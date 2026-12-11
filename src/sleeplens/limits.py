"""What SleepLens cannot answer, and why, decided before any model call.

Each rule covers a kind of question rather than one wording: a stretch longer
than 14 days, something the records don't contain, a profile that doesn't
exist, an age the references don't cover, or a message with no sleep question.
"""

import re
from dataclasses import dataclass

from sleeplens import own_records

ZH = re.compile(r"[一-鿿]")

# --- Stretches of time -----------------------------------------------------

_EN_NUMBERS = {word: number for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), 1)}
_EN_NUMBERS.update({"a": 1, "thirty": 30, "sixty": 60, "ninety": 90, "couple of": 2, "a couple of": 2})
_EN_COUNT = r"\d{1,4}|" + "|".join(sorted(_EN_NUMBERS, key=len, reverse=True))
_UNIT_DAYS = {"day": 1, "night": 1, "week": 7, "month": 30, "quarter": 90, "year": 365}
_MONTH = (r"(?:january|february|march|april|june|july|august|september|october|november|december|"
          r"jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)")
_REPORT_WORD = r"(?:sleep )?(?:report|summary|overview|recap|average|trend|record|data|sleep)"
_SPAN_EN = re.compile(
    rf"\b(?:the |my |these |those )?(?:last|past|previous|recent|most recent|latest) (?P<n1>{_EN_COUNT})[ -]?(?:full |whole )?(?P<u1>day|night|week|month|year)s?\b|"
    rf"\b(?P<n2>{_EN_COUNT})[ -](?P<u2>day|night|week|month|year)s?(?= (?:sleep )?(?:report|summary|overview|recap|average|trend|records?|data)\b)|"
    rf"(?<=report of )(?P<n3>{_EN_COUNT}) (?P<u3>day|night|week|month|year)s?\b|"
    r"\b(?:the |my )?(?:last|past|previous|this|whole|entire) (?P<u4>month|quarter|year)\b|"
    rf"\b(?:in|during|for|since|throughout|over) {_MONTH}\b(?!\.?\s*\d)|\b{_MONTH}(?:'s|’s)? (?={_REPORT_WORD}\b)|"
    rf"\b(?P<adj>monthly|yearly|annual)(?= {_REPORT_WORD}\b)", re.I)
_ZH_COUNT = r"\d{1,4}|[一二两三四五六七八九十]{1,3}|半"
_SPAN_ZH = re.compile(
    rf"(?:最近|过去|近|前|这|上)(?:的)?(?P<n1>{_ZH_COUNT})(?:个)?(?:整)?(?P<u1>天|晚|日|夜|周|星期|礼拜|月|年)(?!前)|"
    rf"(?<![\d第月])(?P<n2>{_ZH_COUNT})(?:个)?(?P<u2>天|晚|周|星期|礼拜|月|年)(?:以来|内|里)?(?=(?:的)?(?:平均)?(?:睡眠)?(?:报告|总结|汇总|概况|小结|平均|趋势|记录|数据|睡眠))|"
    r"(?:上个?|这个?|本|整个?|最近一个?)(?P<u3>月)(?!\s*\d)|(?P<u4>今年|去年|全年|整年)|"
    r"(?<![\d个])(?:\d{1,2}|[一二三四五六七八九十]{1,2})月(?:份)?(?!\s*[\d一二三四五六七八九十])(?=.{0,8}(?:睡|记录|数据|报告|总结))|(?P<adj>月报|年报|月度|年度)(?:报告|总结)?", re.I)
_ZH_DIGITS = {c: n for n, c in enumerate("一二三四五六七八九", 1)} | {"两": 2}
_ZH_UNIT = {"天": 1, "晚": 1, "日": 1, "夜": 1, "周": 7, "星期": 7, "礼拜": 7, "月": 30, "年": 365}
# "I haven't slept well for the last 3 months, what can I do?" tells a story;
# only a request to see or count records is fitted to a stretch of dates.
_WANTS_RECORDS = re.compile(
    r"\b(?:show|see|view|list|report|summar\w+|overview|recap|average|trend|records?|data|compar\w+|which night|did i|have i|is my|are my|am i|"
    r"how (?:did|was|were|has|have|much|long|many|well|often|is|am)|what (?:was|is|were|are|about)|what's)\b|"
    r"看|查|列|多久|多少|几次|几点|怎么样|如何|咋样|比较|对比|报告|总结|汇总|概况|小结|平均|趋势|记录|数据|月报|年报|哪[天晚]", re.I)
_FILLER = re.compile(
    r"(?:\b(?:and|so|ok|okay|please|what about|how about|for|from|the|my|me|give|i want|sleep|of|over|in|now|then|also)\b|那|呢|的|请|我|睡眠|还有|给|要|[\W_])+", re.I)


def _zh_number(raw):
    if raw.isdigit():
        return int(raw)
    if raw == "半":
        return .5
    tens, mark, ones = raw.rpartition("十")
    return (_ZH_DIGITS.get(tens, 1) * 10 if mark else 0) + (_ZH_DIGITS.get(ones, 0) if ones else 0)


@dataclass(frozen=True)
class Span:
    asked_days: int
    nights: int  # What is looked up instead: 7 or 14.
    question: str  # The question with the supported stretch written in.


def span_request(question):
    """A stretch of records other than 1, 7 or 14 days, fitted to one that works."""
    if not isinstance(question, str) or len(question) > 400:
        return None
    zh = bool(ZH.search(question))
    match = (_SPAN_ZH if zh else _SPAN_EN).search(question)
    if not match:
        return None
    rest = question[:match.start()] + " " + question[match.end():]
    if not _WANTS_RECORDS.search(question) and not _FILLER.fullmatch(rest):
        return None
    found = match.groupdict()
    number = next((found[key] for key in ("n1", "n2", "n3") if found.get(key)), None)
    unit = next((found[key] for key in ("u1", "u2", "u3", "u4") if found.get(key)), None)
    if zh:
        size = _ZH_UNIT.get(unit, 365 if unit or (found["adj"] or "").startswith("年") else 30)
        days = size * (_zh_number(number) if number else 1)
    else:
        size = _UNIT_DAYS.get((unit or "").lower(), 30 if (found["adj"] or "").lower() in {"", "monthly"} else 365)
        days = size * (int(number) if number and number.isdigit() else _EN_NUMBERS.get((number or "a").lower(), 1))
    if days <= 1:
        return None
    if days in {7, 14} and found.get("n1") and not re.fullmatch(r"night|晚|夜", unit or "", re.I):
        return None  # Already understood as it stands.
    nights = 7 if days <= 7 else 14
    wording = f"最近{nights}天" if zh else f"last {nights} days"
    if not zh:
        before = question[:match.start()]
        lead = match.group().split(" ")[0].lower()
        if lead in {"in", "during", "for", "since", "throughout", "over"}:
            wording = "over the " + wording
        elif lead in {"the", "my", "these", "those"}:
            wording = "the " + wording
        elif not re.search(r"\b(?:the|my|these|those)\s+$", before, re.I):
            wording = "the " + wording
        if found.get("adj") or found.get("n2") or re.match(_MONTH, match.group(), re.I):
            wording = f"last {nights} days"
    if zh and found.get("adj"):
        wording += "的报告"
    elif not zh and match.group().endswith(" "):
        wording += " "
    text = question[:match.start()] + wording + question[match.end():]
    # "Compare this month with last month": one supported window is enough.
    text = (_SPAN_ZH if zh else _SPAN_EN).sub(lambda m: m.group() if str(nights) in m.group() else ("前一周" if zh else "the previous week"), text)
    return Span(int(days), nights, text)


def span_note(span, nights, language):
    """One sentence saying how much the answer covers, and why. The answer itself gives the dates."""
    if span.asked_days == nights:
        return ""
    if span.asked_days > 14:
        return (f"我一次最多能看14天，所以下面用的是最近{nights}天。" if language == "Chinese" else
                f"14 days is the most I can look at in one go, so this uses the most recent {nights}.")
    return (f"我一次可以看1天、7天或14天，所以下面用的是最近{nights}天。" if language == "Chinese" else
            f"I can look at 1, 7 or 14 days at a time, so this uses the most recent {nights}.")


# --- Things the records don't contain --------------------------------------

_UNRECORDED = (
    (r"heart[- ]?rates?|\bhrv\b|\bpulse\b|\bbpm\b|heart beat|heartbeat|心率|心跳|脉搏", "心率", "heart rate"),
    (r"blood oxygen|oxygen (?:level|saturation)|\bspo2\b|血氧", "血氧", "blood oxygen"),
    (r"(?:breathing|respiratory|respiration) rate|呼吸(?:频率|率|次数)", "呼吸频率", "breathing rate"),
    (r"\bsnor(?:e|es|ed|ing)\b|打鼾|打呼|呼噜", "打鼾", "snoring"),
    (r"\bnap(?:s|ped|ping)?\b|午睡|小睡|午觉|打盹", "小睡", "naps"),
    (r"\bdream(?:s|ed|t|ing)?\b|\bnightmares?\b|做.{0,3}梦|噩梦|我的?梦|梦到|梦见", "梦", "dreams"),
    (r"(?:body|skin|wrist) temperature|体温|皮肤温度", "体温", "body temperature"),
    (r"(?:room|bedroom) temperature|\bhumidity\b|室温|房间温度|湿度", "房间环境", "room conditions"),
    (r"\bnoise level|\bhow (?:noisy|loud)\b|噪音|噪声", "噪音", "noise"),
    (r"blood pressure|血压", "血压", "blood pressure"),
    (r"blood (?:sugar|glucose)|血糖", "血糖", "blood sugar"),
    (r"\bstep count\b|\bhow many steps\b|\bmy steps\b|步数|走了(?:多少|几)步", "步数", "steps"),
    (r"\bcalories\b|卡路里|热量消耗", "热量", "calories"),
    (r"stress (?:level|score)s?|\bhow stressed\b|压力(?:值|指数|水平|有多大)", "压力", "stress levels"),
    (r"(?:sleep|readiness|recovery|energy) score|睡眠(?:评分|得分|分数|打分)|身体电量", "睡眠评分", "a sleep score"),
    (r"sleep efficiency|睡眠效率", "睡眠效率", "sleep efficiency"),
    (r"\bp0[1-4]\b.*\b(?:weigh(?:s|t|ed)?|exercis\w+|activity|work(?:s|ed)? out)\b|\b(?:weigh(?:s|t)?|exercises?|activity)\b.*\bp0[1-4]\b|p0[1-4].*(?:体重|多重|运动|锻炼)|(?:体重|运动量).*p0[1-4]", "体重和运动", "weight or exercise"),
    (r"\btoss(?:ed|ing)?\b.{0,5}\bturn|\b(?:body )?movements?\b|sleep(?:ing)? position|翻身|体动|睡姿", "翻身和睡姿", "movement or sleep position"),
)
# Advice and general knowledge about the same thing are different questions.
_GENERAL = re.compile(
    r"\b(?:should|ought|good|bad|okay|ok|safe|healthy|affect\w*|caus\w*|because|help\w*|reduce|stop|lower|prevent|improve|mean|means|why|impact|influence|will|would|hurt|harm|ruin|do (?:for|to)|recommend\w*|advice|worry|worried|best|ideal|people|adults?)\b|"
    r"\bcan (?:i|you|a|an)\b(?! (?:see|show|tell|check|look|find))|\bis (?:a |an )?(?:nap|snor|dream)|"
    r"该|建议|怎么办|影响|导致|引起|因为|可以(?!看|查|告诉)|好吗|好不好|有害|有好处|为什么|为啥|什么意思|改善|减少|避免|一般|通常|人们", re.I)
_LOOKUP = re.compile(
    r"\b(?:what|how|did|do|does|was|were|is|are|show|tell|give|check|see|look|any|which|when)\b|[?？]|多少|几|吗|呢|看|查|有没有|是不是|怎么样|如何|告诉我|显示", re.I)
_OF_MINE = re.compile(
    r"\bmy\b|\bi\b|\bme\b|(?<![a-z0-9])p0[1-4](?!\d)|\blast (?:night|week)\b|\byesterday\b|\btoday\b|\bthis week\b|\brecords?\b|"
    r"我|昨|前晚|今天|这周|本周|上周|那晚|记录|数据", re.I)


def unrecorded(question):
    """(Chinese name, English name) of a measure asked for that no record has."""
    if not _LOOKUP.search(question) or not _OF_MINE.search(question) or _GENERAL.search(question):
        return None
    return next(((zh, en) for pattern, zh, en in _UNRECORDED if re.search(pattern, question, re.I)), None)


def mentions_unrecorded(question):
    return any(re.search(pattern, question, re.I) for pattern, _, _ in _UNRECORDED)


def unrecorded_reply(names, language, *, alone=True):
    zh, en = names
    if language == "Chinese":
        return f"睡眠记录里没有{zh}这一项，所以这个我答不了。[B1:Fields]" + (
            "能看的有：睡了多久、几点睡着和醒来、醒了几次，还有深睡、浅睡和REM的时长。" if alone else "")
    return f"Your records don't include {en}, so I can't answer that part. [B1:Fields]" if not alone else (
        f"I can't answer that one: the sleep records don't include {en}. [B1:Fields] "
        "What they do have is how long you slept, when you fell asleep and woke up, how often you woke, and your deep, light and REM sleep.")


# --- Profiles and ages -----------------------------------------------------

_NO_PROFILE = re.compile(r"(?<![a-z0-9])p(?!0[123](?!\d))\d{1,3}(?![a-z0-9])", re.I)


def unknown_profile_reply(question, language):
    match = _NO_PROFILE.search(question)
    if not match:
        return None
    name, mine = match.group().upper(), bool(own_records.active())
    if language == "Chinese":
        return f"没有{name}这个档案，所以没有数据可看。目前有P01、P02、P03和P04四个示例档案" + ("，还有你自己填的记录。" if mine else "。") + "你想看哪一个？"
    return (f"There's no profile called {name}, so I have no data for it. The sample profiles are P01 to P04"
            + (", plus the records you entered yourself" if mine else "") + ". Which one would you like?")


_AGE = re.compile(
    r"\b(?:i'm|i am|i turned|he's|she's|he is|she is|aged?|at age|(?:mom|mum|mother|dad|father|nan|gran\w*|aunt|uncle|friend|wife|husband|partner|parents?|son|daughter|brother|sister) (?:is|are)) (?:age |aged )?"
    r"(\d{2,3})\b(?!\s*(?:%|:|\.\d|/|-?\s*(?:min|hour|hr|h\b|day|night|week|month|percent|pm|am|times|kg|lb|cm)))|"
    r"\b(\d{1,3})[- ]?(?:years?[- ]old|yo\b|y/o)|(\d{1,3})\s*岁", re.I)
_OLDER = re.compile(r"\b(?:over|above|older than) (?:60|65|70|75|80)\b|\b(?:elderly|older adults?|seniors?|retirees?)\b|老年人|老人|(?:60|六十|65|70|七十)多?岁?以上", re.I)
_AMOUNT = re.compile(
    r"\b(?:enough|normal|typical|healthy|too (?:little|much|few|many)|how (?:much|many|long)|okay|ok|need|should|average|range|good)\b|够|正常|多少|多久|几个?小时|太少|太多|偏|应该|需要|达标|标准", re.I)


def beyond_reference_age(question):
    """The question judges an amount of sleep for someone under 18 or over 60."""
    ages = [int(next(value for value in match.groups() if value)) for match in _AGE.finditer(question)]
    return bool(_AMOUNT.search(question) and (any(0 < age < 18 or 60 < age <= 120 for age in ages) or _OLDER.search(question)))


def age_reply(language):
    return ("这个我没法判断够不够、正不正常：我手上的参考范围只适用于18到60岁的成年人，硬套过来不合适。可以问问医生多少算合适；睡了多久、醒了几次这些记录，我照样能查。" if language == "Chinese" else
            "I can't judge that one: my reference ranges only cover adults aged 18 to 60, and it wouldn't be right to stretch them. "
            "A doctor can say what's suitable. I can still look up the numbers, like how long you slept or how often you woke.")


# answer_validation statuses of replies that only explain a limit. Nothing may
# replace them with figures that don't answer the question.
LIMIT_STATUSES = frozenset({"unknown_profile", "age_outside_references", "not_in_records", "stage_definition", "glossary", "about_you"})


# --- Nothing to go on ------------------------------------------------------

_ABOUT_SLEEP = re.compile(
    r"sle(?:ep|pt)|\b(?:bed|bedtime|night|nights|nap|naps|dream\w*|awake\w*|wak\w+|woke|rem|insomnia|tired\w*|fatigue|rest\w*|snor\w*|doze|drowsy|pillow|mattress|"
    r"caffeine|coffee|tea|alcohol|melatonin|stress\w*|anxi\w+|health\w*|doctor|record\w*|data|average|metric\w*|week|today|yesterday|p0\d|energy|relax\w*|routine|circadian|jet ?lag|shift|light|screen\w*|exercise)\b|"
    r"睡|眠|醒|梦|困|累|床|枕|夜|晚|觉|打呼|打鼾|咖啡|茶|酒|褪黑素|压力|焦虑|健康|医生|记录|数据|平均|指标|周|今天|昨天|报告|总结|作息|放松|运动|屏幕|精神", re.I)


# "Why?" and "what do you mean?" build on the last answer, whatever it was.
_REACTION = re.compile(r"^\W*(?:(?:but|so|and|ok|okay|wait)\W+)?(?:why|how come|how so|huh|what|really|what do you mean|meaning|explain|go on|and|为什么|为啥|什么意思|啥意思|怎么说|真的吗?|然后呢?|所以呢?)\W*$", re.I)


def off_topic(question, plan):
    """No sleep, record or health wording, and no earlier answer it builds on."""
    return plan.task == "conversation" and not plan.followup and not _ABOUT_SLEEP.search(question) and not _REACTION.search(question)
