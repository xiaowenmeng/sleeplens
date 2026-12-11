"""Does the reply answer the question that was asked?

Every number can be right and the reply still miss the point: "Was it because I
drank coffee?" answered with a list of sleep stages. This module

- recognizes questions about a cause, in any wording, and the factor named;
- checks what the question takes for granted ("I slept less") against the record;
- checks that a reply contains the kind of content its question needs;
- writes the fallback for cause and "how was it?" questions, so a failed model
  answer never turns into a bare list of data.

All of it is local pattern matching: no extra model call, no noticeable delay.
"""

import re

from sleeplens import sensitive
from sleeplens.judgment import _read, _show, own_nights, reference_position
from sleeplens.presentation import comparison_answer, friendly_range, night_label, sleep_length, who


SUMMARY_TOKEN = "{{sleep_summary}}"

# name -> (pattern, (Chinese, English) name, sourced sentence, citation)
FACTORS = {
    "caffeine": (r"咖啡|奶茶|浓茶|喝茶|能量饮料|\b(?:coffee|caffeine|espresso|latte|tea|energy drinks?|cola|matcha)\b", ("咖啡因", "caffeine"),
                 ("咖啡因对睡眠的影响可以长达8小时，所以有这个可能，尤其是下午以后喝的。", "Caffeine can interfere with sleep for up to eight hours, so it's possible, especially if you had it in the afternoon or later."), "H2:Caffeine"),
    "alcohol": (r"喝酒|喝了酒|酒精|红酒|啤酒|白酒|\b(?:alcohol|wine|beer|(?:few|some|couple of|two|three) drinks|drunk|hangover|hungover|cocktails?|whisky|vodka)\b", ("喝酒", "alcohol"),
                ("一般不建议睡前喝酒，所以有这个可能。", "Alcohol before bed is generally best avoided for sleep, so it's possible."), "H2:Caffeine"),
    "meal": (r"晚饭|夜宵|吃(?:得)?太(?:多|饱|晚)|大餐|\b(?:dinner|meal|ate|eating|food|snacks?|supper)\b", ("吃得晚或吃得多", "a late or heavy meal"),
             ("一般不建议睡前吃得太多，所以有这个可能。", "Heavy late meals are generally best avoided before sleep, so it's possible."), "H2:Caffeine"),
    "screens": (r"手机|屏幕|刷视频|电脑|平板|游戏|追剧|\b(?:phone|screens?|screen time|laptop|tablet|tiktok|netflix|gaming|tv|scrolling)\b", ("睡前看屏幕", "screen time"),
                ("晚上的亮光会让人更难入睡，所以有这个可能。", "Bright light late in the evening can make it harder to fall asleep, so it's possible."), "H7:EveningLight"),
    "exercise": (r"运动|健身|跑步|锻炼|\b(?:exercise|workout|gym|running|run|training)\b", ("运动", "exercise"),
                 ("一般建议睡前一小时避免剧烈运动，所以如果是睡前练的，有这个可能。", "Intense exercise in the hour before bed is generally best avoided, so it's possible if it was that late."), "H2:WindDown"),
    "nap": (r"午睡|小睡|打盹|\bnap(?:s|ped|ping)?\b", ("午睡", "a nap"),
            ("午睡太长或太晚，可能会让晚上更难入睡，所以有这个可能。", "Long or late naps can make it harder to fall asleep, so it's possible."), "H2:Naps"),
    "stress": (r"压力|焦虑|紧张|心事|烦恼|\b(?:stress(?:ed|ful)?|anxiety|anxious|worr(?:y|ied|ying)|nervous|exam|deadline)\b", ("压力", "stress"), None, None),
}
_CAUSAL = (r"为什么|为啥|怎么会|怎么回事|原因|因为|由于|导致|造成|引起|害(?:的|得)|搞(?:的|得)|的缘故|跟.{0,10}有(?:没有)?关|影响(?:了|到)|"
           r"\bwhy\b|\bhow come\b|\bbecause\b|\bdue to\b|\bcaus(?:e|ed|es|ing)\b|\breasons?\b|\bblame\b|\bfault\b|\bthanks to\b|\bbehind\b|"
           r"\b(?:affect|hurt|ruin|disrupt|wreck|spoil)(?:ed|s|ing)?\b|\bmess(?:ed)? (?:up|with)\b|\b(?:kept|keeping) me\b|\bmade me\b|\bhave (?:anything )?to do with\b|\bis it the\b|\bwas it (?:the |my |from |that )?")


def named_factors(text):
    return [name for name, (pattern, *_) in FACTORS.items() if re.search(pattern, text, re.I)]


def asks_cause(text, *, past_night=False):
    """Is this about what caused the user's own night, rather than sleep in general?"""
    if not re.search(_CAUSAL, text, re.I):
        return False
    if re.search(r"\bwas it\b", text, re.I) and not re.search(r"\bwas it (?:definitely |really |just |maybe |probably )?(?:because|due|the |my |from )", text, re.I) and not re.search(r"因为|\bwhy\b|\bcaus", text, re.I):
        return False  # "How was it?" asks about the night, not its cause.
    if re.search(r"\b(?:will|would|going to)\b|会不会|明天|今晚", text, re.I) and not past_night:
        return False  # Planning ahead is advice.
    own = past_night or re.search(r"我|昨晚|那晚|这晚|\b(?:i|my|me|last night)\b", text, re.I) or re.search(r"\bwas it\b", text, re.I)
    return bool(own)


# --- what the question takes for granted -----------------------------------
_PREMISES = (
    ("duration", "low", r"睡得?(?:很|更|比较|这么|那么|有点|太)?(?:少|短)|没睡多久|\b(?:slept|sleep|sleeping|got) (?:so |much |a lot |way |too )?(?:less|little|short)\b|\bshort night\b|\bso little sleep\b"),
    ("duration", "high", r"睡得?(?:很|更|比较|这么|那么|有点|太)?(?:多|久|长)|\b(?:slept|sleep) (?:so |much |a lot |way |too )?(?:more|long|longer)\b|\boverslept\b"),
    ("awakenings", "high", r"醒了?(?:很多|好多|好几|这么多|那么多|无数)次|一直醒|老是醒|\bwoke up (?:a lot|so (?:often|much|many)|constantly|all the time|many times)\b|\bkept waking\b"),
    ("sleep_onset", "high", r"(?:睡|入睡)(?:得)?(?:很|这么|那么|太|有点)?晚|\bfell asleep (?:so |too |really )?late\b|\bwent to (?:sleep|bed) (?:so |too |really )?late\b"),
)


def mistaken_premise(question, record):
    """What the user assumes about one night that their record does not show.

    Returns {"measure", "assumed", "value", "own"} or None. Comparisons with a
    named period ("less than last week") are answered by the comparison itself.
    """
    period = (record or {}).get("period") or {}
    day = period.get("start_date")
    if not day or day != period.get("end_date") or re.search(r"\bthan (?:last|the) |比上周|比前", question, re.I):
        return None
    row = next((r for r in (record.get("daily_records") or {}).get("current") or [] if r["record_date"] == day), None)
    for measure, assumed, pattern in _PREMISES:
        if not row or not re.search(pattern, question, re.I):
            continue
        value = _read(measure, row)
        own = own_nights(measure, day, value, record) if value is not None else None
        general = reference_position(measure, value, record.get("profile_age")) if value is not None else None
        if own and own["position"] != assumed and general != assumed:
            return {"measure": measure, "assumed": assumed, "value": value, "own": own}
    return None


def premise_sentence(premise, record, language, subject=None):
    zh, person = language == "Chinese", who(subject, language)
    label = night_label(record["period"]["start_date"], language, record.get("as_of_date"))
    measure, own = premise["measure"], premise["own"]
    value, low, high = (_show(measure, number, language) for number in (premise["value"], own["lowest"], own["highest"]))
    if measure == "awakenings" and not zh:
        low, high = f"{own['lowest']:g}", f"{own['highest']:g} times"
    said = {("duration", "low"): ("不算睡得少", "wasn't actually a short night"), ("duration", "high"): ("不算睡得久", "wasn't actually a long night"),
            ("awakenings", "high"): ("醒的次数不算多", "didn't have more awakenings than usual"), ("sleep_onset", "high"): ("睡得不算晚", "wasn't actually a late night")}[measure, premise["assumed"]]
    fact = {"duration": (f"{person}睡了{value}", f"{person} slept {value}"), "awakenings": (f"{person}中途醒了{value}", f"{person} woke {value}"),
            "sleep_onset": (f"{person}在{value}睡着", f"{person} fell asleep at {value}")}[measure]
    if zh:
        return f"从记录看，{label}其实{said[0]}：{fact[0]}，最近另外{own['other_nights']}晚在{low}到{high}之间。"
    lead = label[0].lower() + label[1:]
    return f"By the record, {lead.removeprefix('on ')} {said[1]}: {fact[1]}, and the other {own['other_nights']} recent nights ranged from {low} to {high}."


# --- does the reply fit the question? --------------------------------------
_HAS = {
    "cause": r"因为|由于|导致|造成|引起|原因|可能|也许|或许|说不准|看不出|不能证明|证明不了|说明不了|有关|影响|不一定|判断不了|"
             r"\b(?:because|due to|caus\w+|reasons?|possib\w+|may|might|could|likely|perhaps|affect\w*|factor\w*|prove\w*|explain\w*|linked|can't (?:say|tell|know|show)|cannot (?:say|tell|show))\b",
    "comparison": r"多|少|一样|差不多|没有差|长|短|比|\b(?:more|less|fewer|longer|shorter|same|similar|close|difference|compare\w*|steady|up|down|better|worse|higher|lower)\b",
    "advice": r"可以|先|试|尽量|建议|别|避免|固定|保持|不妨|\b(?:try|keep|start|aim|avoid|cut|set|get|go|make|stick|limit|move|turn|put|wait|skip|swap|consider|begin|focus|work on|worth|first step|help(?:s|ful)?|biggest (?:win|difference)|matters? most|best bet)\b|有帮助|有用|入手",
    "verdict": r"好|差|短|长|够|安稳|踏实|完整|断断续续|正常|常见|平时|还行|不错|偏|算|稳|一般|糟|说不准|"
               r"\b(?:well|good|solid|calm\w*|full|short|long|settled|broken|rough|fine|poor|normal|typical\w*|usual|enough|steady|restless|quiet|decent|bad|badly|okay|ok|great|reasonable|light|heavy|not|no|yes|looks|looked|seems?|wrong|unusual\w*|odd|barely|mostly|stands? out|can't say|hard to say)\b(?! help)",
}
_METRIC_WORDS = {
    "awakenings": r"醒|\b(?:woke|wake|waking|awaken\w*)\b", "awake": r"清醒|醒着|\bawake\b", "sleep_onset": r"睡着|入睡|\b(?:asleep|onset|dozed|drifted)\b",
    "wake_time": r"醒来|醒|\b(?:woke|wake|waking|up at)\b", "deep": r"深睡|\bdeep\b", "light": r"浅睡|\blight\b", "rem": r"REM|快速眼动|rem",
    "mean": r"小时|分钟|\b(?:hours?|minutes?|mins?|h)\b",
}


# What is left of a bare list of data once these are removed: nothing.
_DATA_WORDS = re.compile(
    r"\d+(?:[.:]\d+)*|%|"
    r"\b(?:you|your|they|their|it|i|p0[1-5]|was|were|is|are|had|have|has|got|get|slept|sleep|sleeping|asleep|fell|woke|wake|waking|up|awake|awakenings?|"
    r"once|twice|times?|during|the|a|an|night|last|on|ending|in|at|for|and|of|that|this|included|including|total|totals?|minutes?|mins?|hours?|h|deep|light|rem|"
    r"stages?|evening|morning|before|from|to|with|records?|recorded|shows?|duration|onset|final|between|about|average|averaged|over|per|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|here|"
    r"one|two|three|four|five|six|seven|eight|nine|ten)\b|"
    r"醒来|入睡|睡着|睡了|睡眠|时长|时间|中途|夜间|夜醒|清醒|深睡|浅睡|快速眼动|记录|昨晚|这晚|那晚|当晚|前一天|当天|平均|每晚|小时|分钟|其中|一共|总共|合计|"
    r"[年月日次共约的了你在是为和，。、；：（）]", re.I)


def is_bare_data(prose):
    """True for a list of values with no statement about them."""
    return bool(re.search(r"\d", prose)) and not re.search(r"[a-z\u4e00-\u9fff]{2,}", _DATA_WORDS.sub(" ", prose.lower()))


def relevance_problem(question, plan, text, record, language):
    """A repair instruction when the reply misses the question, or None."""
    if sensitive.unsafe_advice(text):
        return sensitive.UNSAFE_ADVICE
    body = re.sub(r"\[[BH]\d+:[A-Za-z0-9_-]+\]", "", text).strip()
    prose = body.replace(SUMMARY_TOKEN, "").strip()
    if not body or re.fullmatch(r"[^。！.!\n]{1,160}[？?]", body):
        return None  # A clarifying question is judged elsewhere.
    from sleeplens.reply_policy import stage_response_scope
    if stage_response_scope(question, plan):
        return None  # The application writes the judgment; this is only the extra part.
    miss = "Does not answer the question: "
    has_data = bool(record and (record.get("current") or {}).get("valid_nights"))
    letters = re.sub(r"P0[1-5]|REM|SleepLens|[^A-Za-z一-鿿]", "", prose)
    if len(letters) >= 20:
        chinese = len(re.findall(r"[一-鿿]", letters)) / len(letters)
        if (language == "Chinese" and chinese < .2) or (language == "English" and chinese > .5):
            return miss + f"reply in {language}."
    if plan.profile_id:
        other = set(re.findall(r"P0[1-5]", prose)) - {plan.profile_id} - {name.upper() for name in re.findall(r"p0[1-5]", question, re.I)}
        if other:
            return miss + f"it talks about {sorted(other)[0]}, but the question is about {plan.profile_id}."
    if plan.causality_question:
        if not re.search(_HAS["cause"], prose, re.I):
            return miss + "the user asks about a cause. Say first whether the record can show it, then what is possible and why."
        missing = [name for name in named_factors(question) if not re.search(FACTORS[name][0] + "|" + "|".join(FACTORS[name][1]), prose, re.I)]
        if missing:
            return miss + f"the user asks about {FACTORS[missing[0]][1][1]}; address it directly."
        premise = mistaken_premise(question, record) if record else None
        if premise and not re.search(r"其实|并不|不算|没有(?:比|少|多)|跟平时|平时|反而|\b(?:actually|usual|wasn't|didn't|isn't|not (?:a |an )?(?:less|short|long|late|unusual\w*)|in fact|similar|typical|normal)\b", prose, re.I):
            return miss + "the question assumes something the record does not show. Gently correct it. " + premise_sentence(premise, record, "English")
    elif plan.wants_improvement and plan.task in {"health", "combined"}:
        if not re.search(_HAS["advice"], prose, re.I):
            return miss + "the user asks what to do. Give one concrete thing to try."
    elif plan.task in {"records", "combined"} and "comparison" in plan.metrics and plan.compare_previous is not False:
        if SUMMARY_TOKEN not in body and not re.search(_HAS["comparison"], prose, re.I):
            return miss + "say whether it was more, less or about the same."
    elif has_data and plan.task == "combined" and (plan.sleep_overview or plan.personal_assessment or plan.wants_analysis or not plan.topics or set(plan.topics) & {"quality", "duration"}):
        says_nothing = not re.search(r"\d|[一二两三四五六七八九十]", prose) and not re.search(_HAS["verdict"], prose, re.I)
        if not prose or is_bare_data(prose) or says_nothing:
            return miss + "give an overall read in words first, then the values that support it. A list of data is not an answer."
    if (has_data and plan.sleep_overview and SUMMARY_TOKEN not in body and len(prose) < 60
            and not re.search(r"\d|[一二两三四五六七八九十]|\b(?:once|twice|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.sub(r"P0[1-5]", "", prose), re.I)):
        return miss + "support that verdict with one or two values from the record."
    if has_data and plan.task == "records" and SUMMARY_TOKEN not in body:
        missing = [metric for metric in plan.metrics if metric in _METRIC_WORDS and not re.search(_METRIC_WORDS[metric], prose, re.I)]
        if missing:
            return miss + f"the user also asked for {missing[0].replace('_', ' ')}."
    return None


# --- fallbacks that still answer -------------------------------------------
def _factor_name(name, question, language):
    """The user's own word where that is clearer than the general term."""
    zh = language == "Chinese"
    if name == "caffeine" and re.search(r"咖啡|\bcoffee\b", question, re.I):
        return "咖啡" if zh else "coffee"
    return FACTORS[name][1][0 if zh else 1]


def cause_reply(question, record, language, *, subject=None):
    """(text, citations) for a cause question, without the model."""
    zh, gap = language == "Chinese", "" if language == "Chinese" else " "
    factors, cites, lines = named_factors(question), [], []
    joined = ("、" if zh else " or ").join(_factor_name(name, question, language) for name in factors)
    premise = mistaken_premise(question, record)
    if premise:
        # Nothing happened that needs explaining, so say that first.
        lines.append(premise_sentence(premise, record, language, subject))
        lines.append((f"所以记录里没有什么需要用{joined}来解释的。" if zh else f"So there's nothing here that {joined} would need to explain.") if factors else
                     ("所以记录里看不出有什么异样需要解释。" if zh else "So the record doesn't show anything that needs explaining."))
    else:
        lines.append((f"光看记录，没办法确定是不是{joined}造成的。" if zh else f"The record can't show whether {joined} was the cause.") if factors else
                     ("光看记录，还说不准是什么原因。" if zh else "The record can't show what caused it."))
        overview = overview_reply(record, language, subject=subject)
        if overview:
            lines.append(overview[0])
    for name in factors:
        sentence, source = FACTORS[name][2:]
        if not sentence:
            label = _factor_name(name, question, language)
            lines.append(f"{label}对某一晚的具体影响，我手上没有可靠的资料。" if zh else f"I don't have a solid source on how {label} affects a single night.")
            continue
        text = sentence[0 if zh else 1]
        if premise:  # Keep the general fact, drop "so it's possible".
            text = re.split(r"，所以|, so it's possible", text)[0]
            text = (f"一般来说，{text}。" if zh else f"In general, though, {text[0].lower()}{text[1:]}.")
        lines.append(text + f"[{source}]")
        cites.append(source)
    if not premise:
        if set(factors) - {"stress"}:
            lines.append("你大概是几点的时候呢？" if zh else "Roughly what time was that?")
        elif not factors:
            lines.append("那晚和平时有什么不一样吗？" if zh else "Was anything different that evening?")
    return gap.join(lines), cites


def overview_reply(record, language, *, subject=None, caveat=False, dated=True):
    """(text, citations) for "how was it?": a read in words, then the key values."""
    zh, person = language == "Chinese", who(subject, language)
    period, stats = record.get("period") or {}, record.get("current") or {}
    one_night = period.get("start_date") == period.get("end_date")
    if one_night:
        row = next((r for r in (record.get("daily_records") or {}).get("current") or [] if r["record_date"] == period.get("start_date")), None)
        if not row or not row.get("sleep_valid"):
            return None
        slept, awake = row.get("sleep_min"), row.get("awake_min")
        label = night_label(period["start_date"], language, record.get("as_of_date"))
    else:
        slept, awake = stats.get("mean_sleep_min"), stats.get("mean_awake_min")
        span = friendly_range(period["start_date"], period["end_date"], language)
        label = f"{span}这段时间" if zh else f"Over {span}"
    if slept is None:
        return None
    if not dated:
        label = ""  # The dates already stand in a title above.
    short, broken = slept < 420, awake is not None and awake >= 45
    thing = ("这晚" if one_night else "这段时间") if zh else ("night" if one_night else "stretch")
    if zh:
        read = f"{thing}{'偏短，中途也醒得比较久' if short and broken else '睡得偏短' if short else '时长够，但中途清醒得比较久' if broken else '看着挺安稳'}。"
        fact = f"{label + '，' if label else ''}{person}{'' if one_night else '平均每晚'}睡了{sleep_length(slept, language)}" + (f"，中途共清醒{int(awake + .5)}分钟" if awake is not None else "") + "。"
    else:
        kind = "short and broken" if short and broken else "short" if short else "long enough but broken" if broken else "settled"
        read = f"It looks like a {kind} {thing}." if kind != "long enough but broken" else f"The {thing} was long enough, but broken."
        be = "was" if subject else "were"
        opening = f"{label}, {person}" if label else person[0].upper() + person[1:]
        fact = (f"{opening} slept {sleep_length(slept, language)}{'' if one_night else ' a night on average'}" +
                (f" and {be} awake for {int(awake + .5)} minute{'' if int(awake + .5) == 1 else 's'} in between" if awake is not None else "") + ".")
    if not caveat:
        return ("" if zh else " ").join((read, fact)), []
    note = (f"不过{person}白天精不精神，记录里看不出来，这一点更重要。[H1:Quality]" if zh else
            f"The record can't show how rested {person} {'feels' if subject else 'feel'}, which matters more.[H1:Quality]")
    change = comparison_answer(record, language, subject=subject)
    return ("" if zh else " ").join(part for part in (read, fact, change, note) if part), ["H1:Quality"]
