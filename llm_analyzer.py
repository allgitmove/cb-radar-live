"""
Optional LLM Analyzer for CB Radar Server (OpenAI-compatible endpoint).
Runs exclusively server-side; API key never leaves the backend.
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, List, Tuple


def analyze_announcements_with_llm(
    announcements: List[Dict[str, Any]],
    base_url: str,
    api_key: str,
    model: str,
) -> Tuple[List[Dict[str, str]], str]:
    if not api_key:
        return [], "后台尚未配置 LLM API Key"
    if not announcements:
        return [], ""

    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint += "/chat/completions"

    batch = announcements[:15]
    lines = []
    for idx, ann in enumerate(batch, 1):
        lines.append(
            f"{idx}. [ID:{ann['art_code']}] [{ann.get('notice_date', '')[:10]}] "
            f"{ann.get('bond_name', '')}({ann.get('bond_code', '')}) / {ann.get('stock_name', '')} - {ann.get('title', '')}"
        )

    prompt = (
        "你是A股可转债资深投研助手。请逐条解读以下可转债及正股新发公告，站在可转债持有人视角判断对转债价格/条款博弈的影响。\n"
        "要求：\n"
        "1. 严格返回 JSON 数组，不加 markdown 代码块。\n"
        "2. 格式：{\"art_code\": \"原ID\", \"sentiment\": \"警示|利空|利好|中性\", \"summary\": \"不超过38字的一句话要点\"}\n"
        "3. 重点识别：强赎/提前赎回（警示）、不下修（利空）、提议下修（利好）、大股东减持（利空/警示）、信用违约或ST（警示）。\n\n"
        "公告列表：\n" + "\n".join(lines)
    )

    payload = {
        "model": model or "deepseek-chat",
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "你输出严格合法的 JSON 数组，不加 markdown 围栏。"},
            {"role": "user", "content": prompt},
        ],
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "CBRadarServer/2.0",
        },
        method="POST",
    )

    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=45, context=ctx) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        return [], f"LLM 接口返回 HTTP {e.code}: {err_body}"
    except Exception as e:
        return [], f"LLM 请求失败: {e}"

    try:
        content = body["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[-1]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
        parsed = json.loads(content)
        if not isinstance(parsed, list):
            return [], "LLM 返回格式不是 JSON 数组"
        valid = []
        for item in parsed:
            if isinstance(item, dict) and item.get("art_code"):
                valid.append({
                    "art_code": str(item["art_code"]).strip(),
                    "summary": str(item.get("summary", "")).strip()[:120],
                    "sentiment": str(item.get("sentiment", "中性")).strip()[:8],
                })
        return valid, ""
    except Exception as e:
        return [], f"解析 LLM 响应失败: {e}"
