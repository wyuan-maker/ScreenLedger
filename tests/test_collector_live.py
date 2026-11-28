"""实机自检：启动采集器 6 秒，确认前台应用会话被正确写入。"""
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "windows"))

from collector import Collector  # noqa: E402
from screen_state import ScreenState  # noqa: E402
from storage import Storage  # noqa: E402


def main() -> None:
    db_path = Path(tempfile.gettempdir()) / "screen_time_collector_live.db"
    if db_path.exists():
        db_path.unlink()
    storage = Storage(db_path)
    screen = ScreenState()
    screen.start()
    collector = Collector(storage, screen)
    collector.start()
    time.sleep(6)
    session = storage.open_session()
    print("screen_on =", screen.is_on())
    print("session =", session)
    assert session is not None, "未采集到前台会话"
    assert session["app_key"] and session["label"], "会话缺少应用标识"
    collector.stop()
    storage.close()
    print("PASS: 实时采集链路正常")


if __name__ == "__main__":
    main()
