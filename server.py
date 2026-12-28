"""
CB Radar Cloud Server — Hardened Production HTTP Server & Daily Scheduler.
Zero external dependencies — Python 3.9+ stdlib only.

Security Architecture:
- Public visitors: Strictly read-only endpoints (/api/public/*), rate-limited per IP,
  never exposed to server secrets or admin actions.
- Admin panel: PBKDF2-SHA256 salted password + HMAC-SHA256 HttpOnly SameSite=Strict
  cookie session + 5-attempt login lockout.
- Full HTTP security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy).
- Also supports local preview mode (--host 127.0.0.1) and public server mode (--host 0.0.0.0).
"""
from __future__ import annotations

import argparse
import gzip
import json
import mimetypes
import os
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from fetcher import run_full_fetch
from llm_analyzer import analyze_announcements_with_llm
from security import SECURITY_HEADERS, SecurityManager, verify_password
from storage import Storage

WEB_DIR = os.path.join(BASE_DIR, "web")
COOKIE_NAME = "cb_radar_admin"

storage = Storage()
sec = SecurityManager(storage.get_or_create_session_secret())
USE_SECURE_COOKIE = os.environ.get("CB_SECURE_COOKIE", "0") == "1"

task_lock = threading.Lock()
task_state: Dict[str, Any] = {
    "running": False,
    "message": "就绪",
    "last_error": "",
    "last_finished_at": "",
}


def trigger_fetch_async(run_llm: bool = False) -> bool:
    with task_lock:
        if task_state["running"]:
            return False
        task_state["running"] = True
        task_state["message"] = "正在初始化全市场抓取..."
        task_state["last_error"] = ""

    def _worker() -> None:
        try:
            def _progress(msg: str) -> None:
                with task_lock:
                    task_state["message"] = msg

            run_full_fetch(storage, progress_cb=_progress, run_llm=run_llm)
            with task_lock:
                task_state["last_finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                task_state["message"] = "最新全市场数据已更新"
        except Exception as e:
            with task_lock:
                task_state["last_error"] = str(e)
                task_state["message"] = f"抓取失败: {e}"
        finally:
            with task_lock:
                task_state["running"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return True


def scheduler_loop() -> None:
    fired = set()
    while True:
        try:
            cfg = storage.get_config(mask_secrets=False)
            if cfg.get("auto_schedule", True):
                now = datetime.now()
                if now.weekday() < 5:
                    hm = now.strftime("%H:%M")
                    slot = f"{now.strftime('%Y-%m-%d')}_{hm}"
                    slots = [
                        t.strip()
                        for t in str(cfg.get("schedule_times") or "15:35,20:30").replace("，", ",").split(",")
                        if t.strip()
                    ]
                    if hm in slots and slot not in fired:
                        fired.add(slot)
                        print(f"[Scheduler] {now.strftime('%Y-%m-%d %H:%M:%S')} 触发定时抓取...")
                        trigger_fetch_async(run_llm=bool(cfg.get("llm_api_key")))
                if len(fired) > 30:
                    fired.clear()
        except Exception as e:
            print(f"[Scheduler] Error: {e}")
        time.sleep(25)


class SecureCBRadarHandler(BaseHTTPRequestHandler):
    server_version = "CBRadar/2.0"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        if args and isinstance(args[0], str) and ("POST" in args[0] or "401" in str(args) or "429" in str(args)):
            super().log_message(format, *args)

    def _client_ip(self) -> str:
        # Respect X-Real-IP only when behind local Nginx reverse proxy
        if self.client_address[0] in ("127.0.0.1", "::1"):
            real = self.headers.get("X-Real-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            if real:
                return real
        return self.client_address[0]

    def _is_admin(self) -> bool:
        tok = sec.parse_cookie(self.headers.get("Cookie", ""), COOKIE_NAME)
        return sec.verify_session_token(tok)

    def _send_common_headers(self) -> None:
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)

    def _send_json(self, data: Any, status: int = 200, extra_headers: Dict[str, str] | None = None) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        use_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower() and len(raw) > 2048
        body = gzip.compress(raw, compresslevel=5) if use_gzip else raw

        self.send_response(status)
        self._send_common_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 256_000:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def _serve_static(self, req_path: str) -> None:
        clean = urllib.parse.unquote(req_path.split("?", 1)[0]).lstrip("/")
        if not clean:
            clean = "index.html"
        web_root = os.path.realpath(WEB_DIR)
        target = os.path.realpath(os.path.join(web_root, clean))
        if not target.startswith(web_root + os.sep) or not os.path.isfile(target):
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        ctype, _ = mimetypes.guess_type(target)
        ctype = ctype or "application/octet-stream"
        if ctype.startswith(("text/", "application/javascript", "application/json")):
            ctype += "; charset=utf-8"

        with open(target, "rb") as f:
            raw = f.read()
        use_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower() and len(raw) > 1024
        body = gzip.compress(raw, compresslevel=5) if use_gzip else raw

        self.send_response(200)
        self._send_common_headers()
        self.send_header("Content-Type", ctype)
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        ip = self._client_ip()
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path.startswith("/api/"):
            if not sec.check_rate_limit(ip, max_reqs=120, window_sec=60):
                self._send_json({"error": "请求过于频繁，请稍后再试"}, status=429)
                return

        if path == "/api/health":
            self._send_json({"ok": True, "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
            return

        if path == "/api/public/meta":
            with task_lock:
                running = task_state["running"]
                msg = task_state["message"]
            meta = storage.get_public_meta()
            meta.update({
                "is_admin": self._is_admin(),
                "running": running,
                "status_message": msg,
                "dates": storage.list_dates(),
            })
            self._send_json(meta)
            return

        if path == "/api/public/snapshot":
            date_param = (qs.get("date") or [None])[0]
            snap = storage.get_snapshot(date_param)
            self._send_json({
                "has_data": bool(snap),
                "dates": storage.list_dates(),
                "snapshot": snap,
            })
            return

        if path == "/api/public/announcements":
            scope = (qs.get("scope") or ["all"])[0]
            date_param = (qs.get("date") or [None])[0]
            codes_param = (qs.get("codes") or [""])[0].strip()
            bond_codes = None
            if codes_param:
                bond_codes = [c.strip() for c in codes_param.split(",") if c.strip()][:150]
            elif scope == "top50":
                snap = storage.get_snapshot(date_param)
                if snap:
                    bond_codes = [b["bond_code"] for b in snap.get("bonds", [])[:50]]
            items = storage.get_announcements(limit=160, bond_codes=bond_codes)
            self._send_json({"items": items, "count": len(items)})
            return

        if path == "/api/admin/config":
            if not self._is_admin():
                self._send_json({"error": "需要管理员登录"}, status=401)
                return
            self._send_json(storage.get_config(mask_secrets=True))
            return

        if path == "/api/admin/status":
            if not self._is_admin():
                self._send_json({"error": "需要管理员登录"}, status=401)
                return
            with task_lock:
                st = dict(task_state)
            self._send_json(st)
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        ip = self._client_ip()
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if not sec.check_rate_limit(ip, max_reqs=40, window_sec=60):
            self._send_json({"error": "请求过于频繁，请稍后再试"}, status=429)
            return

        if path == "/api/admin/login":
            locked, wait_s = sec.is_login_locked(ip)
            if locked:
                self._send_json({"error": f"密码尝试次数过多，请 {wait_s} 秒后再试"}, status=429)
                return
            body = self._read_json_body()
            pwd = str(body.get("password") or "")
            if not verify_password(pwd, storage.get_admin_password_hash()):
                sec.record_login_result(ip, False)
                self._send_json({"error": "管理员密码错误"}, status=401)
                return
            sec.record_login_result(ip, True)
            tok = sec.create_session_token("admin")
            cookie_val = f"{COOKIE_NAME}={tok}; Path=/; HttpOnly; SameSite=Strict; Max-Age={86400 * 7}"
            if USE_SECURE_COOKIE:
                cookie_val += "; Secure"
            self._send_json({"ok": True}, extra_headers={"Set-Cookie": cookie_val})
            return

        if path == "/api/admin/logout":
            cookie_val = f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
            self._send_json({"ok": True}, extra_headers={"Set-Cookie": cookie_val})
            return

        # All remaining POST endpoints strictly require valid Admin session
        if not self._is_admin():
            self._send_json({"error": "权限不足，请先登录管理员"}, status=401)
            return

        if path == "/api/admin/refresh":
            body = self._read_json_body()
            started = trigger_fetch_async(run_llm=bool(body.get("run_llm", False)))
            with task_lock:
                st = dict(task_state)
            self._send_json({"started": started, "status": st})
            return

        if path == "/api/admin/config":
            body = self._read_json_body()
            new_pwd = str(body.pop("new_admin_password", "") or "").strip()
            if new_pwd:
                if len(new_pwd) < 8:
                    self._send_json({"error": "新管理员密码长度不能少于 8 位"}, status=400)
                    return
                storage.set_admin_password(new_pwd)
            updated = storage.save_config(body)
            self._send_json({"ok": True, "config": updated})
            return

        if path == "/api/admin/announcements/analyze":
            cfg = storage.get_config(mask_secrets=False)
            if not cfg.get("llm_api_key"):
                self._send_json({"error": "请先在管理员配置中填写 LLM API Key"}, status=400)
                return
            body = self._read_json_body()
            codes = body.get("codes")
            bond_codes = codes[:120] if isinstance(codes, list) and codes else None
            candidates = [
                a for a in storage.get_announcements(limit=60, bond_codes=bond_codes)
                if not a.get("ai_summary")
            ][:15]
            if not candidates:
                self._send_json({"ok": True, "analyzed": 0, "message": "当前范围内最新公告均已解读完成"})
                return
            results, err = analyze_announcements_with_llm(
                candidates,
                str(cfg.get("llm_base_url") or ""),
                str(cfg.get("llm_api_key") or ""),
                str(cfg.get("llm_model") or ""),
            )
            if err:
                self._send_json({"error": err}, status=502)
                return
            for r in results:
                storage.update_announcement_ai(r["art_code"], r["summary"], r["sentiment"])
            self._send_json({"ok": True, "analyzed": len(results), "message": f"已完成 {len(results)} 条公告的 AI 解读"})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Unknown endpoint")


def main() -> None:
    parser = argparse.ArgumentParser(description="CB Radar Cloud Server (安全前后端版)")
    parser.add_argument("--host", default=os.environ.get("CB_HOST", "127.0.0.1"), help="绑定地址 (服务器填 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("CB_PORT", "8765")), help="监听端口 (默认 8765)")
    parser.add_argument("--fetch-now", action="store_true", help="立即执行一次全市场抓取并退出")
    parser.add_argument("--reset-password", default="", help="重置管理员密码并退出")
    args = parser.parse_args()

    if args.reset_password:
        if len(args.reset_password) < 8:
            print("错误：管理员密码至少需要 8 位")
            sys.exit(1)
        storage.set_admin_password(args.reset_password)
        print("管理员密码已安全更新（PBKDF2-SHA256 哈希存储）。")
        return

    gen_pwd, created = storage.ensure_admin_password(os.environ.get("CB_ADMIN_PASSWORD"))

    if args.fetch_now:
        res = run_full_fetch(storage, progress_cb=lambda m: print(f"[Fetch] {m}"))
        print("[Done]", json.dumps(res, ensure_ascii=False))
        return

    threading.Thread(target=scheduler_loop, daemon=True).start()

    today = datetime.now().strftime("%Y-%m-%d")
    latest = storage.get_snapshot()
    if not latest or latest.get("trade_date") != today:
        trigger_fetch_async(run_llm=False)

    server = ThreadingHTTPServer((args.host, args.port), SecureCBRadarHandler)
    print("=" * 62)
    print("  CB Radar Cloud Server (可转债每日雷达 · 安全服务端版) 已启动")
    print(f"  监听地址: http://{args.host}:{args.port}")
    if created and gen_pwd:
        print(f"  [首次启动] 已生成随机管理员密码: {gen_pwd}")
        print("  请妥善保存！可在右上角「管理」登录后修改，或运行 --reset-password 重置")
    print("  安全防护: 公开只读分离 · HttpOnly 会话 · 频率限流 · CSP 防护头")
    print("=" * 62)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在安全关闭服务...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
