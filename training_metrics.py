"""Garmin running references with explicit provenance and unit conversion."""
from datetime import date

from garmin import number, rows, running
from performance import REFERENCE_DAYS, threshold_equivalent_pace


ZONE_FLOORS = tuple(f"zone{i}Floor" for i in range(1, 6))
ACTIVITY_METRICS = ("thresholdPace", "thresholdHR", "vo2max")
DEMO_ZONES = [{"sport": "RUNNING", "trainingMethod": "LACTATE_THRESHOLD",
               "lactateThresholdHeartRateUsed": 170, "maxHeartRateUsed": 190,
               **dict(zip(ZONE_FLOORS, (111, 137, 153, 165, 175)))}]


def zone_profile(zone_data):
    options = rows(zone_data)
    for official_sport, accepted in (("RUNNING", {"run", "running"}),
                                     ("DEFAULT", {"", "all", "default", "generic", "other", "general"})):
        for row in options:
            if str(row.get("sport", "")).lower() not in accepted:
                continue
            floors = [number(row.get(key), 25, 250) for key in ZONE_FLOORS]
            if any(value is None or value != int(value) for value in floors) or floors != sorted(set(floors)):
                continue
            method = row.get("trainingMethod")
            return {
                "sport": official_sport,
                "method": method,
                "zones": [{"name": f"Z{i+1}", "floor": floor,
                           "ceil": floors[i+1] - 1 if i + 1 < len(floors) else None}
                          for i, floor in enumerate(floors)],
                "maxHR": number(row.get("maxHeartRateUsed"), 70, 250),
                "restingHR": number(row.get("restingHeartRateUsed"), 25, 150) if method == "HR_RESERVE" else None,
                "thresholdHR": number(row.get("lactateThresholdHeartRateUsed"), 60, 240)
                if method == "LACTATE_THRESHOLD" else None,
            }
    return None


def activity_readings(activities, previous=None):
    latest = dict(previous or {})
    for activity in activities:
        if not running(activity.get("type")):
            continue
        for field in ACTIVITY_METRICS:
            reading = activity.get(field)
            if reading is None or not activity.get("date"):
                continue
            existing = latest.get(field)
            if existing and (existing.get("start") or existing["date"]) > (activity.get("start") or activity["date"]):
                continue
            latest[field] = {"value": reading, "date": activity["date"], "start": activity.get("start"),
                             "source": "garmin_activity"}
    return latest


def display_metrics(snapshot, activities, manual, goal, demo, today, reference):
    last_known = (snapshot or {}).get("trainingReadings")
    readings = activity_readings(activities, last_known)
    zone_data = DEMO_ZONES if demo else (snapshot or {}).get("runningZones")
    profile = zone_profile(zone_data)
    if demo:
        readings = {**readings, "thresholdPace": {"value": 268, "source": "demo"},
                    "vo2max": {"value": 53, "source": "demo"}}
    if profile and profile["thresholdHR"] is not None and not readings.get("thresholdHR"):
        readings["thresholdHR"] = {"value": profile["thresholdHR"], "source": "demo" if demo else "garmin_zone"}
    manual = manual or {}
    for field in ("thresholdPace", "thresholdHR"):
        if manual.get(field) is not None:
            readings[field] = {"value": manual[field], "date": manual.get("date"), "source": "manual"}
    pace = readings.get("thresholdPace")
    if pace and pace["source"] == "garmin_activity":
        age = (today - date.fromisoformat(pace["date"])).days
        if age >= REFERENCE_DAYS:
            readings["thresholdPace"] = {**pace, "source": "garmin_old"}
    benchmark = (goal or {}).get("benchmark")
    estimate = ({"value": reference["pace"], **reference} if reference else
                {"value": round(threshold_equivalent_pace(benchmark)), "source": "estimate_benchmark"}
                if benchmark and benchmark["source"] == "manual" else None)
    if estimate and estimate.get("trainingReady", True) and (not pace or readings["thresholdPace"]["source"] == "garmin_old"):
        readings["thresholdPace"] = estimate
    running_meters = sum(a.get("meters") or 0 for a in activities if running(a.get("type")))
    return {"readings": readings, "zones": profile, "manual": manual, "paceEstimate": estimate,
            "referenceDays": REFERENCE_DAYS,
            "recentWeeklyKm": round(running_meters / 4000, 1) if running_meters else None}
