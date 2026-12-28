"""
Full-Market A-Share Convertible Bond Data Fetcher for CB Radar Server.
Zero external dependencies — Python standard library only.

Verified live data engines:
1. Full-market quotes: Eastmoney push2 (primary, includes main net capital inflow)
   with automatic fallback to Sina Finance hskzz_z + Jisilu/Eastmoney conversion data.
2. Redemption progress (满足强赎天数): Jisilu redeem_list (primary, ~308 CBs)
   with automatic fallback to Eastmoney 30-day stock K-lines self-calculation.
3. Downward revision progress (满足下修天数) [NEW]: Jisilu adjust_list (primary, ~308 CBs)
   parsing exact clause days (10/15/20), satisfied days, trigger price, cooling days & PB,
   with automatic Eastmoney K-line fallback.
4. Conversion Start Date (转股日期) [NEW]: convert_dt + days_to_convert (exact countdown).
5. Exact Actual Circulating Balance (实际流通余额): Eastmoney RPT_BOND_CB_HOLDER
   cross-matched with RPT_F10_EH_HOLDERS (stock top-10 shareholders) to deduct
   controlling/major shareholders' locked CB holdings, plus top-10-deducted caliber.
6. New Announcements: Eastmoney KZZ announcements (np-anotice-stock, ann_type=KZZ).
"""
from __future__ import annotations

import concurrent.futures
import gzip
import html
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from llm_analyzer import analyze_announcements_with_llm
from risk_engine import classify_announcement, evaluate_bond_risks
from storage import Storage

SSL_CTX = ssl.create_default_context()

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "close",
}

PUBLIC_INST_KEYWORDS = (
    "基金",
    "证券投资",
    "信托",
    "保险",
    "社保",
    "中央结算",
    "资产管理",
    "理财",
    "券商",
    "年金",
    "UBS",
    "MORGAN",
    "GOLDMAN",
    "QFII",
    "银行股份",
    "证券股份",
    "全国社会保障",
)

CN_NUM_MAP = {"五": 5, "十": 10, "十五": 15, "二十": 20, "二十五": 25, "三十": 30}


def _http_json(
    url: str,
    extra_headers: Optional[Dict[str, str]] = None,
    post_data: Optional[bytes] = None,
    timeout: int = 16,
    retries: int = 1,
) -> Any:
    headers = dict(BASE_HEADERS)
    if extra_headers:
        headers.update(extra_headers)
    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=post_data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8-sig", errors="replace"))
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.45 * (attempt + 1))
    raise last_err  # type: ignore[misc]


def _to_float(val: Any) -> Optional[float]:
    if val is None or val == "-" or val == "" or val == "member":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or val == "-" or val == "" or val == "member":
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<br\s*/?>", " ", raw, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def _secucode_of(bond_code: str, market_int: int) -> str:
    suffix = "SH" if market_int == 1 or bond_code.startswith("11") else "SZ"
    return f"{bond_code}.{suffix}"


def _stock_secid(stock_code: str) -> str:
    if not stock_code:
        return ""
    prefix = "1" if stock_code.startswith(("6", "9")) else "0"
    return f"{prefix}.{stock_code}"


def _parse_adjust_clause_days(tc: str) -> Tuple[int, int]:
    """Parse (need_days, window_days) from Chinese downward-revision clause text."""
    if not tc:
        return 15, 30
    window = 30
    need = 15
    m_win = re.search(r"连续\s*(\d+|三十|二十|十五|十)\s*个?交易日", tc)
    if m_win:
        tok = m_win.group(1)
        window = int(tok) if tok.isdigit() else CN_NUM_MAP.get(tok, 30)
    m_need = re.search(r"至少有?\s*(\d+|二十五|二十|十五|十|五)\s*个?交易日", tc)
    if m_need:
        tok = m_need.group(1)
        need = int(tok) if tok.isdigit() else CN_NUM_MAP.get(tok, 15)
    return need, window


def _days_between_today(date_str: str) -> Optional[int]:
    if not date_str:
        return None
    try:
        d = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        return (d - datetime.now().date()).days
    except ValueError:
        return None


# ---------- 1. Realtime Quotes (Eastmoney + Sina Fallback) ----------
def fetch_sina_realtime_fallback() -> Tuple[List[Dict[str, Any]], int]:
    bonds = []
    seen = set()
    for page in range(1, 7):
        url = (
            "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            f"Market_Center.getHQNodeDataSimple?page={page}&num=80&sort=volume&asc=0&node=hskzz_z"
        )
        rows = _http_json(url, {"Referer": "https://vip.stock.finance.sina.com.cn/"}, retries=2)
        if not rows or not isinstance(rows, list):
            break
        for r in rows:
            code = str(r.get("code") or "").strip()
            if not code or code in seen:
                continue
            seen.add(code)
            sym = str(r.get("symbol") or "").lower()
            market = 1 if sym.startswith("sh") or code.startswith("11") else 0
            price = _to_float(r.get("trade"))
            vol_zhang = _to_int(r.get("volume"), 0)
            amt = _to_float(r.get("amount")) or 0.0
            bonds.append({
                "bond_code": code,
                "market": market,
                "bond_name": str(r.get("name") or "").strip(),
                "price": price,
                "change_pct": _to_float(r.get("changepercent")),
                "volume": vol_zhang // 10,
                "amount_wan": round(amt / 1e4, 2),
                "turnover_rt": None,
                "net_inflow_wan": None,
                "net_inflow_ratio": None,
                "convert_price": None,
                "convert_value": None,
                "premium_rt": None,
                "pure_bond_value": None,
                "est_remaining_em": None,
            })
        if len(rows) < 80:
            break
        time.sleep(0.12)
    bonds.sort(key=lambda x: (x["volume"] or 0, x["amount_wan"] or 0), reverse=True)
    return bonds, len(bonds)


def fetch_eastmoney_realtime() -> Tuple[List[Dict[str, Any]], int, str]:
    fields = (
        "f2,f3,f4,f5,f6,f7,f8,f12,f13,f14,f15,f16,f17,f18,f20,f21,"
        "f62,f184,f227,f235,f236,f237,f238,f241,f242"
    )
    bonds = []
    seen_codes = set()
    total = 0

    try:
        for pn in range(1, 8):
            url = (
                "https://push2.eastmoney.com/api/qt/clist/get"
                f"?pn={pn}&pz=100&po=1&np=1"
                "&ut=bd1d9ddb04089700cf9c27f6f7426281&fltt=2&invt=2"
                f"&fid=f5&fs=b:MK0354&fields={fields}"
            )
            if pn > 1:
                time.sleep(0.35)
            res = _http_json(url, {"Referer": "https://quote.eastmoney.com/"}, retries=2)
            data = res.get("data") or {}
            diff = data.get("diff") or []
            if pn == 1:
                total = _to_int(data.get("total"), len(diff))
            if not diff:
                break

            for row in diff:
                code = str(row.get("f12", "")).strip()
                if not code or code in seen_codes:
                    continue
                seen_codes.add(code)
                price = _to_float(row.get("f2"))
                vol = _to_int(row.get("f5"), 0)
                amt = _to_float(row.get("f6")) or 0.0
                net_inflow = _to_float(row.get("f62"))
                float_mv = _to_float(row.get("f20"))
                est_rem = None
                if float_mv and price and price > 0:
                    est_rem = round((float_mv / price * 100.0) / 1e8, 3)

                bonds.append({
                    "bond_code": code,
                    "market": _to_int(row.get("f13"), 0),
                    "bond_name": str(row.get("f14", "")).strip(),
                    "price": price,
                    "change_pct": _to_float(row.get("f3")),
                    "volume": vol,
                    "amount_wan": round(amt / 1e4, 2),
                    "turnover_rt": _to_float(row.get("f8")),
                    "net_inflow_wan": round(net_inflow / 1e4, 2) if net_inflow is not None else None,
                    "net_inflow_ratio": _to_float(row.get("f184")),
                    "convert_price": _to_float(row.get("f235")),
                    "convert_value": _to_float(row.get("f236")),
                    "premium_rt": _to_float(row.get("f237")),
                    "pure_bond_value": _to_float(row.get("f227")),
                    "est_remaining_em": est_rem,
                })

            if total and len(bonds) >= total:
                break

        if bonds:
            bonds.sort(key=lambda x: (x["volume"] or 0, x["amount_wan"] or 0), reverse=True)
            return bonds, total or len(bonds), "eastmoney"
    except Exception:
        pass

    sina_bonds, sina_total = fetch_sina_realtime_fallback()
    return sina_bonds, sina_total, "sina_fallback"


# ---------- 2. Jisilu Redemption Progress ----------
def fetch_jisilu_redeem_map(cookie: str = "") -> Dict[str, Dict[str, Any]]:
    headers = {
        "Origin": "https://www.jisilu.cn",
        "Referer": "https://www.jisilu.cn/data/cbnew/redeem/",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
    if cookie:
        headers["Cookie"] = cookie

    res = _http_json(
        "https://www.jisilu.cn/data/cbnew/redeem_list/",
        extra_headers=headers,
        post_data=b"rp=600",
        timeout=16,
        retries=2,
    )
    rows = res.get("rows") or []
    if not rows:
        raise RuntimeError("Jisilu redeem_list returned 0 rows")

    today_str = datetime.now().strftime("%Y-%m-%d")
    out: Dict[str, Dict[str, Any]] = {}
    for item in rows:
        cell = item.get("cell") or {}
        bid = str(cell.get("bond_id", "")).strip()
        if not bid:
            continue
        real_days = _to_int(cell.get("redeem_real_days"), 0)
        need_days = _to_int(cell.get("redeem_count_days"), 15) or 15
        total_days = _to_int(cell.get("redeem_total_days"), 30) or 30
        flag = str(cell.get("redeem_flag") or "").upper()
        raw_count = _strip_html(str(cell.get("redeem_count") or ""))
        convert_dt = str(cell.get("convert_dt") or "").strip()[:10]

        if flag == "Y":
            status = "已公告强赎"
            satisfied = True
        elif flag == "N":
            status = "暂不行使强赎"
            satisfied = False
        elif "临近到期" in raw_count:
            status = "临近到期"
            satisfied = False
        elif real_days >= need_days or "已满足强赎" in raw_count:
            status = "已满足强赎条件"
            satisfied = True
        elif real_days > 0:
            status = f"计数中({real_days}/{need_days})"
            satisfied = False
        elif convert_dt and convert_dt > today_str:
            status = "未到转股期"
            satisfied = False
        else:
            status = "未触发"
            satisfied = False

        out[bid] = {
            "stock_code": str(cell.get("stock_id") or "").strip(),
            "stock_name": str(cell.get("stock_nm") or "").strip(),
            "stock_price": _to_float(cell.get("sprice")),
            "convert_price": _to_float(cell.get("convert_price")),
            "orig_iss_amt": _to_float(cell.get("orig_iss_amt")),
            "curr_iss_amt": _to_float(cell.get("curr_iss_amt")),
            "redeem_flag": flag,
            "redeem_real_days": real_days,
            "redeem_count_days": need_days,
            "redeem_total_days": total_days,
            "redeem_satisfied": satisfied,
            "redeem_status": status,
            "redeem_count_text": raw_count,
            "force_redeem_price": _to_float(cell.get("force_redeem_price")),
            "redeem_dt": str(cell.get("redeem_dt") or "").strip(),
            "recount_dt": str(cell.get("recount_dt") or "").strip(),
            "force_redeem_detail": str(cell.get("force_redeem") or "").strip(),
            "maturity_dt": str(cell.get("maturity_dt") or "").strip(),
            "convert_dt": convert_dt,
            "redeem_source": "集思录",
        }
    return out


# ---------- 3. Jisilu Downward Revision Progress (满足下修天数) ----------
def fetch_jisilu_adjust_map(cookie: str = "") -> Dict[str, Dict[str, Any]]:
    """Fetch full downward-revision (下修) progress for all ~308 active CBs from Jisilu adjust_list."""
    headers = {
        "Origin": "https://www.jisilu.cn",
        "Referer": "https://www.jisilu.cn/data/cbnew/",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
    if cookie:
        headers["Cookie"] = cookie

    res = _http_json(
        "https://www.jisilu.cn/data/cbnew/adjust_list/",
        extra_headers=headers,
        post_data=b"rp=600",
        timeout=16,
        retries=2,
    )
    rows = res.get("rows") or []
    if not rows:
        raise RuntimeError("Jisilu adjust_list returned 0 rows")

    out: Dict[str, Dict[str, Any]] = {}
    for item in rows:
        cell = item.get("cell") or {}
        bid = str(cell.get("bond_id", "")).strip()
        if not bid:
            continue

        tc = str(cell.get("adjust_tc") or "")
        need_days, total_days = _parse_adjust_clause_days(tc)
        rem_days = _to_int(cell.get("adjust_remain_days"), -1)
        drdays = _to_int(cell.get("drdays"), 0)
        adj_tips = str(cell.get("adj_tips") or "").strip()
        trig_price = _to_float(cell.get("threshold_value"))
        ratio = _to_int(cell.get("adjust_price_ratio"), 85) or 85
        pb = _to_float(cell.get("pb"))
        raw_count = _strip_html(str(cell.get("adjust_count") or ""))
        if raw_count == "member":
            raw_count = ""

        # Decode satisfied days cleanly:
        #   rem == 0 -> 已满足下修 (need_days / need_days)
        #   0 < rem < need_days -> 计数中 (need_days - rem) / need_days
        #   rem == -1 & drdays > 0 -> 暂不下修冷却中 (还需 drdays 天重算)
        #   otherwise -> 未触发 (0 / need_days)
        if rem_days == 0:
            real_days = need_days
            satisfied = True
            status = "已满足下修"
            cooling = False
        elif 0 < rem_days < need_days:
            real_days = max(0, need_days - rem_days)
            satisfied = False
            status = f"下修计数({real_days}/{need_days})"
            cooling = False
        elif rem_days == -1 and drdays > 0:
            real_days = 0
            satisfied = False
            status = f"暂不下修({drdays}天)"
            cooling = True
        else:
            real_days = 0
            satisfied = False
            status = "未触发"
            cooling = False

        # If member adjust_count text is available (e.g., "14/15 | 30"), refine real_days
        m_cnt = re.search(r"(\d+)\s*/\s*(\d+)", raw_count)
        if m_cnt:
            real_days = int(m_cnt.group(1))
            need_days = int(m_cnt.group(2)) or need_days
            if real_days >= need_days:
                satisfied = True
                status = "已满足下修"
            elif real_days > 0:
                status = f"下修计数({real_days}/{need_days})"

        out[bid] = {
            "adjust_real_days": real_days,
            "adjust_count_days": need_days,
            "adjust_total_days": total_days,
            "adjust_remain_days": rem_days,
            "adjust_satisfied": satisfied,
            "adjust_cooling": cooling,
            "adjust_cooling_days": drdays if cooling else 0,
            "adjust_status": status,
            "adjust_trig_price": trig_price,
            "adjust_ratio": ratio,
            "adjust_tc": tc,
            "adjust_tips": adj_tips,
            "pb": pb,
            "adjust_source": "集思录",
        }
    return out


# ---------- 4. Eastmoney Fallback Calculators (Redeem + Adjust K-lines) ----------
def compute_kline_fallbacks_eastmoney(
    bonds: List[Dict[str, Any]],
    meta_map: Dict[str, Dict[str, Any]],
    recent_by_bond: Dict[str, List[Dict[str, Any]]],
    redeem_map: Dict[str, Dict[str, Any]],
    adjust_map: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Self-calculate redemption and downward-revision days via Eastmoney 30-day K-lines when Jisilu is unavailable."""
    today_str = datetime.now().strftime("%Y-%m-%d")
    fb_redeem: Dict[str, Dict[str, Any]] = {}
    fb_adjust: Dict[str, Dict[str, Any]] = {}
    need_kline: Dict[str, Tuple[str, Optional[float], Optional[float], str]] = {}

    for b in bonds:
        code = b["bond_code"]
        mt = meta_map.get(code, {})
        stock_code = mt.get("stock_code") or redeem_map.get(code, {}).get("stock_code") or ""
        convert_dt = mt.get("transfer_start_date") or redeem_map.get(code, {}).get("convert_dt") or ""
        cp = b.get("convert_price") or redeem_map.get(code, {}).get("convert_price") or mt.get("transfer_price")
        redeem_trig = mt.get("redeem_trig_price") or (round(cp * 1.30, 2) if cp else None)
        adjust_trig = round(cp * 0.85, 2) if cp else None

        want_r = code not in redeem_map
        want_a = code not in adjust_map
        if not want_r and not want_a:
            continue

        anns = recent_by_bond.get(code, [])
        ann_titles = " ".join(a.get("title", "") for a in anns)

        if want_r:
            if str(mt.get("is_redeem") or "").strip() == "是" or any(k in ann_titles for k in ("实施赎回", "提前赎回实施")):
                fb_redeem[code] = {
                    "stock_code": stock_code,
                    "stock_name": mt.get("stock_name") or "",
                    "redeem_flag": "Y",
                    "redeem_real_days": 15,
                    "redeem_count_days": 15,
                    "redeem_total_days": 30,
                    "redeem_satisfied": True,
                    "redeem_status": "已公告强赎",
                    "force_redeem_price": redeem_trig,
                    "maturity_dt": mt.get("expire_date") or "",
                    "convert_dt": convert_dt,
                    "redeem_source": "东财K线自算",
                }
                want_r = False
            elif any(k in ann_titles for k in ("不行使", "不提前赎回")):
                fb_redeem[code] = {
                    "stock_code": stock_code,
                    "stock_name": mt.get("stock_name") or "",
                    "redeem_flag": "N",
                    "redeem_real_days": 0,
                    "redeem_count_days": 15,
                    "redeem_total_days": 30,
                    "redeem_satisfied": False,
                    "redeem_status": "暂不行使强赎",
                    "force_redeem_price": redeem_trig,
                    "maturity_dt": mt.get("expire_date") or "",
                    "convert_dt": convert_dt,
                    "redeem_source": "东财K线自算",
                }
                want_r = False
            elif convert_dt and convert_dt > today_str:
                fb_redeem[code] = {
                    "stock_code": stock_code,
                    "stock_name": mt.get("stock_name") or "",
                    "redeem_flag": "X",
                    "redeem_real_days": 0,
                    "redeem_count_days": 15,
                    "redeem_total_days": 30,
                    "redeem_satisfied": False,
                    "redeem_status": "未到转股期",
                    "force_redeem_price": redeem_trig,
                    "maturity_dt": mt.get("expire_date") or "",
                    "convert_dt": convert_dt,
                    "redeem_source": "东财K线自算",
                }
                want_r = False

        if want_a and any(k in ann_titles for k in ("不向下修正", "暂不修正")):
            fb_adjust[code] = {
                "adjust_real_days": 0,
                "adjust_count_days": 15,
                "adjust_total_days": 30,
                "adjust_remain_days": -1,
                "adjust_satisfied": False,
                "adjust_cooling": True,
                "adjust_cooling_days": 0,
                "adjust_status": "近期暂不下修",
                "adjust_trig_price": adjust_trig,
                "adjust_ratio": 85,
                "adjust_source": "东财K线自算",
            }
            want_a = False

        if (want_r or want_a) and stock_code:
            need_kline[code] = (
                stock_code,
                redeem_trig if want_r else None,
                adjust_trig if want_a else None,
                convert_dt,
            )

    def _fetch_one(item: Tuple[str, Tuple[str, Optional[float], Optional[float], str]]):
        code, (s_code, r_trig, a_trig, conv_dt) = item
        secid = _stock_secid(s_code)
        url = (
            "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f53"
            "&klt=101&fqt=0&end=20500101&lmt=30"
        )
        try:
            r = _http_json(url, {"Referer": "https://quote.eastmoney.com/"}, timeout=10, retries=1)
            klines = (r.get("data") or {}).get("klines") or []
            r_hits, a_hits = 0, 0
            last_c = None
            for row in klines:
                parts = row.split(",")
                if len(parts) < 2:
                    continue
                d_str, c_val = parts[0], float(parts[1])
                last_c = c_val
                if r_trig and (not conv_dt or d_str >= conv_dt) and c_val >= round(r_trig, 2) - 1e-6:
                    r_hits += 1
                if a_trig and c_val < round(a_trig, 2) + 1e-6:
                    a_hits += 1
            return code, r_hits if r_trig else None, a_hits if a_trig else None, last_c
        except Exception:
            return code, None, None, None

    if need_kline:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            for code, r_hits, a_hits, last_c in ex.map(_fetch_one, need_kline.items()):
                mt = meta_map.get(code, {})
                _, r_trig, a_trig, conv_dt = need_kline[code]
                if r_hits is not None:
                    sat = r_hits >= 15
                    st = "已满足强赎条件" if sat else (f"计数中({r_hits}/15)" if r_hits > 0 else "未触发")
                    fb_redeem[code] = {
                        "stock_code": mt.get("stock_code") or "",
                        "stock_name": mt.get("stock_name") or "",
                        "stock_price": last_c,
                        "redeem_flag": "X",
                        "redeem_real_days": r_hits,
                        "redeem_count_days": 15,
                        "redeem_total_days": 30,
                        "redeem_satisfied": sat,
                        "redeem_status": st,
                        "redeem_count_text": f"{r_hits}/15 | 30 (东财自算)",
                        "force_redeem_price": r_trig,
                        "maturity_dt": mt.get("expire_date") or "",
                        "convert_dt": conv_dt,
                        "redeem_source": "东财K线自算",
                    }
                if a_hits is not None:
                    sat = a_hits >= 15
                    st = "已满足下修" if sat else (f"下修计数({a_hits}/15)" if a_hits > 0 else "未触发")
                    fb_adjust[code] = {
                        "adjust_real_days": a_hits,
                        "adjust_count_days": 15,
                        "adjust_total_days": 30,
                        "adjust_remain_days": max(0, 15 - a_hits),
                        "adjust_satisfied": sat,
                        "adjust_cooling": False,
                        "adjust_cooling_days": 0,
                        "adjust_status": st,
                        "adjust_trig_price": a_trig,
                        "adjust_ratio": 85,
                        "adjust_source": "东财K线自算",
                    }
    return fb_redeem, fb_adjust


# ---------- 5. Eastmoney Metadata & Exact Holder Float ----------
def fetch_eastmoney_cb_meta(target_codes: List[str]) -> Dict[str, Dict[str, Any]]:
    needed = set(target_codes)
    meta: Dict[str, Dict[str, Any]] = {}
    cols = (
        "SECURITY_CODE,RATING,ACTUAL_ISSUE_SCALE,LISTING_DATE,EXPIRE_DATE,"
        "CONVERT_STOCK_CODE,SECURITY_SHORT_NAME,TRANSFER_START_DATE,"
        "REDEEM_TRIG_PRICE,IS_REDEEM,TRANSFER_PRICE,TRANSFER_VALUE,TRANSFER_PREMIUM_RATIO"
    )
    for page in (1, 2):
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get"
            f"?reportName=RPT_BOND_CB_LIST&columns={cols}"
            f"&pageNumber={page}&pageSize=500&sortColumns=LISTING_DATE&sortTypes=-1"
        )
        try:
            res = _http_json(url, {"Referer": "https://data.eastmoney.com/"}, retries=1)
            rows = (res.get("result") or {}).get("data") or []
            for r in rows:
                code = str(r.get("SECURITY_CODE") or "").strip()
                if code:
                    meta[code] = {
                        "rating": str(r.get("RATING") or "").strip(),
                        "listing_date": str(r.get("LISTING_DATE") or "")[:10],
                        "expire_date": str(r.get("EXPIRE_DATE") or "")[:10],
                        "transfer_start_date": str(r.get("TRANSFER_START_DATE") or "")[:10],
                        "stock_code": str(r.get("CONVERT_STOCK_CODE") or "").strip(),
                        "stock_name": str(r.get("SECURITY_SHORT_NAME") or "").strip(),
                        "issue_scale": _to_float(r.get("ACTUAL_ISSUE_SCALE")),
                        "redeem_trig_price": _to_float(r.get("REDEEM_TRIG_PRICE")),
                        "is_redeem": str(r.get("IS_REDEEM") or "").strip(),
                        "transfer_price": _to_float(r.get("TRANSFER_PRICE")),
                        "transfer_value": _to_float(r.get("TRANSFER_VALUE")),
                        "premium_rt": _to_float(r.get("TRANSFER_PREMIUM_RATIO")),
                    }
            if needed.issubset(meta.keys()):
                break
        except Exception:
            break
    return meta


def fetch_exact_holder_float_map(
    bonds: List[Dict[str, Any]],
    bond_to_stock: Dict[str, Tuple[str, str, str]],
) -> Dict[str, Dict[str, Any]]:
    secucodes = [_secucode_of(b["bond_code"], b["market"]) for b in bonds]
    stock_codes = sorted({v[0] for v in bond_to_stock.values() if v[0]})
    cb_cutoff = (datetime.now() - timedelta(days=430)).strftime("%Y-%m-%d")
    stk_cutoff = (datetime.now() - timedelta(days=270)).strftime("%Y-%m-%d")

    def _chunk(seq: List[str], size: int) -> List[List[str]]:
        return [seq[i:i + size] for i in range(0, len(seq), size)]

    def _fetch_cb_batch(batch: List[str]) -> List[Dict[str, Any]]:
        in_str = ",".join(f'"{s}"' for s in batch)
        flt = urllib.parse.quote(f'(SECUCODE in ({in_str}))(END_DATE>=\'{cb_cutoff}\')')
        u = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get"
            "?reportName=RPT_BOND_CB_HOLDER"
            "&columns=SECUCODE,END_DATE,HOLDER_NAME,HOLD_NUM,HOLD_RATIO,TYPE"
            f"&filter={flt}&sortColumns=END_DATE,HOLD_RATIO&sortTypes=-1,-1"
            "&pageNumber=1&pageSize=500"
        )
        try:
            r = _http_json(u, {"Referer": "https://data.eastmoney.com/"}, timeout=15, retries=1)
            return (r.get("result") or {}).get("data") or []
        except Exception:
            return []

    def _fetch_stk_batch(batch: List[str]) -> List[Dict[str, Any]]:
        in_str = ",".join(f'"{s}"' for s in batch)
        flt = urllib.parse.quote(f'(SECURITY_CODE in ({in_str}))(END_DATE>=\'{stk_cutoff}\')')
        u = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get"
            "?reportName=RPT_F10_EH_HOLDERS"
            "&columns=SECURITY_CODE,END_DATE,HOLDER_NAME,HOLD_NUM_RATIO"
            f"&filter={flt}&sortColumns=END_DATE&sortTypes=-1"
            "&pageNumber=1&pageSize=500"
        )
        try:
            r = _http_json(u, {"Referer": "https://data.eastmoney.com/"}, timeout=15, retries=1)
            return (r.get("result") or {}).get("data") or []
        except Exception:
            return []

    cb_rows: List[Dict[str, Any]] = []
    stk_rows: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        cb_futs = [ex.submit(_fetch_cb_batch, ch) for ch in _chunk(secucodes, 15)]
        stk_futs = [ex.submit(_fetch_stk_batch, ch) for ch in _chunk(stock_codes, 15)]
        for fut in cb_futs:
            cb_rows.extend(fut.result())
        for fut in stk_futs:
            stk_rows.extend(fut.result())

    stk_latest_dt: Dict[str, str] = {}
    for row in stk_rows:
        sc = str(row.get("SECURITY_CODE") or "").strip()
        dt = str(row.get("END_DATE") or "")[:10]
        if sc and (sc not in stk_latest_dt or dt > stk_latest_dt[sc]):
            stk_latest_dt[sc] = dt

    stk_major_names: Dict[str, Set[str]] = {}
    for row in stk_rows:
        sc = str(row.get("SECURITY_CODE") or "").strip()
        dt = str(row.get("END_DATE") or "")[:10]
        if dt != stk_latest_dt.get(sc):
            continue
        nm = str(row.get("HOLDER_NAME") or "").strip()
        if nm and not any(kw in nm for kw in PUBLIC_INST_KEYWORDS):
            stk_major_names.setdefault(sc, set()).add(nm)

    cb_latest_dt: Dict[str, str] = {}
    by_code: Dict[str, List[Dict[str, Any]]] = {}
    for row in cb_rows:
        sec = str(row.get("SECUCODE") or "").strip()
        code = sec.split(".")[0]
        dt = str(row.get("END_DATE") or "")[:10]
        if not code:
            continue
        if code not in cb_latest_dt or dt > cb_latest_dt[code]:
            cb_latest_dt[code] = dt
        by_code.setdefault(code, []).append(row)

    out: Dict[str, Dict[str, Any]] = {}
    for code, rows in by_code.items():
        latest_dt = cb_latest_dt[code]
        latest = [x for x in rows if str(x.get("END_DATE") or "")[:10] == latest_dt]
        sum_row = next((x for x in latest if str(x.get("TYPE")) == "2"), None)
        indiv = [x for x in latest if str(x.get("TYPE")) == "1"]

        if sum_row and sum_row.get("HOLD_NUM") is not None:
            top10_amt = round(float(sum_row["HOLD_NUM"]) * 100.0 / 1e8, 4)
            top10_ratio = round(float(sum_row.get("HOLD_RATIO") or 0.0), 2)
        else:
            top10_amt = round(sum(float(x.get("HOLD_NUM") or 0.0) * 100.0 / 1e8 for x in indiv), 4)
            top10_ratio = round(sum(float(x.get("HOLD_RATIO") or 0.0) for x in indiv), 2)

        stock_code = bond_to_stock.get(code, ("", "", ""))[0]
        s_names = stk_major_names.get(stock_code, set())

        major_holders = []
        major_amt = 0.0
        major_ratio = 0.0
        for h in indiv:
            h_name = str(h.get("HOLDER_NAME") or "").strip()
            if not h_name or any(kw in h_name for kw in PUBLIC_INST_KEYWORDS):
                continue
            if h_name in s_names:
                amt = round(float(h.get("HOLD_NUM") or 0.0) * 100.0 / 1e8, 4)
                rat = round(float(h.get("HOLD_RATIO") or 0.0), 2)
                major_amt += amt
                major_ratio += rat
                major_holders.append({"name": h_name, "ratio": rat, "amt": round(amt, 3)})

        out[code] = {
            "holder_report_date": latest_dt,
            "major_hold_amt": round(major_amt, 3),
            "major_hold_ratio": round(major_ratio, 2),
            "major_holders": major_holders,
            "top10_hold_amt": round(top10_amt, 3),
            "top10_hold_ratio": round(top10_ratio, 2),
        }
    return out


# ---------- 6. Announcements ----------
def fetch_announcements(
    bond_to_stock: Dict[str, Tuple[str, str, str]],
) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    seen = set()
    stock_to_bond = {v[0]: (k, v[1]) for k, v in bond_to_stock.items() if v[0]}

    for page in (1, 2):
        url = (
            "https://np-anotice-stock.eastmoney.com/api/security/ann"
            f"?sr=-1&page_size=50&page_index={page}&ann_type=KZZ&client_source=web&f_node=0&s_node=0"
        )
        try:
            res = _http_json(url, {"Referer": "https://data.eastmoney.com/"}, retries=1)
            lst = (res.get("data") or {}).get("list") or []
        except Exception:
            break

        for row in lst:
            art_code = str(row.get("art_code") or "").strip()
            if not art_code or art_code in seen:
                continue
            seen.add(art_code)

            title = str(row.get("title") or "").strip()
            notice_date = str(row.get("notice_date") or "")[:10]
            columns = [c.get("column_name", "") for c in (row.get("columns") or []) if c.get("column_name")]
            category = columns[0] if columns else "转债公告"

            bond_code, bond_name, stock_code, stock_name = "", "", "", ""
            for c in row.get("codes") or []:
                ann_t = str(c.get("ann_type") or "")
                sc = str(c.get("stock_code") or "").strip()
                sn = str(c.get("short_name") or "").strip()
                if "KZZ" in ann_t or "Bond" in ann_t or sc.startswith(("11", "12")):
                    bond_code, bond_name = sc, sn
                else:
                    stock_code, stock_name = sc, sn

            if not bond_code and stock_code in stock_to_bond:
                bond_code, bond_name = stock_to_bond[stock_code]
            if not stock_code and bond_code in bond_to_stock:
                stock_code = bond_to_stock[bond_code][0]
                stock_name = bond_to_stock[bond_code][2]

            link_code = stock_code or bond_code
            detail_url = (
                f"https://data.eastmoney.com/notices/detail/{link_code}/{art_code}.html"
                if link_code
                else "https://data.eastmoney.com/notices/kzz.html"
            )
            event_tags, risk_level = classify_announcement(title)

            items.append({
                "art_code": art_code,
                "notice_date": notice_date,
                "bond_code": bond_code,
                "bond_name": bond_name,
                "stock_code": stock_code,
                "stock_name": stock_name,
                "title": title,
                "category": category,
                "url": detail_url,
                "event_tags": event_tags,
                "risk_level": risk_level,
            })
    return items


# ---------- Full Pipeline ----------
def run_full_fetch(
    storage: Storage,
    progress_cb: Optional[Callable[[str], None]] = None,
    run_llm: bool = False,
) -> Dict[str, Any]:
    def log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)

    cfg = storage.get_config(mask_secrets=False)
    cookie = str(cfg.get("jisilu_cookie") or "").strip()

    log("1/7 抓取全市场可转债实时行情与主力资金流...")
    realtime_all, total_market, quote_source = fetch_eastmoney_realtime()
    active_bonds = [b for b in realtime_all if b.get("price") is not None and b.get("price") > 0]
    all_codes = [b["bond_code"] for b in active_bonds]

    log("2/7 抓取集思录全量强赎进度与剩余规模...")
    try:
        redeem_map = fetch_jisilu_redeem_map(cookie)
        jsl_redeem_ok = True
    except Exception:
        redeem_map = {}
        jsl_redeem_ok = False

    log("3/7 抓取集思录全量下修进度与满足下修天数...")
    try:
        adjust_map = fetch_jisilu_adjust_map(cookie)
        jsl_adjust_ok = True
    except Exception:
        adjust_map = {}
        jsl_adjust_ok = False

    log("4/7 抓取东方财富转股起始日、信用评级与条款...")
    meta_map = fetch_eastmoney_cb_meta(all_codes)

    bond_to_stock: Dict[str, Tuple[str, str, str]] = {}
    for b in active_bonds:
        code = b["bond_code"]
        rd = redeem_map.get(code, {})
        mt = meta_map.get(code, {})
        sc = rd.get("stock_code") or mt.get("stock_code") or ""
        sn = rd.get("stock_name") or mt.get("stock_name") or ""
        bond_to_stock[code] = (sc, b["bond_name"], sn)

    log("5/7 抓取最新转债公告并补算缺失强赎/下修天数...")
    ann_items = fetch_announcements(bond_to_stock)
    saved_ann_count = storage.upsert_announcements(ann_items)

    cutoff_date = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
    recent_by_bond: Dict[str, List[Dict[str, Any]]] = {}
    for ann in storage.get_announcements(limit=250):
        if ann.get("notice_date", "") >= cutoff_date and ann.get("bond_code"):
            recent_by_bond.setdefault(ann["bond_code"], []).append(ann)

    fb_r, fb_a = compute_kline_fallbacks_eastmoney(active_bonds, meta_map, recent_by_bond, redeem_map, adjust_map)
    redeem_map.update(fb_r)
    adjust_map.update(fb_a)

    log("6/7 交叉核对转债前十大持有人与正股大股东，精准计算实际流通余额...")
    holder_map = fetch_exact_holder_float_map(active_bonds, bond_to_stock)

    log("7/7 汇总全市场指标并运行潜在风险标记引擎...")
    enriched: List[Dict[str, Any]] = []

    for idx, b in enumerate(active_bonds, 1):
        code = b["bond_code"]
        rd = redeem_map.get(code, {})
        ad = adjust_map.get(code, {})
        mt = meta_map.get(code, {})
        hm = holder_map.get(code, {})

        remaining = rd.get("curr_iss_amt") if rd.get("curr_iss_amt") is not None else b.get("est_remaining_em")
        orig_scale = rd.get("orig_iss_amt") or mt.get("issue_scale")

        major_hold_amt = hm.get("major_hold_amt", 0.0)
        major_hold_ratio = hm.get("major_hold_ratio", 0.0)
        major_holders = hm.get("major_holders") or []
        top10_hold_amt = hm.get("top10_hold_amt")
        top10_hold_ratio = hm.get("top10_hold_ratio")
        holder_report_date = hm.get("holder_report_date", "")

        actual_float = remaining
        non_top10_float = remaining
        float_source = "无大股东持仓"
        if remaining is not None and hm:
            actual_float = round(max(0.0, remaining - min(major_hold_amt, remaining)), 3)
            if top10_hold_amt is not None:
                non_top10_float = round(max(0.0, remaining - min(top10_hold_amt, remaining)), 3)
            float_source = (
                f"已扣大股东{major_hold_ratio:.1f}%({holder_report_date})"
                if major_hold_amt > 0.001
                else f"大股东未持仓({holder_report_date})"
            )
        elif remaining is not None:
            float_source = "待披露持有人(暂按剩余规模)"

        bond_anns = recent_by_bond.get(code, [])
        if any(
            "大股东减持" in (a.get("event_tags") or [])
            and (not holder_report_date or a.get("notice_date", "") > holder_report_date)
            for a in bond_anns
        ):
            float_source += "·近期有减持公告"

        rating = mt.get("rating") or ""
        maturity_dt = rd.get("maturity_dt") or mt.get("expire_date") or ""
        convert_dt = rd.get("convert_dt") or mt.get("transfer_start_date") or ""
        days_to_convert = _days_between_today(convert_dt)
        in_convert_period = days_to_convert is not None and days_to_convert <= 0

        stock_code = rd.get("stock_code") or mt.get("stock_code") or ""
        stock_name = rd.get("stock_name") or mt.get("stock_name") or ""

        conv_price = b["convert_price"] or rd.get("convert_price") or mt.get("transfer_price")
        sprice = rd.get("stock_price")
        conv_val = b["convert_value"]
        if conv_val is None:
            if sprice and conv_price and conv_price > 0:
                conv_val = round(sprice / conv_price * 100.0, 2)
            else:
                conv_val = mt.get("transfer_value")
        prem_rt = b["premium_rt"]
        if prem_rt is None:
            if conv_val and conv_val > 0 and b["price"] is not None:
                prem_rt = round((b["price"] / conv_val - 1.0) * 100.0, 2)
            else:
                prem_rt = mt.get("premium_rt")
        turnover_rt = b["turnover_rt"]
        if turnover_rt is None and remaining and remaining > 0 and b["price"] and b["amount_wan"]:
            mv_wan = remaining * 10000.0 * (b["price"] / 100.0)
            if mv_wan > 0:
                turnover_rt = round(b["amount_wan"] / mv_wan * 100.0, 2)

        dblow_val = round(b["price"] + prem_rt, 2) if (b["price"] is not None and prem_rt is not None) else None

        record: Dict[str, Any] = {
            "rank": idx,
            "volume_rank": idx,
            "bond_code": code,
            "bond_name": b["bond_name"],
            "market": "SH" if b["market"] == 1 else "SZ",
            "stock_code": stock_code,
            "stock_name": stock_name,
            "stock_price": sprice,
            "price": b["price"],
            "change_pct": b["change_pct"],
            "volume": b["volume"],
            "amount_wan": b["amount_wan"],
            "turnover_rt": turnover_rt,
            "net_inflow_wan": b["net_inflow_wan"],
            "net_inflow_ratio": b["net_inflow_ratio"],
            "premium_rt": prem_rt,
            "dblow": dblow_val,
            "convert_price": conv_price,
            "convert_value": conv_val,
            "convert_dt": convert_dt,
            "days_to_convert": days_to_convert,
            "in_convert_period": in_convert_period,
            "remaining_scale": round(remaining, 3) if remaining is not None else None,
            "orig_scale": round(orig_scale, 3) if orig_scale is not None else None,
            "actual_float_scale": round(actual_float, 3) if actual_float is not None else None,
            "non_top10_float_scale": round(non_top10_float, 3) if non_top10_float is not None else None,
            "actual_float_source": float_source,
            "major_hold_amt": major_hold_amt,
            "major_hold_ratio": major_hold_ratio,
            "major_holders": major_holders,
            "top10_hold_amt": top10_hold_amt,
            "top10_hold_ratio": top10_hold_ratio,
            "holder_report_date": holder_report_date,
            # Redemption fields
            "redeem_satisfied": rd.get("redeem_satisfied", False),
            "redeem_real_days": rd.get("redeem_real_days", 0),
            "redeem_count_days": rd.get("redeem_count_days", 15),
            "redeem_total_days": rd.get("redeem_total_days", 30),
            "redeem_flag": rd.get("redeem_flag", ""),
            "redeem_status": rd.get("redeem_status", "暂无数据"),
            "redeem_count_text": rd.get("redeem_count_text", ""),
            "redeem_source": rd.get("redeem_source", ""),
            "force_redeem_price": rd.get("force_redeem_price"),
            "redeem_dt": rd.get("redeem_dt", ""),
            "recount_dt": rd.get("recount_dt", ""),
            "force_redeem_detail": rd.get("force_redeem_detail", ""),
            # Downward-revision fields [NEW]
            "adjust_real_days": ad.get("adjust_real_days", 0),
            "adjust_count_days": ad.get("adjust_count_days", 15),
            "adjust_total_days": ad.get("adjust_total_days", 30),
            "adjust_satisfied": ad.get("adjust_satisfied", False),
            "adjust_cooling": ad.get("adjust_cooling", False),
            "adjust_cooling_days": ad.get("adjust_cooling_days", 0),
            "adjust_status": ad.get("adjust_status", "暂无数据"),
            "adjust_trig_price": ad.get("adjust_trig_price"),
            "adjust_ratio": ad.get("adjust_ratio", 85),
            "adjust_source": ad.get("adjust_source", ""),
            "pb": ad.get("pb"),
            "maturity_dt": maturity_dt,
            "listing_date": mt.get("listing_date") or "",
            "rating": rating,
            "recent_ann_count": len(bond_anns),
        }

        record.update(evaluate_bond_risks(record, bond_anns))
        enriched.append(record)

    trade_date = datetime.now().strftime("%Y-%m-%d")
    source_meta = {
        "quote_source": quote_source,
        "jisilu_redeem_ok": jsl_redeem_ok,
        "jisilu_adjust_ok": jsl_adjust_ok,
        "holders_matched_count": len(holder_map),
        "major_deducted_count": sum(1 for x in enriched if (x.get("major_hold_amt") or 0) > 0),
        "adjust_active_count": sum(1 for x in enriched if (x.get("adjust_real_days") or 0) > 0),
        "announcements_fetched": saved_ann_count,
    }
    storage.save_snapshot(trade_date, enriched, total_market, source_meta)

    llm_msg = ""
    if run_llm and cfg.get("llm_api_key"):
        top_codes = all_codes[:50]
        pending = [
            a for a in storage.get_announcements(limit=40, bond_codes=top_codes)
            if not a.get("ai_summary")
        ][:12]
        if pending:
            log(f"正在调用 LLM 解读 {len(pending)} 条重点公告...")
            results, err = analyze_announcements_with_llm(
                pending,
                str(cfg.get("llm_base_url") or ""),
                str(cfg.get("llm_api_key") or ""),
                str(cfg.get("llm_model") or ""),
            )
            for r in results:
                storage.update_announcement_ai(r["art_code"], r["summary"], r["sentiment"])
            llm_msg = err or f"已解读 {len(results)} 条公告"

    log("全市场抓取与指标计算完成")
    return {
        "trade_date": trade_date,
        "count": len(enriched),
        "total_market": total_market,
        "holders_matched": len(holder_map),
        "major_deducted": source_meta["major_deducted_count"],
        "adjust_active": source_meta["adjust_active_count"],
        "announcements": saved_ann_count,
        "llm_msg": llm_msg,
    }
