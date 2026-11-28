"""本地 HTTP API：仅绑定 127.0.0.1，供共享 Web UI 调用。"""
from __future__ import annotations

import json
import mimetypes
import sys
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from config import HOST, PORT, UI_DIR

try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None


def apply_autostart(enabled: bool) -> None:
    """写入/移除当前用户的开机自启项。"""
    if winreg is None:
        return
    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE)
        if enabled:
            exe = Path(sys.executable).resolve()
            script = Path(__file__).resolve().with_name("app.py")
            command = f'"{exe}" "{script}"'
            winreg.SetValueEx(key, "ScreenTimeMonitor", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "ScreenTimeMonitor")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


class APIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # 静默，避免托盘程序刷屏

    # ---------- 响应辅助 ----------
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _static(self, rel: str) -> None:
        root = UI_DIR.resolve()
        target = (root / rel).resolve()
        if not str(target).startswith(str(root)):
            self._json({"error": "forbidden"}, 403)
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            self._json({"error": "not found"}, 404)
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def _query(self) -> dict:
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query, keep_blank_values=True).items()}

    @property
    def storage(self):
        return self.server.storage

    @property
    def collector(self):
        return self.server.collector

    # ---------- GET ----------
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        q = self._query()
        s = self.storage
        try:
            if path == "/api/health":
                return self._json({"ok": True, "version": "1.0"})
            if path == "/api/bootstrap":
                today = datetime.now().strftime("%Y-%m-%d")
                return self._json({
                    "settings": s.all_settings(),
                    "range": s.data_range(),
                    "today": today,
                    "status": {"running": self.collector.running, "paused": self.collector.paused},
                })
            if path == "/api/day":
                day = q.get("date", datetime.now().strftime("%Y-%m-%d"))
                return self._json(s.day_detail(day))
            if path == "/api/trend":
                days = min(365, max(1, int(q.get("days", "30"))))
                end = datetime.now().strftime("%Y-%m-%d")
                start = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
                return self._json({"days": s.daily_totals(start, end), "start": start, "end": end})
            if path == "/api/apps":
                end = q.get("end", datetime.now().strftime("%Y-%m-%d"))
                start = q.get("start", (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d"))
                return self._json({"apps": s.app_totals(start, end), "start": start, "end": end})
            if path == "/api/calendar":
                month = q.get("month", datetime.now().strftime("%Y-%m"))
                start = f"{month}-01"
                dt = datetime.strptime(start, "%Y-%m-%d")
                end = (dt.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
                return self._json({"month": month, "days": s.daily_totals(start, end.strftime("%Y-%m-%d"))})
            if path == "/api/report/day":
                day = q.get("date", datetime.now().strftime("%Y-%m-%d"))
                return self._json(s.report_day(day))
            if path == "/api/report/week":
                start = q.get("start")
                if not start:
                    today = datetime.now()
                    start = (today - timedelta(days=today.weekday())).strftime("%Y-%m-%d")
                return self._json(s.report_week(start))
            if path == "/api/status":
                return self._json({"running": self.collector.running, "paused": self.collector.paused})
            if path.startswith("/api/"):
                return self._json({"error": "unknown endpoint"}, 404)
            return self._static(path.lstrip("/") or "index.html")
        except Exception as exc:
            return self._json({"error": str(exc)}, 500)

    # ---------- POST ----------
    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        try:
            if parsed.path == "/api/settings":
                allowed = {"retention_days", "autostart", "poll_interval_ms", "max_session_hours"}
                for key, value in payload.items():
                    if key in allowed:
                        self.storage.set_setting(key, str(value).lower() if isinstance(value, bool) else str(value))
                if "retention_days" in payload:
                    self.storage.cleanup()
                if "autostart" in payload:
                    apply_autostart(str(payload["autostart"]).lower() in ("true", "1", "yes"))
                return self._json({"ok": True, "settings": self.storage.all_settings()})
            if parsed.path == "/api/pause":
                paused = self.collector.toggle_pause()
                return self._json({"ok": True, "paused": paused})
            if parsed.path == "/api/cleanup":
                return self._json({"ok": True, "removed": self.storage.cleanup()})
            return self._json({"error": "unknown endpoint"}, 404)
        except Exception as exc:
            return self._json({"error": str(exc)}, 500)


def create_server(storage, collector, host: str = HOST, port: int = PORT) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), APIHandler)
    server.storage = storage
    server.collector = collector
    return server
