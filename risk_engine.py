"""
Deterministic Risk & Event Engine for CB Radar Server.
Auditable A-share convertible bond risk rules + downward-revision / redemption cues.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Tuple

ANNOUNCEMENT_RULES: List[Tuple[str, str, List[str]]] = [
    ("强赎公告", "high", ["提前赎回", "实施赎回", "停止交易", "最后交易日", "强赎"]),
    ("预计强赎", "high", ["预计触发赎回", "可能满足赎回", "预计满足赎回", "赎回条件提示"]),
    ("信用/退市风险", "high", ["退市风险", "终止上市", "债务逾期", "立案", "评级下调", "违约", "冻结", "破产", "重整"]),
    ("不下修提示", "medium", ["不向下修正", "暂不修正"]),
    ("下修动议", "opportunity", ["向下修正转股价格", "提议向下修正", "修正转股价格"]),
    ("大股东减持", "medium", ["减持可转", "持有可转", "减持公司可转", "配售可转", "变动达10%"]),
    ("异动/风险提示", "medium", ["异常波动", "风险提示", "严重异常波动", "交易风险"]),
    ("回售/到期", "medium", ["回售", "到期兑付", "付息公告"]),
    ("暂不强赎", "info", ["不行使", "不提前赎回"]),
]

LOW_RATINGS = {"A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-", "CCC", "CC", "C", "D"}


def classify_announcement(title: str) -> Tuple[List[str], str]:
    tags: List[str] = []
    severity_rank = {"info": 0, "opportunity": 1, "medium": 2, "high": 3}
    best_level = "info"

    for tag, level, keywords in ANNOUNCEMENT_RULES:
        if any(kw in title for kw in keywords):
            tags.append(tag)
            if severity_rank[level] > severity_rank[best_level]:
                best_level = level

    if not tags:
        if any(k in title for k in ["转股", "可转债", "转债"]):
            tags.append("转债常规")
        else:
            tags.append("正股动态")
    return tags, best_level


def _days_until(date_str: str) -> int | None:
    if not date_str:
        return None
    cleaned = date_str.strip()[:10]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            return (dt.date() - datetime.now().date()).days
        except ValueError:
            continue
    return None


def evaluate_bond_risks(
    bond: Dict[str, Any],
    recent_announcements: List[Dict[str, Any]],
) -> Dict[str, Any]:
    flags: List[Dict[str, str]] = []
    price = bond.get("price") or 0.0
    premium = bond.get("premium_rt")
    remaining = bond.get("remaining_scale")
    actual_float = bond.get("actual_float_scale")
    turnover = bond.get("turnover_rt") or 0.0
    rating = (bond.get("rating") or "").strip().upper()
    stock_name = bond.get("stock_name") or ""
    redeem_flag = (bond.get("redeem_flag") or "").upper()
    redeem_days = bond.get("redeem_real_days") or 0
    redeem_need = bond.get("redeem_count_days") or 15
    redeem_status = bond.get("redeem_status") or ""
    maturity_dt = bond.get("maturity_dt") or ""
    redeem_dt = bond.get("redeem_dt") or ""
    pb = bond.get("pb")
    adjust_days = bond.get("adjust_real_days") or 0

    # 1. Forced redemption risks
    if redeem_flag == "Y" or "已公告强赎" in redeem_status or (redeem_dt and redeem_flag != "N"):
        flags.append({
            "level": "high",
            "tag": "已公告强赎",
            "detail": f"已公告强赎（参考强赎/最后交易日：{redeem_dt or '请查看公告'}），高溢价标的面临剧烈杀溢价风险",
        })
    elif redeem_flag != "N":
        if redeem_days >= redeem_need and redeem_need > 0:
            flags.append({
                "level": "high",
                "tag": f"已满足强赎({redeem_days}/{redeem_need})",
                "detail": f"正股已满足强赎条件 {redeem_days}/{redeem_need} 天，随时可能发布提前赎回公告",
            })
        elif redeem_days >= max(redeem_need - 4, 10):
            flags.append({
                "level": "high",
                "tag": f"强赎临近({redeem_days}/{redeem_need})",
                "detail": f"强赎计数已达 {redeem_days}/{redeem_need} 天，距触发仅差 {max(0, redeem_need - redeem_days)} 个交易日",
            })
        elif redeem_days >= 5:
            flags.append({
                "level": "medium",
                "tag": f"强赎计数({redeem_days}/{redeem_need})",
                "detail": f"正股已进入强赎计数区间（{redeem_days}/{redeem_need} 天），需持续跟踪",
            })

    # 2. Near maturity risk
    days_left = _days_until(maturity_dt)
    if days_left is not None and days_left <= 180:
        if price >= 115:
            flags.append({
                "level": "high",
                "tag": f"临近到期({max(days_left, 0)}天)",
                "detail": f"到期日 {maturity_dt[:10]}，现价 {price:.2f} 元远高于到期赎回价，溢价回归风险极大",
            })
        else:
            flags.append({
                "level": "medium",
                "tag": f"临近到期({max(days_left, 0)}天)",
                "detail": f"到期日 {maturity_dt[:10]}，距到期不足半年，留意流动性与兑付节奏",
            })

    # 3. ST / *ST stock risk
    if "ST" in stock_name.upper():
        flags.append({
            "level": "high",
            "tag": "正股ST风险",
            "detail": f"对应正股为 {stock_name}，存在退市或信用违约风险",
        })

    # 4. Double-high / high premium risk
    if premium is not None:
        if price >= 130 and premium >= 30:
            flags.append({
                "level": "medium",
                "tag": "双高风险",
                "detail": f"现价 {price:.2f} 元且转股溢价率 {premium:.2f}%，同时承受高价与高溢价双重回撤风险",
            })
        elif premium >= 80:
            flags.append({
                "level": "medium",
                "tag": "高溢价率",
                "detail": f"转股溢价率达 {premium:.2f}%，明显偏离正股走势",
            })
        elif price >= 200:
            flags.append({
                "level": "medium",
                "tag": "超高价波动",
                "detail": f"现价达 {price:.2f} 元，债底保护失效，波动剧烈",
            })

    # 5. Low rating / below par credit alert
    if rating and rating in LOW_RATINGS:
        lvl = "high" if rating.startswith(("B", "C", "D")) else "medium"
        flags.append({
            "level": lvl,
            "tag": f"低评级({rating})",
            "detail": f"信用评级为 {rating}，弱资质转债需警惕违约或流动性风险",
        })
    elif price > 0 and price < 90:
        flags.append({
            "level": "high",
            "tag": "破面信用预警",
            "detail": f"现价仅 {price:.2f} 元（低于 90 元），市场可能在定价信用或退市风险",
        })

    # 6. PB < 1 constraint during downward revision
    if pb is not None and pb < 1.0 and adjust_days > 0:
        flags.append({
            "level": "low",
            "tag": f"破净下修受限(PB {pb:.2f})",
            "detail": f"正股市净率仅 {pb:.2f}，受“下修不低于每股净资产”条款限制，下修空间受限",
        })

    # 7. Mini actual float + high turnover
    eff_scale = actual_float if actual_float is not None else remaining
    if eff_scale is not None and eff_scale > 0 and eff_scale < 3.0 and turnover >= 150:
        flags.append({
            "level": "low",
            "tag": "迷你流通高换手",
            "detail": f"实际流通余额仅 {eff_scale:.2f} 亿且换手率 {turnover:.1f}%，资金博弈剧烈谨防追高",
        })

    # 8. Recent risky announcements
    high_ann_tags = set()
    med_ann_tags = set()
    for ann in recent_announcements:
        ann_lvl = ann.get("risk_level", "info")
        for t in ann.get("event_tags", []):
            if ann_lvl == "high":
                high_ann_tags.add(t)
            elif ann_lvl == "medium":
                med_ann_tags.add(t)

    if high_ann_tags:
        tag_str = "/".join(sorted(high_ann_tags)[:2])
        flags.append({
            "level": "high",
            "tag": f"公告:{tag_str}",
            "detail": f"近 10 日发布高风险公告（{', '.join(sorted(high_ann_tags))}），请及时查看新发公告栏目",
        })
    elif med_ann_tags:
        tag_str = "/".join(sorted(med_ann_tags)[:2])
        flags.append({
            "level": "low",
            "tag": f"公告:{tag_str}",
            "detail": f"近 10 日发布关注公告（{', '.join(sorted(med_ann_tags))}）",
        })

    weights = {"high": 40, "medium": 18, "low": 8}
    score = sum(weights.get(f["level"], 0) for f in flags)
    levels = [f["level"] for f in flags]
    if "high" in levels:
        overall = "high"
    elif "medium" in levels:
        overall = "medium"
    elif "low" in levels:
        overall = "low"
    else:
        overall = "safe"

    return {
        "risk_level": overall,
        "risk_score": min(score, 100),
        "risk_flags": flags,
    }
