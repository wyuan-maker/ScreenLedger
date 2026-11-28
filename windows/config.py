"""路径与默认配置。所有运行时数据落在项目 data/ 下，便于整体备份与迁移。"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "windows"
DB_PATH = DATA_DIR / "usage.db"
UI_DIR = PROJECT_ROOT / "shared" / "ui"

HOST = "127.0.0.1"
PORT = 8765

DEFAULT_SETTINGS = {
    "retention_days": "90",          # 30 / 90 / 365 / permanent
    "autostart": "false",
    "poll_interval_ms": "1000",
    "max_session_hours": "8",
}

# 常见 Windows 进程的友好名称；未收录的用文件名去掉 .exe 并首字母大写
APP_LABELS = {
    "explorer.exe": "桌面 / 文件资源管理器",
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Firefox",
    "code.exe": "Visual Studio Code",
    "devenv.exe": "Visual Studio",
    "pycharm64.exe": "PyCharm",
    "idea64.exe": "IntelliJ IDEA",
    "python.exe": "Python",
    "pythonw.exe": "Python",
    "powershell.exe": "PowerShell",
    "cmd.exe": "命令提示符",
    "windowsTerminal.exe": "Windows 终端",
    "notepad.exe": "记事本",
    "winword.exe": "Microsoft Word",
    "excel.exe": "Microsoft Excel",
    "powerpnt.exe": "Microsoft PowerPoint",
    "wps.exe": "WPS Office",
    "tencentMeeting.exe": "腾讯会议",
    "wechat.exe": "微信",
    "weixin.exe": "微信",
    "qq.exe": "QQ",
    "dingtalk.exe": "钉钉",
    "feishu.exe": "飞书",
    "steam.exe": "Steam",
    "logonui.exe": "锁屏界面",
    "lockapp.exe": "锁屏界面",
    "dwm.exe": "桌面窗口管理器",
    "applicationframehost.exe": "Windows 应用",
    "ms-teams.exe": "Microsoft Teams",
    "obs64.exe": "OBS Studio",
    "blender.exe": "Blender",
    "msedgewebview2.exe": "Edge WebView",
    "taskmgr.exe": "任务管理器",
    "control.exe": "控制面板",
    "regedit.exe": "注册表编辑器",
    "snippingtool.exe": "截图工具",
    "spotify.exe": "Spotify",
    "vlc.exe": "VLC 播放器",
}

SYSTEM_NOISE = {"dwm.exe", "applicationframehost.exe", "msedgewebview2.exe"}
