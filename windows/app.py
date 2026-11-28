"""Windows 端入口：采集 + 本地 API + 系统托盘。"""
from __future__ import annotations

import threading
import webbrowser

from api import create_server
from collector import Collector
from config import HOST, PORT
from screen_state import ScreenState
from storage import Storage

try:
    import pystray
    from PIL import Image, ImageDraw

    _HAS_TRAY = True
except ImportError:  # pragma: no cover
    _HAS_TRAY = False


def make_icon():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((3, 3, 61, 61), fill=(37, 99, 235, 255))
    d.arc((16, 16, 48, 48), 0, 360, fill=(255, 255, 255, 255), width=4)
    d.line((32, 32, 32, 20), fill=(255, 255, 255, 255), width=4)
    d.line((32, 32, 43, 36), fill=(255, 255, 255, 255), width=4)
    return img


def main() -> None:
    storage = Storage()
    screen = ScreenState()
    screen.start()
    collector = Collector(storage, screen)
    collector.start()
    removed = storage.cleanup()

    try:
        server = create_server(storage, collector)
    except OSError as exc:
        print(f"启动失败：端口 {PORT} 无法绑定（可能已有实例在运行）。{exc}")
        collector.stop()
        return
    threading.Thread(target=server.serve_forever, daemon=True, name="http").start()
    url = f"http://{HOST}:{PORT}/"
    print(f"屏幕使用时长监视器已启动，看板地址：{url}")
    if removed:
        print(f"已清理 {removed} 条过期记录")

    if not _HAS_TRAY:
        print("未安装 pystray，以控制台模式运行。按 Ctrl+C 退出。")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        collector.stop()
        server.shutdown()
        return

    def open_dashboard(icon, item):
        webbrowser.open(url)

    def toggle_pause(icon, item):
        collector.toggle_pause()
        icon.update_menu()

    def open_settings(icon, item):
        webbrowser.open(url + "#settings")

    def quit_app(icon, item):
        collector.stop()
        server.shutdown()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("打开看板", open_dashboard, default=True),
        pystray.MenuItem(
            lambda _text: "▶ 继续记录" if collector.paused else "⏸ 暂停记录", toggle_pause
        ),
        pystray.MenuItem("设置", open_settings),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", quit_app),
    )
    icon = pystray.Icon("ScreenTimeMonitor", make_icon(), "屏幕使用时长监视器", menu)
    icon.run()


if __name__ == "__main__":
    main()
