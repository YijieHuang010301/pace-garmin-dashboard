"""Read-only adapter for the official Garmin Connect Personal API."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from hashlib import sha256
import math
from threading import Lock
from time import monotonic

import requests


REGIONS = {
    "global": "https://personal.connectapi.garmin.com",
    "china": "https://personal.connectapi.garmin.cn",
}
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
RUNS_PATH = "/activitylist-service/activities/search/activities"
HEART_ZONES_PATH = "/biometric-service/heartRateZones/v2"
_token_lock = Lock()
_token_cache = {}


class GarminError(RuntimeError):
    pass


def request_json(method, url, authorization, params=None, optional=False, raw=False):
    accept = "*/*" if raw else "application/json"
    try:
        response = requests.request(
            method, url, headers={"Authorization": authorization, "Accept": accept},
            params=params, timeout=(6, 20), allow_redirects=False,
        )
    except requests.RequestException:
        raise GarminError("暂时无法连接 Garmin，请稍后重试。") from None
    if response.status_code in (401, 403) or (raw and response.status_code in (400, 404)):
        raise GarminError("Garmin 密钥无效、已过期或账户地区不匹配。请检查后重新连接。")
    if response.status_code == 429:
        raise GarminError("Garmin 暂时限制了请求次数，请稍后重试。")
    if optional and response.status_code in (204, 404):
        return None
    if response.status_code != 200:
        raise GarminError("Garmin 暂时无法返回数据（HTTP %s）。" % response.status_code)
    if raw:
        # Garmin's documented response body is the token itself.
        token = response.text.strip().strip('"')
        if token.count(".") != 2 or not token.isascii() or any(c.isspace() for c in token):
            raise GarminError("Garmin 返回的访问令牌格式异常。")
        return token
    try:
        return response.json()
    except ValueError:
        raise GarminError("Garmin 返回的数据格式异常，请稍后重试。") from None


def access_token(api_key, region):
    identity = (region, sha256(api_key.encode()).digest())
    with _token_lock:
        cached = _token_cache.get(identity)
        if cached and cached[0] > monotonic():
            return cached[1]
        token = request_json("POST", REGIONS[region] + TOKEN_PATH, "ApiKey " + api_key, raw=True)
        _token_cache.clear()
        _token_cache[identity] = (monotonic() + 600, token)
        return token


def clear_token():
    with _token_lock:
        _token_cache.clear()


def number(value, minimum=0, maximum=math.inf):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(value) and minimum <= value <= maximum:
            return value
    return None


def rows(payload, key=None):
    if key and isinstance(payload, dict):
        payload = payload.get(key)
    return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []


def iso_day(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def running(type_key):
    return isinstance(type_key, str) and ("running" in type_key or type_key in {"track_run", "ultra_run", "run"})


def threshold_pace(speed_mps):
    speed = number(speed_mps, 1, 10)
    return round(1000 / speed) if speed is not None else None


def activity_record(row):
    start = row.get("startTimeLocal")
    day = iso_day(start)
    identifier = row.get("activityId")
    if not day or not isinstance(identifier, (str, int)):
        return None
    # Garmin's activity search exposes this speed in cm/ms, unlike the detail API's m/s.
    threshold_speed = number(row.get("getlactateThresholdSpeed"), .1, 1)
    event = row.get("eventType")
    return {
        "id": str(identifier), "date": day, "start": start,
        "name": str(row.get("activityName") or "Garmin 活动")[:120],
        "type": str((row.get("activityType") or {}).get("typeKey") or ""),
        "seconds": number(row.get("duration")), "meters": number(row.get("distance")),
        "load": number(row.get("activityTrainingLoad")), "effect": number(row.get("aerobicTrainingEffect"), 0, 5),
        "avgHR": number(row.get("averageHR"), 30, 250),
        "cadence": number(row.get("averageRunningCadenceInStepsPerMinute"), 1, 260),
        "best5k": number(row.get("fastestSplit_5000"), 720, 7200),
        "best10k": number(row.get("fastestSplit_10000"), 1200, 14400),
        "best15k": number(row.get("fastestSplit_15000"), 1800, 21600),
        "bestHalf": number(row.get("fastestSplit_21098") or row.get("fastestSplit_21097"), 2400, 25200),
        "eventType": event.get("typeKey") if isinstance(event, dict) else None,
        "effectLabel": row.get("trainingEffectLabel"),
        "elapsed": number(row.get("elapsedDuration")),
        "thresholdPace": threshold_pace(threshold_speed * 10) if threshold_speed is not None else None,
        "thresholdHR": number(row.get("lactateThresholdBpm"), 60, 240),
        "vo2max": number(row.get("vO2MaxValue"), 10, 100),
    }


def normalize(sleep, hrv, wellness, activities):
    days = {}
    for row in rows(sleep):
        day = iso_day(row.get("calendarDate"))
        if day:
            item = days.setdefault(day, {})
            item["sleepSeconds"] = number(row.get("sleepTimeSeconds"), 1, 86400)
            scores = row.get("sleepScores") or {}
            item["sleepScore"] = number((scores.get("overall") or {}).get("value"), 0, 100)
            for key, field in {"deep": "deepSleepSeconds", "light": "lightSleepSeconds",
                               "rem": "remSleepSeconds", "awake": "awakeSleepSeconds"}.items():
                item[key] = number(row.get(field), 0, 86400) if item["sleepSeconds"] else None
            if row.get("deviceRemCapable") is False:
                item["rem"] = None
            item["nightHR"] = number(row.get("avgHeartRate"), 25, 250)
            item["nightBreath"] = number(row.get("averageRespirationValue"), 1, 80)
            item["nightSpO2"] = number(row.get("averageSpO2Value"), 1, 100)
    for row in rows(hrv, "hrvSummaries"):
        day = iso_day(row.get("calendarDate"))
        if day:
            item = days.setdefault(day, {})
            item["hrv"] = number(row.get("lastNightAvg"), 1)
            item["hrvWeekly"] = number(row.get("weeklyAvg"), 1)
            item["hrvStatus"] = row.get("status")
    for row in rows(wellness, "data"):
        day = iso_day(row.get("calendarDate"))
        if day:
            battery = row.get("bodyBattery") or {}
            heart = row.get("heartRate") or {}
            item = days.setdefault(day, {})
            item["battery"] = number(battery.get("latestValue"), 0, 100)
            if item["battery"] is None:
                item["battery"] = number(battery.get("endOfDayValue"), 0, 100)
            item["restingHR"] = number(heart.get("restingValue"), 1)
            item["stress"] = number((row.get("stress") or {}).get("avgLevel"), 0, 100)
            item["steps"] = number((row.get("movement") or {}).get("steps"))
    records = {}
    for row in rows(activities):
        activity = activity_record(row)
        if activity:
            records[activity["id"]] = activity
    return days, sorted(records.values(), key=lambda activity: activity["start"], reverse=True)


def fetch_snapshot(api_key, region, today):
    host = REGIONS[region]
    token = access_token(api_key, region)
    return fetch_window(host, token, today - timedelta(days=27), today, include_zones=True)


def fetch_window(host, token, first, last, include_zones=False):
    start, end = first.isoformat(), last.isoformat()
    date_params = {"startDate": start, "endDate": end}
    with ThreadPoolExecutor(max_workers=4) as executor:
        health_requests = {
            "sleep": ("/sleep-service/sleep/dailySleepSummariesByDate", date_params),
            "hrv": (f"/hrv-service/hrv/daily/{start}/{end}", None),
            "wellness": ("/usersummary-service/v2/dailysummaries", date_params),
        }

        def get(path, params, optional=True):
            return request_json("GET", host + path, "Bearer " + token, params, optional)

        health = {name: executor.submit(get, *args) for name, args in health_requests.items()}
        zones = executor.submit(fetch_heart_zones, host, token) if include_zones else None
        activities = []
        while True:
            page = get(RUNS_PATH, {
                **date_params, "start": len(activities), "limit": 99, "excludeChildren": "true",
            }, optional=False)
            if not isinstance(page, list):
                raise GarminError("Garmin 返回的活动列表格式异常。")
            activities.extend(page)
            if len(page) < 99:
                break
            if len(activities) >= 990:
                raise GarminError("近期活动数量超过单次同步范围。")
        days, records = normalize(*(health[name].result() for name in health_requests), activities)
        return days, records, zones.result() if zones else None


def fetch_trend_history(connection, start, end, still_connected):
    """Read historical metrics in ranges that the Garmin sleep endpoint accepts."""
    region = connection["region"]
    host, token = REGIONS[region], access_token(connection["key"], region)
    days, activities = {}, []
    right = end
    while right >= start:
        if not still_connected():
            return None
        left = max(start, right - timedelta(days=27))
        chunk_days, chunk_activities, _ = fetch_window(host, token, left, right)
        days.update(chunk_days)
        activities.extend(chunk_activities)
        right = left - timedelta(days=1)
    return days, activities


def list_runs(connection, offset, limit):
    region = connection["region"]
    token = access_token(connection["key"], region)
    data = request_json("GET", REGIONS[region] + RUNS_PATH, "Bearer " + token,
                        {"activityType": "running", "start": offset, "limit": limit})
    if not isinstance(data, list):
        raise GarminError("Garmin 返回的活动列表格式异常。")
    return [activity for item in rows(data) if (activity := activity_record(item))], len(data) == limit


def download_original(host, token, identifier):
    max_size = 18 * 1024 * 1024
    try:
        with requests.get(f"{host}/download-service/files/activity/{identifier}",
                          headers={"Authorization": "Bearer " + token, "Accept": "*/*"},
                          timeout=(6, 22), allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                return None
            content = bytearray()
            for chunk in response.iter_content(65536):
                content.extend(chunk)
                if len(content) > max_size:
                    return None
            return content
    except requests.RequestException:
        return None


def fetch_heart_zones(host, token):
    try:
        payload = request_json("GET", host + HEART_ZONES_PATH, "Bearer " + token, optional=True)
    except GarminError:
        return None
    return rows(payload) if isinstance(payload, list) else None


def run_detail(connection, identifier):
    region = connection["region"]
    host, token = REGIONS[region], access_token(connection["key"], region)
    with ThreadPoolExecutor(max_workers=3) as executor:
        activity = executor.submit(request_json, "GET", f"{host}/activity-service/activity/{identifier}",
                                   "Bearer " + token, optional=True)
        original = executor.submit(download_original, host, token, identifier)
        zones = executor.submit(fetch_heart_zones, host, token)
        return activity.result(), original.result(), zones.result()
