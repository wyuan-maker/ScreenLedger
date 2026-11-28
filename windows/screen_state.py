"""屏幕物理亮灭检测：优先用 Power Setting Notification，失败时降级为常亮。

锁屏但屏幕仍亮的情况由采集器按前台进程（LogonUI / LockApp）识别并记录。
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

try:
    import win32api
    import win32con
    import win32gui

    _HAS_PYWIN32 = True
except ImportError:  # pragma: no cover - 仅在非 Windows 开发机上发生
    _HAS_PYWIN32 = False


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_byte * 8),
    ]


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [
        ("PowerSetting", GUID),
        ("DataLength", wintypes.DWORD),
        ("Data", ctypes.c_byte * 1),
    ]


# GUID_CONSOLE_DISPLAY_STATE: {6FE69556-704A-47A0-8F24-C28D936FDA47}
DISPLAY_GUID = GUID(
    0x6FE69556,
    0x704A,
    0x47A0,
    (ctypes.c_byte * 8)(0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47),
)

PBT_POWERSETTINGCHANGE = 0x8013
_DESKTOP_READOBJECTS = 0x0001


class ScreenState:
    def __init__(self) -> None:
        self._display_on = True
        self._notification_active = False
        self._thread: threading.Thread | None = None
        self._user32 = ctypes.windll.user32
        self._user32.RegisterPowerSettingNotification.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD
        ]
        self._user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
        self._user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self._user32.OpenInputDesktop.restype = wintypes.HANDLE
        self._user32.CloseDesktop.argtypes = [wintypes.HANDLE]

    def start(self) -> None:
        if not _HAS_PYWIN32 or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._message_loop, daemon=True, name="screen-state")
        self._thread.start()

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        if msg == win32con.WM_POWERBROADCAST and wparam == PBT_POWERSETTINGCHANGE:
            try:
                setting = ctypes.cast(lparam, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
                if setting.DataLength >= 1:
                    self._display_on = setting.Data[0] != 0
            except Exception:
                pass
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _message_loop(self) -> None:
        try:
            wc = win32gui.WNDCLASS()
            wc.hInstance = win32api.GetModuleHandle(None)
            wc.lpfnWndProc = self._wnd_proc
            wc.lpszClassName = "ScreenTimePowerNotify"
            win32gui.RegisterClass(wc)
            hwnd = win32gui.CreateWindow(
                wc.lpszClassName, "", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None
            )
            handle = self._user32.RegisterPowerSettingNotification(
                hwnd, ctypes.byref(DISPLAY_GUID), 0
            )
            self._notification_active = bool(handle)
            win32gui.PumpMessages()
        except Exception:
            self._notification_active = False

    def is_on(self) -> bool:
        """屏幕物理点亮返回 True；熄灭返回 False。"""
        if not self._display_on:
            return False
        if not _HAS_PYWIN32:
            return True
        # 辅助判断：无法打开输入桌面通常意味着处于安全桌面（锁屏/UAC）
        try:
            desktop = self._user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
            if not desktop:
                return True  # 锁屏仍算屏幕占用，由前台进程记为「锁屏界面」
            self._user32.CloseDesktop(desktop)
        except Exception:
            pass
        return True
