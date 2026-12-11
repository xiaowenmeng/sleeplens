"""What was asked, answered and looked up in this conversation.

Questions about the conversation itself ("who was that for?", "what did you
just say?", "which of the two slept longer?") are answered from this ledger, so
they are exact and need no model call. It lives only in the current session and
is cleared with it; nothing is saved between visits.
"""

import re
from dataclasses import dataclass, field

from sleeplens import own_records
from sleeplens.data import OWN_PROFILE_ID
from sleeplens.judgment import _read, _show
from sleeplens.presentation import friendly_date, friendly_range


MAX_ENTRIES = 30
_PROFILE = re.compile(r"(?<![a-z0-9])p0[1-5](?![a-z0-9])", re.I)
# Question wording -> measure. The more specific wording comes first.
_MEASURES = {
    "wake_time": r"醒来(?:的)?(?:时间|时刻)|[醒起](?:得|来得)?(?:更|比较|最)?(?:早|晚)|\bwake-?(?: ?up)? time\b|\b(?:wake|woke)(?: up)? (?:\w+ )?(?:at|earlier|later)\b|\bwhat time .{0,20}\bw(?:ake|oke)\b",
    "sleep_onset": r"入睡|睡着|睡得?(?:更|比较|最)?(?:早|晚)|\b(?:fell|fall|falling) asleep\b|\bsleep onset\b",
    "awakenings": r"夜醒|醒(?:来|了)?(?:的)?(?:次数|几次|得?更?[多少])|\bawakenings?\b|\bwoke\b|\bwake(?:-?ups?)?\b",
    "awake": r"清醒|\bawake\b",
    "deep": r"深睡|\bdeep\b",
    "light": r"浅睡|\blight\b",
    "rem": r"(?<![a-z])rem(?![a-z])|快速眼动",
    "duration": r"睡(?:了|得)?(?:更|比较)?(?:多久|时长|多|久|少|长|短)|睡眠时[长间]|\bslept\b|\bduration\b|\bhow (?:long|much|many hours)\b.{0,20}\bsleep\b",
}
_IT = r"(?:that|this|it|those|these)"
_VALUE = r"(?:number|figure|value|count|result|answer|data|info(?:rmation)?|record|duration|total|time|percentage|awakenings?(?: count)?)"
# "that", "the number", "the awakening count you just gave"
_SAID = r"(?:that|this|it|the) (?:\w+ ){0,3}?" + _VALUE
_YOU_SAID = r"(?:you(?:'ve| have)? (?:just )?(?:gave|given|said|told|showed|shown|mentioned|reported)|(?:did you (?:just )?|you just )(?:give|say|tell|show|mention|report)|are you talking about|(?:do|did) you mean)"
_WHICH = r"(?:whose(?: \w+){0,2}|(?:which|what) (?:profile|person|user|date|day|night|waking date|sleep)(?:(?: and|,) (?:which |what )?(?:profile|person|date|day|night|waking date))?|who)"
_ZH_REF = r"(?:(?:你)?(?:刚才|刚刚|刚|前面|上面|之前)(?:说|给|讲|查|提到)?(?:的|了)?(?:那个|这个)?|你(?:说|给)的(?:那个|这个)?|[那这](?!些)个?)"
_ZH_WHO = r"(?:谁|哪个(?:人|档案|用户)|哪一?[天晚]|什么(?:时候|日期))"
_MORE_EN = r"(?:longer|shorter|more|less|fewer|earlier|later|most|least|longest|shortest|better)"
_END = r"\s*[?？!！.。]*\s*$"

# The first kind that matches wins.
_KINDS = (
    ("first_question", r"我?(?:第一个|最开始|一开始)(?:问|的?问题).{0,6}什么|\bfirst (?:thing|question)\b.{0,12}\bi\b.{0,6}\bask|\bwhat did i ask(?: you)? first\b|\bmy first question\b"),
    ("last_question", r"我(?:刚才|刚刚|刚|上一个|上次)的?(?:问题|问).{0,6}什么|\bwhat did i (?:just )?ask(?: you)?(?: just now| before)?" + _END + r"|\bwhat was my (?:last |previous )?question\b"),
    ("compare", r"(?:这|那)?(?:两个|俩|两人|两位|两晚|两者).{0,14}(?:更|比较|一样)(?:多|少|久|长|短|早|晚|吗)?|(?:谁|哪个(?:人|档案)?)(?:睡|醒|入睡|起|的).{0,8}(?:更|比较)(?:多|少|久|长|短|早|晚)|"
                r"\b(?:which|who) (?:one |profile |person |night )?(?:of (?:the |those |them |these )?(?:two|both|them)\b.{0,30}\b" + _MORE_EN + r"|(?:slept|woke|fell|had|got|was) (?:\w+ ){0,3}?" + _MORE_EN + r")\b|\bcompare (?:those|these|them|the two|both)\b(?: (?:two|nights?|profiles?|people))?" + _END +
                r"|p0[1-5].{0,25}(?:\b(?:or|than|and|vs)\b|和|跟|比|还是).{0,12}p0[1-5](?=.*(?:更|谁))|\b" + _MORE_EN + r"\b.{0,25}p0[1-5].{0,8}\b(?:or|than)\b.{0,4}p0[1-5]|p0[1-5].{0,8}\b(?:or|and)\b.{0,4}p0[1-5].{0,30}\b" + _MORE_EN + r"\b|p0[1-5].{0,25}\b" + _MORE_EN + r" than\b.{0,4}p0[1-5]"),
    ("source", r"(?:" + _ZH_REF + r"|你的?)(?:数字|数据|数值|结果|答案|结论|次数|时长)?.{0,4}(?:哪来|哪里来|从哪|哪儿来|怎么(?:来|得)|来自|(?:有)?什么(?:依据|根据)|依据是?什么)|\bwhere (?:did|do) you (?:get|take|find) (?:" + _IT + "|" + _SAID + r")\b|\bwhere (?:does|did|is|do) (?:" + _SAID + "|" + _IT + r") (?:come |came )?from\b|\bhow do you know (?:that|this)" + _END),
    ("scope", _ZH_REF + r".{0,14}(?:是|属于|指的是|说的是|对应).{0,3}(?:" + _ZH_WHO + r"|p0[1-5])|^\s*(?:是|这是|那是)" + _ZH_WHO + r"的?(?:数据|记录|次数|结果)?[呀啊呢]?" + _END + "|"
              r"\b" + _WHICH + r"\b.{0,60}\b" + _YOU_SAID + r"\b|\b(?!what da(?:y|te) is (?:it|this|today)\b)" + _WHICH + r" (?:was|were|is|are|does|did|do) (?:" + _SAID + "|" + _IT + r")(?: (?:for|about|from|of|on|belong to|refer to|cover|relate to|come from))*" + _END +
              r"|^\s*(?:for |on )?(?:which|what) (?:profile|person|date|night|day)(?: (?:and|or) (?:which |what )?(?:profile|person|date|night|day))?" + _END +
              r"|\b(?:was|were|is|are) (?:" + _SAID + "|" + _IT + r") (?:for |about |from )?(?:p0[1-5]|last night|yesterday)\b"),
    ("certain", r"^\s*(?:你)?(?:真的)?(?:确定|肯定|没错|没看错|没搞错)(?:吗|么|吧)?" + _END + r"|^\s*(?:请)?(?:再|重新)(?:帮我)?(?:确认|核对|检查|查)(?:一下|一遍|一次)?" + _END + r"|\b(?:are|r) (?:you|u) (?:really |absolutely |quite |100% )?(?:sure|certain)(?: about (?:that|this|it))?" + _END + r"|\b(?:double[- ]?check|check) (?:that|it|this)?(?: again)?" + _END + r"|\bis (?:that|this) (?:right|correct|accurate|true)" + _END),
    ("repeat", r"你?(?:刚才|刚刚|前面|上面|之前)(?:都)?(?:说|讲|回答)(?:了|的)?(?:是)?(?:什么|啥)|再(?:说|讲)一(?:遍|次)|重复一?(?:下|遍)|\bwhat did you (?:just )?(?:say|tell me)\b(?! (?:to|i should))|\b(?:say|repeat) (?:that|it|" + _SAID + r"|your (?:last )?answer)(?: again)?" + _END + r"|\bcome again" + _END + r"|\bwhat was that (?:again|" + _VALUE + r")\b|\bwhat was " + _SAID + r" (?:again|" + _YOU_SAID + ")"),
)
# Talks about an earlier reply, in wording none of the kinds above cover.
_REFERS_BACK = re.compile(r"你(?:刚才|刚刚|刚|前面|之前)?(?:说|给|讲|提到)(?:过|的|了)|刚才(?:的|那)|\b" + _YOU_SAID + r"\b|\byour (?:last|previous|earlier) (?:answer|reply|message)\b", re.I)


# "Is that normal?" names no measure; the previous answer does.
_VAGUE_JUDGMENT = re.compile(
    r"^\s*(?:(?:so|and|but|hmm|ok|okay),? )*(?:is|was|isn't|wasn't) (?:that|this|it) (?:really |considered |pretty |quite |all |still )?"
    r"(?:normal|typical|usual|unusual|abnormal|enough|healthy|okay|ok|good|bad|concerning|worrying|too (?:much|little|many|few|long|short|late|early|often)|a lot|high|low)(?: or not| though)?" + _END +
    r"|^\s*(?:那|所以)?(?:这|那|这样|那样|这个|那个)?(?:数字|次数|结果)?(?:算|是|还)?(?:不算|不是)?(?:太|偏|很|比较)?(?:正常|异常|够|足够|达标|多|少|高|低|好|频繁|健康)(?:不够|不正常)?(?:了)?(?:吗|么|嘛)" + _END, re.I)
# "And how many awakenings?", "深睡呢？": a new measure for the same record.
_NEXT_MEASURE = re.compile(
    r"^\s*(?:and |what about |how about |how (?:many|much|long) )(?!.*\b(?:should|need|normal|enough|people|adults?|mean|is|are|can|better|last|this|week|today|yesterday|night)\b).{3,45}$|"
    r"^\s*(?:那|还有)?(?!.*(?:应该|需要|正常|一般|人|什么|意思|怎么|昨|今|周|天)).{1,10}(?:呢|几次|几点|多久|多少)" + _END, re.I)
_NEXT_PERSON = re.compile(r"\W*(?:(?:and|so|then|ok(?:ay)?|but) )*(?:(?:what|how) about )?(?:me|mine|myself|(?P<en>p0[1-5]))(?: then| too)?\W*|\W*那?(?:么)?(?:我|(?P<zh>p0[1-5]))(?:自己)?(?:的)?呢\W*", re.I)
# "If not deep sleep, then what?", "what's the rest?", "剩下的是什么？"
_STAGES = ("deep", "light", "rem")
_THE_REST = re.compile(
    r"\b(?:if )?(?:it'?s |it is |it was |that'?s |they'?re )?(?:not|isn'?t|wasn'?t) (?:in |my |all )?(?:deep|light|rem)\b.{0,25}\bwhat\b.{0,25}$|"
    r"\bwhat (?:is|was|are|were|about|happened (?:to|in|during)|kind of sleep (?:is|was))? ?(?:the |my )?(?:rest|remainder|remaining\b.{0,15}|other (?:part|parts|stages?|minutes|hours|time|sleep|types?))(?: of (?:it|that|the (?:night|time|sleep)|my (?:night|sleep)))?" + _END + "|"
    r"\bwhat'?s (?:the |my )(?:rest|remainder)(?: of (?:it|that|the (?:night|time|sleep)|my (?:night|sleep)))?(?: then)?" + _END + "|"
    r"^\s*(?:(?:so|and|then|ok|okay),? )*(?:what else(?: (?:is|was) (?:there|it|in it|that))?|(?:and )?the (?:rest|others?|other stages?))(?: then)?" + _END + "|"
    r"(?:不是|除了|非)(?:深睡|浅睡|rem|快速眼动)(?:眠|睡眠)?(?:的)?(?:之外|以外)?.{0,6}(?:什么|啥|哪|呢|多少)|"
    r"^\s*(?:那|那么|所以)?(?:剩下|其余|其他|其它|余下|另外)(?:的)?(?:时间|部分|阶段|睡眠|分钟|时候)?(?:的)?(?:呢|是什么|是啥|都是什么|都是啥|算什么|在干(?:什么|嘛)|是多少|是哪些|有哪些)" + _END, re.I)
_LEANS_ON_EARLIER = re.compile(
    r"^\s*(?:and|but|so|or|then|also|what about|how about|ok(?:ay)?|no|yes|yeah|sure|why(?: not)?\W*$)\b|"
    r"\b(?:it|its|that|those|these|them|they|he|she|him|her|one|ones|same|again|else|instead|other|others|earlier|previous(?!ly)(?! week)|above|you (?:said|mentioned|told|suggested|gave)|your (?:answer|advice|suggestion)|"
    r"first|second|third|tip|mean by)\b|\bthis\b(?! (?:week|month|morning|year))|"
    r"^\s*(?:那|所以|但|可是|还有|另外|然后|为什么\W*$)|这(?!周|星期|礼拜|几天|几晚|两周|个月|段时间)|那|它|他|她|刚才|刚刚|之前|前面|上面|你(?:说|讲|提|建议)|继续|其他|别的|第[一二三123]|再|呢\W*$", re.I)
_TOPIC = re.compile(r"sle(?:ep|pt)|awake|\bw(?:ake|oke|aking)\b|\bnights?\b|\bbed|nap|insomnia|\brem\b|caffeine|coffee|tired|睡|醒|失眠|咖啡|困|熬夜|午觉|rem", re.I)


def stands_alone(question):
    """Whether a question makes sense to someone who has not read the conversation."""
    enough = len(re.findall(r"[a-z']+", question.lower())) >= 4 or len(re.findall(r"[\u3400-\u9fff]", question)) >= 5
    return bool(enough and _TOPIC.search(question) and not _LEANS_ON_EARLIER.search(question))


_MEASURE_NAMES = {
    "wake_time": ("醒来时间", "wake-up time"), "sleep_onset": ("入睡时间", "sleep onset"), "awakenings": ("夜醒次数", "awakenings"),
    "awake": ("夜里清醒时间", "time awake"), "deep": ("深睡", "deep sleep"), "light": ("浅睡", "light sleep"),
    "rem": ("快速眼动睡眠", "REM sleep"), "duration": ("睡眠时长", "sleep duration")}


@dataclass
class Entry:
    turn: int
    question: str
    answer: str
    language: str
    record: dict | None = None  # The looked-up record behind the answer.
    lookup_only: bool = False  # The answer only states recorded values.
    recalled: bool = False  # The reply only looked back, or gave no answer.
    meaning: str = ""  # The question with "that" spelled out.
    stale: bool = False  # The visitor edited their records after this answer.
    private: bool = False  # A safety reply; never copied into later prompts.

    @property
    def profile(self):
        return (self.record or {}).get("profile_id")

    @property
    def scope(self):
        period = (self.record or {}).get("period") or {}
        return self.profile, period.get("start_date"), period.get("end_date")


def _plain(text):
    return re.sub(r"\s*\[[BH]\d+:[A-Za-z0-9_-]+\]", "", text or "").strip()


def _measure(text):
    return next((name for name, pattern in _MEASURES.items() if re.search(pattern, text, re.I)), None)


def recall_kind(question):
    """Which kind of question about the conversation this is, or None."""
    if len(question) > 160:
        return None
    return next((kind for kind, pattern in _KINDS if re.search(pattern, question, re.I)), None)


def _owner(profile, language):
    """How to name whose record it was: "P01", or the visitor's own."""
    return profile if profile != OWN_PROFILE_ID else "你自己" if language == "Chinese" else "your own record"


def _person(record, language, you=OWN_PROFILE_ID):
    return record["profile_id"] if record["profile_id"] != you else "你" if language == "Chinese" else "you"


def _when(start, end, today, language):
    zh = language == "Chinese"
    if start != end:
        return friendly_range(start, end, language)
    night = f"{friendly_date(start, language)}醒来的那一晚" if zh else f"the night ending {friendly_date(start, language)}"
    return night + (("（昨晚）" if zh else " (last night)") if start == today else "")


@dataclass
class ConversationMemory:
    entries: list = field(default_factory=list)

    def add(self, **details):
        details["answer"] = _plain(details["answer"])
        self.entries.append(Entry(**details))
        del self.entries[:-MAX_ENTRIES]

    def records_changed(self):
        """The visitor edited their own nights: earlier readings are only history."""
        for entry in self.entries:
            entry.stale = entry.stale or entry.profile == OWN_PROFILE_ID

    def _answers(self):
        """Substantive replies, newest first."""
        return [entry for entry in reversed(self.entries) if not entry.recalled]

    def _pointed_at(self, question):
        """The looked-up answer the user means: by profile or measure, else the latest."""
        found = [entry for entry in self._answers() if entry.record]
        named = {name.upper() for name in _PROFILE.findall(question)}
        # "Was that for P01?" asks about the latest answer; it does not name one.
        if len(named) == 1 and recall_kind(question) != "scope":
            found = [entry for entry in found if entry.profile in named]
        measure = _measure(question)
        if measure:
            about = [entry for entry in found if re.search(_MEASURES[measure], entry.question + " " + entry.answer, re.I)]
            found = about or found
        return found[0] if found else None

    def record_for(self, question):
        """(record, name to use) for the earlier record meant by "and P01 again?" or "the count you just gave"."""
        named = {name.upper() for name in _PROFILE.findall(question)}
        refers_back = _REFERS_BACK.search(question)
        if len(named) > 1 or not (refers_back or (named and re.search(r"再|刚才|刚刚|前面|\bagain\b", question, re.I))):
            return None
        entry = self._pointed_at(question)
        if not entry or entry.stale:
            return None
        return entry.record, entry.profile if named or _PROFILE.search(entry.meaning or entry.question) else None

    @staticmethod
    def _about_someone_else(entry):
        # "My" is the profile chosen on the page; anyone else is named.
        you = own_records.speaker()
        return bool(_PROFILE.search(entry.meaning or entry.question) or (you and entry.profile != you))

    @classmethod
    def _whose(cls, entry, zh):
        """"P03's", "my", or "my own records'" when a sample profile is chosen on the page."""
        if entry.profile == OWN_PROFILE_ID and own_records.speaker() != OWN_PROFILE_ID:
            return "我自己的记录里" if zh else "my own records'"
        if cls._about_someone_else(entry):
            return f"{entry.profile}的" if zh else f"{entry.profile}'s"
        return "我的" if zh else "my"

    def spell_out(self, question):
        """Say what "that" is, when "is that normal?" follows one measure."""
        entry = next(iter(self._answers()), None)
        if not entry or not entry.record:
            return question
        if other := _NEXT_PERSON.fullmatch(question):
            measure = _measure(entry.meaning or entry.question)
            # "And me?", "P03呢": the same thing for someone else.
            _, start, end = entry.scope
            name = other["en"] or other["zh"]
            zh, who = bool(re.search(r"[\u4e00-\u9fff]", question)), name.upper() if name else None
            if measure in {None, "duration"}:
                if zh:
                    when = start if start == end else f"{start}至{end}"
                    return f"{who or '我'} {when} {'睡了多久' if measure else '睡得怎么样'}？"
                when = f"on {start}" if start == end else f"from {start} to {end}"
                return f"How {'long ' if measure else ''}did {who or 'I'} sleep {when}?"
            if zh:
                return f"{start if start == end else f'{start}至{end}'} {name.upper() + '的' if name else '我的'}{_MEASURE_NAMES[measure][0]}是多少？"
            when = f"on {start}" if start == end else f"from {start} to {end}"
            return f"Show {name.upper() + chr(39) + 's' if name else 'my'} {_MEASURE_NAMES[measure][1]} {when}."
        if _NEXT_MEASURE.search(question) and _measure(question) and not _PROFILE.search(question):
            _, start, end = entry.scope
            theirs = self._about_someone_else(entry)
            if theirs and re.search(r"我|\b(?:i|my)\b", question, re.I):
                return question  # "How much deep sleep did I get?" after a question about P03 is about "I".
            label = _MEASURE_NAMES[_measure(question)]
            if re.search(r"[\u4e00-\u9fff]", question):
                return f"{start if start == end else f'{start}至{end}'} {self._whose(entry, True)}{label[0]}是多少？"
            when = f"on {start}" if start == end else f"from {start} to {end}"
            return f"Show {self._whose(entry, False)} {label[1]} {when}."
        if not _VAGUE_JUDGMENT.search(question):
            return question
        named = [name for name, pattern in _MEASURES.items() if re.search(pattern, entry.meaning or entry.question, re.I)]
        if not named:
            return question
        zh = bool(re.search(r"[\u4e00-\u9fff]", question))
        label = _MEASURE_NAMES[named[0]][0 if zh else 1]
        owner = self._whose(entry, zh) + ("" if zh else " ")
        _, start, end = entry.scope
        when = (start if start == end else f"{start}至{end}") if zh else (f"on {start}" if start == end else f"from {start} to {end}")
        # One sentence, so it is read like any question that names its measure.
        if zh:
            rest = re.sub(r"^\s*(?:那|所以)?(?:这样|那样|这个|那个|这|那)?(?:数字|次数|结果)?", "", question, count=1).strip()
            return f"{when} {owner}{label}{rest}"
        return re.sub(r"\b(?:that|this|it)\b", f"{owner}{label} {when}", question, count=1, flags=re.I).strip()

    @staticmethod
    def asks_the_rest(question):
        """The same wording with no earlier record, naming the stage itself."""
        found = len(question) <= 160 and _THE_REST.search(question)
        return bool(found and any(re.search(_MEASURES[name], found.group(), re.I) for name in _STAGES))

    def the_rest(self, question):
        """"If it's not deep sleep, what is it?": the other stages of the same record.

        Returns (question spelled out, first sentence), or None.
        """
        if len(question) > 160 or not (found := _THE_REST.search(question)):
            return None
        entry = next(iter(self._answers()), None)
        if not entry or not entry.record:
            return None
        named = {name for name in _STAGES if re.search(_MEASURES[name], found.group(), re.I)} or {
            name for name in _STAGES if re.search(_MEASURES[name], entry.meaning or entry.question, re.I)}
        others = [name for name in _STAGES if name not in named]
        if not named or not others:
            return None
        zh = bool(re.search(r"[\u4e00-\u9fff]", question))
        _, start, end = entry.scope
        theirs = self._about_someone_else(entry)
        known, rest = ([_MEASURE_NAMES[name][0 if zh else 1] for name in group] for group in (sorted(named), others))
        if zh:
            when = start if start == end else f"{start}至{end}"
            return (f"{when} {self._whose(entry, True)}{'和'.join(rest)}是多少？",
                    f"睡着的时间里，除了{'和'.join(known)}，就是{'和'.join(rest)}。")
        when = f"on {start}" if start == end else f"from {start} to {end}"
        return (f"Show {self._whose(entry, False)} {' and '.join(rest)} {when}.",
                f"While you're asleep, whatever isn't {' or '.join(known)} is {' or '.join(rest)}."
                if not theirs else f"Any sleep that isn't {' or '.join(known)} is {' or '.join(rest)}.")

    def earlier_questions(self):
        """What the user said lately, without our replies: enough to honor "my roommate is noisy"."""
        return [entry.question[:200] for entry in self.entries if not entry.private and not entry.recalled][-5:]

    def ledger(self, before_turn):
        """Compact recap of turns the model no longer receives in full."""
        lines = []
        for entry in self.entries:
            if entry.turn >= before_turn or entry.recalled or entry.private:
                continue
            profile, start, end = entry.scope
            lines.append({"turn": entry.turn, "asked": entry.question[:160], "answered": entry.answer[:240],
                          **({"profile": profile, "waking_dates": [start, end]} if profile else {})})
        return lines[-10:]

    def answer(self, question, language, *, today, confirm=None):
        """(kind, text) from memory, or None when the question is something else."""
        kind = recall_kind(question)
        if not kind or not self.entries:
            return None
        text = getattr(self, "_" + kind)(question, language, today, confirm)
        return (kind, text) if text else None

    def describe(self, question, language, today):
        """What was said and which record it came from, for any other wording."""
        if not _REFERS_BACK.search(question):
            return None
        entry = self._pointed_at(question) or next(iter(self._answers()), None)
        if not entry:
            return None
        text = f"我刚才说的是：{entry.answer}" if language == "Chinese" else f"What I said was: {entry.answer}"
        if entry.record:
            text += "\n\n" + self._belongs(entry, language, today)
        return text

    def _belongs(self, entry, language, today):
        profile, start, end = entry.scope
        profile = _owner(profile, language)
        when = _when(start, end, today, language)
        return f"这是{profile}的记录，{when}。" if language == "Chinese" else f"That was {profile}, for {when}."

    def _first_question(self, question, language, today, confirm):
        entry = self.entries[0]
        if entry.private:
            return None
        if entry.turn != 1:
            return (f"更早的我已经看不到了，我还记得的最早一个问题是：“{entry.question}”" if language == "Chinese" else
                    f"I no longer have the very start of our chat. The earliest question I still have is: \"{entry.question}\"")
        return f"你一开始问的是：“{entry.question}”" if language == "Chinese" else f"You started by asking: \"{entry.question}\""

    def _last_question(self, question, language, today, confirm):
        entry = self.entries[-1]
        if entry.private:
            return None
        return f"你刚才问的是：“{entry.question}”" if language == "Chinese" else f"You just asked: \"{entry.question}\""

    def _repeat(self, question, language, today, confirm):
        entry = self._pointed_at(question) if _measure(question) or _PROFILE.search(question) else next(iter(self._answers()), None)
        if not entry or entry.language != language:
            return None  # The model can restate it in the other language.
        return f"我刚才说的是：{entry.answer}" if language == "Chinese" else f"I said: {entry.answer}"

    def _latest_lookup(self, question):
        """The record behind "that", unless the last answer used none."""
        latest = next(iter(self._answers()), None)
        return self._pointed_at(question) if _measure(question) or (latest and latest.record) else None

    def _source(self, question, language, today, confirm):
        entry = self._latest_lookup(question)
        if not entry or not entry.lookup_only:
            return None
        profile, start, end = entry.scope
        when = _when(start, end, today, language)
        whose = "your own" if profile == OWN_PROFILE_ID else f"{profile}'s"
        return (f"来自{_owner(profile, language)}的睡眠记录，{when}。" if language == "Chinese" else
                f"From {whose} sleep record for {when}.")

    def _scope(self, question, language, today, confirm):
        entry = self._latest_lookup(question)
        if not entry:
            return None
        zh, lead = language == "Chinese", ""
        profile, start, end = entry.scope
        named = {name.upper() for name in _PROFILE.findall(question)}
        yes_no = re.search(r"吗|是不是|^\s*(?:so |and |wait,? )?(?:was|were|is|are)\b", question, re.I)
        checks = [profile in named] if len(named) == 1 else []
        if re.search(r"昨晚|\b(?:last night|yesterday)\b", question, re.I):
            checks.append(start == end == today)
        if yes_no and checks:
            lead = ("对，" if zh else "Yes. ") if all(checks) else ("不是，" if zh else "No. ")
        return lead + self._belongs(entry, language, today)

    def _certain(self, question, language, today, confirm):
        entry = next(iter(self._answers()), None)
        if not entry or not entry.record or not entry.lookup_only or not confirm or not confirm(entry.record):
            return None
        if entry.language != language:
            return ("确定，我又核对了一遍记录，结果一样。" if language == "Chinese" else
                    "Yes. I checked the record again and it's the same. ") + self._belongs(entry, language, today)
        return (f"确定，我又核对了一遍记录，结果一样：{entry.answer}" if language == "Chinese" else
                f"Yes. I checked the record again and it's the same: {entry.answer}")

    def _compare(self, question, language, today, confirm):
        """Compare two looked-up nights on the measure asked about."""
        seen, records = set(), []
        named = {name.upper() for name in _PROFILE.findall(question)}
        for entry in self._answers():
            profile, start, end = entry.scope
            if not profile or entry.stale or start != end or entry.scope in seen or (named and profile not in named):
                continue
            if len(named) == 2 and any(profile == record["profile_id"] for record in records):
                continue
            seen.add(entry.scope)
            records.append(entry.record)
        if len(records) < 2 or len(named) == 1 or len(named) > 2:
            return None
        return compare_records(question, records[:2][::-1], language, today)


def compare_records(question, records, language, today, *, default=None):
    """Two single-night records, oldest first, compared on the measure asked about."""
    zh = language == "Chinese"
    measure = _measure(question) or default
    if measure is None or re.search(r"\bbetter\b|更好", question, re.I):
        return None  # "Better" needs judgment, not arithmetic.
    # "You" is the visitor's own record, or else the chosen profile when the question says "I".
    you = OWN_PROFILE_ID
    if all(record["profile_id"] != OWN_PROFILE_ID for record in records) and re.search(r"我|\b(?:i|me|my|mine)\b", question, re.I):
        you = own_records.speaker()
    values = []
    for record in records:
        row = next((row for row in record["daily_records"]["current"] if row["record_date"] == record["period"]["start_date"]), None)
        value = _read(measure, row) if row else None
        if value is None:
            if default is None:
                return None
            night = friendly_date(record["period"]["start_date"], language)
            return (f"{_person(record, language, you)}在{night}醒来的那晚没有可用的记录，所以没法比较这两晚。" if zh else
                    f"There's no usable record of that for {_person(record, language, you)} on the night ending {night}, so I can't compare the two nights.")
        values.append((record, value))
    (first, a), (second, b) = values
    same_night = first["period"] == second["period"]
    same_person = first["profile_id"] == second["profile_id"]

    def name(record):
        night = friendly_date(record["period"]["start_date"], language)
        if same_night:
            return _person(record, language, you)
        if same_person:
            return f"{night}醒来的那晚" if zh else f"the night ending {night}"
        return f"{_person(record, language, you)}（{night}）" if zh else f"{_person(record, language, you)} ({night})"

    def shown(value):
        return f"{value:g} awakening{'' if value == 1 else 's'}" if measure == "awakenings" and not zh else _show(measure, value, language)

    if measure in {"deep", "rem"}:  # Shares are what is compared, so show shares.
        shown_a, shown_b = (f"{value:.1f}%" + ("" if zh else " of sleep") for value in (a, b))
    else:
        shown_a, shown_b = shown(a), shown(b)
    when = _when(first["period"]["start_date"], first["period"]["start_date"], today, language)
    nights = (f"都是{when}的记录。" if zh else f" Both are for {when}.") if same_night else ""
    if shown_a == shown_b:
        return (f"一样，{name(first)}和{name(second)}都是{shown_a}。{nights}" if zh else
                f"They're the same: {shown_a} for both {name(first)} and {name(second)}.{nights}")
    low = re.search(r"更?(?:少|短|早)|\b(?:less|shorter|fewer|earlier|shortest|least)\b", question, re.I)
    ordered = [(first, shown_a), (second, shown_b)]
    if (a > b) == bool(low):
        ordered.reverse()
    (top, top_shown), (other, other_shown) = ordered
    if measure == "duration" and not zh:
        top_shown += " of sleep"
    if same_person and not same_night:
        return (f"{name(top)}是{top_shown}，{name(other)}是{other_shown}。" if zh else
                f"{top_shown[0].upper() + top_shown[1:]} on {name(top)}, compared with {other_shown} on {name(other)}.")
    lead = name(top)
    if not zh:
        lead = lead[0].upper() + lead[1:]
    return (f"{lead}，{top_shown}；{name(other)}是{other_shown}。{nights}" if zh else
            f"{lead}, with {top_shown}, compared with {other_shown} for {name(other)}.{nights}")
