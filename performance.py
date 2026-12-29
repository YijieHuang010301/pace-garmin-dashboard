"""Rolling estimates of one-hour race pace from observable running performances."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from garmin import number


REFERENCE_DAYS = 42
ROAD_TYPES = {"running", "street_running", "track_running", "track_run", "run"}
SPLIT_FIELDS = ((5000, "best5k"), (10000, "best10k"), (15000, "best15k"), (21097.5, "bestHalf"))
QUALITY_LABELS = ("THRESHOLD", "VO2", "TEMPO")


def estimate_time(seconds, have_m, want_m):
    return seconds * (want_m / have_m) ** 1.06


def threshold_equivalent_pace(benchmark):
    distance_in_hour = benchmark["meters"] * (3600 / benchmark["seconds"]) ** (1 / 1.06)
    return 3600000 / distance_in_hour


def recent_records(today, *sources):
    first = (today - timedelta(days=REFERENCE_DAYS - 1)).isoformat()
    last = today.isoformat()
    return {row["id"]: row for source in sources for row in source
            if row.get("id") and first <= (row.get("date") or "") <= last}.values()


def plausible_pace(meters, seconds):
    return number(1000 * seconds / meters, 110, 600) if meters and seconds else None


def activity_performance(row):
    if row.get("type") not in ROAD_TYPES:
        return None
    meters, seconds = number(row.get("meters"), 4900), number(row.get("seconds"), 600)
    if not plausible_pace(meters, seconds):
        return None
    race = row.get("eventType") in {"race", "racing"}
    label = str(row.get("effectLabel") or "").upper()
    effect = number(row.get("effect"), 0, 5)
    elapsed = number(row.get("elapsed"), 1)
    if elapsed and elapsed > seconds * 1.05 + 30:
        return None
    if race and meters <= 21800:
        return meters, max(seconds, elapsed or 0), "race"
    hard_work = any(word in label for word in QUALITY_LABELS) if label else (effect or 0) >= 4
    if not hard_work:
        return None
    for distance, field in reversed(SPLIT_FIELDS):
        time = number(row.get(field), 600)
        if meters >= distance and time is not None and time <= seconds + 10 and plausible_pace(distance, time):
            return distance, time, "split"
    return None


def rolling_reference(today, activities):
    """Use one result per date and give longer and newer efforts more influence."""
    candidates = defaultdict(list)
    for row in recent_records(today, activities):
        effort = activity_performance(row)
        if not effort:
            continue
        meters, seconds, kind = effort
        if not plausible_pace(meters, seconds):
            continue
        age = (today - date.fromisoformat(row["date"])).days
        result = {"meters": meters, "seconds": seconds, "date": row["date"], "kind": kind}
        pace = threshold_equivalent_pace(result)
        weight = (0.5 ** (age / 21)) * min(2.4, seconds / 1500) * (1.45 if kind == "race" else 1)
        candidates[row["date"]].append((pace, weight, result))
    daily = [max(options, key=lambda item: (item[2]["kind"] == "race", item[2]["seconds"], -item[0]))
             for options in candidates.values()]
    if not daily:
        return None
    # Select the strongest observed performances, allowing a new verified race to drive the estimate.
    daily.sort(key=lambda item: (-item[1], item[0], item[2]["date"]))
    selected = daily[:6]
    if len(selected) >= 3:
        middle = median(pace for pace, _, _ in selected)
        selected = [item for item in selected if .88 <= item[0] / middle <= 1.12]
    weighted_pace = sum(pace * weight for pace, weight, _ in selected) / sum(weight for _, weight, _ in selected)
    closest = min(selected, key=lambda item: abs(item[0] - weighted_pace))[2]
    long_efforts = [result for _, _, result in selected if result["seconds"] >= 1800]
    return {
        **closest, "source": "rolling", "pace": round(weighted_pace / 5) * 5,
        "date": max(result["date"] for _, _, result in selected),
        "efforts": len(selected), "longEfforts": len(long_efforts),
        "trainingReady": bool(long_efforts and (len(selected) >= 2 or any(item["kind"] == "race" for item in long_efforts))),
        "maxMeters": max(result["meters"] for _, _, result in selected),
        "hasRace": any(result["kind"] == "race" for _, _, result in selected),
    }
