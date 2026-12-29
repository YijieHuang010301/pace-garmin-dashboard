"""Build running reviews from Garmin summaries and original FIT recordings."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from io import BytesIO
from math import sin
from statistics import mean, median, pstdev
from zipfile import BadZipFile, ZipFile

from garmin_fit_sdk import Decoder, Stream

from garmin import GarminError, iso_day, number, running, threshold_pace
from training_metrics import zone_profile


METRICS = ("pace", "hr", "cadence", "elevation", "power")
MAX_FIT_BYTES = 18 * 1024 * 1024


def parse_fit(content):
    if not content:
        return {}
    try:
        if content[8:12] == b".FIT":
            fit = content
        else:
            with ZipFile(BytesIO(content)) as archive:
                entry = next((x for x in archive.infolist()
                              if x.filename.lower().endswith(".fit") and x.file_size <= MAX_FIT_BYTES), None)
                if entry is None:
                    return {}
                fit = bytearray(archive.read(entry))
        data, errors = Decoder(Stream.from_byte_array(fit)).read()
        return {} if errors else data
    except (BadZipFile, ValueError, OSError, IndexError, RuntimeError, OverflowError):
        return {}


def positive(value, maximum):
    return number(value, 0.001, maximum)


def sec_per_km(distance, time):
    return round(1000 * time / distance) if distance and time else None


def preferred(row, primary, fallback):
    value = row.get(primary)
    return value if value is not None else row.get(fallback)


def stride_multiplier(recs, garmin_cadence):
    values = [row["cadence"] for row in recs if number(row.get("cadence"), 30, 260) is not None]
    if not values:
        return 1
    typical = median(values)
    if garmin_cadence:
        return 2 if abs(typical * 2 - garmin_cadence) < abs(typical - garmin_cadence) else 1
    return 2 if typical < 120 else 1


def stamp(value):
    return value.timestamp() if isinstance(value, datetime) else None


def points_from_fit(fit, multiplier):
    by_time = {}
    for row in fit.get("record_mesgs", []):
        epoch = stamp(row.get("timestamp"))
        if epoch is None:
            continue
        speed = number(preferred(row, "enhanced_speed", "speed"), .4, 12)
        cadence = number(row.get("cadence"), 1, 260)
        if cadence is not None:
            cadence = number((cadence + (row.get("fractional_cadence") or 0)) * multiplier, 1, 300)
        by_time[epoch] = {
            "epoch": epoch, "distance": number(row.get("distance")),
            "pace": round(1000 / speed) if speed else None, "hr": number(row.get("heart_rate"), 25, 250),
            "cadence": cadence, "elevation": number(preferred(row, "enhanced_altitude", "altitude"), -600, 9500),
            "power": number(row.get("power"), 0, 1600),
        }
    points = sorted(by_time.values(), key=lambda row: row["epoch"])
    if not points:
        return points
    start = points[0]["epoch"]
    for point in points:
        point["t"] = round(point["epoch"] - start)
    return points


def timer_clocks(points, fit):
    events = []
    for row in fit.get("event_mesgs", []):
        epoch = stamp(row.get("timestamp"))
        kind = row.get("event_type")
        if epoch is not None and row.get("event") == "timer" and isinstance(kind, str):
            if kind == "start" or kind.startswith("stop"):
                events.append((epoch, kind == "start"))
    events.sort(key=lambda pair: pair[0])
    if not events:
        clocks = [0]
        for left, right in zip(points, points[1:]):
            gap = right["epoch"] - left["epoch"]
            clocks.append(clocks[-1] + (gap if gap <= 20 else 0))
        return clocks
    times, totals, states = [], [], []
    for epoch, active in events:
        totals.append(totals[-1] + (epoch - times[-1] if states[-1] else 0) if totals else 0)
        times.append(epoch)
        states.append(active)
    out = []
    for point in points:
        epoch = point["epoch"]
        index = bisect_right(times, epoch) - 1
        out.append(0 if index < 0 else totals[index] + (epoch - times[index] if states[index] else 0))
    return out


def format_split(distance, duration, sums, coverage, start, end):
    result = {"meters": round(distance), "seconds": round(duration), "pace": sec_per_km(distance, duration),
              "start": round(start), "end": round(end)}
    for metric in ("hr", "cadence"):
        result[metric] = round(sums[metric] / coverage[metric]) if coverage[metric] else None
    return result


def kilometer_splits(points, clocks):
    result = []
    sums, coverage = defaultdict(float), defaultdict(float)
    distance = duration = 0
    valid = [(point, elapsed) for point, elapsed in zip(points, clocks) if point["distance"] is not None]
    if not valid:
        return []
    last_distance = valid[0][0]["distance"]
    start = end = 0
    for (left, left_clock), (right, right_clock) in zip(valid, valid[1:]):
        dt = right_clock - left_clock
        delta = max(0, right["distance"] - last_distance)
        last_distance = max(last_distance, right["distance"])
        if delta > max(75, 15 * (right["epoch"] - left["epoch"])) or dt <= 0:
            continue
        if delta == 0:
            duration += dt
            continue
        remaining = delta
        while remaining > .001:
            part = min(remaining, 1000 - distance)
            time = dt * part / delta
            duration += time
            distance += part
            end = left["t"] + (right["t"] - left["t"]) * ((delta - remaining + part) / delta)
            for metric in ("hr", "cadence"):
                value = right.get(metric)
                if value is not None:
                    sums[metric] += time * value
                    coverage[metric] += time
            remaining -= part
            if distance >= 999.999:
                result.append(format_split(distance, duration, sums, coverage, start, end))
                distance = duration = 0
                start = end
                sums, coverage = defaultdict(float), defaultdict(float)
    if distance >= 15 and duration > 0:
        result.append(format_split(distance, duration, sums, coverage, start, end))
    return result


def heart_zones(zone_data, points, clocks):
    profile = zone_profile(zone_data)
    if not profile:
        return []
    definitions = profile["zones"]
    floors = [zone["floor"] for zone in definitions]
    times = [0] * 6
    for index, point in enumerate(points[1:], start=1):
        hr = point["hr"]
        dt = clocks[index] - clocks[index - 1]
        if hr is not None and 0 < dt <= 20:
            times[bisect_right(floors, hr)] += dt
    if not sum(times):
        return []
    total = sum(times)
    return [{**zone, "seconds": round(seconds), "share": round(100 * seconds / total, 1)}
            for zone, seconds in zip([{"name": "低于 Z1", "floor": None, "ceil": floors[0]-1}, *definitions], times)
            if zone["floor"] is not None or seconds]


def series(points):
    if not points:
        return []
    window = max(1, (points[-1]["t"] + 1) / 240)
    buckets = defaultdict(list)
    for point in points:
        buckets[int(point["t"] // window)].append(point)
    return [{"t": round(mean(row["t"] for row in bucket)), **{
        metric: round(median(values), 1) if (values := [row[metric] for row in bucket if row[metric] is not None]) else None
        for metric in METRICS}}
        for bucket in buckets.values()]


def pace_text(seconds):
    pace = round(seconds)
    return f"{pace // 60}:{pace % 60:02}"


def split_halves(splits):
    complete = [row for row in splits if row["meters"] >= 995 and row["pace"]]
    half = len(complete) // 2
    return complete, complete[:half], complete[-half:] if half else []


def splits_note(splits, elevation_gain, total_meters):
    km, first, second = split_halves(splits)
    if len(km) < 2:
        return []
    before, after = (mean(row["pace"] for row in part) for part in (first, second))
    delta = round(after - before)
    split_count = len(first)
    detail = f"前后各取 {split_count} 个完整公里，均配分别是 {pace_text(before)} 和 {pace_text(after)}/公里"
    direction = f"，后段每公里{'快' if delta < 0 else '慢'} {abs(delta)} 秒" if abs(delta) >= 3 else "，节奏接近"
    fastest_index, fastest = min(
        ((i, row) for i, row in enumerate(splits, 1) if row["meters"] >= 995 and row["pace"]),
        key=lambda item: item[1]["pace"],
    )
    notes = [detail + direction + "。", f"最快的是第 {fastest_index} 公里（{pace_text(fastest['pace'])}/公里）。"]
    for field, caption, unit, minimum in (
        ("hr", "心率", " bpm", 4), ("cadence", "步频", " 步/分", 3),
    ):
        groups = [[row[field] for row in part if row.get(field) is not None] for part in (first, second)]
        if all(len(group) >= max(2, split_count * .75) for group in groups):
            early, late = (round(mean(group)) for group in groups)
            if abs(late - early) >= minimum:
                notes.append(f"在这两段里，平均{caption}从 {early} 到 {late}{unit}。")
    drift_rows = km[1:]
    if (len(drift_rows) >= 4 and sum(x["seconds"] for x in drift_rows) >= 2100 and
            elevation_gain is not None and total_meters and elevation_gain / total_meters <= .012 and
            pstdev(x["pace"] for x in drift_rows) / mean(x["pace"] for x in drift_rows) <= .08):
        half = len(drift_rows) // 2
        parts = (drift_rows[:half], drift_rows[-half:])
        if all(x["hr"] for x in drift_rows):
            paces = [mean(x["pace"] for x in part) for part in parts]
            if abs(paces[1] / paces[0] - 1) <= .06:
                hearts = [mean(x["hr"] for x in part) for part in parts]
                change = round((paces[0] * hearts[0] / (paces[1] * hearts[1]) - 1) * 100, 1)
                notes.append(f"去掉首公里后，前后段配速接近，后段速度／心率比变化 {change:+.1f}%。")
    return notes


def interval_laps(laps):
    """Identify repeated work laps only when slower or shorter recovery laps separate them."""
    for i, anchor in enumerate(laps[:-4]):
        distance, pace = anchor["meters"], anchor["pace"]
        if not 180 <= distance <= 3000 or not pace:
            continue
        work = [anchor]
        for index in range(i + 2, len(laps), 2):
            recovery, lap = laps[index - 1:index + 1]
            if (not lap["pace"] or abs(lap["meters"] / distance - 1) > .12 or
                    not (recovery["meters"] < .7 * distance or (recovery["pace"] or 0) > pace * 1.15)):
                break
            work.append(lap)
        if len(work) >= 3:
            return work
    return []


def coaching(splits, laps, zones, duration, effect, label="", elevation_gain=None, distance=None, average_hr=None):
    """Describe execution, then prescribe one useful adjustment for the observed pattern."""
    measured = sum(row["seconds"] for row in zones)
    reliable_hr = bool(duration and measured >= max(180, duration * .65))
    high = sum(row["seconds"] for row in zones if row["name"] in {"Z4", "Z5"})
    low = sum(row["seconds"] for row in zones if row["name"] in {"低于 Z1", "Z1", "Z2"})
    hard_label = any(key in str(label or "").upper() for key in ("THRESHOLD", "VO2", "SPRINT", "ANAEROBIC", "TEMPO"))
    hard_session = hard_label or (effect or 0) >= 4 or reliable_hr and high / measured >= .20
    hilly = distance and elevation_gain is not None and elevation_gain / distance > .012
    terrain = "坡度变化大的路段优先看用力感。" if hilly else ""
    complete, first, last = split_halves(splits)
    repeats = interval_laps(laps)
    if repeats:
        early = mean(row["pace"] for row in repeats[:2])
        late = mean(row["pace"] for row in repeats[-2:])
        change = round(late - early)
        direction = f"最后两组每公里慢了 {change} 秒" if change > 0 else (
            f"最后两组每公里快了 {-change} 秒" if change < 0 else "头尾两组均配一致")
        action = ("下次用前两组慢 5–10 秒/公里的方式开场，原样保留组间恢复。观察最后两组能否回到前段配速。"
                  if change >= 8 else
                  "下次先复刻组数和恢复时长，把每组用力感控制在同一水平。末组仍可控时，再考虑增加一组。")
        return [{"title": "主训练执行", "text": f"记录里能分出 {len(repeats)} 组约 {round(repeats[0]['meters'])} 米的工作段，{direction}。"},
                {"title": "下一次间歇", "text": action + terrain}]

    if len(complete) >= 4:
        early, late = (mean(row["pace"] for row in part) for part in (first, last))
        difference = round(late - early)
        meaningful = max(8, early * .04)
        if difference <= -meaningful:
            faster = sum(row["pace"] <= early - meaningful for row in last)
            if faster >= 2 and faster >= len(last) / 2:
                description = f"后段有 {faster} 个完整公里都明显快过前段均配，提速贯穿了后半程的一大部分。"
                action = ("如果这是渐进跑，下次可以把最后 10–15 分钟跑在 RPE 6–7（满分 10），"
                          "留一点余力，不额外冲最后一公里。若今天原定轻松跑，下次用能完整说一句话的呼吸守住后程。")
            else:
                description = "快段集中在少数几个公里，全程均配会把这些变化摊平。"
                action = ("下次若想练渐进，把提速摊在最后 10–15 分钟，每几分钟小幅加一点；"
                          "若是轻松跑，收尾保持能交谈。")
            if reliable_hr:
                if high / measured >= .15:
                    description += f"有效心率里约有 {high / measured:.0%} 在 Z4–Z5，这趟的快段有一定负担。"
                else:
                    zone = max(zones, key=lambda item: item["seconds"])
                    description += f"整趟有效心率以 {zone['name']} 为主；评估快段要单看后程，别用全程分布给快段定强度。"
            return [{"title": "这趟怎么跑出来的", "text": description},
                    {"title": "下一次渐进跑", "text": action + terrain}]
        if difference >= meaningful:
            description = "后程明显掉速，看得出前段和后段的配速分配不一样。"
            if reliable_hr and high / measured >= .15:
                description += f"有效心率里约有 {high / measured:.0%} 在 Z4–Z5，整趟有一定强度。"
            action = (f"如果是平路匀速课，下次前 2 公里先试约 {pace_text(early + 10)} 到 "
                      f"{pace_text(early + 15)}/公里，中段再回到计划配速。看最后 3 公里能否维持，而不是靠冲刺补均配。")
            return [{"title": "配速分配", "text": description},
                    {"title": "下一次匀速跑", "text": action + terrain}]

    if hard_session:
        observed = []
        if effect is not None:
            observed.append(f"Garmin 有氧效果 {effect:g}/5")
        if reliable_hr and high:
            observed.append(f"有效心率中 Z4–Z5 占 {high / measured:.0%}")
        evidence = ("这次" + "，".join(observed) + "。") if observed else "Garmin 把这次标成了高强度训练。"
        return [{"title": "强度与恢复", "text": evidence + "把快段的负荷算进本周安排。下一次跑步先做能轻松交谈的恢复跑，"
                 "前 10 分钟若腿仍沉或呼吸偏重，就缩短这趟，等状态回来再排质量课。" + terrain}]
    if reliable_hr and low / measured >= .70:
        minutes = round(duration / 60)
        return [{"title": "有氧执行", "text": f"这次跑了 {minutes} 分钟，有效心率有 {low / measured:.0%} 在 Z2 或以下。"
                 "如果原计划是轻松跑，这样的强度分配很合适。下一次沿用这个时长，最后 10 分钟也保持能完整说一句话。" + terrain}]
    if len(complete) >= 4:
        action = f"下次在相似路线试着守住约 {pace_text(mean(row['pace'] for row in complete))}/公里"
        action += "，看最后 10 分钟还能不能维持同样的呼吸和步幅。"
        if not reliable_hr:
            action += "这次心率覆盖不足，可以记下末段 RPE，和下次同配速的体感对照。"
        return [{"title": "节奏复盘", "text": "这一趟前后段配速差不大。"}, {"title": "下次对照", "text": action + terrain}]
    if duration:
        intro = f"这次计时约 {round(duration / 60)} 分钟"
        intro += f"，Garmin 平均心率 {round(average_hr)} bpm" if average_hr else ""
        text = intro + "。完整分段有限，下次可以手动标记热身结束和主训练结束，复盘时就能单独对照主段的配速和体感。"
    else:
        text = "这条记录缺少计时或分段。下次开启活动计时并保留分圈，复盘时就能看出快段落在哪里。"
    return [{"title": "下次怎么记录", "text": text}]


def review(activity, original, zone_data, fallback=None):
    if not isinstance(activity, dict):
        raise GarminError("Garmin 没有返回该活动。")
    raw = activity.get("summaryDTO") or {}
    sport = (activity.get("activityTypeDTO") or {}).get("typeKey") or (fallback or {}).get("type")
    if not running(sport):
        raise GarminError("这个活动不是跑步记录。")
    start = raw.get("startTimeLocal") or (fallback or {}).get("start")
    distance, duration = number(raw.get("distance")), number(raw.get("duration"))
    fit = parse_fit(original)
    reference = number(raw.get("averageRunCadence"), 1, 300)
    multiplier = stride_multiplier(fit.get("record_mesgs", []), reference)
    points = points_from_fit(fit, multiplier)
    clocks = timer_clocks(points, fit) if points else []
    split_data = kilometer_splits(points, clocks) if len(points) > 1 else []
    elevation_gain = number(raw.get("elevationGain"))
    notes = splits_note(split_data, elevation_gain, distance)
    if not notes:
        notes = ["这次活动可复盘 Garmin 汇总指标。" if not points else "这次活动没有足够的完整公里用于前后段比较。"]
    elapsed = number(raw.get("elapsedDuration"))
    if elapsed and duration and elapsed - duration >= 30:
        notes.append(f"总用时比计时用时多 {round(elapsed - duration)} 秒。")
    zones = heart_zones(zone_data, points, clocks)
    zone_seconds = sum(z["seconds"] for z in zones)
    if zone_seconds >= 180:
        biggest = max(zones, key=lambda z: z["seconds"])
        fraction = round(100 * biggest["seconds"] / zone_seconds)
        coverage = f"；约覆盖计时用时的 {min(1, zone_seconds / duration):.0%}" if duration else ""
        notes.append(f"有效心率采样中，{biggest['name']} 所占时间最多（{fraction}%{coverage}）。")
    cad = reference
    metric_values = [p["cadence"] for p in points if p["cadence"] is not None]
    if cad is None and metric_values:
        cad = round(mean(metric_values), 1)
    segments = []
    for index, lap in enumerate(fit.get("lap_mesgs", []), start=1):
        meters, seconds = number(lap.get("total_distance")), number(lap.get("total_timer_time"))
        if meters and seconds:
            raw_cad = number(lap.get("avg_running_cadence") or lap.get("avg_cadence"), 1, 260)
            segments.append({"lap": index, "meters": round(meters), "seconds": round(seconds),
                             "pace": sec_per_km(meters, seconds), "hr": number(lap.get("avg_heart_rate"), 25, 250),
                             "cadence": round(raw_cad * multiplier) if raw_cad else None})
    profile = zone_profile(zone_data)
    average_hr = number(raw.get("averageHR"), 25, 250)
    return {
        "id": str(activity.get("activityId") or (fallback or {}).get("id") or ""),
        "date": iso_day(start), "name": str(activity.get("activityName") or "Garmin 跑步")[:120],
        "type": sport, "meters": distance, "seconds": duration, "elapsed": elapsed,
        "pace": sec_per_km(distance, duration),
        "avgHR": average_hr, "maxHR": number(raw.get("maxHR"), 25, 250),
        "cadence": cad, "elevation": elevation_gain, "effect": number(raw.get("trainingEffect"), 0, 5),
        "anaerobic": number(raw.get("anaerobicTrainingEffect"), 0, 5),
        "load": number(raw.get("activityTrainingLoad")), "stride": number(raw.get("strideLength")),
        "contact": number(raw.get("groundContactTime")), "oscillation": number(raw.get("verticalOscillation")),
        "power": number(raw.get("averagePower")), "series": series(points), "splits": split_data[:250],
        "thresholdPace": threshold_pace(raw.get("lactateThresholdSpeed")),
        "thresholdHR": number(raw.get("lactateThresholdHeartRate"), 60, 240),
        "laps": segments[:250], "zones": zones, "notes": notes, "zoneProfile": profile,
        "coach": coaching(split_data, segments, zones, duration, number(raw.get("trainingEffect"), 0, 5),
                          raw.get("trainingEffectLabel"), elevation_gain, distance, average_hr),
        "hasFit": bool(points),
    }


def demo_review(activity):
    duration = activity["seconds"]
    meters = activity.get("meters") or round(duration / 5.3)
    pace = sec_per_km(meters, duration)
    data = [{"t": elapsed, "pace": round(pace + 12 * sin(elapsed / 63)),
             "hr": round(140 + 13 * elapsed / duration + 3 * sin(elapsed / 71)),
             "cadence": round(174 + 3 * sin(elapsed / 23)), "elevation": round(20 + 5 * sin(elapsed / 130)),
             "power": round(245 + 15 * sin(elapsed / 42))}
            for elapsed in range(0, duration + 1, max(10, duration // 160))]
    laps, remainder = divmod(meters, 1000)
    splits = [{"meters": km, "pace": pace, "seconds": round(pace * km / 1000), "hr": 141 + i,
               "cadence": 174, "start": i * pace, "end": i * pace + round(pace * km / 1000)}
              for i, km in enumerate([1000] * laps + ([remainder] if remainder else []))]
    notes = splits_note(splits, 25, meters) or ["这是一笔用于展示分公里分析的示例记录。"]
    return {**activity, "meters": meters, "pace": pace, "elapsed": duration + 18,
            "avgHR": 147, "maxHR": 159, "cadence": 174, "elevation": 25,
            "anaerobic": .1, "stride": 108, "contact": 244, "oscillation": 7.9, "power": 245,
            "series": data, "splits": splits, "laps": [], "zones": [], "notes": notes, "hasFit": True,
            "coach": coaching(splits, [], [], duration, activity.get("effect"), average_hr=147)}
