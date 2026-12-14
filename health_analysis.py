"""Personal rolling summaries for the metrics Garmin actually measured."""
from statistics import median


TREND_METRICS = {
    "restingHR": ("静息心率", "bpm", 4),
    "hrv": ("夜间 HRV", "ms", 6),
    "sleepSeconds": ("睡眠时长", "分钟", 45 * 60),
}


def measure(rows, metric):
    return [row[metric] for row in rows if row.get(metric) is not None]


def trends(timeline, period):
    window = timeline[-period:]
    latest_week = timeline[-7:]
    reference_days = timeline[-28:-7]
    signals = []
    metrics = {}
    for name, (label, unit, threshold) in TREND_METRICS.items():
        recent = measure(latest_week, name)
        reference = measure(reference_days, name)
        visible = measure(window, name)
        current = median(recent) if len(recent) >= 3 else None
        baseline = median(reference) if len(reference) >= 7 else None
        diff = current - baseline if current is not None and baseline is not None else None
        metrics[name] = {"count": len(visible), "median": median(visible) if visible else None,
                         "recent": current, "baseline": baseline, "delta": diff, "referenceCount": len(reference)}
        if diff is None:
            continue
        if name == "restingHR" and diff >= threshold:
            signals.append(f"最近 7 天静息心率中位数较此前 21 天高 {diff:.0f} bpm。")
        elif name == "hrv" and diff <= -max(threshold, baseline * .1):
            signals.append(f"最近 7 天夜间 HRV 中位数较此前 21 天低 {abs(diff):.0f} ms。")
        elif name == "sleepSeconds" and diff <= -threshold:
            signals.append(f"最近 7 天夜间睡眠中位数较此前 21 天少 {abs(diff)/60:.0f} 分钟。")
    comparable = sum(info["delta"] is not None for info in metrics.values())
    if signals:
        context = "关注恢复" if len(signals) >= 2 else "有一项变化值得关注"
        if len(signals) >= 2:
            signals.append("几项指标同时变化时，可以结合近期跑量、旅行、训练和主观疲劳一起看。")
    else:
        context = "近期指标相对稳定" if comparable >= 2 else "正在建立个人基线"
        signals.append("有足够记录的指标目前接近各自的近期基线。" if comparable >= 2 else
                       "每项至少需要近 7 天有 3 天、此前 21 天有 7 天记录，才会生成基线对比。")
    return {"metrics": metrics, "signals": signals, "context": context}
