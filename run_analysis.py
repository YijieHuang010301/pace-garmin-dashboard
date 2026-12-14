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


def splits_note(splits, elevation_gain, total_meters):
    km = [x for x in splits if x["meters"] >= 995 and x["pace"]]
    if len(km) < 2:
        return []
    fastest = min(km, key=lambda x: x["pace"])
    index = splits.index(fastest) + 1
    pace = f"{fastest['pace'] // 60}:{fastest['pace'] % 60:02}"
    notes = [f"最快完整公里是第 {index} 公里，配速 {pace}/公里。"]
    equal = len(km) // 2
    first, second = km[:equal], km[-equal:]
    before, after = mean(x["pace"] for x in first), mean(x["pace"] for x in second)
    delta = round(abs(after - before))
    if delta >= 3:
        trend = "快" if after < before else "慢"
        notes.append(f"前后等长分段对比，后段平均每公里{trend}约 {delta} 秒。")
    else:
        notes.append("前后等长分段的平均配速相近。")
    cadence_groups = [[x["cadence"] for x in group if x["cadence"] is not None] for group in (first, second)]
    if all(cadence_groups):
        change = round(mean(cadence_groups[1]) - mean(cadence_groups[0]))
        if abs(change) >= 3:
            notes.append(f"后段平均步频比前段{'高' if change > 0 else '低'} {abs(change)} 步/分。可与分段配速一起看。")
    drift_rows = km[1:]
    if (len(drift_rows) >= 4 and sum(x["seconds"] for x in drift_rows) >= 2100 and
            elevation_gain is not None and total_meters and elevation_gain / total_meters <= .012 and
            pstdev(x["pace"] for x in drift_rows) / mean(x["pace"] for x in drift_rows) <= .08):
        parts = [drift_rows[:len(drift_rows)//2], drift_rows[len(drift_rows)//2:]]
        if all(x["hr"] for x in drift_rows):
            paces = [mean(x["pace"] for x in part) for part in parts]
            if abs(paces[1] / paces[0] - 1) <= .06:
                hearts = [mean(x["hr"] for x in part) for part in parts]
                change = round((1 - paces[0] * hearts[0] / (paces[1] * hearts[1])) * 100, 1)
                notes.append(f"去掉首公里后，前后段配速接近，后段速度／心率比变化 {-change:+.1f}%。可结合气温、坡度和补给复盘。")
    return notes


def coaching(splits, laps, zones, duration, effect, label=""):
    """Turn observed session execution into short, conditional coaching advice."""
    label = str(label or "").upper()
    measured = sum(row["seconds"] for row in zones)
    reliable_hr = bool(duration and measured >= max(180, duration * .65))
    lower = sum(row["seconds"] for row in zones if row["name"] in {"低于 Z1", "Z1", "Z2"})
    higher = sum(row["seconds"] for row in zones if row["name"] in {"Z4", "Z5"})
    quality_label = any(word in label for word in ("THRESHOLD", "VO2", "SPRINT", "ANAEROBIC", "TEMPO"))
    if quality_label or (effect or 0) >= 4 or reliable_hr and higher / measured >= .20:
        intensity = "把它计入本周质量课。到下一次质量训练之间，可以安排轻松跑或休息。"
    elif reliable_hr and lower / measured >= .70:
        intensity = ("有氧长跑可以继续用能交谈的强度完成，坡段优先守住用力感。" if duration >= 4200 else
                     "如果原目标是轻松跑，这次的强度分布与目标一致。下次可以延续这种用力感，让配速随地形变化。")
    elif reliable_hr:
        intensity = "下次先定这堂课的目的。恢复日把用力控制在能交谈的水平，质量课则用主训练段来评估强度。"
    else:
        intensity = "这次可先用分段和主观用力复盘。记录训练结束时的 RPE，有助于区分轻松跑与质量课。"

    complete = [row for row in splits if row["meters"] >= 995 and row["pace"]]
    if quality_label and len(laps) >= 3:
        execution = "复盘时把热身和组间慢跑分开看。对照同距离工作圈，检查最后两组是否还能守住用力感和动作。"
    elif len(complete) >= 4:
        half = len(complete) // 2
        first, last = complete[:half], complete[-half:]
        early, late = (mean(row["pace"] for row in group) for group in (first, last))
        if late > early * 1.05:
            execution = "如果原计划是匀速跑，而且后段坡度相近，下次开跑前 1–2 公里可收一点，进入节奏后再提速。"
        elif late < early * .95:
            execution = "后段提速可以留作渐进跑的做法。如果是恢复课，后程也尽量维持原定的轻松强度。"
        else:
            execution = "匀速训练可以沿用这次的节奏，下一次试着把注意力放在相似配速下的心率和呼吸是否更轻松。"
    elif len(laps) >= 3:
        execution = "若有分组训练，手动计圈把热身、工作组和恢复分开，下一次就能逐组核对执行质量。"
    else:
        execution = None
    return [{"title": "强度安排", "text": intensity}] + ([{"title": "下次怎么跑", "text": execution}] if execution else [])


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
        notes.append(f"按 Garmin 当前区间设置，有效心率计时主要落在 {biggest['name']}（{fraction}%）。")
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
    return {
        "id": str(activity.get("activityId") or (fallback or {}).get("id") or ""),
        "date": iso_day(start), "name": str(activity.get("activityName") or "Garmin 跑步")[:120],
        "type": sport, "meters": distance, "seconds": duration, "elapsed": elapsed,
        "pace": sec_per_km(distance, duration),
        "avgHR": number(raw.get("averageHR"), 25, 250), "maxHR": number(raw.get("maxHR"), 25, 250),
        "cadence": cad, "elevation": elevation_gain, "effect": number(raw.get("trainingEffect"), 0, 5),
        "anaerobic": number(raw.get("anaerobicTrainingEffect"), 0, 5),
        "load": number(raw.get("activityTrainingLoad")), "stride": number(raw.get("strideLength")),
        "contact": number(raw.get("groundContactTime")), "oscillation": number(raw.get("verticalOscillation")),
        "power": number(raw.get("averagePower")), "series": series(points), "splits": split_data[:250],
        "thresholdPace": threshold_pace(raw.get("lactateThresholdSpeed")),
        "thresholdHR": number(raw.get("lactateThresholdHeartRate"), 60, 240),
        "laps": segments[:250], "zones": zones, "notes": notes, "zoneProfile": profile,
        "coach": coaching(split_data, segments, zones, duration, number(raw.get("trainingEffect"), 0, 5),
                          raw.get("trainingEffectLabel")),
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
            "coach": coaching(splits, [], [], duration, activity.get("effect"))}
