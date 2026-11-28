"""本地 API 自检：用假采集器启动 HTTP 服务，验证契约与静态文件。"""
import json
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "windows"))

from api import create_server  # noqa: E402
from storage import Storage, local_day  # noqa: E402


class FakeCollector:
    running = True
    paused = False

    def toggle_pause(self):
        self.paused = not self.paused
        return self.paused


def main() -> None:
    db_path = Path(tempfile.gettempdir()) / "screen_time_api_test.db"
    if db_path.exists():
        db_path.unlink()
    storage = Storage(db_path)
    today = local_day()
    t = datetime.strptime(today, "%Y-%m-%d").timestamp() + 10 * 3600
    storage.switch_session("chrome.exe", "Google Chrome", t)
    storage.heartbeat(t + 300)
    storage.close_session(t + 300)

    server = create_server(storage, FakeCollector(), port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def get(path):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as res:
            return json.loads(res.read().decode("utf-8"))

    def post(path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read().decode("utf-8"))

    assert get("/api/health")["ok"] is True
    boot = get("/api/bootstrap")
    assert boot["today"] == today and boot["range"]["last_day"] == today
    assert get("/api/day")["total"] == 300
    assert len(get("/api/trend?days=7")["days"]) == 1
    assert get("/api/apps")["apps"][0]["label"] == "Google Chrome"
    assert get("/api/calendar")["month"] == today[:7]
    assert get("/api/report/day")["delta"] >= -1
    assert get("/api/report/week")["total"] == 300
    assert get("/api/status")["paused"] is False
    assert post("/api/pause", {})["paused"] is True
    assert get("/api/status")["paused"] is True
    assert post("/api/settings", {"retention_days": "365"})["settings"]["retention_days"] == "365"

    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as res:
        html = res.read().decode("utf-8")
        assert "每日时间轴" in html and "app.js" in html

    server.shutdown()
    storage.close()
    print("PASS: 全部 API 端点、POST 写入与静态页面服务正常")


if __name__ == "__main__":
    main()
