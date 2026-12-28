"""
Production Security Layer for CB Radar Server.
Zero external dependencies — stdlib hashlib, hmac, secrets, time.

Protections:
- PBKDF2-HMAC-SHA256 salted password hashing for Admin authentication
- HMAC-SHA256 signed HttpOnly, SameSite=Strict session tokens with TTL
- Per-IP sliding-window rate limiting for public APIs
- Login brute-force lockout (5 failed attempts -> 10 min cooldown)
- Strict HTTP security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Dict, List, Optional, Tuple


SECURITY_HEADERS: Dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    ),
}


def hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iters_s, salt_hex, dk_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters_s),
        )
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


class SecurityManager:
    def __init__(self, secret_key: str, session_ttl_sec: int = 86400 * 7):
        self._secret = secret_key.encode("utf-8")
        self._ttl = session_ttl_sec
        self._lock = threading.Lock()
        # IP -> list of request timestamps
        self._rate_hits: Dict[str, List[float]] = {}
        # IP -> (fail_count, locked_until_ts)
        self._login_fails: Dict[str, Tuple[int, float]] = {}

    def check_rate_limit(self, ip: str, max_reqs: int = 90, window_sec: int = 60) -> bool:
        now = time.time()
        with self._lock:
            hits = [t for t in self._rate_hits.get(ip, []) if now - t < window_sec]
            if len(hits) >= max_reqs:
                self._rate_hits[ip] = hits
                return False
            hits.append(now)
            self._rate_hits[ip] = hits
            # Periodic cleanup to avoid unbounded memory growth
            if len(self._rate_hits) > 2000:
                self._rate_hits = {
                    k: v for k, v in self._rate_hits.items() if v and now - v[-1] < window_sec
                }
            return True

    def is_login_locked(self, ip: str) -> Tuple[bool, int]:
        now = time.time()
        with self._lock:
            cnt, until = self._login_fails.get(ip, (0, 0.0))
            if until > now:
                return True, int(until - now)
            return False, 0

    def record_login_result(self, ip: str, success: bool) -> None:
        now = time.time()
        with self._lock:
            if success:
                self._login_fails.pop(ip, None)
                return
            cnt, _ = self._login_fails.get(ip, (0, 0.0))
            cnt += 1
            locked_until = now + 600 if cnt >= 5 else 0.0
            self._login_fails[ip] = (cnt, locked_until)

    def create_session_token(self, subject: str = "admin") -> str:
        payload = {
            "sub": subject,
            "iat": int(time.time()),
            "exp": int(time.time()) + self._ttl,
            "jti": secrets.token_hex(8),
        }
        raw = base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":")).encode("utf-8")
        ).decode("ascii")
        sig = hmac.new(self._secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{raw}.{sig}"

    def verify_session_token(self, token: str) -> bool:
        if not token or "." not in token:
            return False
        raw, sig = token.rsplit(".", 1)
        expected = hmac.new(self._secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return False
        try:
            data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
            return int(data.get("exp", 0)) > int(time.time())
        except Exception:
            return False

    @staticmethod
    def parse_cookie(cookie_header: str, name: str) -> str:
        if not cookie_header:
            return ""
        for part in cookie_header.split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v.strip()
        return ""
