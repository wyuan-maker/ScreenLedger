"""前台应用采集器：屏幕熄灭停表，跨零点切分，异常重启续接。"""
from __future__ import annotations

import threading
import time

import psutil

from config import APP_LABELS
from screen_state import ScreenState
from storage import Storage, day_bounds, local_day

try:
    import win32gui
    import win32process

    _HAS_PYWIN32 = True
except ImportError:  # pragma: no cover
    _HAS_PYWIN32 = False


class Collector:
    def __init__(self, storage: Storage, screen: ScreenState | None = None):
        self.storage = storage
        self.screen = screen or ScreenState()
        self._running = False
        self._paused = False
        self._thread: threading.Thread | None = None
        self._app: tuple[str, str] | None = None
        self._day: str | None = None
        self._session_start = 0.0

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def running(self) -> bool:
        return self._running

    def toggle_pause(self) -> bool:
        self._paused = not self._paused
        if self._paused and self._app:
            self.storage.close_session(time.time())
            self._app = None
        return self._paused

    def start(self) -> None:
        if self._running:
            return
        self.storage.recover_open_sessions()
        # 恢复后如有未闭合会话，从最后心跳时间继续
        open_row = self.storage.open_session()
        if open_row:
            self._app = (open_row["app_key"], open_row["label"])
            self._session_start = open_row["start_ts"]
            self._day = local_day(open_row["start_ts"])
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="collector")
        self._thread.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self.storage.close_session(time.time())
        self._app = None

    def _run(self) -> None:
        interval = max(0.2, int(self.storage.get_setting("poll_interval_ms", "1000")) / 1000)
        max_hours = max(1, int(self.storage.get_setting("max_session_hours", "8")))
        while self._running:
            try:
                self._tick(time.time(), max_hours)
            except Exception:
                pass  # 单帧异常不能让采集线程退出
            time.sleep(interval)

    def _foreground_app(self) -> tuple[str, str] | None:
        if not _HAS_PYWIN32:
            return None
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = psutil.Process(pid).name().lower()
        except Exception:
            return None
        if not name:
            return None
        label = APP_LABELS.get(name)
        if not label:
            stem = name[:-4] if name.endswith(".exe") else name
            label = stem[:1].upper() + stem[1:]
        return name, label

    def _tick(self, now: float, max_hours: int) -> None:
        day = local_day(now)

        # 屏幕熄灭或手动暂停：停表，闭合当前会话
        if self._paused or not self.screen.is_on():
            if self._app:
                self.storage.close_session(now)
                self._app = None
            self._day = day
            return

        app = self._foreground_app() or self._app
        if app is None:
            app = ("unknown", "未知应用")

        # 跨零点：把上一天会话闭合到 23:59:59，新一天从 00:00:00 起算
        if self._day and day != self._day:
            self.storage.close_session(day_bounds(self._day)[1])
            self._app = None
            self._day = day

        # 单次会话上限，避免异常记录吞掉整天
        if self._app and now - self._session_start >= max_hours * 3600:
            self.storage.close_session(now)
            self._app = None

        if app != self._app:
            self.storage.switch_session(app[0], app[1], now)
            self._app = app
            self._session_start = now
            self._day = day
        else:
            self.storage.heartbeat(now)
