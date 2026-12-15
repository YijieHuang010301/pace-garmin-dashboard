"""Summarize Garmin records and suggest a conservative, adjustable training week."""
from collections import defaultdict
from datetime import timedelta
from statistics import median

from running_stats import run_totals


def back(today, count):
    return [today - timedelta(days=offset) for offset in range(count - 1, -1, -1)]


def demo(today, count=28):
    days = {}
    for offset, current in enumerate(back(today, count)):
        position = (offset - count) % 7
        days[current.isoformat()] = {
            "sleepSeconds": [25200, 27900, 26400, 27600, 27000, 25800, 27360][position],
            "sleepScore": [78, 86, 81, 88, 84, 80, 86][position],
            "hrv": [51, 53, 50, 57, 55, 54, 58][position],
            "hrvWeekly": 54, "hrvStatus": "BALANCED",
            "battery": [64, 70, 68, 82, 77, 71, 78][position],
            "restingHR": [52, 51, 53, 51, 51, 52, 51][position],
            "deep": [5000, 4850, 5300, 5800, 5300, 4920, 5520][position],
            "rem": [6100, 6400, 5200, 6500, 6000, 5800, 6140][position],
            "light": [14100, 16650, 15900, 15300, 15700, 15080, 15700][position],
            "awake": [1400, 900, 1500, 950, 1200, 1280, 1100][position],
            "stress": [30, 24, 26, 28, 23, 26, 25][position],
            "nightHR": [52, 53, 54, 51, 53, 52, 51][position],
            "nightBreath": 13.8 + .2 * position, "nightSpO2": 96 + position % 3,
        }
    sample = [(28, 41, "轻松跑", "running"), (42, 64, "有氧骑行", "cycling"),
              (24, 28, "力量与核心", "strength_training"), (50, 76, "耐力跑", "running"),
              (34, 46, "轻松跑", "running"), (45, 68, "有氧跑", "running"),
              (30, 37, "恢复骑行", "cycling")]
    activities = []
    for index, current in enumerate(back(today, count)):
        position = (index - count) % 7
        duration, load, name, kind = sample[position]
        if position == 2 and index < count - 7:
            continue
        day = current.isoformat()
        activities.append({"id": str(index), "date": day, "start": day + " 07:30:00", "name": name,
                           "type": kind, "seconds": duration * 60, "load": load,
                           "meters": round(duration * 1000 / 5.1) if kind == "running" else None, "effect": 2.5,
                           "avgHR": 146 if kind == "running" else None, "cadence": 174 if kind == "running" else None,
                           "best5k": 1380 if duration >= 34 and kind == "running" else None})
    return days, list(reversed(activities))


def trend(today, days, activities, count=28):
    by_day = defaultdict(list)
    for activity in activities:
        by_day[activity["date"]].append(activity)
    result = []
    for day in back(today, count):
        key = day.isoformat()
        daily = by_day[key]
        loads = [item["load"] for item in daily if item["load"] is not None]
        times = [item["seconds"] for item in daily if item["seconds"] is not None]
        result.append({
            "date": key, "minutes": round(sum(times) / 60), "count": len(daily),
            "load": round(sum(loads)) if loads else (None if daily else 0),
            **run_totals(daily),
            **days.get(key, {}),
        })
    return result


def training_plan(today, latest, timeline, activities, goal, focus):
    fatigue = []
    good = []
    if latest.get("sleepSeconds"):
        if latest["sleepSeconds"] < 6 * 3600 or (latest.get("sleepScore") is not None and latest["sleepScore"] < 60):
            fatigue.append("睡眠偏少")
        elif latest["sleepSeconds"] >= 7 * 3600:
            good.append("睡眠充足")
    status = latest.get("hrvStatus")
    if status in ("LOW", "POOR"):
        fatigue.append("HRV 低于个人基线")
    elif status == "UNBALANCED":
        fatigue.append("HRV 偏离个人基线")
    elif status == "BALANCED":
        good.append("HRV 处于个人基线范围")
    battery = latest.get("battery")
    if battery is not None:
        if battery < 30:
            fatigue.append("身体电量较低")
        elif battery >= 60:
            good.append("身体电量良好")
    resting = latest.get("restingHR")
    baseline = [row["restingHR"] for row in timeline[:-1] if row.get("restingHR")]
    if resting and len(baseline) >= 7 and resting - median(baseline) >= 7:
        fatigue.append("静息心率高于近期水平")

    yesterday = (today - timedelta(days=1)).isoformat()
    hard_recent = any(
        activity["date"] in (yesterday, today.isoformat())
        and (activity.get("effect") or 0) >= 4
        for activity in activities
    )
    recent_times = [r["minutes"] for r in timeline[-15:-1] if r["minutes"]]
    usual = median(recent_times) if recent_times else 0
    easy_minutes = 35 if usual >= 30 else 25 if usual >= 20 else 20
    easy_minutes = min(easy_minutes, max(15, round(goal / 15) * 5))
    easy_kind = {"balanced": "轻松有氧", "running": "轻松跑", "cycling": "轻松骑行"}[focus]
    easy_desc = {"balanced": "选择快走、轻松跑或骑行", "running": "以轻松跑为主，必要时穿插步行",
                 "cycling": "选平缓路线，保持轻松踏频"}[focus]
    if fatigue:
        title, minutes, kind = ("休息或轻松散步", 15, "rest")
        status_text = "优先恢复"
        detail = "、".join(fatigue) + "。今天留出恢复时间，感觉疲惫时可以直接休息。"
    elif hard_recent:
        title, minutes, kind = ("主动恢复", 20, "rest")
        status_text = "降低强度"
        detail = "近期有较高强度的训练，今天适合散步或做轻柔的活动，按体感调整。"
    elif not good:
        title, minutes, kind = ("轻松活动", 20, "easy")
        status_text = "等待恢复数据"
        detail = "今天的恢复数据暂时不足。可以按体感做轻松活动，待设备上传后再调整。"
    else:
        title, minutes, kind = (easy_kind, easy_minutes, "easy")
        status_text = "恢复良好" if len(good) >= 2 else "保持轻松"
        reason = "、".join(good[:2])
        detail = reason + "。今天适合低强度有氧，保持能自然交谈的配速。"

    plan = [{"date": today.isoformat(), "name": title, "minutes": minutes, "kind": kind,
             "tag": status_text, "detail": detail}]
    options = {
        "rest": ("恢复与拉伸", 15, "恢复", "散步或做舒适的动态拉伸。觉得累的话，可以安排完整休息。"),
        "easy": (easy_kind, easy_minutes, "低强度", easy_desc + "，全程保持能自然交谈。"),
        "strength": ("基础力量", min(25, easy_minutes), "力量", "做熟悉的基础动作，保留余力，动作稳定即可。"),
        "long": ("有氧耐力" if focus == "balanced" else ("耐力跑" if focus == "running" else "耐力骑行"),
                 easy_minutes + (10 if usual >= 30 else 0), "低强度", easy_desc + "，在恢复良好时按计划进行。"),
    }
    sequence = ["rest", "easy", "strength", "rest", "long", "rest"]
    if fatigue or hard_recent:
        sequence = ["easy", "rest", "strength", "easy", "rest", "long"]
    for index, option in enumerate(sequence, start=1):
        name, duration, tag, description = options[option]
        plan.append({"date": (today + timedelta(days=index)).isoformat(), "name": name, "minutes": duration,
                     "kind": option, "tag": tag, "detail": description})
    return plan
