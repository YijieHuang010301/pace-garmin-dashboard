"""Export the existing dashboard with generated, non-personal records for Android."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from datetime import timedelta
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent


def export(output):
    output.mkdir(parents=True, exist_ok=True)
    api = output / "api"
    api.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "static", output / "static", dirs_exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pace-android-demo-") as state:
        sys.path.insert(0, str(ROOT))
        for key in ("PACE_ENCRYPTION_KEY", "PACE_ACCESS_PASSWORD", "PACE_WECHAT_APP_ID",
                    "PACE_WECHAT_APP_SECRET", "PACE_WECHAT_ENROLLMENT_CODE"):
            os.environ.pop(key, None)
        os.environ.update(PACE_DATA_DIR=state, PACE_TRUST_PRIVATE_PROXY="1")
        from app import STATE, app, local_now
        from planning import demo
        from race_plan import goal_inputs, week_meta

        tz = ZoneInfo("Asia/Shanghai")
        today = local_now(tz.key).date()
        assert STATE["connection"] is None
        STATE["settings"]["timezone"] = tz.key
        STATE["timezoneConfigured"] = True
        goal = goal_inputs({"distance": "10k", "raceDate": (today + timedelta(weeks=6)).isoformat(),
                            "finishSeconds": 2700, "frequency": 4, "weeklyKm": 35,
                            "benchmarkDistance": "5k", "benchmarkSeconds": 1380}, today, demo(today)[1])
        STATE["raceGoal"] = goal

        def capture(client, route, target):
            response = client.get(route, base_url="https://appassets.androidplatform.net")
            if response.status_code != 200:
                raise RuntimeError(f"Demo export failed for {route} ({response.status_code}).")
            target.write_bytes(response.data)
            return response.get_json(silent=True)

        with app.test_client() as client:
            dashboard = capture(client, "/api/dashboard", api / "dashboard.json")
            assert dashboard["connected"] is False
            capture(client, "/", output / "index.html")
            for days in (7, 30, 90, 365):
                capture(client, f"/api/trends?period={days}", api / f"trend-{days}.json")
            capture(client, "/api/race-plan", api / "plan-current.json")
            for week in week_meta(goal):
                index = week["index"]
                capture(client, f"/api/race-plan?week={index}", api / f"plan-{index}.json")
            offset = 0
            while True:
                page = capture(client, f"/api/runs?offset={offset}", api / f"runs-{offset}.json")
                for run in page["runs"]:
                    identifier = run["id"]
                    capture(client, f"/api/runs/{identifier}", api / f"run-{identifier}.json")
                if not page["more"]:
                    break
                offset = page["nextOffset"]
            (api / "readonly.json").write_text(json.dumps({
                "error": "当前是离线示例。请在顶部菜单连接你的 Pace 服务器后再操作。"
            }, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
