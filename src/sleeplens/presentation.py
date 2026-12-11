"""Render validated record facts for chat and CLI; tool values stay unrounded."""

from dataclasses import replace
from datetime import date, datetime


WARNING_TEXT = {
    "zero_value_requires_verification": "有效0分钟记录已保留，但需核验；不能据此认定整夜未睡。",
    "incomplete_coverage": "有不可用记录，均值仅描述有效夜；缺失分布可能影响比较。",
    "descriptive_comparison_only": "差值只描述记录时长，不代表统计显著、变化原因、睡眠质量或诊断。",
    "comparison_requires_four_nights": "两段均至少4夜有效才比较，这是产品规则，不是医学标准。",
}

ERROR_TEXT = {
    "unknown_profile": "请选择P01到P05中的一个。",
    "invalid_compare_previous": "比较选项必须是布尔值。",
    "invalid_date": "请输入真实日期，格式为YYYY-MM-DD。",
    "invalid_period": "请选择一个醒来日期，或正好包含7天、14天的起止日期。",
    "single_day_comparison_not_supported": "单日查询请关闭与前7夜比较。",
    "two_week_comparison_not_supported": "14天查询请关闭比较；想比较这两周，请查后7天并与前7夜比较。",
    "date_out_of_range": "无法计算超出日历范围的前一周期。",
    "period_not_finished": "只能分析截至今天醒来日期（昨晚的睡眠）的记录。",
    "dataset_unavailable": "无法读取本地数据，未生成统计结果。",
}


def format_analysis(result: dict) -> str:
    lines = ["SleepLens · 离线分析（合成数据；未调用模型）", f"状态：{result['status']}"]
    if result["error"]:
        error = result["error"]
        lines.append("原因：" + ERROR_TEXT.get(error["code"], error["message"]))
        return "\n".join(lines)
    lines.extend([f"角色：{result['profile_id']}",
                  f"数据版本：{result['dataset_version']}；规则版本：{result['rule_version']}"])
    for scope, label in (("current", "本期"), ("previous", "前期")):
        stats = result[scope]
        if stats is None:
            continue
        period = result["period"] if scope == "current" else result["previous_period"]
        mean = "不可计算" if stats["mean_sleep_min"] is None else f"{stats['mean_sleep_min']:.1f}分钟"
        lines.append(
            f"{label} {period['start_date']}—{period['end_date']}："
            f"有效{stats['valid_nights']}/{stats['expected_nights']}夜，覆盖率{stats['coverage']:.1%}，"
            f"有效记录均值{mean}"
        )
    state = result["comparison_state"]
    if state == "available":
        lines.append(f"本期减前期：{result['difference_min']:+.1f}分钟")
    elif state == "insufficient_data":
        lines.append("两周差值：不可计算（至少一段有效记录不足4夜）")
    seen = set()
    for warning in result["warnings"]:
        code = warning["code"]
        if code not in seen:
            lines.append("提示：" + WARNING_TEXT.get(code, warning["message"]))
            seen.add(code)
    return "\n".join(lines)


MONTHS = "January February March April May June July August September October November December".split()


def usage_line(turn, language):
    """How long an answer took, the tokens it used and their cost, or None when not shown."""
    if (turn.get("reply_policy") or {}).get("category") == "emergency" or turn.get("elapsed_seconds") is None:
        return None  # Nothing should compete with urgent help.
    zh = language == "Chinese"
    seconds = turn["elapsed_seconds"]
    spent = ("不到0.1秒" if zh else "under 0.1 s") if seconds < .1 else f"{seconds:.1f}秒" if zh else f"{seconds:.1f} s"
    calls = turn.get("model_calls") or []
    known = [call for call in calls if call.get("total_tokens") is not None]
    if not calls:
        tokens = "0（没有调用AI模型）" if zh else "0 (no AI model call)"
    elif not known:
        tokens = "暂无数据" if zh else "not reported"
    else:
        total, sent, written = (sum(call.get(key) or 0 for call in known) for key in ("total_tokens", "prompt_tokens", "completion_tokens"))
        tokens = f"{total:,}（输入{sent:,}，输出{written:,}）" if zh else f"{total:,} ({sent:,} in, {written:,} out)"
        if len(known) < len(calls):  # A failed request may not report its usage.
            tokens = ("至少" if zh else "at least ") + tokens
    priced = [call["cost_cny"] for call in calls if call.get("cost_cny") is not None]
    if not calls:
        cost = "0元" if zh else "CNY 0"
    elif not priced:
        cost = "暂无数据" if zh else "not available"
    else:
        total = sum(priced)
        amount = "0.0001" if total < .0001 else f"{total:.4f}"
        about = (("至少" if zh else "at least ") if len(priced) < len(calls) else
                 ("不到" if zh else "under ") if total < .0001 else "约" if zh else "about ")
        cost = f"{about}{amount}元" if zh else f"{about}CNY {amount}"
    return (f"思考时间：{spent} · Token用量：{tokens} · 费用：{cost}" if zh else
            f"Thinking time: {spent} · Tokens: {tokens} · Cost: {cost}")


def friendly_date(value, language):
    """Full date in everyday form; the year stays so no date is ambiguous."""
    day = date.fromisoformat(value)
    return f"{day.year}年{day.month}月{day.day}日" if language == "Chinese" else f"{MONTHS[day.month - 1]} {day.day}, {day.year}"


def friendly_range(start, end, language):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a == b:
        return friendly_date(start, language)
    if language == "Chinese":
        tail = (f"{b.year}年" if a.year != b.year else "") + (f"{b.month}月" if (a.year, a.month) != (b.year, b.month) else "")
        return f"{friendly_date(start, language)}至{tail}{b.day}日"
    if a.year != b.year:
        return f"{friendly_date(start, language)} – {friendly_date(end, language)}"
    if a.month != b.month:
        return f"{MONTHS[a.month - 1]} {a.day} – {MONTHS[b.month - 1]} {b.day}, {b.year}"
    return f"{MONTHS[a.month - 1]} {a.day}–{b.day}, {a.year}"


def night_label(day, language, as_of=None):
    """Name one night by its waking date; the newest one is simply last night."""
    zh = language == "Chinese"
    if day == as_of:
        return f"昨晚（{friendly_date(day, language)}醒来）" if zh else f"Last night (waking on {friendly_date(day, language)})"
    return f"{friendly_date(day, language)}这晚" if zh else f"On the night ending {friendly_date(day, language)}"


def sleep_length(minutes, language):
    """Whole hours and minutes, the way a person would say a length of sleep."""
    hours, rest = divmod(int(minutes + .5), 60)
    if language == "Chinese":
        return (f"{hours}小时" if hours else "") + (f"{rest}分钟" if rest or not hours else "")
    parts = [f"{hours} hour{'' if hours == 1 else 's'}"] if hours else []
    if rest or not hours:
        parts.append(f"{rest} minute{'' if rest == 1 else 's'}")
    return " ".join(parts)


def _join(items, language):
    if language == "Chinese":
        return "，".join(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + (" and " if len(items) == 2 else ", and ") + items[-1]


def who(subject, language):
    """The profile being discussed, or "you"."""
    return subject or ("你" if language == "Chinese" else "you")


def comparison_answer(output, language, *, exact=False, subject=None):
    """Answer "more or less than the previous week?" in one sentence, or None.

    Rounded for conversation; the exact difference stays in the tool result.
    """
    delta = output.get("difference_min")
    if not output.get("previous"):
        return None
    zh = language == "Chinese"
    person = who(subject, language)
    opening = person[0].upper() + person[1:]
    if delta is None:
        return ((subject or "") + "还说不准比前一周睡得多还是少：每周至少要有4晚记录，才好放在一起比。" if zh else
                f"I can't tell yet whether {person} slept more or less than the previous week: I'd need at least 4 recorded nights in each week to compare them.")
    if round(delta, 1) == 0:
        return "跟前一周一样长，两周平均下来没有差别。" if zh else "The same as the previous week, on average."
    word = ("多" if delta > 0 else "少") if zh else ("more" if delta > 0 else "less")
    if exact:
        return (f"比前一周{word}{abs(delta):.1f}分钟，这是平均每晚的差值。" if zh else
                f"Exactly {abs(delta):.1f} minutes {word} per night than the previous week, on average.")
    if abs(delta) < 1:
        return (f"{subject or ''}比前一周{word}睡了一点点，平均每晚不到1分钟，几乎一样。" if zh else
                f"{opening} slept very slightly {word} than the previous week, by under a minute a night. Practically the same.")
    size = int(abs(delta) + .5)
    return (f"{subject or ''}比前一周睡得{word}，平均每晚{word}了约{size}分钟。" if zh else
            f"{opening} slept {word} than the previous week, by about {size} minute{'' if size == 1 else 's'} a night.")


def _average_sentence(output, language, *, coverage=True, exact=False, subject=None):
    """The selected period's average, plus the previous week's when compared."""
    zh = language == "Chinese"
    period, current, previous = output.get("period") or {}, output["current"], output.get("previous")
    span = friendly_range(period["start_date"], period["end_date"], language)

    def length(stats):
        if exact:
            return f"{stats['mean_sleep_min']:.1f}" + ("分钟" if zh else " minutes")
        return ("约" if zh else "about ") + sleep_length(stats["mean_sleep_min"], language)

    def gaps(stats):
        if not coverage or stats["valid_nights"] == stats["expected_nights"]:
            return ""
        return (f"（{stats['expected_nights']}晚里有{stats['valid_nights']}晚的记录）" if zh else
                f" ({stats['valid_nights']} of {stats['expected_nights']} nights recorded)")
    if zh:
        label = f"{span}这{'两周' if current['expected_nights'] == 14 else '一周'}"
        text = (f"{label}，{who(subject, language)}平均每晚睡了{length(current)}{gaps(current)}" if current["mean_sleep_min"] is not None
                else f"{label}没有可用的睡眠记录，算不出平均时长")
        if previous:
            text += (f"；前一周是{length(previous)}{gaps(previous)}" if previous["mean_sleep_min"] is not None
                     else "；前一周没有可用的记录")
        return text + "。"
    text = (f"Over {span}, {who(subject, language)} averaged {length(current)} of sleep a night{gaps(current)}" if current["mean_sleep_min"] is not None
            else f"There are no usable sleep records for {span}, so I can't work out an average")
    if previous:
        text += (f"; the previous week it was {length(previous)}{gaps(previous)}" if previous["mean_sleep_min"] is not None
                 else "; the previous week has no usable records either" if current["mean_sleep_min"] is None else "; the previous week has no usable records")
    return text + "."


def record_summary(output, language, *, lead_with_change=False, exact=False, subject=None):
    """Render personal statistics solely from the validated Python result.

    With lead_with_change, a comparison opens with the direct "more/less" answer.
    """
    averages = _average_sentence(output, language, exact=exact, subject=subject)
    change = comparison_answer(output, language, exact=exact, subject=subject)
    if not change:
        return averages
    ordered = (change, averages) if lead_with_change else (averages, change)
    return ("" if language == "Chinese" else " ").join(ordered)


def render_detail_facts(output, requested, language, *, daily=False, include_means=False, subject=None):
    """Render extended measurements without having the model copy numbers."""
    zh = language == "Chinese"
    stats = output["current"]
    stages_only = not set(requested) - {"deep", "light", "rem", "stages"}
    staged = stats.get("stage_nights", stats.get("detail_nights", 0))
    count = staged if stages_only else stats.get("detail_nights", 0)
    dates = output.get("period") or {}
    if not count:
        span = friendly_range(dates["start_date"], dates["end_date"], language)
        if stats.get("detail_nights", 0):
            return (f"{span}的记录里没有填睡眠阶段，所以深睡、浅睡和 REM 都看不了。" if zh else
                    f"The records for {span} don't include sleep stages, so I can't show deep, light or REM sleep.")
        text = (f"{span}没有可用的详细记录，这几项暂时算不出来。" if zh else
                f"There are no usable detailed records for {span}, so I can't work these out.")
        available = output.get("available_period")
        if available:
            covered = friendly_range(available["start_date"], available["end_date"], language)
            text += f"{covered}是有记录的，可以换这段时间看看。" if zh else f" There are records for {covered} if you'd like to look at those."
        return text
    specs = [("sleep_onset", "mean_sleep_onset", "{}左右睡着", "fell asleep around {}"),
             ("wake_time", "mean_wake_time", "{}左右醒来", "woke up around {}"),
             ("awakenings", "mean_night_awakenings", "每晚中途醒{}次", "woke {} times a night"),
             ("awake", "mean_awake_min", "每晚中途清醒约{}分钟", "spent about {} minutes awake during the night"),
             ("deep", "mean_deep_sleep_min", "每晚深睡约{}分钟", "got about {} minutes of deep sleep a night"),
             ("light", "mean_light_sleep_min", "每晚浅睡约{}分钟", "got about {} minutes of light sleep a night"),
             ("rem", "mean_rem_sleep_min", "每晚 REM 约{}分钟", "got about {} minutes of REM sleep a night")]
    selected = [spec for spec in specs if spec[0] in requested or ("stages" in requested and spec[0] in {"deep", "light", "rem"})]
    items = []
    for metric, key, chinese, english in selected:
        value = stats.get(key)
        if value is not None:
            shown = value if isinstance(value, str) else f"{value:.1f}" if metric == "awakenings" else str(int(value + .5))
            items.append((chinese if zh else english).format(shown))
    span, expected = friendly_range(dates["start_date"], dates["end_date"], language), stats["expected_nights"]
    unknown = [(cn, en) for metric, key, cn, en in (("awakenings", "mean_night_awakenings", "夜醒次数", "how often you woke"), ("awake", "mean_awake_min", "夜里清醒的时间", "how long you were awake in the night"))
               if metric in requested and stats.get(key) is None]
    partly = [(cn, en, stats[key]) for metric, key, cn, en in (("awakenings", "awakening_nights", "夜醒次数", "how often you woke"), ("awake", "awake_nights", "夜里清醒的时间", "how long you were awake"))
              if metric in requested and stats.get(key)]
    text = "" if daily and not include_means or not items else (
        f"{span}这段时间，{subject or ''}平均下来{_join(items, language)}。" if zh else f"On average over {span}, {who(subject, language)} {_join(items, language)}.")
    if count < expected:
        note = (f"{expected}晚里有{count}晚的详细记录，缺的没有算进去。" if zh else
                f"That's based on the {count} of {expected} nights with detailed records; the missing ones aren't counted.")
        text += ("" if zh or not text else " ") + note
    if unknown:
        text += (f"{span}的记录里没有{'和'.join(cn for cn, _ in unknown)}。" if zh else
                 f"{' ' if text else ''}The records for {span} don't say {' or '.join(en for _, en in unknown)}.")
    for cn, en, nights in partly:
        text += (f"其中{nights}晚有{cn}的记录。" if zh else f" {nights} of those nights say {en}.")
    if not stages_only and staged < count and set(requested) & {"deep", "light", "rem", "stages"}:
        text += (f"其中{staged}晚填了睡眠阶段。" if zh else f" {staged} of those nights include sleep stages.")
    if daily:
        fields = {"sleep_onset": "sleep_onset", "wake_time": "wake_time", "awakenings": "night_awakenings",
                  "awake": "awake_min", "deep": "deep_sleep_min", "light": "light_sleep_min", "rem": "rem_sleep_min"}
        headings = {"sleep_onset": ("入睡时刻", "Sleep onset"), "wake_time": ("最终醒来", "Final wake-up"),
                    "awakenings": ("夜醒次数", "Awakenings"), "awake": ("清醒分钟数", "Awake minutes"),
                    "deep": ("深睡分钟数", "Deep minutes"), "light": ("浅睡分钟数", "Light minutes"), "rem": ("REM分钟数", "REM minutes")}
        header = ["醒来日期" if zh else "Waking date"] + [headings[metric][0 if zh else 1] for metric, *_ in selected]
        text += ("\n\n" if text else "") + "| " + " | ".join(header) + " |\n| " + " | ".join("---" for _ in header) + " |"
        for row in (output.get("daily_records") or {}).get("current") or []:
            cells = [row["record_date"]]
            for metric, *_ in selected:
                value = row.get(fields[metric])
                cells.append(str(value) if value is not None else ("缺少记录" if zh else "Unavailable"))
            text += "\n| " + " | ".join(cells) + " |"
    return text + "\n\n" if daily else text


def render_facts(output, plan, language):
    """Select facts without asking the LLM to copy or convert any numbers."""
    period = output.get("period") or {}
    if period.get("start_date") and period.get("start_date") == period.get("end_date"):
        return render_single_record(output, plan, language)
    zh = language == "Chinese"
    metrics = set(plan.metrics)
    details = metrics & {"sleep_onset", "wake_time", "awakenings", "awake", "deep", "light", "rem", "stages"}
    if details:
        text = render_detail_facts(output, details, language, daily="daily" in metrics,
                                   include_means=plan.include_detail_means, subject=plan.subject)
        remaining = metrics - details - {"daily"}
        if remaining:
            text += "\n" + render_facts(output, replace(plan, metrics=tuple(remaining)), language)
        return text
    if (plan.brief_record_recap or plan.lead_change) and output.get("difference_min") is not None:
        if plan.lead_change:
            return record_summary(output, language, lead_with_change=True, subject=plan.subject)
        # A one-sentence recap: both averages and the change, nothing else.
        cur, prev = (sleep_length(output[key]["mean_sleep_min"], language) for key in ("current", "previous"))
        change = comparison_answer(output, language, subject=plan.subject)
        return (f"这一周平均每晚约{cur}，前一周约{prev}，{change}" if zh else
                f"About {cur} a night this time, versus about {prev} the week before: {change[0].lower()}{change[1:]}")
    if not metrics or "comparison" in metrics:
        # A comparison question gets its "more or less" answer first.
        return record_summary(output, language, lead_with_change="comparison" in metrics, exact=plan.exact_values, subject=plan.subject)
    current = output["current"]
    parts = []
    if "mean" in metrics:
        parts.append(_average_sentence({**output, "previous": None}, language, coverage="coverage" not in metrics, exact=plan.exact_values, subject=plan.subject))
    if "coverage" in metrics:
        n, expected = current["valid_nights"], current["expected_nights"]
        if n == expected:
            parts.append(f"{expected}晚都有记录。" if zh else f"All {expected} nights have records.")
        else:
            parts.append(f"{expected}晚里有{n}晚的记录，缺了{expected - n}晚，缺的没有算进去。" if zh else
                         f"{n} of the {expected} nights have records; the {expected - n} without aren't counted.")
    daily = (output.get("daily_records") or {}).get("current") or []
    valid = [row for row in daily if row["sleep_valid"]]
    if "extrema" in metrics:
        if valid:
            choices = []
            if "longest" not in metrics or "shortest" in metrics:
                choices.append(("最短" if zh else "shortest", min(r["sleep_min"] for r in valid)))
            if "shortest" not in metrics or "longest" in metrics:
                choices.append(("最长" if zh else "longest", max(r["sleep_min"] for r in valid)))
            for label, value in choices:
                dates = _join([friendly_date(row["record_date"], language) for row in valid if row["sleep_min"] == value], language)
                parts.append(f"{plan.subject or ''}睡得{label}的是{dates}，睡了{sleep_length(value, language)}。" if zh else
                             f"{plan.subject + chr(39) + 's' if plan.subject else 'Your'} {label} night was {dates}, at {sleep_length(value, language)}.")
        else:
            parts.append("这段时间没有可用的逐夜记录，比不出长短。" if zh else "There are no usable nightly records here, so I can't compare the nights.")
    if "daily" in metrics:
        parts.append("\n".join(f"- {friendly_date(r['record_date'], language)}" + ("：" if zh else ": ") +
                     (sleep_length(r["sleep_min"], language) if r["sleep_valid"] else ("没有记录" if zh else "no record")) for r in daily))
    if len(parts) > 1 and "daily" not in metrics:
        return ("" if zh else " ").join(parts)
    return "\n\n".join(parts) or record_summary(output, language, subject=plan.subject)


def render_single_record(output, plan, language):
    """Describe the requested row without aggregating or substituting dates."""
    zh = language == "Chinese"
    day = output["period"]["start_date"]
    rows = (output.get("daily_records") or {}).get("current") or []
    row = next((r for r in rows if r["record_date"] == day), None)
    if not row or not row["sleep_valid"]:
        return (f"{friendly_date(day, language)}没有可用的睡眠记录，所以那晚睡得怎么样我也看不到。" if zh else
                f"There's no usable sleep record for {friendly_date(day, language)}, so I can't see how that night went.")
    metrics = set(plan.metrics) - {"daily", "coverage", "comparison", "extrema", "shortest", "longest"}
    if not metrics:
        metrics = {"mean", "sleep_onset", "wake_time", "awakenings", "awake", "stages"}
    if "stages" in metrics:
        metrics.update({"deep", "light", "rem"})
    phrases, gaps = [], []
    if "mean" in metrics:
        phrases.append(f"睡了{sleep_length(row['sleep_min'], language)}" if zh else f"slept {sleep_length(row['sleep_min'], language)}")
    fields = [("sleep_onset", "sleep_onset", "入睡时间", "sleep-onset time"), ("wake_time", "wake_time", "醒来时间", "wake-up time"),
              ("awakenings", "night_awakenings", "夜醒次数", "awakenings"), ("awake", "awake_min", "中途清醒时长", "time awake"),
              ("deep", "deep_sleep_min", "深睡时长", "deep sleep"), ("light", "light_sleep_min", "浅睡时长", "light sleep"),
              ("rem", "rem_sleep_min", "REM时长", "REM sleep")]
    stages = []
    for metric, field, cn, en in fields:
        if metric not in metrics:
            continue
        value = row.get(field)
        if value is None:
            gaps.append(cn if zh else en)
        elif metric == "sleep_onset":
            onset = datetime.fromisoformat(value)
            before = onset.date().isoformat() != day
            phrases.append(f"{'前一天' if before else '当天'}{onset:%H:%M}睡着" if zh else f"fell asleep at {onset:%H:%M}" + (" the evening before" if before else ""))
        elif metric == "wake_time":
            phrases.append(f"{datetime.fromisoformat(value):%H:%M}醒来" if zh else f"woke up at {datetime.fromisoformat(value):%H:%M}")
        elif metric == "awakenings":
            phrases.append((f"中途醒了{value}次" if value else "中途没有醒来的记录") if zh else
                           ("woke " + {1: "once", 2: "twice"}.get(value, f"{value} times") + " during the night" if value else "had no recorded awakenings"))
        elif metric == "awake":
            phrases.append(f"中途共清醒{value}分钟" if zh else f"{'was' if plan.subject else 'were'} awake for {value} minute{'' if value == 1 else 's'} in total")
        else:
            stages.append(f"{cn.removesuffix('时长')}{' ' if metric == 'rem' else ''}{value}分钟" if zh else f"{value} minutes of {en}")
    label, person = night_label(day, language, output.get("as_of_date")), who(plan.subject, language)
    sentences = []
    if phrases:
        sentences.append(f"{label}，{person}{_join(phrases, language)}。" if zh else f"{label}, {person} {_join(phrases, language)}.")
    if stages:
        sentences.append((f"其中{'、'.join(stages)}。" if phrases else f"{label}，{plan.subject or ''}{'的' if plan.subject and stages[0].startswith('REM') else ''}{'、'.join(stages)}。") if zh else
                         (f"That included {_join(stages, language)}." if phrases else f"{label}, {person} got {_join(stages, language)}."))
    if gaps:
        sentences.append(f"{'、'.join(gaps)}没有记录。" if zh else f"There's no record of {plan.subject + chr(39) + 's' if plan.subject else 'your'} {_join(gaps, language)} for that night.")
    if not sentences:
        sentences.append(f"{label}有记录。" if zh else f"{label}, there is a sleep record.")
    return ("" if zh else " ").join(sentences)
