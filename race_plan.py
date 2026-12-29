"""Date-based running plans with paces anchored to a recent performance."""
from datetime import date, timedelta
from math import ceil

from garmin import number, running
from performance import estimate_time, threshold_equivalent_pace


DISTANCES = {"5k": (5000, "5 公里"), "10k": (10000, "10 公里"),
             "half": (21097.5, "半程马拉松"), "marathon": (42195, "全程马拉松")}
SCHEDULES = {3: (1, 3, 6), 4: (1, 3, 5, 6), 5: (0, 1, 3, 5, 6),
             6: (0, 1, 2, 3, 5, 6), 7: tuple(range(7))}
WORKOUTS = {
    "easy": ("轻松跑", "RPE 3–4 · 可自然交谈"), "long": ("长距离有氧", "RPE 3–4 · 全程留有余力"),
    "threshold": ("阈值节奏跑", "RPE 7 · 可持续的强度"), "interval": ("间歇训练", "RPE 8 · 完成每组时仍可控制动作"),
    "specific": ("专项节奏跑", "RPE 6–7 · 保持强度稳定"), "rest": ("休息", "可以散步或做轻柔活动"),
    "race": ("目标比赛", "按赛况和体感分配强度"),
}


def iso(value):
    if isinstance(value, str):
        try:
            day = date.fromisoformat(value)
            return day if day.isoformat() == value else None
        except ValueError:
            pass
    return None


def pace_range(seconds, low_speed, high_speed):
    return [round(seconds / high_speed), round(seconds / low_speed)]


def goal_inputs(payload, today, activities):
    race = iso(payload.get("raceDate"))
    distance = payload.get("distance")
    finish = number(payload.get("finishSeconds"), 1, 90000)
    frequency = payload.get("frequency")
    if not race or not today <= race <= today + timedelta(weeks=36):
        raise ValueError("目标日期需在今天至未来 36 周内。")
    if not isinstance(distance, str) or distance not in DISTANCES or not finish:
        raise ValueError("请选择比赛距离，并填写目标完赛时间。")
    if not 110 <= finish / (DISTANCES[distance][0] / 1000) <= 1200:
        raise ValueError("目标时间与距离不匹配，请检查小时、分钟和秒。")
    if type(frequency) is not int or frequency not in SCHEDULES:
        raise ValueError("每周安排 3 至 7 个跑步日。")
    benchmark_key = payload.get("benchmarkDistance")
    benchmark_seconds = payload.get("benchmarkSeconds")
    if benchmark_seconds is not None:
        if not isinstance(benchmark_key, str) or benchmark_key not in DISTANCES:
            raise ValueError("请选择参考成绩的距离。")
        benchmark_seconds = number(benchmark_seconds, 1, 90000)
        if not benchmark_seconds or not 110 <= benchmark_seconds / (DISTANCES[benchmark_key][0] / 1000) <= 1200:
            raise ValueError("请核对近期参考成绩的完赛时间。")
    numeric_base = payload.get("weeklyKm")
    if numeric_base is not None and number(numeric_base, 0, 220) is None:
        raise ValueError("近况周跑量请输入 0 至 220 公里。")
    runs = [a for a in activities if running(a.get("type")) and a.get("meters")]
    total = sum(a["meters"] for a in runs)
    default_base = round(total / 4000, 1)
    baseline = numeric_base if numeric_base is not None else default_base
    longest = max((a["meters"] / 1000 for a in runs), default=0)
    hint = None
    if benchmark_seconds:
        hint = {"meters": DISTANCES[benchmark_key][0], "seconds": benchmark_seconds, "source": "manual", "date": None}
    return {
        "start": today.isoformat(), "raceDate": race.isoformat(), "distance": distance,
        "finishSeconds": round(finish), "frequency": frequency, "weeklyKm": numeric_base,
        "benchmarkDistance": benchmark_key if benchmark_seconds else None,
        "benchmarkSeconds": benchmark_seconds, "baseKm": baseline, "longestKm": longest, "benchmark": hint,
    }


def refresh_benchmark(goal, reference):
    if not goal or (goal.get("benchmark") or {}).get("source") == "manual":
        return goal
    return {**goal, "benchmark": reference if reference and reference["trainingReady"] else None}


def goal_summary(goal):
    meters, label = DISTANCES[goal["distance"]]
    target = round(1000 * goal["finishSeconds"] / meters)
    benchmark = goal.get("benchmark")
    paces = {}
    equivalent = None
    if benchmark:
        if benchmark["source"] == "rolling":
            threshold = benchmark["pace"]
            hour_meters = 3600000 / threshold
            at_5k = estimate_time(3600, hour_meters, 5000) / 5
            at_goal = estimate_time(3600, hour_meters, meters)
        else:
            threshold = threshold_equivalent_pace(benchmark)
            at_5k = estimate_time(benchmark["seconds"], benchmark["meters"], 5000) / 5
            at_goal = estimate_time(benchmark["seconds"], benchmark["meters"], meters)
        equivalent = round(at_goal)
        paces = {"easy": pace_range(threshold, .72, .82), "long": pace_range(threshold, .74, .83),
                 "threshold": pace_range(threshold, .96, 1.01), "interval": pace_range(at_5k, .97, 1.02)}
        sustainable = max(target, at_goal * 1000 / meters)
        # Reserve the fastest pace for race day when the target is ahead of the reference.
        paces["specific"] = [round(sustainable), round(sustainable * 1.035)]
    return {**goal, "label": label, "meters": meters, "goalPace": target, "paces": paces,
            "equivalentSeconds": equivalent, "aheadOfReference": equivalent is not None and goal["finishSeconds"] < .95 * equivalent}


def workout(kind, day, km, paces, goal):
    title, effort = WORKOUTS[kind]
    target = paces.get(kind)
    easy = paces.get("easy")
    if kind == "rest":
        return {"date": day.isoformat(), "name": title, "tag": "恢复", "kind": "rest", "workoutType": kind,
                "detail": effort, "effort": effort, "minutes": None, "km": 0, "pace": None, "blocks": []}
    if kind == "race":
        return {"date": day.isoformat(), "name": goal["label"], "tag": "比赛", "kind": "long", "workoutType": kind,
                "detail": "目标平均配速按完赛时间换算，比赛当天可根据天气和体感调整。",
                "effort": effort, "minutes": round(goal["finishSeconds"] / 60), "km": km,
                "pace": [goal["goalPace"]] * 2, "blocks": []}
    quality = kind in ("threshold", "interval", "specific")
    time_pace = (sum(easy) / 2 if quality else sum(target) / 2) if target and easy else 360
    minutes = max(12, round(km * time_pace / 60))
    blocks = []
    if quality and minutes >= 32 and km >= 4.5:
        warm = 12 if minutes >= 38 else 10
        recovery = 2 if kind != "interval" else 1.5
        available = minutes - warm - 9
        work = 3 if kind == "interval" else 6 if kind == "threshold" else 9
        count = min(6 if kind == "interval" else 4, int((available + recovery) / (work + recovery)))
        if count >= 2:
            cooldown = round(minutes - warm - count * work - (count - 1) * recovery)
            blocks = [{"label": "热身慢跑", "minutes": warm, "pace": easy, "effort": "可自然交谈"},
                      {"label": title, "reps": count, "minutes": work, "recovery": recovery,
                       "pace": target, "effort": effort},
                      {"label": "放松慢跑", "minutes": cooldown, "pace": easy, "effort": "逐步降低强度"}]
    if quality and not blocks:
        return workout("easy", day, km, paces, goal)
    if not blocks:
        blocks = [{"label": title, "minutes": minutes, "pace": target, "effort": effort}]
    detail = (f"{blocks[0]['minutes']} 分钟热身，{blocks[1]['reps']} × {blocks[1]['minutes']} 分钟主训练，"
              f"组间慢跑 {blocks[1]['recovery']:g} 分钟，最后 {blocks[2]['minutes']} 分钟放松。") if quality else effort
    return {"date": day.isoformat(), "name": title, "tag": "主训练" if quality else "低强度",
            "kind": "long" if kind == "long" else "easy", "workoutType": kind, "detail": detail,
            "effort": effort, "minutes": minutes, "km": km, "pace": target, "blocks": blocks}


def week_meta(goal):
    start = date.fromisoformat(goal["start"])
    race = date.fromisoformat(goal["raceDate"])
    monday = start - timedelta(days=start.weekday())
    count = (race - monday).days // 7 + 1
    taper = 2 if goal["distance"] == "marathon" and count >= 6 else 1
    return [{"index": i, "start": (monday + timedelta(weeks=i)).isoformat(),
             "phase": ("比赛周" if i == count-1 else "减量" if i >= count-1-taper else
                       "基础" if i < ceil((count-1-taper) * .48) else "专项")}
            for i in range(count)]


def build_week(goal, index, activities=()):
    summary = goal_summary(goal)
    weeks = week_meta(goal)
    block = weeks[index]
    monday = date.fromisoformat(block["start"])
    start, race = date.fromisoformat(goal["start"]), date.fromisoformat(goal["raceDate"])
    phase = block["phase"]
    days = SCHEDULES[goal["frequency"]]
    base = goal["baseKm"]
    effective_base = max(6, base)
    taper_scale = {"减量": .72, "比赛周": .5}
    volume = effective_base * (1 + min(index * .025, .19))
    volume *= taper_scale.get(phase, .78 if index % 4 == 3 else 1)
    quality = base >= 15 and phase not in ("减量", "比赛周") and len(weeks) >= 3
    double_quality = quality and base >= 45 and len(days) >= 5 and phase == "专项" and index % 4 != 3
    main_days = [1] if quality else []
    if double_quality:
        main_days.append(3)
    weights = {day: 1.4 if day in main_days else 2.35 if day == 6 else 1 for day in days}
    weight_total = sum(weights.values())
    activity_distances = {}
    for row in activities:
        if running(row.get("type")) and row.get("meters"):
            activity_distances[row["date"]] = activity_distances.get(row["date"], 0) + row["meters"] / 1000
    sessions = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        if not start <= day <= race:
            continue
        gap = (race - day).days
        if day == race:
            kind, km = "race", summary["meters"] / 1000
        elif offset not in days or (phase == "比赛周" and gap <= 1):
            kind, km = "rest", 0
        else:
            kind = ("long" if offset == 6 and phase not in ("比赛周", "减量") else
                    "interval" if offset == 3 and double_quality else
                    ("specific" if phase == "专项" and index % 2 else "threshold") if offset in main_days else "easy")
            km = volume * weights[offset] / weight_total
            if kind == "long":
                cap = max(5, goal["longestKm"] * (1.10 + min(index * .015, .13)), effective_base * .29)
                km = min(km, cap, 33)
            else:
                km = min(km, 20 if kind == "easy" else 18)
        session = workout(kind, day, round(km, 1), summary["paces"], summary)
        if day.isoformat() in activity_distances:
            session["actualKm"] = round(activity_distances[day.isoformat()], 1)
        sessions.append(session)
    planned = round(sum(item["km"] for item in sessions if item["workoutType"] != "race"), 1)
    return {**block, "days": sessions, "plannedKm": planned}


def current_week(goal, today):
    weeks = week_meta(goal)
    return min(len(weeks) - 1, max(0, (today - date.fromisoformat(weeks[0]["start"])).days // 7))


def apply_goal_to_overview(goal, today, activities, plan):
    if not goal or today > date.fromisoformat(goal["raceDate"]):
        return plan
    current = current_week(goal, today)
    sessions = {}
    for index in range(current, min(len(week_meta(goal)), current + 2)):
        for item in build_week(goal, index, activities)["days"]:
            sessions[item["date"]] = item
    output = []
    for original in plan:
        item = sessions.get(original["date"])
        if not item:
            break
        if not output and original["tag"] in {"优先恢复", "降低强度"} and item["workoutType"] not in {"rest", "race"}:
            item = {**original, "detail": f"原课表安排{item['name']}。{original['detail']}", "adjustedToday": True}
        output.append(item)
    return output or plan
