"""
Export CB Radar SQLite data + minimalist frontend into a 100% static site (`dist/`)
ready for 0-cost hosting on Netlify / Cloudflare Pages / GitHub Pages!
Zero secrets are ever written to `dist/`.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from storage import Storage

WEB_DIR = os.path.join(BASE_DIR, "web")
DIST_DIR = os.path.join(BASE_DIR, "dist")
DIST_DATA = os.path.join(DIST_DIR, "data")
DIST_SNAPS = os.path.join(DIST_DATA, "snapshots")


def export_static() -> None:
    storage = Storage()

    if os.path.exists(DIST_DIR):
        shutil.rmtree(DIST_DIR)
    os.makedirs(DIST_SNAPS, exist_ok=True)

    # 1. Copy static frontend assets (HTML / CSS / JS)
    for fname in ("index.html", "styles.css", "app.js"):
        src = os.path.join(WEB_DIR, fname)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(DIST_DIR, fname))

    # 2. Write strict Netlify/Cloudflare security headers (_headers)
    headers_content = """/*
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'

/data/*
  Cache-Control: public, max-age=120, must-revalidate
"""
    with open(os.path.join(DIST_DIR, "_headers"), "w", encoding="utf-8", newline="\n") as f:
        f.write(headers_content)

    # 3. Export public-safe meta.json (NEVER includes API keys or cookies!)
    pub_meta = storage.get_public_meta()
    pub_meta["static_exported_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(DIST_DATA, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(pub_meta, f, ensure_ascii=False)

    # 4. Export historical dates & snapshots (up to last 30 trading days)
    dates = storage.list_dates()[:30]
    with open(os.path.join(DIST_DATA, "dates.json"), "w", encoding="utf-8") as f:
        json.dump(dates, f, ensure_ascii=False)

    latest_snap = None
    for idx, d in enumerate(dates):
        snap = storage.get_snapshot(d["trade_date"])
        if not snap:
            continue
        if idx == 0:
            latest_snap = snap
        with open(os.path.join(DIST_SNAPS, f"{d['trade_date']}.json"), "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False)

    if latest_snap:
        with open(os.path.join(DIST_DATA, "latest.json"), "w", encoding="utf-8") as f:
            json.dump(latest_snap, f, ensure_ascii=False)

    # 5. Export announcements
    anns = storage.get_announcements(limit=200)
    with open(os.path.join(DIST_DATA, "announcements.json"), "w", encoding="utf-8") as f:
        json.dump({"items": anns, "count": len(anns)}, f, ensure_ascii=False)

    total_bonds = len(latest_snap["bonds"]) if latest_snap else 0
    print(f"Static site exported -> {DIST_DIR} ({total_bonds} bonds, {len(dates)} dates, {len(anns)} announcements)")


if __name__ == "__main__":
    export_static()
