"""Answer "is this normal / enough / too much?" the same way for every measure.

One order for all of them: a verdict, the value, what it is judged against, how
it compares with the person's own nights, and one short caveat.

- A sourced general reference is used where one applies: CDC for duration and
  Boulos et al. for awake time (deep sleep and REM live in stage_reference).
- Where no source gives one (number of awakenings, clock times, light sleep),
  the verdict is about the person's own pattern and the reply says so. It never
  invents a cutoff.
"""

import re
from datetime import date, datetime, timedelta

from sleeplens import analysis, stage_reference
from sleeplens.presentation import friendly_range, night_label, sleep_length, who


MIN_OTHER_NIGHTS = 5
# Upper end of the individual range in H12:AwakeTime, by highest age covered.
AWAKE_LIMITS = ((28, 70), (35, 77), (42, 84), (50, 92), (60, 106))
RECOMMENDED_SLEEP = 420  # H1:AdultDuration, adults 18-60.

SHARES = {"deep", "light", "rem"}
FIELDS = {"deep": "deep_sleep_min", "rem": "rem_sleep_min", "duration": "sleep_min", "awakenings": "night_awakenings", "awake": "awake_min", "light": "light_sleep_min",
          "sleep_onset": "sleep_onset", "wake_time": "wake_time"}
_WEEK_MEANS = {"duration": "mean_sleep_min", "awakenings": "mean_night_awakenings", "awake": "mean_awake_min",
               "sleep_onset": "mean_sleep_onset", "wake_time": "mean_wake_time"}
_ASKS = {
    "wake_time": r"醒来(?:的)?(?:时间|时刻)|醒(?:得|来得)?(?:是不是|会不会)?(?:太|有点)?(?:早|晚)|\b(?:wake|wak(?:e|ing)|woke)[- ]?(?:up)? ?(?:time|too early|too late|early|late)\b|\bwak(?:e|ing) up (?:so |too )?(?:early|late)\b",
    "sleep_onset": r"入睡|睡着|睡得(?:是不是)?(?:太|有点)?(?:晚|早)|几点睡|\b(?:fall(?:ing)?|fell) asleep\b|\bsleep[- ]onset\b|\b(?:go|going|went) to (?:sleep|bed)\b",
    "awakenings": r"夜醒|醒(?:了|来)?(?:的)?(?:次数|几次|[一二两三四五六\d]+次|这么多次|太多|得?太?频繁)|\bawakenings?\b|\b(?:wake|waking|woke) up (?:(?:too|so|that|very) )?(?:often|much|many|a lot|frequently|once|twice|\w+ times)\b|\bwake-?ups\b",
    "awake": r"清醒|醒着|\bawake\b",
    "duration": r"睡眠时长|睡眠时间|睡(?:得|了)?(?:是不是|算不算)?(?:够|足|太少|太多|太短|太长|太久|少|短|长)|睡了?.{0,6}(?:够|少|短|长)|\bsleep (?:duration|long enough|enough|too (?:little|much|long))\b|\b(?:slept|sleep(?:ing)?) (?:for )?(?:too |long |so )?(?:little|enough|much|short|long)\b|\b(?:enough|average|total|amount of|hours of) sleep\b",
}
_JUDGE = (r"正常|异常|够不够|够吗|足够|够了吗|达标|太|偏|算不算|算多|算少|多吗|少吗|要紧|频繁|好吗|"
          r"\b(?:normal|abnormal|typical|usual|unusual|enough|healthy|okay|ok|too|a lot|concerning|worried|worrying|bad|excessive)\b")


def judged_measure(question, plan):
    """The one measure whose value the user wants judged, or None.

    Broader questions ("did I sleep well?"), reasons, advice, comparisons and
    general knowledge stay with the model, which can weigh several things.
    """
    if (plan.task not in {"records", "combined"} or plan.knowledge_only or plan.wants_improvement or plan.causality_question
            or plan.compare_previous or plan.experience_reply or plan.date_error
            or not re.search(_JUDGE, question, re.I)
            or re.search(r"为什么|怎么办|\bwhy\b|\bhow (?:can|do|should)\b", question, re.I)):
        return None
    # Someone else's data or the user's own, not "is 6 hours enough?" in general.
    if not (plan.subject or plan.period or re.search(r"我|昨晚|这周|本周|\b(?:i|i'm|my|last night|this week)\b", question, re.I)):
        return None
    found = [name for name, pattern in _ASKS.items() if re.search(pattern, question, re.I)]
    if "awakenings" in found and "awake" in found and not re.search(r"清醒|醒着|\bawake\b", question, re.I):
        found.remove("awake")
    if re.search(r"深睡|浅睡|快速眼动|(?<![a-z])rem(?![a-z])|\b(?:deep|light) sleep\b|\bstages?\b|阶段|质量|\bquality\b", question, re.I):
        return None
    return found[0] if len(found) == 1 else None


def _number(measure, value):
    """A comparable number; clock times count from noon so midnight is not a jump."""
    if measure not in {"sleep_onset", "wake_time"}:
        return float(value)
    clock = datetime.fromisoformat(value) if "T" in value else datetime.strptime(value, "%H:%M")
    return float((clock.hour * 60 + clock.minute - (720 if measure == "sleep_onset" else 0)) % 1440)


def _show(measure, number, language):
    zh = language == "Chinese"
    if measure in {"sleep_onset", "wake_time"}:
        minutes = (int(number + .5) + (720 if measure == "sleep_onset" else 0)) % 1440
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    if measure == "duration":
        return sleep_length(number, language)
    if measure == "awakenings":
        shown = f"{number:g}" if number == int(number) else f"{number:.1f}"
        return f"{shown}次" if zh else {"0": "never", "1": "once", "2": "twice"}.get(shown, f"{shown} times")
    if measure == "light":
        return f"{number:.1f}%"
    return f"{int(number + .5)}分钟" if zh else f"{int(number + .5)} minute{'' if int(number + .5) == 1 else 's'}"


def _read(measure, row):
    value = row.get(FIELDS[measure])
    if not row.get("sleep_valid") or value is None or (measure in SHARES and not row.get("sleep_min")):
        return None
    return value / row["sleep_min"] * 100 if measure in SHARES else _number(measure, value)


def own_nights(measure, day, value, record):
    """Where one night sits among the person's other recent nights, or None."""
    try:
        end = date.fromisoformat(record["available_period"]["end_date"])
        window = analysis.analyze_sleep(record["profile_id"], (end - timedelta(days=13)).isoformat(), end.isoformat(), False,
                                        today=date.fromisoformat(record["as_of_date"]))
    except (KeyError, TypeError, ValueError):
        return None
    if window.get("status") not in {"ok", "partial_data"}:
        return None
    others = [number for row in window["daily_records"]["current"] if row["record_date"] != day
              and (number := _read(measure, row)) is not None]
    if len(others) < MIN_OTHER_NIGHTS:
        return None
    below, above = sum(o < value for o in others) / len(others), sum(o > value for o in others) / len(others)
    place = "high" if below >= .8 else "low" if above >= .8 else "usual"
    return {"measure": measure, "position": place, "other_nights": len(others), "lowest": round(min(others), 1), "highest": round(max(others), 1)}


_OWN_WORDS = {  # low, high, usual
    "duration": (("比平时短", "比平时长", "跟平时差不多"), ("shorter than usual", "longer than usual", "about usual")),
    "awakenings": (("比平时少", "比平时多", "跟平时差不多"), ("fewer times than usual", "more times than usual", "about usual")),
    "awake": (("比平时短", "比平时长", "跟平时差不多"), ("less than usual", "more than usual", "about usual")),
    "light": (("比平时低", "比平时高", "跟平时差不多"), ("lower than usual", "higher than usual", "about usual")),
    "sleep_onset": (("比平时早", "比平时晚", "跟平时差不多"), ("earlier than usual", "later than usual", "about the usual time")),
    "wake_time": (("比平时早", "比平时晚", "跟平时差不多"), ("earlier than usual", "later than usual", "about the usual time")),
}


def own_words(measure, place, language):
    return _OWN_WORDS[measure][0 if language == "Chinese" else 1][{"low": 0, "high": 1, "usual": 2}[place]]


# Measures without a general reference: what to say instead, and the passage for it.
_NO_STANDARD = {
    "awakenings": (("夜里醒几次算正常，并没有统一的标准，更要看醒了能不能很快再睡着、白天困不困。", "There's no set number that counts as normal; getting back to sleep easily and feeling okay during the day matter more."), "H8:NightWaking"),
    "sleep_onset": (("几点睡没有统一的标准，每天时间差不多更重要。", "There's no single right time to fall asleep; keeping it consistent matters more."), "H2:Schedule"),
    "wake_time": (("几点醒没有统一的标准，每天时间差不多更重要。", "There's no single right time to wake up; keeping it consistent matters more."), "H2:Schedule"),
    # Only reached when no age, or one outside the sources, is on record.
    "duration": (("一般建议是给18到60岁成年人的，这里没有适用的年龄，我就不拿它来评判了。", "The general advice I have is for ages 18 to 60, and I don't have an age in that range here, so I won't judge it against that."), "H1:AdultDuration"),
    "awake": (("清醒时长的参考范围跟年龄有关，这里没有适用的年龄，我就不拿它来评判了。", "The reference range for time awake depends on age, and I don't have one that fits here, so I won't judge it against that."), "H12:AwakeTime"),
    "light": (("浅睡没有可靠的通用范围可以对照。", "I don't have a reliable general range for light sleep."), "H12:StageLimits"),
}


def reference_position(measure, value, age):
    """"typical", "low", "high" against a sourced reference, or None."""
    if type(age) is not int or not 18 <= age <= 60:
        return None
    if measure == "duration":
        return "low" if value < RECOMMENDED_SLEEP else "typical"
    if measure == "awake" and age >= 20:
        return "high" if value > awake_limit(age) else "typical"
    return None


def awake_limit(age):
    return next(limit for oldest, limit in AWAKE_LIMITS if age <= oldest)


def assess(measure, record, language, *, subject=None):
    """(text, citations, own-night details) for one judged measure, or None."""
    zh, person = language == "Chinese", who(subject, language)
    period, rows = record.get("period") or {}, (record.get("daily_records") or {}).get("current") or []
    one_night = period.get("start_date") == period.get("end_date")
    if one_night:
        day = period.get("start_date")
        row = next((r for r in rows if r["record_date"] == day), None)
        value = _read(measure, row) if row else None
        label = night_label(day, language, record.get("as_of_date")) if day else ""
    else:
        stats = record["current"].get(_WEEK_MEANS.get(measure, ""))
        value = None if stats is None else _number(measure, stats)
        if measure == "light" and record["current"].get("mean_light_sleep_min") is not None:
            detailed = [row for row in rows if _read("light", row) is not None]
            value = 100 * sum(row["light_sleep_min"] for row in detailed) / sum(row["sleep_min"] for row in detailed)
        span = friendly_range(period["start_date"], period["end_date"], language)
        label = f"{span}这段时间" if zh else f"Over {span}"
    if value is None:
        return None
    place = reference_position(measure, value, record.get("profile_age"))
    own = own_nights(measure, day, value, record) if one_night else None
    shown, about = _show(measure, value, language), "" if one_night else ("平均" if zh else " on average")
    if zh:
        fact = {"duration": f"{person}{about}睡了{shown}", "awakenings": f"{person}{about}中途醒了{shown}" if value else f"{person}中途没有醒来的记录",
                "awake": f"{person}{about}中途共清醒{shown}", "light": f"{subject + '的' if subject else ''}浅睡占{shown}",
                "sleep_onset": f"{person}{about}在{shown}睡着", "wake_time": f"{person}{about}在{shown}醒来"}[measure]
    else:
        be = "was" if subject else "were"
        fact = {"duration": f"{person} slept {shown}{about}", "awakenings": f"{person} woke {shown} during the night{about}" if value else f"{person} had no recorded awakenings",
                "awake": f"{person} {be} awake for {shown} in total{about}", "light": f"{person} got {shown} light sleep",
                "sleep_onset": f"{person} fell asleep at {shown}{about}", "wake_time": f"{person} woke up at {shown}{about}"}[measure]
    cite, lines = [], []
    if place is None and own is None:
        # A whole week, or too few nights to compare: lead with what matters.
        (note_zh, note_en), source = _NO_STANDARD.get(measure, ((None, None), None))
        if not source:
            return None
        return (f"{note_zh}[{source}]{label}，{fact}。" if zh else f"{note_en}[{source}] {label}, {fact}."), [source], None
    if place:
        if measure == "duration":
            verdict = ({"typical": "这个时长不算少。", "low": "有点短。"} if zh else
                       {"typical": "That's a reasonable amount of sleep.", "low": "That's on the short side."})[place]
            basis = ("一般建议成年人每天至少睡7小时。[H1:AdultDuration]" if zh else "The general advice for adults is at least 7 hours a day.[H1:AdultDuration]")
            if place == "low":
                basis += "这里没有记录午睡。" if zh else " Naps aren't in these records."
            cite.append("H1:AdultDuration")
        else:
            limit = awake_limit(record["profile_age"])
            verdict = ({"typical": "这不算长。", "high": "比一般人长一些。"} if zh else
                       {"typical": "That's within what's common.", "high": "That's longer than for most people."})[place]
            basis = (f"睡眠研究里，差不多年纪的健康成年人大多不超过{limit}分钟。[H12:AwakeTime]" if zh else
                     f"In sleep studies, most healthy adults around that age stay under about {limit} minutes a night.[H12:AwakeTime]")
            cite.append("H12:AwakeTime")
        lines = [verdict, f"{label}，{fact}。" if zh else f"{label}, {fact}.", basis]
    if own:
        bound = (lambda number: f"{number:g}") if measure == "awakenings" and not zh else (lambda number: _show(measure, number, language))
        words, low, high = own_words(measure, own["position"], language), bound(own["lowest"]), bound(own["highest"])
        count = own["other_nights"]
        other = (f"最近另外{count}晚在{low}到{high}之间" if low != high else f"最近另外{count}晚都是{low}") if zh else (
            f"the other {count} recent nights ranged from {low} to {high}{' awakenings' if measure == 'awakenings' else ''}" if low != high else f"the other {count} recent nights were all {low}")
        if lines:
            differs = {"low": "low", "high": "high", "usual": "typical"}[own["position"]] != place
            lines.append(f"{'不过' if differs else ''}跟{subject or '你'}自己比，{words}：{other}。" if zh else f"For {person}, it's {words}{', though' if differs else ''}: {other}.")
        else:
            lines = ([f"对{person}来说，{words}。", f"{label}，{fact}；{other}。"] if zh else [f"For {person}, that's {words}.", f"{label}, {fact}; {other}."])
            note, source = _NO_STANDARD[measure]
            lines.append((note[0] if zh else note[1]) + f"[{source}]")
            cite.append(source)
            return ("" if zh else " ").join(lines), cite, own
    if place == "typical":
        feels = "feels" if subject else "feel"
        lines.append(f"{person}白天精不精神，比数字更重要。[H1:Quality]" if zh else f"How rested {person} {feels} still matters more than the number.[H1:Quality]")
        cite.append("H1:Quality")
    else:
        lines.append("偶尔这样说明不了什么；如果经常如此，白天也明显受影响，可以问问医生。[H4:WhenToSeekHelp]" if zh else
                     "Now and then that doesn't mean much; if it keeps happening and the days get hard, it's worth asking a doctor.[H4:WhenToSeekHelp]")
        cite.append("H4:WhenToSeekHelp")
    return ("" if zh else " ").join(lines), cite, own


def reading_hints(record):
    """The same readings, in words, for answers the model writes itself.

    Values stay out so the model quotes only the record it looked up.
    Returns (hints, citation ids) for a single night, or (None, ()).
    """
    period = record.get("period") or {}
    day = period.get("start_date")
    row = next((r for r in (record.get("daily_records") or {}).get("current") or [] if r["record_date"] == day), None)
    if day != period.get("end_date") or not row:
        return None, ()
    hints, cites, age = {}, set(), record.get("profile_age")
    for measure in FIELDS:
        value = _read(measure, row)
        if value is None:
            continue
        place = (stage_reference.position(measure, round(value, 1), age) if measure in stage_reference.RANGES
                 else reference_position(measure, value, age))
        own = own_nights(measure, day, value, record)
        hints[measure] = {"compared_with_healthy_adults": place or "no reference available",
                          "compared_with_own_recent_nights": own["position"] if own else "too few nights"}
        if place:
            cites.add({"duration": "H1:AdultDuration", "awake": "H12:AwakeTime"}.get(measure, stage_reference.CITATION))
    return hints, tuple(sorted(cites | {"H1:Quality"}))
