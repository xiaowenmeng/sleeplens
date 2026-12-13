"""Compose a personal review from independently checkable record operations."""
from statistics import mean, median

from sleeplens import record_insights as insights


def _minutes(value, zh):
    hours, minutes = divmod(int(value + .5), 60)
    return f"{hours}小时{minutes}分钟" if zh else f"{hours} h {minutes} min"


def patterns(rows, zh):
    """Contrast recurring timing differences with isolated disruptions."""
    detail = {"nights": len(rows)}
    if len(rows) < 3:
        return ("只有不到三晚记录，还无法分辨反复出现的规律。" if zh else
                "Fewer than three nights are available, so I can't identify a recurring pattern."), detail
    timed = [(insights._value(row, "sleep_onset"), row) for row in rows if row.get("sleep_onset")]
    earlier = [row for t, row in timed if t < 0]
    later = [row for t, row in timed if t >= 0]
    lines = []
    if min(len(earlier), len(later)) >= 2:
        a, b = (mean(row["sleep_min"] for row in group) for group in (earlier, later))
        delta = round(b - a)
        detail["timing"] = {"before_midnight": len(earlier), "from_midnight": len(later),
                            "before_mean_min": a, "after_mean_min": b, "difference_min": delta}
        if zh:
            direction = f"平均{'多' if delta > 0 else '少'}睡了{abs(delta)}分钟" if delta else "平均睡眠时长相同"
            lines.append(f"零点后入睡的{len(later)}晚平均睡了{_minutes(b, zh)}，零点前入睡的{len(earlier)}晚平均睡了{_minutes(a, zh)}。前一组{direction}。")
        else:
            direction = f"{abs(delta)} minutes {'more' if delta > 0 else 'less'}" if delta else "about the same amount"
            lines.append(f"On the {len(later)} nights you fell asleep at or after midnight, you slept {direction} on average "
                         f"({_minutes(b, zh)} versus {_minutes(a, zh)} on the {len(earlier)} earlier nights).")
    else:
        durations = [r["sleep_min"] for r in rows]
        typical = median(durations)
        close = sum(abs(v - typical) <= 30 for v in durations)
        detail.update(median_min=typical, within_30_min=close)
        lines.append(f"{len(rows)}晚的睡眠时长中位数为{_minutes(typical, zh)}，其中{close}晚与它相差不超过半小时。" if zh else
                     f"On {close} of {len(rows)} nights, sleep duration was within half an hour of the median of {_minutes(typical, zh)}.")
        if len(timed) >= 3:
            times = [t for t, _ in timed]
            span = max(times) - min(times)
            detail["onset_span_min"] = span
            lines.append(f"{len(times)}晚有入睡记录，最早和最晚相差{span}分钟。" if zh else
                         f"Sleep onset varied by {span} minutes across the {len(times)} nights with timing data.")
    awake = [r for r in rows if r.get("awake_min") is not None]
    if len(awake) >= 3:
        peak = max(awake, key=lambda r: r["awake_min"])
        typical = median(r["awake_min"] for r in awake)
        if peak["awake_min"] - typical >= 15 and sum(r["awake_min"] == peak["awake_min"] for r in awake) == 1:
            date, minutes = peak["record_date"], peak["awake_min"]
            detail["peak_awake"] = {"waking_date": date, "minutes": minutes, "median": typical}
            lines.append(f"醒来日期为{date}的那晚，夜间清醒了{minutes}分钟，明显高于中位数{typical:g}分钟。" if zh else
                         f"The night ending {date} stood out for time awake ({minutes} minutes versus a median of {typical:g}).")
    return " ".join(lines), detail


def review(tasks, rows, age, goal, coach, question, history, language, turn):
    """Only count outputs supported by actual evidence, never a bare weekly mean."""
    zh = language == "Chinese"
    sections, evidence, missing = {}, {}, []
    focus, rationale = insights.priority(rows, age, zh)
    for task in tasks:
        supported = True
        if task == "patterns":
            text, data = patterns(rows, zh)
            supported = len(rows) >= 3
            diff = data.get("timing", {}).get("difference_min")
            if diff is not None and diff <= -30 and focus != "broken":
                focus = "short"
                rationale = ("先保护睡眠时间。晚睡和睡得短在这些记录里同时出现，但不能据此判断因果。" if zh else
                             "I’d start by protecting time for sleep. The later starts and shorter nights occurred together, but that doesn't prove cause and effect.")
        elif task == "outlier":
            text, data = insights.unusual(rows, goal.measures if goal and goal.operation == task else (), zh)
            supported = bool(data["medians"]) and len(rows) >= 3
        elif task == "association":
            text, data = insights.association(rows, goal.measures, zh)
            supported = "spearman_rho" in data
        elif task == "priority":
            data = {"focus": focus}
            text = rationale
        elif task in {"actions", "schedule"}:
            text, keys = coach.structured(goal, question, history, rows, focus, language, turn)
            data = {"actions": keys, "focus": focus, "days": goal.days}
            supported = (all((f"第{i}天 " if zh else f"Day {i} ") in text for i in range(1, goal.days + 1))
                         if goal.days else len(keys) == goal.count)
        elif task == "first_action":
            action = insights.Goal("first_action", count=1)
            text, keys = coach.structured(action, question, history, rows, focus, language, turn)
            data = {"actions": keys, "focus": focus}
            supported = len(keys) == 1 and "[H" in text
            if supported:
                text = text.replace("1. **", "**", 1)
                if keys == ["wind_down"] and focus == "short":
                    starts = [insights._value(r, "sleep_onset") for r in rows if r.get("sleep_onset")]
                    if len(starts) >= 3:
                        target = round(median(starts) / 5) * 5
                        when = insights._format(target - 60, "sleep_onset", zh)
                        usual = insights._format(target, "sleep_onset", zh)
                        data["wind_down"] = when
                        text = (f"**今晚先试一件事**。你的入睡时间中位数约为{usual}，可以在{when}左右收工，留一小时安静放松。[H2:WindDown]" if zh else
                                f"**Try one change tonight.** Your median sleep onset was around {usual}. Set a reminder for {when} to wrap up work and spend the next hour winding down. [H2:WindDown]")
        else:
            raise ValueError("Unknown review operation")
        if not supported or not text or not data:
            missing.append(task)
        sections[task] = text
        evidence[task] = data
    return "\n\n".join(dict.fromkeys(sections.values())), evidence, missing
