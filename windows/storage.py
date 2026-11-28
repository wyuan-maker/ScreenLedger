"""SQLite 数据层：会话记录、聚合查询、保留策略。双端共用同一套语义。"""
from __future__ import annotations

import colorsys
import hashlib
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

from config import DATA_DIR, DEFAULT_SETTINGS


def local_day(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).strftime("%Y-%m-%d")


def day_bounds(day: str) -> tuple[float, float]:
    start = datetime.strptime(day, "%Y-%m-%d")
    return start.timestamp(), (start + timedelta(days=1)).timestamp() - 1


def color_for(key: str) -> str:
    """按应用标识生成稳定颜色，保证同一应用跨天同色。"""
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    hue = (digest[0] * 360 // 256 + digest[1] // 8) % 360
    r, g, b = colorsys.hsv_to_rgb(hue / 360, 0.62, 0.88)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


class Storage:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or (DATA_DIR / "usage.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                day          TEXT NOT NULL,
                app_key      TEXT NOT NULL,
                app_label    TEXT NOT NULL,
                start_ts     REAL NOT NULL,
                end_ts       REAL NOT NULL,
                duration_sec REAL NOT NULL,
                last_seen    REAL NOT NULL,
                is_open      INTEGER NOT NULL DEFAULT 0,
                source       TEXT NOT NULL DEFAULT 'windows'
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day);
            CREATE INDEX IF NOT EXISTS idx_sessions_app ON sessions(app_key, day);
            CREATE INDEX IF NOT EXISTS idx_sessions_open ON sessions(is_open);

            CREATE TABLE IF NOT EXISTS app_catalog (
                app_key     TEXT PRIMARY KEY,
                label       TEXT NOT NULL,
                color       TEXT,
                first_seen  REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        for key, value in DEFAULT_SETTINGS.items():
            self.conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value)
            )
        self.conn.commit()

    # ---------- 设置 ----------
    def get_setting(self, key: str, default: str | None = None) -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else (default if default is not None else "")

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        self.conn.commit()

    def all_settings(self) -> dict:
        return {r["key"]: r["value"] for r in self.conn.execute("SELECT key, value FROM settings")}

    # ---------- 采集写入 ----------
    def recover_open_sessions(self) -> None:
        """异常退出后，把未闭合会话闭合到最后心跳时间。"""
        self.conn.execute(
            "UPDATE sessions SET is_open = 0, end_ts = last_seen, "
            "duration_sec = MAX(0, last_seen - start_ts) WHERE is_open = 1"
        )
        self.conn.commit()

    def switch_session(self, app_key: str, label: str, ts: float, close_ts: float | None = None) -> None:
        """闭合当前会话并开启新会话。"""
        end = close_ts if close_ts is not None else ts
        self.conn.execute(
            "UPDATE sessions SET is_open = 0, end_ts = ?, "
            "duration_sec = MAX(0, ? - start_ts) WHERE is_open = 1",
            (end, end),
        )
        self.conn.execute(
            "INSERT INTO app_catalog(app_key, label, color, first_seen) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(app_key) DO UPDATE SET label = excluded.label",
            (app_key, label, color_for(app_key), ts),
        )
        self.conn.execute(
            "INSERT INTO sessions(day, app_key, app_label, start_ts, end_ts, "
            "duration_sec, last_seen, is_open, source) VALUES (?, ?, ?, ?, ?, 0, ?, 1, 'windows')",
            (local_day(ts), app_key, label, ts, ts, ts),
        )
        self.conn.commit()

    def open_session(self) -> dict | None:
        row = self.conn.execute(
            "SELECT app_key, app_label, start_ts FROM sessions WHERE is_open = 1 "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        return {
            "app_key": row["app_key"],
            "label": row["app_label"],
            "start_ts": row["start_ts"],
        }

    def heartbeat(self, ts: float) -> None:
        self.conn.execute(
            "UPDATE sessions SET end_ts = ?, last_seen = ?, "
            "duration_sec = MAX(0, ? - start_ts) WHERE is_open = 1",
            (ts, ts, ts),
        )
        self.conn.commit()

    def close_session(self, ts: float) -> None:
        self.conn.execute(
            "UPDATE sessions SET is_open = 0, end_ts = ?, "
            "duration_sec = MAX(0, ? - start_ts) WHERE is_open = 1",
            (ts, ts),
        )
        self.conn.commit()

    def cleanup(self) -> int:
        retention = self.get_setting("retention_days", "90")
        if retention == "permanent":
            return 0
        try:
            days = int(retention)
        except ValueError:
            return 0
        cutoff = local_day(time.time() - days * 86400)
        cur = self.conn.execute("DELETE FROM sessions WHERE day < ?", (cutoff,))
        self.conn.commit()
        return cur.rowcount

    # ---------- 查询 ----------
    def sessions_for_day(self, day: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT app_key, app_label, start_ts, end_ts, duration_sec FROM sessions "
            "WHERE day = ? AND duration_sec > 0 ORDER BY start_ts",
            (day,),
        ).fetchall()
        return [self._session_dict(r) for r in rows]

    def _session_dict(self, r: sqlite3.Row) -> dict:
        return {
            "app_key": r["app_key"],
            "label": r["app_label"],
            "start": r["start_ts"],
            "end": r["end_ts"],
            "duration": round(r["duration_sec"], 1),
            "color": color_for(r["app_key"]),
        }

    def daily_totals(self, start_day: str, end_day: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT day, SUM(duration_sec) AS total FROM sessions "
            "WHERE day BETWEEN ? AND ? GROUP BY day ORDER BY day",
            (start_day, end_day),
        ).fetchall()
        return [{"day": r["day"], "total": round(r["total"], 1)} for r in rows]

    def app_totals(self, start_day: str, end_day: str, limit: int = 0) -> list[dict]:
        sql = (
            "SELECT s.app_key, MAX(s.app_label) AS label, SUM(s.duration_sec) AS total "
            "FROM sessions s WHERE s.day BETWEEN ? AND ? "
            "GROUP BY s.app_key ORDER BY total DESC"
        )
        params: list = [start_day, end_day]
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [
            {
                "app_key": r["app_key"],
                "label": r["label"],
                "total": round(r["total"], 1),
                "color": color_for(r["app_key"]),
            }
            for r in rows
        ]

    def data_range(self) -> dict:
        row = self.conn.execute(
            "SELECT MIN(day) AS first_day, MAX(day) AS last_day FROM sessions"
        ).fetchone()
        return {"first_day": row["first_day"], "last_day": row["last_day"]}

    def day_detail(self, day: str) -> dict:
        start, end = day_bounds(day)
        total = self.conn.execute(
            "SELECT COALESCE(SUM(duration_sec), 0) AS t FROM sessions "
            "WHERE start_ts >= ? AND start_ts <= ?",
            (start, end),
        ).fetchone()["t"]
        return {
            "day": day,
            "total": round(total, 1),
            "sessions": self.sessions_for_day(day),
            "apps": self.app_totals(day, day),
        }

    def report_day(self, day: str) -> dict:
        current = self.day_detail(day)
        prev = (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        prev_total = self.day_detail(prev)["total"]
        current["prev_total"] = prev_total
        current["delta"] = round(current["total"] - prev_total, 1)
        return current

    def report_week(self, start_day: str) -> dict:
        start = datetime.strptime(start_day, "%Y-%m-%d")
        end_day = (start + timedelta(days=6)).strftime("%Y-%m-%d")
        prev_start = (start - timedelta(days=7)).strftime("%Y-%m-%d")
        prev_end = (start - timedelta(days=1)).strftime("%Y-%m-%d")
        total = sum(d["total"] for d in self.daily_totals(start_day, end_day))
        prev_total = sum(d["total"] for d in self.daily_totals(prev_start, prev_end))
        return {
            "week_start": start_day,
            "week_end": end_day,
            "total": round(total, 1),
            "prev_total": round(prev_total, 1),
            "delta": round(total - prev_total, 1),
            "daily": self.daily_totals(start_day, end_day),
            "apps": self.app_totals(start_day, end_day),
        }

    def close(self) -> None:
        self.conn.close()
