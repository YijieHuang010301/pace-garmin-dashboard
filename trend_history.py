"""Rolling trend windows and calendar aggregation for the training and health views."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median

from health_analysis import trends as health_trends
from planning import trend
from running_stats import RUN_TOTAL_FIELDS, synced


PERIODS = (7, 30, 90, 365)
HEALTH_FIELDS = (
    "sleepSeconds", "sleepScore", "restingHR", "hrv", "battery", "stress",
    "nightHR", "nightBreath", "nightSpO2", "steps",
)
STAGES = ("deep", "light", "rem", "awake")


def uncovered_ranges(first, last, coverage):
    """Return the inclusive date spans outside any synced window."""
    missing = []
    cursor = first
    day = timedelta(days=1)
    for start, end in sorted(coverage):
        left, right = date.fromisoformat(start), date.fromisoformat(end)
        if right < cursor:
            continue
        if left > last:
            break
        if left > cursor:
            missing.append((cursor, left - day))
        cursor = max(cursor, right + day)
        if cursor > last:
            break
    if cursor <= last:
        missing.append((cursor, last))
    return missing


def archive_records(older, recent, today):
    cutoff = (today - timedelta(days=365)).isoformat()
    days = {day: row for source in (older, recent) for day, row in source.get("days", {}).items()
            if day >= cutoff}
    by_id = {item["id"]: item for source in (older, recent) for item in source.get("activities", [])
             if item["date"] >= cutoff}
    return {"start": max(cutoff, min(s["start"] for s in (older, recent))),
            "end": max(s["end"] for s in (older, recent)), "days": days,
            "activities": list(by_id.values())}


def period_rows(today, days, activities, period, coverage):
    daily = trend(today, days, activities, period)
    for row in daily:
        known = synced(row["date"], coverage)
        row["covered"] = known
        if not known:
            row.update(minutes=None, load=None, count=None)
            row.update(dict.fromkeys(RUN_TOTAL_FIELDS))
    analysis = health_trends(daily, period)
    grouping = "day" if period <= 30 else "week" if period == 90 else "month"
    if grouping == "day":
        return daily, analysis, grouping
    buckets = defaultdict(list)
    for row in daily:
        current = date.fromisoformat(row["date"])
        group = ((current - timedelta(days=current.weekday())).isoformat()
                 if grouping == "week" else current.strftime("%Y-%m"))
        buckets[group].append(row)
    aggregated = []
    for items in buckets.values():
        recorded = [row for row in items if row["covered"]]
        mapped = {"start": items[0]["date"], "date": items[-1]["date"], "covered": bool(recorded),
                  "days": len(items), "coverageDays": len(recorded)}
        for metric in ("minutes", "load", "count", *RUN_TOTAL_FIELDS, "missingRunDistance"):
            values = [row[metric] for row in recorded if row[metric] is not None]
            mapped[metric] = sum(values) if values else None
        if mapped["runCount"] and mapped["missingRunDistance"] == mapped["runCount"]:
            mapped["runMeters"] = None
        mapped["partialLoad"] = any(row["load"] is None for row in recorded)
        for field in HEALTH_FIELDS:
            values = [row[field] for row in items if row.get(field) is not None]
            mapped[field] = round(median(values), 1) if values else None
        stages = [row for row in items if any(row.get(key) is not None for key in STAGES)]
        mapped["stageNights"] = len(stages)
        for field in STAGES:
            values = [row[field] for row in stages if row.get(field) is not None]
            mapped[field] = round(mean(values)) if values else None
        aggregated.append(mapped)
    return aggregated, analysis, grouping
