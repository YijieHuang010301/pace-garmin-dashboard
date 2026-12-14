"""Read-only adapter for the official Garmin Connect Personal API."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import math

import requests


REGIONS = {
    "global": "https://personal.connectapi.garmin.com",
    "china": "https://personal.connectapi.garmin.cn",
}
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"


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


def normalize(sleep, hrv, wellness, activities):
    days = {}
    for row in rows(sleep):
        day = iso_day(row.get("calendarDate"))
        if day:
            item = days.setdefault(day, {})
            item["sleepSeconds"] = number(row.get("sleepTimeSeconds"), 1, 86400)
            scores = row.get("sleepScores") or {}
            item["sleepScore"] = number((scores.get("overall") or {}).get("value"), 0, 100)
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
    records = {}
    for row in rows(activities):
        start = row.get("startTimeLocal")
        day = iso_day(start)
        identifier = row.get("activityId")
        if not day or not isinstance(identifier, (str, int)):
            continue
        records[str(identifier)] = {
            "id": str(identifier), "date": day, "start": start,
            "name": str(row.get("activityName") or "Garmin 活动")[:120],
            "type": str((row.get("activityType") or {}).get("typeKey") or ""),
            "seconds": number(row.get("duration")),
            "meters": number(row.get("distance")),
            "load": number(row.get("activityTrainingLoad")),
            "effect": number(row.get("aerobicTrainingEffect"), 0, 5),
        }
    return days, sorted(records.values(), key=lambda activity: activity["start"], reverse=True)


def fetch_snapshot(api_key, region, today):
    host = REGIONS[region]
    token = request_json("POST", host + TOKEN_PATH, "ApiKey " + api_key, raw=True)
    start = (today - timedelta(days=27)).isoformat()
    end = today.isoformat()
    date_params = {"startDate": start, "endDate": end}
    with ThreadPoolExecutor(max_workers=3) as executor:
        health_requests = {
            "sleep": ("/sleep-service/sleep/dailySleepSummariesByDate", date_params),
            "hrv": (f"/hrv-service/hrv/daily/{start}/{end}", None),
            "wellness": ("/usersummary-service/v2/dailysummaries", date_params),
        }

        def get(path, params, optional=True):
            return request_json("GET", host + path, "Bearer " + token, params, optional)

        health = {name: executor.submit(get, *args) for name, args in health_requests.items()}
        activities = []
        while True:
            page = get("/activitylist-service/activities/search/activities", {
                **date_params, "start": len(activities), "limit": 99, "excludeChildren": "true",
            }, optional=False)
            if not isinstance(page, list):
                raise GarminError("Garmin 返回的活动列表格式异常。")
            activities.extend(page)
            if len(page) < 99:
                break
            if len(activities) >= 990:
                raise GarminError("近期活动数量超过单次同步范围。")
        return normalize(*(health[name].result() for name in health_requests), activities)
