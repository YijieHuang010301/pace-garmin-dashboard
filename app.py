import copy
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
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
from itsdangerous import BadData, URLSafeTimedSerializer
import requests

from garmin import GarminError, REGIONS, clear_token, fetch_snapshot, fetch_trend_history, list_runs, number, run_detail, running
from health_analysis import trends as health_trends
from performance import recent_records, rolling_reference
from planning import demo, training_plan, trend
from race_plan import apply_goal_to_overview, build_week, current_week, goal_inputs, goal_summary, iso, refresh_benchmark, week_meta
from run_analysis import demo_review, review
from running_stats import calendar_totals, synced
from training_metrics import activity_readings, display_metrics
from trend_history import PERIODS, archive_records, period_rows, uncovered_ranges


ROOT = Path(__file__).resolve().parent
STORE = Path(os.environ.get("PACE_DATA_DIR", ROOT / "private"))
STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
ACCESS_PASSWORD = os.environ.get("PACE_ACCESS_PASSWORD")
WECHAT_APP_ID = os.environ.get("PACE_WECHAT_APP_ID")
WECHAT_APP_SECRET = os.environ.get("PACE_WECHAT_APP_SECRET")
WECHAT_ENROLLMENT_CODE = os.environ.get("PACE_WECHAT_ENROLLMENT_CODE", "")
if not ACCESS_PASSWORD and os.environ.get("PACE_TRUST_PRIVATE_PROXY") != "1":
    raise RuntimeError("Configure PACE_ACCESS_PASSWORD or run behind an authenticated private proxy.")
if bool(WECHAT_APP_ID) != bool(WECHAT_APP_SECRET) or (WECHAT_APP_ID and not ACCESS_PASSWORD):
    raise RuntimeError("WeChat requires the AppID, AppSecret and a separate web dashboard password.")
if WECHAT_ENROLLMENT_CODE and len(WECHAT_ENROLLMENT_CODE) < 32:
    raise RuntimeError("Use a random WeChat enrollment code of at least 32 characters.")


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
WECHAT_SESSION = URLSafeTimedSerializer(SECRET, salt=f"pace-wechat:{WECHAT_APP_ID}")
WECHAT_SESSION_SECONDS = 12 * 60 * 60
STATE_FILE = STORE / "state.enc"
DEFAULT_SETTINGS = {"auto": True, "time": "07:30", "timezone": "UTC", "goal": 150, "focus": "balanced"}
STATE = {"settings": dict(DEFAULT_SETTINGS), "connection": None, "snapshot": None,
         "lastAttempt": None, "lastSync": None, "syncError": None, "timezoneConfigured": False,
         "raceGoal": None, "manualThreshold": None, "trendHistory": None}
if STATE_FILE.exists():
    STATE.update(json.loads(CIPHER.decrypt(STATE_FILE.read_bytes())))
    STATE["settings"] = {**DEFAULT_SETTINGS, **STATE["settings"]}

LOCK = threading.RLock()
JOB = {"busy": False}
HISTORY_JOB = {"connection": None, "busy": False, "error": None, "attempt": None}
RUN_REVIEWS = OrderedDict()
app = Flask(__name__, static_folder="static")
ASSET_VERSIONS = {
    name: sha256((ROOT / "static" / name).read_bytes()).hexdigest()[:12]
    for name in ("app.js", "sport.js", "intervals.js", "style.css", "hero.webp")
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


def valid_wechat_session(token):
    if not WECHAT_APP_ID or not token or len(token) > 512:
        return False
    try:
        subject = WECHAT_SESSION.loads(token, max_age=WECHAT_SESSION_SECONDS)
    except BadData:
        return False
    with LOCK:
        return isinstance(subject, str) and subject == STATE.get("wechatOwner")


@app.before_request
def authorize():
    if request.endpoint in {"health_check", "wechat_login"}:
        return
    auth = request.authorization
    if request.path.startswith("/api/") and auth and auth.type == "bearer":
        if not valid_wechat_session(auth.token):
            return fail("微信登录已失效，请重新登录。", 401)
        if request.method not in {"GET", "HEAD"} and not request.is_json:
            return fail("请求格式不正确。", 415)
        return
    if ACCESS_PASSWORD:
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
        days, activities, zones = fetch_snapshot(connection["key"], connection["region"], today)
        with LOCK:
            settings = {**STATE["settings"], "timezone": tz} if candidate_zone else STATE["settings"]
            previous = (STATE["snapshot"] or {}) if STATE["connection"] == connection else {}
            snapshot = {"days": days, "activities": activities,
                        "start": (today - timedelta(days=27)).isoformat(), "end": today.isoformat(),
                        "runningZones": previous.get("runningZones") if zones is None else zones,
                        "performanceRecords": list(recent_records(today, previous.get("performanceRecords", []),
                                                                 previous.get("activities", []), activities)),
                        "trainingReadings": activity_readings(activities, previous.get("trainingReadings"))}
            history = STATE["trendHistory"] if STATE["connection"] == connection else None
            if history and date.fromisoformat(history["end"]) + timedelta(days=1) >= date.fromisoformat(snapshot["start"]):
                history = archive_records(history, snapshot, today)
            commit(connection=connection, snapshot=snapshot,
                   settings=settings, timezoneConfigured=STATE["timezoneConfigured"] or bool(candidate_zone),
                   lastSync=utc_now().isoformat(), lastAttempt=start, syncError=None, trendHistory=history)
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


@app.get("/healthz")
def health_check():
    return "ok\n", 200, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}


@app.post("/api/wechat/login")
def wechat_login():
    if not WECHAT_APP_ID:
        return fail("服务器尚未启用微信登录。", 503)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("请求格式不正确。")
    code = payload.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", code):
        return fail("微信登录凭证无效，请重试。", 400)
    try:
        result = requests.get("https://api.weixin.qq.com/sns/jscode2session", params={
            "appid": WECHAT_APP_ID, "secret": WECHAT_APP_SECRET, "js_code": code,
            "grant_type": "authorization_code",
        }, timeout=8, allow_redirects=False)
        result.raise_for_status()
        reply = result.json()
    except (ValueError, requests.RequestException):
        return fail("暂时无法连接微信登录服务，请稍后再试。", 502)
    openid = reply.get("openid") if isinstance(reply, dict) else None
    if not isinstance(openid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", openid):
        return fail("微信登录凭证未通过验证，请重新登录。", 401)
    with LOCK:
        owner = STATE.get("wechatOwner")
        if owner is None:
            enrollment = payload.get("enrollment")
            if not WECHAT_ENROLLMENT_CODE or not isinstance(enrollment, str) or not hmac.compare_digest(
                enrollment.encode(), WECHAT_ENROLLMENT_CODE.encode()
            ):
                return jsonify(error="首次使用需要输入看板绑定码。", enrollmentRequired=True), 403
            commit(wechatOwner=openid)
        elif owner != openid:
            return fail("这个微信账号没有访问此看板的权限。", 403)
        return jsonify(token=WECHAT_SESSION.dumps(openid))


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
        state = copy.deepcopy({key: value for key, value in STATE.items() if key != "trendHistory"})
        history = STATE["trendHistory"]
        busy = JOB["busy"]
    settings = state["settings"]
    connected = state["connection"] is not None
    follows_browser_zone = not connected and not state["timezoneConfigured"]
    browser_zone = parse_zone(session.get("browser_zone")) if follows_browser_zone else None
    if browser_zone is not None:
        settings["timezone"] = browser_zone.key
    today = local_now(settings["timezone"]).date()
    snapshot = state["snapshot"] if connected else None
    if connected:
        recent_start = (today - timedelta(days=27)).isoformat()
        days = {day: row for day, row in (history or {}).get("days", {}).items() if day >= recent_start}
        days.update((snapshot or {}).get("days", {}))
        activities = (snapshot or {}).get("activities", [])
        records, coverage = trend_activity_data(history, snapshot, today)
    else:
        days, activities = demo(today)
        first = today.replace(month=1, day=1)
        demo_count = max(28, (today - first).days + 1)
        records = demo(today, demo_count)[1] if demo_count > 28 else activities
        coverage = [((today - timedelta(days=demo_count-1)).isoformat(), today.isoformat())]
    calendar = trend(today, days, records)
    for day in calendar:
        day["covered"] = synced(day["date"], coverage)
    latest = days.get(today.isoformat(), {})
    plan = training_plan(today, latest, calendar, activities, settings["goal"], settings["focus"])
    reference = performance_reference(today, snapshot, history if connected else None)
    race_goal = refresh_benchmark(state.get("raceGoal"), reference)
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
        trainingMetrics=display_metrics(snapshot, activities, state["manualThreshold"], race_goal,
                                        not connected, today, reference),
        runningTotals=calendar_totals(today, records, coverage),
        yearTrendCached=not connected or not uncovered_ranges(today - timedelta(days=364), today, coverage),
    )


def activity_snapshot():
    with LOCK:
        connection = STATE["connection"]
        zone = STATE["settings"]["timezone"]
        snapshot = STATE["snapshot"] or {}
    today = local_now(zone).date()
    activities = snapshot.get("activities", []) if connection else demo(today)[1]
    return connection, today, activities


def performance_reference(today, snapshot, history):
    snapshot = snapshot or {}
    records = recent_records(today, (history or {}).get("activities", []),
                             snapshot.get("performanceRecords", []), snapshot.get("activities", []))
    return rolling_reference(today, records)


def snapshot_range(snapshot, today):
    end = date.fromisoformat(snapshot.get("end", today.isoformat()))
    return snapshot.get("start", (end - timedelta(days=27)).isoformat()), end.isoformat()


def trend_activity_data(history, snapshot, today):
    coverage = [(history["start"], history["end"])] if history else []
    if snapshot:
        coverage.append(snapshot_range(snapshot, today))
    records = {item["id"]: item for source in (history, snapshot) for item in (source or {}).get("activities", [])}
    return list(records.values()), coverage


def execute_history(connection, today):
    first = today - timedelta(days=365)
    try:
        def still_connected():
            with LOCK:
                return STATE["connection"] is connection

        with LOCK:
            _, coverage = trend_activity_data(STATE["trendHistory"], STATE["snapshot"], today)
        history = {"start": first.isoformat(), "end": today.isoformat(), "days": {}, "activities": []}
        for start, end in reversed(uncovered_ranges(first, today, coverage)):
            result = fetch_trend_history(connection, start, end, still_connected)
            if result is None:
                return
            days, activities = result
            history["days"].update(days)
            history["activities"].extend(activities)
        with LOCK:
            if STATE["connection"] is connection:
                existing = STATE["trendHistory"]
                if existing:
                    history = archive_records(history, existing, today)
                recent = STATE["snapshot"]
                if recent:
                    start, end = snapshot_range(recent, today)
                    history = archive_records(history, {**recent, "start": start, "end": end}, today)
                commit(trendHistory=history)
    except Exception as error:
        app.logger.info("Garmin history sync incomplete (%s)", type(error).__name__)
        with LOCK:
            if HISTORY_JOB["connection"] is connection:
                HISTORY_JOB["error"] = "Garmin 历史同步暂未完成。已同步的记录仍可查看。"
    finally:
        with LOCK:
            if HISTORY_JOB["connection"] is connection:
                HISTORY_JOB["busy"] = False


@app.get("/api/trends")
def training_trends():
    period = request.args.get("period", 7, type=int)
    if period not in PERIODS:
        return fail("请选择有效的趋势时间范围。")
    with LOCK:
        connection = STATE["connection"]
        zone = STATE["settings"]["timezone"]
        if not connection and not STATE["timezoneConfigured"]:
            browser_zone = parse_zone(session.get("browser_zone"))
            if browser_zone:
                zone = browser_zone.key
        today = local_now(zone).date()
        since = (today - timedelta(days=period-1)).isoformat()
        history = STATE["trendHistory"] if connection else None
        snapshot = STATE["snapshot"] if connection else None
        if not connection:
            ready, pending, error = True, False, None
        else:
            records, coverage = trend_activity_data(history, snapshot, today)
            ready = not uncovered_ranges(date.fromisoformat(since), today, coverage)
            job_matches = HISTORY_JOB["connection"] is connection
            failed = job_matches and HISTORY_JOB["error"]
            retry = not failed or utc_now() - HISTORY_JOB["attempt"] >= timedelta(minutes=3)
            if not ready and not JOB["busy"] and not (job_matches and HISTORY_JOB["busy"]) and retry:
                HISTORY_JOB.update(connection=connection, busy=True, error=None, attempt=utc_now())
                threading.Thread(target=execute_history, args=(connection, today), daemon=True).start()
                job_matches = True
            pending = not ready and (JOB["busy"] or job_matches and HISTORY_JOB["busy"])
            error = HISTORY_JOB["error"] if not ready and job_matches else None
    if connection:
        days = {**(history or {}).get("days", {}), **(snapshot or {}).get("days", {})}
    else:
        coverage = [(since, today.isoformat())]
        days, records = demo(today, period)
    points, analysis, grouping = period_rows(today, days, records, period, coverage)
    return jsonify(rows=points, analysis=analysis, grouping=grouping, pending=pending, error=error, ready=ready,
                   fromDate=since, toDate=today.isoformat())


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


@app.post("/api/threshold-reference")
def save_threshold_reference():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("阈值资料格式不正确。")
    pace, heart = payload.get("thresholdPace"), payload.get("thresholdHR")
    if pace is not None and (type(pace) is not int or number(pace, 100, 1200) is None):
        return fail("阈值配速请输入有效的每公里时间。")
    if heart is not None and (type(heart) is not int or number(heart, 60, 240) is None):
        return fail("阈值心率请输入 60 至 240 bpm 的整数。")
    reference = None
    if pace is not None or heart is not None:
        measured = iso(payload.get("date"))
        browser_zone = parse_zone(session.get("browser_zone"))
        with LOCK:
            timezone_name = (browser_zone.key if browser_zone and not STATE["timezoneConfigured"]
                             else STATE["settings"]["timezone"])
        if not measured or measured > local_now(timezone_name).date():
            return fail("请选择今天或更早的测试日期。")
        reference = {"thresholdPace": pace, "thresholdHR": heart, "date": measured.isoformat()}
    with LOCK:
        commit(manualThreshold=reference)
    return jsonify(ok=True)


@app.get("/api/race-plan")
def running_plan():
    with LOCK:
        goal = STATE["raceGoal"]
        snapshot = STATE["snapshot"]
        history = STATE["trendHistory"]
        today = local_now(STATE["settings"]["timezone"]).date()
    if not goal:
        return jsonify(goal=None)
    activities = (snapshot or {}).get("activities", []) if snapshot else demo(today)[1]
    goal = refresh_benchmark(goal, performance_reference(today, snapshot, history))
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
        commit(connection=None, snapshot=None, lastSync=None, lastAttempt=None, syncError=None, trendHistory=None)
        RUN_REVIEWS.clear()
    clear_token()
    return jsonify(ok=True)


threading.Thread(target=auto_loop, name="garmin-daily-sync", daemon=True).start()
