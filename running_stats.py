"""Calendar totals for Garmin running activities, with sync coverage disclosed."""
from datetime import date, timedelta

from garmin import running


RUN_TOTAL_FIELDS = ("runMeters", "runSeconds", "runCount")


def run_totals(activities):
    runs = [activity for activity in activities if running(activity.get("type"))]
    distances = [activity["meters"] for activity in runs if activity.get("meters")]
    return {
        "runMeters": round(sum(distances), 2) if distances or not runs else None,
        "runSeconds": sum(activity.get("seconds") or 0 for activity in runs),
        "runCount": len(runs),
        "missingRunDistance": len(runs) - len(distances),
    }


def synced(day, coverage):
    return any(start <= day <= end for start, end in coverage)


def calendar_totals(today, activities, coverage):
    windows = {
        "week": today - timedelta(days=today.weekday()),
        "month": today.replace(day=1),
        "year": date(today.year, 1, 1),
    }
    now = today.isoformat()
    output = {}
    for key, start in windows.items():
        first = start.isoformat()
        size = (today - start).days + 1
        known_days = sum(synced((start + timedelta(days=i)).isoformat(), coverage) for i in range(size))
        records = [activity for activity in activities if first <= activity["date"] <= now]
        totals = run_totals(records)
        if not known_days and not totals["runCount"]:
            totals.update(dict.fromkeys(RUN_TOTAL_FIELDS))
        output[key] = {**totals, "fromDate": first, "toDate": now, "coveredDays": known_days, "days": size}
    return output
