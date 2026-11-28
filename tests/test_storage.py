"""数据层自检：无需第三方依赖，直接运行 python tests/test_storage.py。"""
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "windows"))

from storage import Storage, color_for, day_bounds, local_day  # noqa: E402


def ts_of(day: str, hour: int, minute: int = 0) -> float:
    return datetime.strptime(f"{day} {hour:02d}:{minute:02d}", "%Y-%m-%d %H:%M").timestamp()


def main() -> None:
    db_path = Path(tempfile.gettempdir()) / "screen_time_selftest.db"
    if db_path.exists():
        db_path.unlink()
    s = Storage(db_path)
    today = local_day()
    yesterday = local_day(time.time() - 86400)

    # 昨天：单条 600 秒记录（跨零点切分后的边界数据）
    s.switch_session("chrome.exe", "Google Chrome", ts_of(yesterday, 9, 0))
    s.heartbeat(ts_of(yesterday, 9, 10))
    s.close_session(ts_of(yesterday, 9, 10))

    # 今天：Chrome 10:00-10:05，VS Code 10:05-10:10
    s.switch_session("chrome.exe", "Google Chrome", ts_of(today, 10, 0))
    s.heartbeat(ts_of(today, 10, 5))
    s.switch_session("code.exe", "Visual Studio Code", ts_of(today, 10, 5))
    s.heartbeat(ts_of(today, 10, 10))
    s.close_session(ts_of(today, 10, 10))

    detail = s.day_detail(today)
    assert abs(detail["total"] - 600) < 1, detail
    assert len(detail["sessions"]) == 2, detail
    assert len(detail["apps"]) == 2, detail
    assert detail["apps"][0]["label"] == "Visual Studio Code"

    totals = s.daily_totals(yesterday, today)
    assert len(totals) == 2 and abs(totals[0]["total"] - 600) < 1, totals

    report = s.report_week(today)
    assert report["total"] >= 600, report
    assert abs(report["prev_total"] - 600) < 1, report

    assert color_for("chrome.exe") == color_for("chrome.exe")
    assert color_for("chrome.exe") != color_for("code.exe")

    start, end = day_bounds(today)
    assert start <= ts_of(today, 0, 0) <= end
    assert ts_of(today, 23, 59) <= end

    s.set_setting("retention_days", "30")
    assert s.get_setting("retention_days") == "30"
    assert s.all_settings()["max_session_hours"] == "8"

    s.close()
    print("PASS: 会话切分、跨天聚合、日报周报、颜色稳定性、设置读写均通过")


if __name__ == "__main__":
    main()
