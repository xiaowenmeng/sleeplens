"""Questions that need paired nights or a comparison with the person's baseline."""
import re
from dataclasses import dataclass
from datetime import datetime
from statistics import correlation, mean, median

from sleeplens.judgment import FIELDS, RECOMMENDED_SLEEP, SHARES


@dataclass(frozen=True)
class Goal:
    operation: str
    measures: tuple = ()
    days: int = 0
    count: int = 0
    tonight: bool = False
    hours: float | None = None


_MEASURES = {
    "sleep_onset": (r"入睡|晚睡|早睡|睡得晚|上床|bed[- ]?time|to bed|fall(?:ing)? asleep|sleep onset|sleep(?:ing)? later", "入睡时间", "sleep onset"),
    "wake_time": (r"起床|醒来时间|wake[- ]?up time|waking up (?:late|earl)", "醒来时间", "wake time"),
    "duration": (r"总睡眠|睡眠时长|睡多久|睡得[久长短]|(?<!深度)(?<!浅度)睡眠时间|how (?:long|much) (?:i|you) (?:sleep|slept)|amount of sleep|(?:longer|shorter|more|less) sleep\b|total sleep|(?<!deep )(?<!rem )(?<!light )sleep (?:length|duration|time)|hours (?:of sleep|asleep)|time asleep|sleep(?:ing)? (?:longer|more|less)", "睡眠时长", "sleep duration"),
    "awakenings": (r"夜醒|醒来次数|awakenings?|wake-ups?", "夜醒次数", "awakenings"),
    "awake": (r"清醒|醒着|\bawake\b|waso\b", "夜间清醒时长", "time awake"),
    "deep": (r"深睡|深度睡眠|\bdeep\b", "深睡", "deep sleep"),
    "rem": (r"快速眼动|(?<![a-z])rem(?![a-z])", "REM", "REM sleep"),
    "light": (r"浅睡|\blight sleep\b", "浅睡", "light sleep"),
}
_RELATION = r"关联|关系|相关|影响|预测|越.+越|有关|联系|correlat|relation|relate|associat|\blink|affect|impact|influence|predict|connection|when I (?:sleep|go to bed|fall asleep)"
_SHARE = r"占比|比例|百分比|[%％]|percentage|percent|share|ratio\b|proportion|fraction"
_NUMBERS = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split(), range(1, 15)))
_NUMBERS.update(dict(zip("一二三四五六七八九十", range(1, 11))))
_NUMBERS.update({"两": 2, "十四": 14, "a": 1})
_NUMBER = r"(?<![a-z0-9])(\d{1,2}|十四|" + "|".join(_NUMBERS) + r")(?![a-z0-9])"


def _number(match):
    word = match[1]
    return int(word) if word.isdecimal() else _NUMBERS[word]


def goal_for(text):
    """Separate the requested operation and output size from historical dates."""
    text = text.lower()
    if re.search(r"一般人|一般成人|in general|people in general|generally speaking", text):
        return None
    if re.search(_RELATION, text, re.I):
        found = sorted((m.start(), key, m.end()) for key, (regex, _, _) in _MEASURES.items()
                       if (m := re.search(regex, text)))
        if len(found) == 2:
            measures = []
            for i, (start, key, end) in enumerate(found):
                segment = text[end:found[i+1][0] if i == 0 else None]
                percent = re.search(_SHARE, segment) or re.search(r"(?:percentage|share|percent) of (?:my )?$", text[:start])
                measures.append(key + "_share" if key in SHARES and percent else key)
            return Goal("association", tuple(measures))
    if re.search(r"最(?:不寻常|反常|异常|特别|不一样|不同)|最偏离|most (?:unusual|atypical|different|abnormal)|outlier|stood out|deviated most|least typical", text):
        if re.search(r"晚|夜|天|night|day", text):
            return Goal("outlier", tuple(k + "_share" if k in SHARES and re.search(_SHARE, text) else k
                                         for k, (pattern, _, _) in _MEASURES.items() if re.search(pattern, text)))
    if re.search(r"最大.*问题|最.*(?:担心|关注|注意|优先)|首要问题|biggest (?:problem|issue|concern|challenge)|most important (?:issue|problem|thing)|main (?:issue|concern|problem)|most (?:concern|worr)|concern.*most|top priority|greatest concern|what stands out", text):
        if re.search(r"睡|作息|记录|sleep|nights?|records?", text):
            return Goal("priority")
    if re.search(r"疲|累|没精神|不解乏|困倦|tired|unrefreshed|exhausted|fatigue|sleepy", text) and re.search(
            r"为什么|为啥|怎么还|为何|\bwhy\b|how come", text) and re.search(r"睡|觉|sleep|slept|hours?", text):
        decimal = re.search(r"(\d{1,2}\.\d+)\s*(?:hours?|hrs?|小时)", text)
        hours = re.search(_NUMBER + r"\s*(?:hours?|hrs?|小时)", text)
        return Goal("fatigue", hours=float(decimal[1]) if decimal else _number(hours) if hours else None)
    advice = re.search(r"今晚.{0,14}(?:怎么做|怎样睡|怎么睡)|建议|计划|方案|小贴士|技巧|tips?\b|suggestions?|recommendations?|advice|plan\b|strategies|steps?\b|ways to", text)
    if advice and re.search(r"sleep|bed|tonight|nights?|personaliz|personalis|told you|discussed|睡|今晚|作息|个性化|之前|我说过", text):
        days = re.search(r"(?:next |未来|接下来(?:的)?)" + _NUMBER + r"[ -]*(?:days?|nights?|weeks?|天|晚|周)", text)
        if not days:
            days = re.search(_NUMBER + r"[ -]*(?:days?|nights?|weeks?|天|晚|周)", text)
        count = re.search(_NUMBER + r"\s*(?:(?:practical|simple|personalized|actionable|easy|specific|quick)\s+)*(?:个|条|点|项|tips?|suggestions?|recommendations?|steps?|ways|strategies)", text)
        tonight = bool(re.search(r"tonight|this evening|今晚|今天晚上", text))
        schedule = re.search(r"计划|方案|plan\b|schedule for", text)
        if schedule and (days or re.search(r"weekly|next week|一周|下周", text)):
            n = _number(days) if days else 7
            if days and re.search(r"weeks?|周", days[0]):
                n *= 7
            if 1 <= n <= 31:
                return Goal("schedule", days=n)
            return None
        if count or tonight or re.search(r"personaliz|personalis|told you|discussed|个性化|之前|我说过", text):
            return Goal("actions", count=_number(count) if count else 3, tonight=tonight)
    return None


def _value(row, measure):
    key = measure.removesuffix("_share")
    value = row.get(FIELDS[key])
    if value is None:
        return None
    if measure.endswith("_share"):
        return value * 100 / row["sleep_min"] if row.get("sleep_min") else None
    if key in ("sleep_onset", "wake_time"):
        clock = datetime.fromisoformat(value)
        minutes = clock.hour * 60 + clock.minute
        return (minutes + 720) % 1440 - 720 if key == "sleep_onset" else minutes
    return value


def _label(key, zh):
    name = _MEASURES[key.removesuffix("_share")][1 if zh else 2]
    return name + (("占比" if zh else " percentage") if key.endswith("_share") else "")


def _format(value, key, zh):
    if key in ("sleep_onset", "wake_time"):
        h, m = divmod(round(value) % 1440, 60)
        return f"{h:02}:{m:02}"
    if key.endswith("_share"):
        return f"{value:.1f}%"
    return f"{round(value, 1):g}" + ("" if key == "awakenings" else "分钟" if zh else " min")


def _ranks(values):
    """Assign the same midrank to tied values (at most 14 nights)."""
    ordered = sorted(values)
    return [ordered.index(v) + (ordered.count(v) + 1) / 2 for v in values]


def association(rows, measures, zh):
    x, y = measures
    pairs = sorted((a, b, row["record_date"]) for row in rows if (a := _value(row, x)) is not None
                   and (b := _value(row, y)) is not None)
    n = len(pairs)
    left, right = _label(x, zh), _label(y, zh)
    proxy = ""
    if "sleep_onset" in measures:
        proxy = ("记录的是入睡时间，不含上床时间。[B1:Fields]" if zh else
                 "The tracker records sleep onset, not when you went to bed. [B1:Fields]")
    details = {"measures": measures, "paired_nights": n, "pairs": [
        {"waking_date": day, x: _format(a, x, zh), y: _format(b, y, zh)} for a, b, day in pairs]}
    if n < 4 or pairs[0][0] == pairs[-1][0]:
        return ((f"有{n}晚同时记录了{left}和{right}。至少需要4晚且{left}有变化，才能分组比较。" if zh else
                 f"{n} nights have both {left} and {right}. I need at least four paired nights and variation in {left} to compare groups. ") + proxy, details)
    if len({p[1] for p in pairs}) == 1:
        value = _format(pairs[0][1], y, zh)
        return ((f"{n}晚的{right}都是{value}，无法估计相关性。" if zh else
                 f"{right.capitalize()} stayed at {value} across all {n} nights. Correlation is undefined. ") + proxy, details)
    rho = correlation(_ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs]))
    details["spearman_rho"] = round(rho, 3)
    # Split as close to the median as possible without separating equal X values.
    cuts = [i for i in range(2, n - 1) if pairs[i-1][0] < pairs[i][0]]
    if not cuts:
        return ((f"{n}晚里，{left}的变化不足以分成各至少两晚的两组。" if zh else
                 f"Across {n} nights, {left} varied too little to form two groups of at least two nights. ") + proxy, details)
    cut = min(cuts, key=lambda i: abs(n - 2*i))
    low, high = pairs[:cut], pairs[cut:]
    a, b = (mean(row[1] for row in group) for group in (low, high))
    details.update(split=cut, lower_mean=a, upper_mean=b)
    clock = x in ("sleep_onset", "wake_time")
    delta = round(b - a, 1)
    word = ("晚" if clock else "长" if x == "duration" else "高") if zh else ("later" if clock else "longer" if x == "duration" else "higher")
    if zh:
        change = ("多" if delta > 0 else "少") + f"{abs(delta):g}" + ("个百分点" if y.endswith("_share") else "次" if y == "awakenings" else "分钟")
        lead = f"在这{n}晚中，{left}较{word}的那组，{right}平均{change if delta else '没有差别'}。"
        limit = "不晚于" if clock else "不超过"
        evidence = f"{left}{limit}{_format(low[-1][0], x, zh)}的{cut}晚，{right}平均为{_format(a,y,zh)}。另一组{n-cut}晚平均为{_format(b,y,zh)}。"
        caveat = "这段记录只能描述过去的差异，不能说明因果或预测下一晚。"
    else:
        change = f"{abs(delta):g} " + ("percentage points" if y.endswith("_share") else "awakenings" if y == "awakenings" else "min")
        direction = ("later" if delta > 0 else "earlier") if y in ("sleep_onset", "wake_time") else ("higher" if delta > 0 else "lower")
        lead = f"Across {n} nights, {right} averaged {change} {direction} in the group with {word} {left}." if delta else f"Average {right} was the same in both groups."
        evidence = (f"With {left} at or {'before' if clock else 'below'} {_format(low[-1][0],x,zh)} ({cut} nights), "
                    f"average {right} was {_format(a,y,zh)}, compared with {_format(b,y,zh)} for the other {n-cut} nights.")
        caveat = "This comparison can't establish cause and effect or predict another night."
    if abs(rho) < .3 or rho * delta <= 0:
        trend = ("逐晚看，两个指标没有一致的变化方向" if zh else
                 "The individual nights show no consistent direction")
    else:
        trend = (("逐晚看，两个指标倾向于同向变化" if rho > 0 else "逐晚看，两个指标倾向于反向变化") if zh else
                 ("The two measures tended to rise together" if rho > 0 else "Higher values of one tended to go with lower values of the other"))
    trend += f"（Spearman ρ = {rho:.2f}）。" if zh else f" (Spearman ρ = {rho:.2f})."
    return " ".join(filter(None, (trend, lead, evidence, proxy, caveat))), details


def unusual(rows, measures, zh):
    # Compare the same fields for every candidate. Mean absolute deviation
    # normalizes minutes and counts without treating a stage as a health grade.
    keys = measures or ("duration", "sleep_onset", "wake_time", "awake", "awakenings")
    vectors = {k: [_value(row, k) for row in rows] for k in keys}
    centers, scores = {}, [[] for _ in rows]
    for key, values in vectors.items():
        if None in values:
            continue
        center = centers[key] = median(values)
        scale = mean(abs(v - center) for v in values)
        if scale:
            for score, value in zip(scores, values):
                score.append((abs(value - center) / scale, key, value))
    details = {"medians": centers, "nights": len(rows)}
    if len(rows) < 3 or not centers:
        return ("至少需要三晚有共同指标的记录才能比较。" if zh else
                "I need at least three nights with a shared measure to identify an unusual night."), details
    if not scores[0]:
        return ("各晚记录的共同指标都一样。" if zh else "All nights match on the available shared measures."), details
    totals = [round(sum(t[0] for t in score), 8) for score in scores]
    details["scores"] = dict(zip((r["record_date"] for r in rows), totals))
    chosen = [i for i, total in enumerate(totals) if total == max(totals)]
    dates = ", ".join(rows[i]["record_date"] for i in chosen)
    lines = [(f"{len(rows)}晚中，偏离平时最多的醒来日期为 {dates}。" if zh else
              f"Across {len(rows)} nights, the largest overall departure from your usual pattern was on {dates} (waking date).")]
    for i in chosen:
        parts = []
        for score, key, value in sorted(scores[i], reverse=True)[:2]:
            if score:
                parts.append(f"{_label(key, zh)} {_format(value,key,zh)} " +
                             ("（中位数 " if zh else "(median ") + _format(centers[key],key,zh) + ("）" if zh else ")"))
        lines.append(rows[i]["record_date"] + " · " + ", ".join(parts))
    lines.append("按各项与中位数的差距除以该项平均绝对偏差后相加。偏离平时不代表健康异常。" if zh else
                 "I summed distances from each measure’s median, scaled by its average absolute deviation. This ranks differences, not health risk.")
    return "\n\n".join(lines), details


def priority(rows, age, zh):
    """Return a focus and its evidence, for both planning and prioritization."""
    n = len(rows)
    if not n:
        return "steady", ""
    short = [r for r in rows if r["sleep_min"] < RECOMMENDED_SLEEP]
    onset = [v for r in rows if (v := _value(r, "sleep_onset")) is not None]
    awake = [r["awake_min"] for r in rows if r.get("awake_min") is not None]
    if age and 18 <= age <= 60 and len(short) >= n / 2:
        return "short", (f"优先看睡眠时长。{n}晚中有{len(short)}晚少于成人参考的7小时。[H1:AdultDuration]" if zh else
                         f"I’d focus on sleep duration first. {len(short)} of {n} nights fell short of the seven-hour adult guideline. [H1:AdultDuration]")
    if len(awake) >= 3 and median(awake) >= 45:
        return "broken", (f"先看夜间清醒。{len(awake)}晚记录的清醒时长中位数为{median(awake):g}分钟，值得留意醒后多久能再睡着。" if zh else
                          f"I’d focus on interruptions first. Across {len(awake)} nights the median time awake was {median(awake):g} minutes. Notice how easily you fall back asleep.")
    if len(onset) >= 4 and max(onset) - min(onset) > 60:
        start, end = (_format(v, "sleep_onset", zh) for v in (min(onset), max(onset)))
        summary = (f"先关注作息。{len(onset)}晚里，入睡时间从{start}到{end}，相差{max(onset)-min(onset)}分钟。[H2:Schedule]" if zh else
                   f"I’d focus first on sleep timing. Across {len(onset)} nights you fell asleep between {start} and {end}, a spread of {max(onset)-min(onset)} minutes. [H2:Schedule]")
        if age and 18 <= age <= 60:
            summary += (f"其中{n-len(short)}晚的睡眠时长达到7小时。[H1:AdultDuration]" if zh else
                        f" You got at least seven hours on {n-len(short)} of the {n} recorded nights. [H1:AdultDuration]")
        return "timing", summary
    if age and 18 <= age <= 60 and short:
        worst = min(short, key=lambda r: r["sleep_min"])
        return "short", (f"先看睡得短的那几晚。{n}晚中有{len(short)}晚不足7小时，最短的是{worst['record_date']}，睡了{worst['sleep_min']}分钟。[H1:AdultDuration]" if zh else
                         f"I’d look at the shorter nights first. {len(short)} of {n} were under seven hours. The shortest ended on {worst['record_date']} ({worst['sleep_min']} min). [H1:AdultDuration]")
    typical = median(r["sleep_min"] for r in rows)
    return "steady", (f"这{n}晚的睡眠时长中位数为{typical:g}分钟。现有记录看不出明确的首要问题，建议先留意醒来是否恢复了精神。[H1:Quality]" if zh else
                      f"No single problem stands out in the available data. Median sleep was {typical:g} minutes over {n} nights. I’d track how refreshed you feel on waking first. [H1:Quality]")


def fatigue(rows, hours, zh):
    matching = [r for r in rows if not hours or abs(r["sleep_min"] - 60*hours) <= 30]
    awake = [r["awake_min"] for r in matching if r.get("awake_min") is not None]
    lines = [("睡得久也可能没有恢复精神。夜里反复醒来会打断睡眠，时长本身解释不了疲劳。[H1:Quality]" if zh else
              "A long night can still leave you tired. Repeated waking can interrupt sleep, and duration alone doesn't explain how rested you feel. [H1:Quality]")]
    if hours and rows:
        lines.append(f"记录里有{len(matching)}晚在{hours}小时上下半小时以内。" if zh else
                     f"{len(matching)} of {len(rows)} recorded nights were within half an hour of {hours} hours.")
    if awake:
        lines.append(f"其中有清醒数据的{len(awake)}晚，清醒时间中位数为{median(awake):g}分钟。" if zh else
                     f"Median time awake was {median(awake):g} minutes on the {len(awake)} matching nights with that detail.")
    lines.append("可以把清晨的精神状态和夜醒记在一起，看看是否同时出现。[H9:Diary] 如果疲劳持续或影响日常生活，建议咨询医生。[H4:WhenToSeekHelp]" if zh else
                 "Note morning energy alongside awakenings to see whether they coincide. [H9:Diary] If tiredness persists or affects daily life, talk with a clinician. [H4:WhenToSeekHelp]")
    return " ".join(lines), {"matching_dates": [r["record_date"] for r in matching]}
