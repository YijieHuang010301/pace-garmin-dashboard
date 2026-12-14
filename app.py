import copy
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet
from flask import Flask, jsonify, render_template, request, session, url_for

from garmin import GarminError, REGIONS, clear_token, fetch_snapshot, list_runs, run_detail, running
from health_analysis import trends as health_trends
from planning import demo, training_plan, trend
from race_plan import apply_goal_to_overview, build_week, current_week, goal_inputs, goal_summary, week_meta
from run_analysis import demo_review, review


ROOT = Path(__file__).resolve().parent
STORE = Path(os.environ.get("PACE_DATA_DIR", ROOT / "private"))
STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
ACCESS_PASSWORD = os.environ.get("PACE_ACCESS_PASSWORD")
if not ACCESS_PASSWORD and os.environ.get("PACE_TRUST_PRIVATE_PROXY") != "1":
    raise RuntimeError("Configure PACE_ACCESS_PASSWORD or run behind an authenticated private proxy.")


def atomic_write(path, data):
    temp = path.with_suffix(".tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def private_key():
    from_env = os.environ.get("PACE_ENCRYPTION_KEY")
    if from_env:
        return from_env.encode("ascii")
    file = STORE / "storage.key"
    if not file.exists():
        atomic_write(file, Fernet.generate_key())
    return file.read_bytes()


SECRET = private_key()
CIPHER = Fernet(SECRET)
STATE_FILE = STORE / "state.enc"
DEFAULT_SETTINGS = {"auto": True, "time": "07:30", "timezone": "UTC", "goal": 150, "focus": "balanced"}
STATE = {"settings": dict(DEFAULT_SETTINGS), "connection": None, "snapshot": None,
         "lastAttempt": None, "lastSync": None, "syncError": None, "timezoneConfigured": False, "raceGoal": None}
if STATE_FILE.exists():
    STATE.update(json.loads(CIPHER.decrypt(STATE_FILE.read_bytes())))
    STATE["settings"] = {**DEFAULT_SETTINGS, **STATE["settings"]}

LOCK = threading.RLock()
JOB = {"busy": False}
RUN_REVIEWS = OrderedDict()
app = Flask(__name__, static_folder="static")
ASSET_VERSIONS = {
    name: sha256((ROOT / "static" / name).read_bytes()).hexdigest()[:12]
    for name in ("app.js", "sport.js", "style.css", "hero.webp")
}
app.config.update(
    SECRET_KEY=SECRET,
    SESSION_COOKIE_NAME="pace_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.environ.get("PACE_COOKIE_SECURE", "1") == "1",
    MAX_CONTENT_LENGTH=16 * 1024,
)


def commit(**changes):
    updated = {**STATE, **changes}
    atomic_write(STATE_FILE, CIPHER.encrypt(json.dumps(updated, ensure_ascii=False).encode()))
    STATE.update(changes)


@app.before_request
def authorize():
    if ACCESS_PASSWORD:
        auth = request.authorization
        if not auth or auth.type != "basic" or not hmac.compare_digest(
            (auth.password or "").encode(), ACCESS_PASSWORD.encode()
        ):
            return ("需要看板密码。", 401, {"WWW-Authenticate": 'Basic realm="Pace"', "Cache-Control": "no-store"})
    if request.path.startswith("/api/") and request.method not in {"GET", "HEAD"}:
        expected = session.get("csrf", "")
        supplied = request.headers.get("X-Pace-CSRF", "")
        if not expected or not hmac.compare_digest(expected.encode(), supplied.encode()):
            return jsonify(error="页面会话已过期，请刷新后重试。"), 403
        if request.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            return jsonify(error="仅允许从看板内操作。"), 403
        if not request.is_json:
            return jsonify(error="请求格式不正确。"), 415


@app.after_request
def security(response):
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
        "form-action 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
    )
    if request.endpoint == "home" or request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    elif request.endpoint == "static" and response.status_code in (200, 304):
        version = ASSET_VERSIONS.get(request.view_args["filename"])
        if version and request.args.get("v") == version:
            response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "private, max-age=3600"
    return response


def utc_now():
    return datetime.now(timezone.utc)


def parse_zone(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        return None
    try:
        return ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        return None


def local_now(tz):
    return utc_now().astimezone(ZoneInfo(tz))


def fail(message, code=400):
    return jsonify(error=message), code


def token_shape(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[\x21-\x7e]{12,2048}", value))


def execute_sync(candidate, candidate_zone, start):
    try:
        with LOCK:
            tz = candidate_zone or STATE["settings"]["timezone"]
            connection = candidate or STATE["connection"]
        today = local_now(tz).date()
        days, activities = fetch_snapshot(connection["key"], connection["region"], today)
        with LOCK:
            settings = {**STATE["settings"], "timezone": tz} if candidate_zone else STATE["settings"]
            commit(connection=connection, snapshot={"days": days, "activities": activities},
                   settings=settings, timezoneConfigured=STATE["timezoneConfigured"] or bool(candidate_zone),
                   lastSync=utc_now().isoformat(), lastAttempt=start, syncError=None)
            if candidate:
                RUN_REVIEWS.clear()
    except GarminError as error:
        clear_token()
        with LOCK:
            commit(lastAttempt=start, syncError=str(error))
    except Exception as error:
        app.logger.error("Garmin sync failed (%s)", type(error).__name__)
        with LOCK:
            STATE.update(lastAttempt=start, syncError="同步未完成，请稍后重试。")
    finally:
        with LOCK:
            JOB["busy"] = False


def start_sync(candidate=None, candidate_zone=None):
    with LOCK:
        if JOB["busy"] or not (STATE["connection"] or candidate):
            return False
        JOB["busy"] = True
        STATE["syncError"] = None
        started = utc_now().isoformat()
        threading.Thread(target=execute_sync, args=(candidate, candidate_zone, started), daemon=True).start()
        return True


def next_auto_sync(now, settings):
    hour, minute = map(int, settings["time"].split(":"))
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


def auto_due(now, settings, last_success, last_attempt):
    due = next_auto_sync(now, settings)
    if now < due:
        return False
    due_utc = due.astimezone(timezone.utc)
    if last_success and datetime.fromisoformat(last_success) >= due_utc:
        return False
    if last_attempt and datetime.fromisoformat(last_attempt) >= due_utc:
        return now.astimezone(timezone.utc) - datetime.fromisoformat(last_attempt) >= timedelta(hours=1)
    return True


def auto_loop():
    stop = threading.Event()
    while not stop.wait(30):
        try:
            with LOCK:
                settings = STATE["settings"]
                if STATE["connection"] and settings["auto"] and not JOB["busy"]:
                    now = local_now(settings["timezone"])
                    if auto_due(now, settings, STATE["lastSync"], STATE["lastAttempt"]):
                        start_sync()
        except Exception as error:
            app.logger.error("Garmin scheduler failed (%s)", type(error).__name__)


@app.get("/")
def home():
    assets = {name: url_for("static", filename=name, v=version) for name, version in ASSET_VERSIONS.items()}
    return render_template("index.html", bootstrap=dashboard_state(), assets=assets)


@app.get("/api/dashboard")
def dashboard():
    browser_zone = parse_zone(request.args.get("tz"))
    if browser_zone is not None and session.get("browser_zone") != browser_zone.key:
        session["browser_zone"] = browser_zone.key
    return jsonify(dashboard_state())


def dashboard_state():
    with LOCK:
        state = copy.deepcopy(STATE)
        busy = JOB["busy"]
    settings = state["settings"]
    connected = state["connection"] is not None
    follows_browser_zone = not connected and not state["timezoneConfigured"]
    browser_zone = parse_zone(session.get("browser_zone")) if follows_browser_zone else None
    if browser_zone is not None:
        settings["timezone"] = browser_zone.key
    today = local_now(settings["timezone"]).date()
    if connected:
        snapshot = state["snapshot"] or {"days": {}, "activities": []}
        days, activities = snapshot["days"], snapshot["activities"]
    else:
        days, activities = demo(today)
    calendar = trend(today, days, activities)
    latest = days.get(today.isoformat(), {})
    plan = training_plan(today, latest, calendar, activities, settings["goal"], settings["focus"])
    race_goal = state.get("raceGoal")
    plan = apply_goal_to_overview(race_goal, today, activities, plan)
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return dict(
        csrf=session["csrf"], date=today.isoformat(), connected=connected, busy=busy,
        region=state["connection"]["region"] if connected else None, error=state["syncError"],
        lastSync=state["lastSync"], settings=settings, health=latest, timeline=calendar,
        plan=plan, activities=activities[:20], followsBrowserZone=follows_browser_zone,
        raceGoal=goal_summary(race_goal) if race_goal else None,
        healthTrends={period: health_trends(calendar, period) for period in (7, 28)},
    )


def activity_snapshot():
    with LOCK:
        connection = STATE["connection"]
        zone = STATE["settings"]["timezone"]
        snapshot = STATE["snapshot"] or {}
    today = local_now(zone).date()
    activities = snapshot.get("activities", []) if connection else demo(today)[1]
    return connection, today, activities


@app.get("/api/runs")
def running_history():
    offset = request.args.get("offset", 0, type=int)
    if not 0 <= offset <= 100000:
        return fail("活动分页参数无效。")
    connection, _, cached = activity_snapshot()
    limit = 20
    if not connection:
        matches = [item for item in cached if running(item.get("type"))]
        return jsonify(runs=matches[offset:offset + limit], more=len(matches) > offset + limit,
                       nextOffset=offset + limit)
    try:
        matches, more = list_runs(connection, offset, limit)
    except GarminError as error:
        return fail(str(error), 502)
    with LOCK:
        if STATE["connection"] is not connection:
            return fail("Garmin 连接已更改，请重新打开跑步记录。", 409)
    return jsonify(runs=matches, more=more, nextOffset=offset + limit)


@app.get("/api/runs/<int:identifier>")
def running_review(identifier):
    if not 0 <= identifier < 2**63:
        return fail("活动编号无效。", 404)
    connection, _, activities = activity_snapshot()
    local = next((a for a in activities if a["id"] == str(identifier) and running(a.get("type"))), None)
    if not connection:
        return jsonify(demo_review(local)) if local else fail("没有找到这笔跑步。", 404)
    with LOCK:
        cached = RUN_REVIEWS.get(identifier)
        if cached and cached[0] is connection and utc_now() < cached[1]:
            RUN_REVIEWS.move_to_end(identifier)
            return jsonify(cached[2])
    try:
        detail, fit, zones = run_detail(connection, identifier)
        if detail is None:
            return fail("Garmin 没有返回这笔跑步。", 404)
        record = review(detail, fit, zones, local)
    except GarminError as error:
        return fail(str(error), 502)
    with LOCK:
        if STATE["connection"] is not connection:
            return fail("Garmin 连接已更改，请重新打开跑步记录。", 409)
        if record["hasFit"]:
            RUN_REVIEWS[identifier] = (connection, utc_now() + timedelta(minutes=30), record)
            RUN_REVIEWS.move_to_end(identifier)
            if len(RUN_REVIEWS) > 24:
                RUN_REVIEWS.popitem(last=False)
    return jsonify(record)


@app.post("/api/race-goal")
def save_race_goal():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("目标格式不正确。")
    _, today, activities = activity_snapshot()
    try:
        goal = None if payload.get("clear") is True else goal_inputs(payload, today, activities)
    except ValueError as error:
        return fail(str(error))
    with LOCK:
        commit(raceGoal=goal)
    return jsonify(ok=True)


@app.get("/api/race-plan")
def running_plan():
    _, today, activities = activity_snapshot()
    with LOCK:
        goal = STATE["raceGoal"]
    if not goal:
        return jsonify(goal=None)
    weeks = week_meta(goal)
    current = current_week(goal, today)
    index = request.args.get("week", current, type=int)
    if not 0 <= index < len(weeks):
        return fail("没有找到这周的训练计划。", 404)
    return jsonify(goal=goal_summary(goal), week=build_week(goal, index, activities), weeks=weeks, current=current)


@app.post("/api/connect")
def connect():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return fail("请求格式不正确。")
    raw = data.get("key")
    key = raw.strip() if isinstance(raw, str) else ""
    region = data.get("region")
    zone = parse_zone(data.get("timezone"))
    if not token_shape(key):
        return fail("请输入 Garmin 生成的个人 API 密钥。")
    if not isinstance(region, str) or region not in REGIONS or zone is None:
        return fail("请选择有效的 Garmin 账户地区与时区。")
    if not start_sync({"key": key, "region": region}, zone.key):
        return fail("正在同步，请稍等。", 409)
    return jsonify(ok=True), 202


@app.post("/api/sync")
def sync():
    with LOCK:
        if not STATE["connection"]:
            return fail("请先连接 Garmin。", 409)
        if not start_sync():
            return fail("正在同步，请稍等。", 409)
    return jsonify(ok=True), 202


@app.post("/api/settings")
def update_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return fail("请求格式不正确。")
    zone = parse_zone(data.get("timezone"))
    goal = data.get("goal")
    focus = data.get("focus")
    time = data.get("time")
    if not zone or type(goal) is not int or not 60 <= goal <= 600:
        return fail("每周训练时间请输入 60 到 600 分钟，并选择有效时区。")
    if focus not in ("balanced", "running", "cycling") or type(data.get("auto")) is not bool:
        return fail("请选择训练方向和自动同步设置。")
    if not isinstance(time, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time):
        return fail("请输入有效的同步时间。")
    settings = {"timezone": zone.key, "goal": goal, "focus": focus, "time": time, "auto": data["auto"]}
    with LOCK:
        if JOB["busy"]:
            return fail("同步结束后即可保存设置。", 409)
        commit(settings=settings, timezoneConfigured=True)
    return jsonify(ok=True)


@app.post("/api/disconnect")
def disconnect():
    with LOCK:
        if JOB["busy"]:
            return fail("同步结束后即可断开连接。", 409)
        commit(connection=None, snapshot=None, lastSync=None, lastAttempt=None, syncError=None)
        RUN_REVIEWS.clear()
    clear_token()
    return jsonify(ok=True)


threading.Thread(target=auto_loop, name="garmin-daily-sync", daemon=True).start()
