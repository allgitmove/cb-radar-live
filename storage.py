"""
SQLite Storage Layer for CB Radar Server.
Handles daily full-market snapshots, announcements, AI summaries,
and server-side encrypted/hashed admin credentials & optional API keys.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from security import hash_password

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "cb_radar.db")

DEFAULT_CONFIG: Dict[str, Any] = {
    "llm_base_url": "https://api.deepseek.com/v1",
    "llm_api_key": "",
    "llm_model": "deepseek-chat",
    "jisilu_cookie": "",
    "schedule_times": "15:35,20:30",
    "auto_schedule": True,
    "site_title": "可转债每日雷达",
    "site_notice": "",
}


class Storage:
    def __init__(self, db_path: str = DB_PATH):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS snapshots (
                    trade_date TEXT PRIMARY KEY,
                    fetched_at TEXT NOT NULL,
                    total_market_count INTEGER NOT NULL DEFAULT 0,
                    data_source_meta TEXT NOT NULL DEFAULT '{}',
                    bonds_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS announcements (
                    art_code TEXT PRIMARY KEY,
                    notice_date TEXT NOT NULL,
                    bond_code TEXT NOT NULL DEFAULT '',
                    bond_name TEXT NOT NULL DEFAULT '',
                    stock_code TEXT NOT NULL DEFAULT '',
                    stock_name TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    event_tags TEXT NOT NULL DEFAULT '[]',
                    risk_level TEXT NOT NULL DEFAULT 'info',
                    ai_summary TEXT NOT NULL DEFAULT '',
                    ai_sentiment TEXT NOT NULL DEFAULT '',
                    fetched_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ann_date ON announcements(notice_date DESC);
                CREATE INDEX IF NOT EXISTS idx_ann_bond ON announcements(bond_code);

                CREATE TABLE IF NOT EXISTS config (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS secrets_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    # ---------- Server Auth Secrets ----------
    def get_or_create_session_secret(self) -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM secrets_meta WHERE key = 'session_secret'"
            ).fetchone()
            if row and row["value"]:
                return row["value"]
            sec = secrets.token_hex(32)
            conn.execute(
                "INSERT INTO secrets_meta(key, value) VALUES('session_secret', ?)",
                (sec,),
            )
            return sec

    def ensure_admin_password(self, env_password: Optional[str] = None) -> Tuple[str, bool]:
        """
        Ensures an admin password hash exists.
        Returns (plaintext_if_newly_generated_else_empty, was_generated).
        """
        with self._lock, self._connect() as conn:
            if env_password:
                h = hash_password(env_password)
                conn.execute(
                    "INSERT INTO secrets_meta(key, value) VALUES('admin_password_hash', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (h,),
                )
                return "", False
            row = conn.execute(
                "SELECT value FROM secrets_meta WHERE key = 'admin_password_hash'"
            ).fetchone()
            if row and row["value"]:
                return "", False
            # First run: generate a readable strong random admin password
            gen = secrets.token_urlsafe(9)
            h = hash_password(gen)
            conn.execute(
                "INSERT INTO secrets_meta(key, value) VALUES('admin_password_hash', ?)",
                (h,),
            )
            return gen, True

    def get_admin_password_hash(self) -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM secrets_meta WHERE key = 'admin_password_hash'"
            ).fetchone()
            return row["value"] if row else ""

    def set_admin_password(self, new_password: str) -> None:
        h = hash_password(new_password)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO secrets_meta(key, value) VALUES('admin_password_hash', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (h,),
            )

    # ---------- Config ----------
    def get_config(self, mask_secrets: bool = False) -> Dict[str, Any]:
        cfg = dict(DEFAULT_CONFIG)
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM config").fetchall()
            for r in rows:
                try:
                    cfg[r["key"]] = json.loads(r["value"])
                except Exception:
                    cfg[r["key"]] = r["value"]
        if mask_secrets:
            masked = dict(cfg)
            masked["has_llm_key"] = bool(cfg.get("llm_api_key"))
            masked["has_jisilu_cookie"] = bool(cfg.get("jisilu_cookie"))
            masked["llm_api_key"] = self._mask(str(cfg.get("llm_api_key", "")))
            masked["jisilu_cookie"] = self._mask(str(cfg.get("jisilu_cookie", "")))
            return masked
        return cfg

    def get_public_meta(self) -> Dict[str, Any]:
        cfg = self.get_config(mask_secrets=False)
        return {
            "site_title": cfg.get("site_title") or "可转债每日雷达",
            "site_notice": cfg.get("site_notice") or "",
            "has_ai": bool(cfg.get("llm_api_key")),
            "schedule_times": cfg.get("schedule_times") or "15:35,20:30",
        }

    @staticmethod
    def _mask(secret: str) -> str:
        if not secret:
            return ""
        if len(secret) <= 8:
            return "****"
        return secret[:4] + "****" + secret[-4:]

    def save_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        current = self.get_config(mask_secrets=False)
        for k, v in updates.items():
            if k not in DEFAULT_CONFIG:
                continue
            if k in ("llm_api_key", "jisilu_cookie") and isinstance(v, str) and "****" in v:
                continue
            current[k] = v

        with self._lock, self._connect() as conn:
            for k, v in current.items():
                conn.execute(
                    "INSERT INTO config(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (k, json.dumps(v, ensure_ascii=False)),
                )
        return self.get_config(mask_secrets=True)

    # ---------- Snapshots ----------
    def save_snapshot(
        self,
        trade_date: str,
        bonds: List[Dict[str, Any]],
        total_market_count: int,
        source_meta: Dict[str, Any],
    ) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO snapshots(trade_date, fetched_at, total_market_count, data_source_meta, bonds_json)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    fetched_at=excluded.fetched_at,
                    total_market_count=excluded.total_market_count,
                    data_source_meta=excluded.data_source_meta,
                    bonds_json=excluded.bonds_json
                """,
                (
                    trade_date,
                    now,
                    total_market_count,
                    json.dumps(source_meta, ensure_ascii=False),
                    json.dumps(bonds, ensure_ascii=False),
                ),
            )

    def list_dates(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT trade_date, fetched_at, total_market_count FROM snapshots ORDER BY trade_date DESC LIMIT 90"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_snapshot(self, trade_date: Optional[str] = None) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if trade_date:
                row = conn.execute(
                    "SELECT * FROM snapshots WHERE trade_date = ?", (trade_date,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM snapshots ORDER BY trade_date DESC LIMIT 1"
                ).fetchone()
            if not row:
                return None
            return {
                "trade_date": row["trade_date"],
                "fetched_at": row["fetched_at"],
                "total_market_count": row["total_market_count"],
                "source_meta": json.loads(row["data_source_meta"] or "{}"),
                "bonds": json.loads(row["bonds_json"] or "[]"),
            }

    # ---------- Announcements ----------
    def upsert_announcements(self, items: List[Dict[str, Any]]) -> int:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        count = 0
        with self._lock, self._connect() as conn:
            for it in items:
                art_code = it.get("art_code")
                if not art_code:
                    continue
                conn.execute(
                    """
                    INSERT INTO announcements(
                        art_code, notice_date, bond_code, bond_name, stock_code, stock_name,
                        title, category, url, event_tags, risk_level, ai_summary, ai_sentiment, fetched_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(art_code) DO UPDATE SET
                        notice_date=excluded.notice_date,
                        bond_code=CASE WHEN excluded.bond_code != '' THEN excluded.bond_code ELSE announcements.bond_code END,
                        bond_name=CASE WHEN excluded.bond_name != '' THEN excluded.bond_name ELSE announcements.bond_name END,
                        stock_code=CASE WHEN excluded.stock_code != '' THEN excluded.stock_code ELSE announcements.stock_code END,
                        stock_name=CASE WHEN excluded.stock_name != '' THEN excluded.stock_name ELSE announcements.stock_name END,
                        title=excluded.title,
                        category=excluded.category,
                        url=excluded.url,
                        event_tags=excluded.event_tags,
                        risk_level=excluded.risk_level,
                        fetched_at=excluded.fetched_at
                    """,
                    (
                        art_code,
                        it.get("notice_date", ""),
                        it.get("bond_code", ""),
                        it.get("bond_name", ""),
                        it.get("stock_code", ""),
                        it.get("stock_name", ""),
                        it.get("title", ""),
                        it.get("category", ""),
                        it.get("url", ""),
                        json.dumps(it.get("event_tags", []), ensure_ascii=False),
                        it.get("risk_level", "info"),
                        it.get("ai_summary", ""),
                        it.get("ai_sentiment", ""),
                        now,
                    ),
                )
                count += 1
        return count

    def update_announcement_ai(self, art_code: str, summary: str, sentiment: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE announcements SET ai_summary = ?, ai_sentiment = ? WHERE art_code = ?",
                (summary, sentiment, art_code),
            )

    def get_announcements(
        self,
        limit: int = 150,
        bond_codes: Optional[List[str]] = None,
        risk_only: bool = False,
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM announcements WHERE 1=1"
        params: List[Any] = []
        if bond_codes:
            placeholders = ",".join("?" for _ in bond_codes)
            query += f" AND bond_code IN ({placeholders})"
            params.extend(bond_codes)
        if risk_only:
            query += " AND risk_level IN ('high', 'medium')"
        query += " ORDER BY notice_date DESC, art_code DESC LIMIT ?"
        params.append(limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["event_tags"] = json.loads(d.get("event_tags") or "[]")
                except Exception:
                    d["event_tags"] = []
                out.append(d)
            return out
