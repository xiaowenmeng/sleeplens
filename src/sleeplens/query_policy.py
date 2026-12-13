"""Small observable query hints, not an extra classification model."""

import re
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta

from sleeplens import own_records
from sleeplens.data import OWN_PROFILE_ID
from sleeplens.knowledge import TOPIC_TERMS, term_matches
from sleeplens.application_dialogue import application_dialogue_kind, product_field_kind, split_introduction
from sleeplens.date_resolution import explicit_period
from sleeplens.experience_context import feedback_fields
from sleeplens.product_rules import asks_blank_or_zero
from sleeplens.relevance import asks_cause
from sleeplens.reply_policy import named_stage_metrics, stage_rankings
from sleeplens.sleep_report import asks_report


def matches(term, text):
    return term_matches(term, text.lower())


# "How can I / my son sleep longer" asks what to do, not how anyone slept.
_HOW_TO = re.compile(
    r"\bhow (?:can|could|do|should|to|would)\b(?: (?:i|we|you|he|she|they|someone|people|(?:my|our|a) \w+))? ?(?:help (?:\w+ ){1,2})?(?:to )?(?:get|stay|fall|sleep|go)\b"
    r"(?!.*\b(?:than|compared?|last (?:night|week))\b).{0,20}\b(?:longer|more|earlier|sooner|faster|quicker|deeper|better|asleep|through)\b", re.I)


def about_own_sleep(text):
    """A personal question about how the user sleeps, in everyday wording.

    "Did I sleep well?" names no metric, date or record, but it can only be
    answered from the user's records.
    """
    if _HOW_TO.search(text):
        return False
    text = re.sub(r"\bp0[1-5](?:'s|’s)?\b|\btheir\b|\bthey\b", " my ", text) if re.search(r"p0[1-5]", text) else text
    zh_question = re.search(r"吗|呢|么|怎么|怎样|如何|为什么|多|几|哪|什么|要紧|[?？]", text)
    en_question = re.search(r"[?]|^\s*(?:how|why|what|when|which|did|do|does|am|is|was|were|are|have|has|should|tell me|show)\b", text)
    return bool(
        (zh_question and re.search(r"我.{0,10}(?:睡|醒|休息)|(?:昨晚|那晚|这晚|这周|本周|最近).{0,8}(?:睡|醒|休息)|(?:夜里|半夜|晚上)?醒(?:了)?[一二两三四五六\d].{0,3}次|我的(?:睡眠|数据|记录)|哪[天晚].{0,4}睡", text))
        or (en_question and (
            re.search(r"\b(?:i|i'm|i've|my)\b.{0,45}\b(?:sleep|sleeping|slept|wake|waking|woke|awake|rest(?:ed)?|nights?|bedtime)\b", text)
            or re.search(r"\b(?:sleep|night|waking up|wak(?:e|ing) (?:up )?(?:once|twice|\w+ times))\b.{0,45}\b(?:i|my|me|last night|this week|lately)\b", text)
            or re.search(r"\bwas (?:last|that|this) night\b|\bmy\b.{0,40}\bsleep quality\b|\bmy (?:data|numbers|stats|results)\b|\b(?:worst|best|shortest|longest) (?:night|sleep)\b|\bwaking up (?:once|twice|\w+ times)\b", text))))


def answer_subject(text, previous, followup):
    """Name a profile the user talks about from the outside, or None for "you".

    "Was P03's night short?" is about P03; "I'm P03, how did I sleep?" is not.
    A follow-up such as "and the REM?" keeps the previous subject.
    """
    named = re.search(r"(?<![a-z0-9])p0[1-5](?![a-z0-9])", text)
    if named:
        own = re.search(r"(?:我是|我就是|我的档案是|\bi am|\bi'm|\bmy profile is)\s*" + named.group(), text)
        return None if own else named.group().upper()
    if followup and not re.search(r"我|\b(?:i|i'm|my|me)\b", text):
        return previous.get("subject")
    return None


# "the records I entered", "我自己填的数据": names the visitor's own records.
_OWN_RECORDS = re.compile(
    r"\bmy own (?:sleep )?(?:records?|data|entries|nights?|sleep|numbers)\b|\b(?:records?|data|nights?|numbers|entries|sleep) (?:that )?(?:i|i've|i have) (?:just )?(?:entered|added|logged|filled in|typed|recorded|put in)\b|\bwhat i (?:just )?(?:entered|logged|filled in)\b|"
    r"我自己(?:的)?(?:睡眠)?(?:记录|数据|睡眠)|我(?:自己|刚才|刚刚|刚)?(?:填|录|输入|添加|记录)(?:的|了的|写的|入的|进去的)")
_I_SLEPT_ZH = re.compile(r"我(?!们|想|要)")
_FIRST_PERSON = re.compile(
    r"\bmy\b|\bmine\b|\b(?:i|i'm|i've|i'd)\b.{0,30}\b(?:sle(?:ep|eping|pt)|w(?:ake|aking|oke)|awake|asleep|rest(?:ed)?|nap|get|got|getting)\b|"
    r"我的|我(?!们|想知道|要看|想看).{0,10}(?:睡|醒|记录|数据|深睡|浅睡|rem)|我(?:自己)?呢")


def names_own_records(text):
    """Whether the question is about the visitor's own nights.

    Saying so always counts. Plain "my sleep" or "did I sleep" means whoever is
    chosen on the page, so it only counts while that is the visitor.
    """
    text = text.lower()
    return bool(_OWN_RECORDS.search(text) or (
        own_records.active() and own_records.speaker() == OWN_PROFILE_ID and _FIRST_PERSON.search(text)))


def asks_why(text):
    return bool(re.search(r"为什么|为啥|怎么会|怎么回事|什么原因|原因是什么|\bwhy\b|\bhow come\b|\bwhat(?:'s| is| was)? (?:caus|the reason|behind)", text))


# "the latest two weeks", "both weeks", "week over week", "这两周".
_RECENT_TWO_WEEKS = re.compile(
    r"\b(?:last|past|latest|recent|most recent|previous) (?:two|2) (?:full |whole )?weeks\b|\b(?:two|2) (?:most recent|latest|last|past|recent) weeks\b|\bweek[- ](?:over|on|by|to)[- ]week\b|"
    r"\b(?:last|past) (?:fortnight|fourteen days|14 days)\b|(?:最近|过去|近)(?:的)?(?:这)?(?:两|二|2)(?:个)?(?:周|星期|礼拜)|(?:最近|过去|近)(?:十四|14)天")
_TWO_WEEKS = re.compile(_RECENT_TWO_WEEKS.pattern + r"|\b(?:the|these|those|my|both) (?:two |2 )?weeks\b|(?:这|那|前后)(?:两|二|2)(?:个)?(?:周|星期|礼拜)")
_COMPARES = re.compile(r"对比|比较|相比|比起来|比一比|变化|差别|区别|差多少|\b(?:compar\w+|versus|vs|differ\w*|chang\w+|more or less|better or worse|improv\w+|trend)\b")


@dataclass(frozen=True)
class QueryPlan:
    task: str = "conversation"
    metrics: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    no_caffeine: bool = False
    no_coffee: bool = False
    caffeine_question: bool = False
    profile_id: str | None = None
    period: tuple[str, str] | None = None
    brief: bool = False
    followup: bool = False
    focus_citations: tuple[str, ...] = ()
    special_population: bool = False
    knowledge_only: bool = False
    compare_sources: bool = False
    brief_record_recap: bool = False
    lead_change: bool = False
    causality_question: bool = False
    personal_assessment: bool = False
    wants_improvement: bool = False
    exact_values: bool = False
    subject: str | None = None
    wants_analysis: bool = False
    sleep_overview: bool = False
    report: bool = False
    unavailable_measurement: str | None = None
    application_dialogue: str | None = None
    date_error: str | None = None
    date_source: str | None = None
    product_field: str | None = None
    intro_requested: bool = False
    population_scope: str = "adult"
    compare_previous: bool | None = None
    include_rule_explanation: bool = False
    include_detail_means: bool = False
    experience_reply: bool = False
    experience_fields: tuple[str, ...] = ()

    @property
    def exclude_caffeine(self):
        return (self.no_coffee or self.no_caffeine) and not self.caffeine_question

    def as_dict(self):
        return asdict(self)


def plan_query(question, *, previous=None, today=None, selected_query=None):
    text = question.lower()
    dialogue = application_dialogue_kind(question)
    if dialogue:
        return QueryPlan(task="capability" if dialogue == "capabilities" else "conversation", application_dialogue=dialogue)
    introduction, remaining = split_introduction(question)
    if introduction:
        return replace(plan_query(remaining, previous=previous, today=today, selected_query=selected_query), intro_requested=True)
    field = product_field_kind(question, include_implicit=True)
    if field:
        return QueryPlan(task="definition", product_field=product_field_kind(question))
    previous = previous or {}
    prior_selection = previous.get("page_selection") or {}
    if selected_query and prior_selection:
        selected_scope = (selected_query.get("profile_id"), selected_query.get("start_date"), selected_query.get("end_date"))
        prior_scope = (prior_selection.get("profile_id"), prior_selection.get("start_date"), prior_selection.get("end_date"))
        resolved_scope = (previous.get("profile_id"), *(previous.get("resolved_period") or (None, None)))
        if selected_scope != prior_scope and selected_scope != resolved_scope:
            previous = {}
    profile = re.search(r"(?<![a-z0-9])p0[1-5](?![a-z0-9])", text)
    if profile and previous.get("profile_id") and profile.group().upper() != previous["profile_id"]:
        previous = {}
    mine = not profile and names_own_records(text)
    if mine and previous.get("profile_id") not in {None, OWN_PROFILE_ID}:
        previous = {}  # "And my sleep?" after a question about P01.
    chosen = (selected_query or {}).get("profile_id")
    if (not mine and not profile and chosen and previous.get("subject") and previous.get("profile_id") != chosen
            and (_FIRST_PERSON.search(text) or _I_SLEPT_ZH.search(text))):
        previous = {}  # "I" is the person chosen on the page, not the one just asked about.
    from sleeplens.analysis import berlin_today
    explicit, date_source, date_error = explicit_period(question, today=today or berlin_today(), selection=selected_query, previous=previous)
    experience = previous.get("experience_context") or {}
    reply_fields = feedback_fields(question, experience.get("pending_questions", ()))
    # Recognize a substantive answer before falling through to generic chat or
    # health routing. No page default alone establishes which night it describes.
    experience_reply = bool(reply_fields) and not (
        previous.get("task") in {"health", "sources"} and not previous.get("resolved_period"))
    no_caffeine = previous.get("no_caffeine", False)
    no_coffee = previous.get("no_coffee", False)
    coffee_negative = r"不喝(?:含)?咖啡(?!因)|(?:戒了|戒掉|戒).*?咖啡(?!因)|咖啡(?!因).*?戒了|不碰咖啡(?!因)|(?:stopped|quit)(?: drinking)? coffee|(?:don't|do not|never) (?:drink|have) coffee"
    caffeine_negative = r"不(?:喝|摄入|碰)(?:含)?咖啡因|(?:don't|do not|never) (?:drink|use|have|consume) caffeine|no caffeine|caffeine.free"
    if re.search(coffee_negative, text):
        no_coffee = True
    elif re.search(r"(?:其实|现在|开始|仍然).*喝咖啡(?!因)|i (?:do drink|drink|have).*coffee", text):
        no_coffee = False
    if re.search(caffeine_negative, text):
        no_caffeine = True
    elif re.search(r"(?:现在|开始|其实).*摄入咖啡因|i (?:do consume|consume).*caffeine", text):
        no_caffeine = False
    current_topic_text = re.sub(caffeine_negative, "", re.sub(coffee_negative, "", text))
    caffeine_question = any(matches(term, current_topic_text) for term in TOPIC_TERMS["caffeine"])
    topics = {name for name, terms in TOPIC_TERMS.items() if any(matches(term, text) for term in terms)}
    if re.search(r"(?:凌晨|午夜|夜里).{0,8}(?:入睡|睡着|睡觉)|入睡.{0,6}(?:太晚|很晚)|(?:早睡|晚睡)(?:习惯|好吗|正常|影响|有什么)|(?:我|经常|总是)(?:早睡|晚睡)", text):
        topics.add("circadian")
    knowledge_only = not profile and bool(re.search(r"不查个人档案|不查.*个人记录|只问.*规则|一般.*成人|general adults?|without.*personal records", text))
    compare_sources = bool(re.search(r"一份.*另一份|适用情境|适用范围.*(?:不同|区别)|来源.*(?:不同|冲突)|sources.*(?:differ|disagree)|compare.*sources", text))
    if knowledge_only and re.search(r"小时|hours?|睡眠时长|sleep duration", text):
        topics.add("duration")
    if knowledge_only and re.search(r"质量|quality", text):
        topics.add("quality")
    if (no_coffee or no_caffeine) and not caffeine_question:
        topics.discard("caffeine")
    followup = bool(re.search(r"那怎么办|再解释|第二条|第[一二三]条|继续|那.*呢|我不喝|不摄入|don't drink|no caffeine|those|that advice|second (?:tip|point)|tell me more|what about|again", text))
    followup = followup or bool(re.search(r"刚才|按刚才|那天|那晚|那一晚|这么|这样|that night|that day|previous answer|as above|that many|is that normal", text))
    record_reference = bool(re.search(r"这(?:一)?(?:段|份|组|些|次|周|期)(?:的)?(?:睡眠)?(?:记录|数据)|上述(?:记录|数据)|刚才(?:的)?(?:记录|数据)|these records|those records|this (?:record|period)|selected records", text, re.I))
    followup = followup or (record_reference and not knowledge_only)
    followup = followup or (experience_reply and bool(previous.get("resolved_period")))
    if followup or ((no_coffee or no_caffeine) and topics <= {"general_advice"}):
        topics.update(previous.get("topics", ()))
        if (no_coffee or no_caffeine) and not caffeine_question:
            topics.discard("caffeine")
    ordinal = re.search(r"第([一二三123])条|\b(first|second|third) (?:tip|point)\b", text)
    focus = ()
    if ordinal:
        value = ordinal.group(1) or ordinal.group(2)
        number = {"一": 0, "二": 1, "三": 2, "1": 0, "2": 1, "3": 2, "first": 0, "second": 1, "third": 2}[value]
        sections = previous.get("answer_sections", [])
        if number < len(sections):
            section = sections[number]
            if not ((no_coffee or no_caffeine) and not caffeine_question and "caffeine" in section.get("topics", [])):
                focus = tuple(section["citation_ids"])
                topics = set(section.get("topics", []))
    record = bool(re.search(r"记录|平均|均值|覆盖|缺失|哪.*[天晚夜]|最[长短少多]|睡了多久|睡眠.*比较|比较.*睡眠|(?:这周|本周|上周).*睡|最近.*睡眠|\bp0[1-5]\b|\b(?:record|records|average|coverage|compare|shortest|longest)\b", text))
    record = record or bool(profile or _OWN_RECORDS.search(text))
    # The week being compared against ("than last week", "vs the previous week",
    # "跟上周比"). Its spans also tell the period logic below that such a
    # "last week" is the baseline, not the week the user is asking about.
    baseline_spans = [match.span() for match in re.finditer(
        r"(?:跟|和|与|比).{0,4}(?:前一周|此前一周|上周)"
        r"|(?:\bthan\b|\bcompared?\b|\bcomparing\b|\bcomparison\b|\bvs\.?|\bversus\b|\bagainst\b)[^.?!。？！]{0,40}?"
        r"(?:(?:the\s+)?(?:previous|preceding|prior|last)\s+week|the\s+week\s+before)", text)]
    comparison_request = bool(baseline_spans or re.search(r"compare.*(?:preceding|previous)|compared with.*week", text))
    comparison_request = comparison_request or bool(re.search(r"比较(?:一下|下)?(?:前一周|上周)", text))
    two_weeks = not knowledge_only and bool(_TWO_WEEKS.search(text))
    comparison_request = comparison_request or bool(two_weeks and _COMPARES.search(text))
    if two_weeks and re.search(r"看|查|列|\b(?:show|list|display|give)\b", text):
        record = True
    if not knowledge_only and re.search(r"(?:根据|结合|基于|看).{0,6}(?:这周|本周|昨晚|最近|这几天|我的)|\b(?:based on|according to|given|looking at) (?:this|last|my|the last|these|yesterday)\b", text):
        record = True  # "How can I sleep better, based on this week?"
    if comparison_request and previous.get("resolved_period") and not knowledge_only:
        followup = True
    record = record or comparison_request
    if record and previous.get("resolved_period") and not explicit and not profile and not knowledge_only:
        followup = True
    if knowledge_only:
        record = False
    personal_assessment = not knowledge_only and bool(re.search(
        r"(?:我的|我现在的|我目前的|我这周的).{0,12}睡眠.{0,18}(?:正常|健康|够|达标|好不好)|"
        r"我.{0,6}睡.{0,12}(?:正常吗|够吗|够不够)|我.{0,4}睡(?:够|足)了?(?:吗|没)|(?:is|does).{0,10}my sleep.{0,15}(?:normal|healthy|enough)|"
        r"(?:am i getting|do i get|do i sleep) enough", text))
    if not knowledge_only and re.search(r"(?:记录|数据|这一天|这晚|那晚|所选|my|this night)", text, re.I) and re.search(r"是否符合|是否正常|睡眠标准|成人.*标准|正常成人|adult.*(?:reference|normal|standard)", text, re.I):
        personal_assessment = True
    analysis_request = bool(re.search(
        r"(?:分析|解读|评估).{0,40}(?:睡眠|睡得|记录|数据|夜醒|深睡|浅睡|REM)|"
        r"(?:睡眠|记录|数据|夜醒|深睡|浅睡|REM).{0,30}(?:分析|解读|评估)|"
        r"(?:analy[sz]e|interpret|assess|review).{0,40}(?:sleep|records|data|awakenings)", text, re.I))
    # Explaining a person's dated records is interpretation. Explaining a
    # general concept/field does not bind the page's selected profile.
    personal_context = bool(explicit or profile or (followup and previous.get("resolved_period"))
                            or re.search(r"我的|我这|这周|本周|上周|这一天|这晚|当晚|那晚|所选|当前|这份|这条|\bmy\b|this night|selected", text))
    personal_explanation = (not knowledge_only and personal_context
                            and re.search(r"解释|讲解|说明|\bexplain\b|help me understand", text)
                            and re.search(r"睡眠|睡得|记录|数据|夜醒|深睡|浅睡|rem|\bsleep\b|\brecords?\b|\bdata\b|awakenings", text))
    analysis_request = analysis_request or bool(personal_explanation)
    if re.search(r"不(?:用|要|需要)(?:再)?(?:分析|解读|评估|解释|讲解|说明)|(?:no|without) (?:analysis|interpretation|explanation)|just (?:show|list)", text, re.I):
        analysis_request = False
    overview = not knowledge_only and (bool(re.search(
        r"(?:这周|本周|上周|最近|我的|这[七7]天).{0,10}睡眠.{0,8}(?:如何|怎么样|怎样)|"
        r"(?:这周|本周|上周).{0,6}睡得.{0,4}(?:如何|怎么样|怎样)|"
        r"how (?:was|is|has|did).{0,20}(?:sleep|slept)|sleep (?:overview|summary)", text)) or
        (analysis_request and not requested_detail_metrics(text)))
    overview = overview or bool(explicit and not knowledge_only and not requested_detail_metrics(text) and re.search(
        r"(?:睡|那晚|这晚|那天|情况).{0,4}(?:怎么样|如何|咋样)|\bhow (?:was|were|is) (?:it|that|the night|things|my night)\b|\bhow did (?:it|that|the night) go\b", text))
    # "Give me my report" asks for everything in the record. Measures from an
    # earlier question ("my deep sleep") must not narrow it.
    report = not knowledge_only and not requested_detail_metrics(text) and asks_report(text)
    if report:
        overview, topics = True, set()
    if overview:
        record = True
        topics.update({"duration", "quality"})
        if analysis_request and not re.search(r"平均|时长|duration|mean|average", text):
            topics.add("night_waking")
    if personal_assessment:
        record = True
        topics.update({"duration", "quality"})
    blank_zero = bool(asks_blank_or_zero(text) and not profile)
    product_definition = bool(re.search(r"sleeplens|本产品|这个(?:产品|应用)|本系统", text, re.I) and re.search(r"定义|什么意思|什么是|是什么|含义|what.*mean|definition", text, re.I))
    definition = product_definition or blank_zero or bool(re.search(r"sleep_min|指标|医学标准|门槛|四夜|计算规则|展示规则|显示规则|分母|four.night|what does.*mean|metric|字段|calculation rule|comparison rule|denominator", text))
    if analysis_request and not re.search(r"计算规则|怎么算|计算公式|字段.{0,5}(?:含义|定义)|是什么意思|what.*mean", text, re.I):
        definition = False
    compound_rule = bool(definition and not knowledge_only
        and re.search(r"查|看看|查看|读取|列出|告诉我|给出|报出|算出|\bshow\b|look up|tell me|give me|calculate", text, re.I)
        and (explicit or profile or re.search(r"我的|我这|这周|本周|上周|所选|\bmy\b|\bselected\b", text, re.I)))
    if compound_rule:
        definition = False  # A field explanation must not consume a requested lookup.
        record = True
    source = bool(re.search(r"根据什么|来源|出处|source|reference", text))
    # "Did P02 sleep better than P01?" and "why can't I sleep better?" ask about nights, not what to do.
    about_nights = re.search(r"^\W*(?:so |and |but )?(?:did|does|do|is|are|am|was|were|has|have|why|how did|which|who)\b|\bthan\b|\b(?:know|tell|see) (?:if|whether|that|when)\b", text)
    advice = bool(re.search(r"先改|该改|该注意|\bfocus on\b|\bwhat (?:should|can|could) (?:i|p0[1-5]) (?:do|change|try|work on|fix)\b|建议|改善|改进|怎么办|怎么.*睡|如何.*睡|计划|advice|recommend|improve|plan|\b(?:suggestions?|tips?|strategies)\b", text) or (not about_nights and re.search(r"sleep better", text)) or _HOW_TO.search(text))
    concept = bool(re.search(r"是什么(?!时候)|什么是|什么意思|什么区别|区别是什么|有何区别|what (?:is|are)|what does.*mean|difference between", text))
    detail_metrics = requested_detail_metrics(text) if not definition else ()
    for metric in set(detail_metrics) & {"deep", "light", "rem", "stages"}:
        topics.add({"deep": "deep_sleep", "light": "light_sleep", "rem": "rem_sleep", "stages": "sleep_stages"}[metric])
    if (advice and not knowledge_only and not definition
            and (explicit or profile or re.search(r"我.{0,4}(?:先改|该改|该注意)|\bwhat (?:should|can|could) i (?:focus on|change|fix|work on)\b|这一天|这晚|那晚|当天|当晚|所选|当前(?:睡眠|记录|档案)|这(?:份|条)(?:睡眠)?(?:记录|数据)|结合.{0,8}记录|this (?:night|day|record)|my records", text))):
        record = True
        topics.add("general_advice")
    detail_personal = bool(profile or explicit or (followup and previous.get("resolved_period")) or re.search(r"我|所选|这周|本周|上周|最近|近[一1]周|\bmy\b|\bselected\b|\bthis week\b|\blast week\b", text)
                           or (about_own_sleep(text) and not knowledge_only and not re.search(r"\bshould\b|\b(?:is|are) (?:it|there)\b|应该|应当", text)))  # "How many times did I wake up?"
    interpretation = analysis_request or bool(re.search(r"正常|健康|够不够|够吗|才够|太少|偏少|太多|多吗|少吗|算多|算少|频繁|不足|越多越好|好吗|好不好|准确|靠谱吗|是否可靠|影响|(?:算|是|是否).{0,4}失眠|\bnormal\b|\bhealthy\b|\benough\b|too (?:little|much)|a lot|frequent|accurate|reliable|insomnia", text))
    personal_question = not knowledge_only and not definition and about_own_sleep(text)
    own_sleep_why = not knowledge_only and not definition and (
        (personal_question and asks_why(text)) or asks_cause(text, past_night=bool(explicit and date_source != "tonight_waking_date")))
    if own_sleep_why or (personal_question and not baseline_spans and re.search(
            r"要紧|严重|有问题吗|担心|越来越|最[差好]|"
            r"\b(?:good|well|bad|badly|poor|poorly|okay|ok|fine|worr(?:y|ied)|concern(?:ed|ing)?|serious|a problem|better|worse|worst|best)\b", text)):
        interpretation = True
    about_length = re.search(r"睡(?:得|了)?(?:更|比较)?(?:多|少|久|长|短|够)|\bsle(?:ep|pt|eping) (?:\w+ )?(?:more|less|longer|shorter|enough)\b", text)
    if not detail_metrics and not personal_assessment and interpretation and followup and not about_length and previous.get("resolved_period"):
        detail_metrics = tuple(metric for metric in previous.get("metrics", ()) if metric in {
            "sleep_onset", "wake_time", "awakenings", "awake", "deep", "light", "rem", "stages"})
        topics.update(previous.get("topics", ()))
    detail_lookup = bool(re.search(r"多少|多久|几点|几次|时长|分钟|占比|比例|分布|[%％]|percentage|percent|proportion|distribution|\bmean\b|\baverage\b|how long|how much|\bshow\b", text))
    total_duration = bool(re.search(r"睡眠时长|(?<![深浅])睡了多久|(?<![深浅])睡多久|(?<!deep )(?<!light )(?<!rem )sleep duration|how much sleep|(?<!sleep )(?<!awake )(?<!average )\bduration\b", text))
    if detail_metrics and not total_duration:
        topics.discard("duration")
    if concept and re.search(r"入睡.*上床|上床.*入睡|sleep onset.*bedtime|bedtime.*sleep onset", text):
        topics.add("sleep_diary")
    clinical_definition = concept and not product_definition and bool(topics & {"sleep_stages", "deep_sleep", "light_sleep", "rem_sleep", "circadian", "night_waking", "sleep_diary", "wearables"})
    if interpretation and topics & {"deep_sleep", "light_sleep", "rem_sleep", "sleep_stages"}:
        topics.add("stage_distribution")
    if personal_assessment and advice:
        topics.add("general_advice")
    health_topics = topics - {"duration", "quality", "general_advice"}
    combined = record and (advice or health_topics or personal_assessment or overview) and not definition
    if (re.search(r"提醒|闹钟|连接.*手表|实时同步|remind|alarm|connect.*watch|real.time", text)
            or (not (health_topics - {"wearables"}) and re.search(r"计算公式|手表.*算法|algorithm|formula", text))):
        task = "capability"
    elif definition:
        task = "definition"
    elif combined:
        task = "combined"
    elif source:
        task = "sources"
    elif record:
        task = "records"
    elif advice or health_topics or re.search(r"成人|睡多久|几小时.*够|how (?:much|many).*sleep", text):
        task = "health"
    elif followup:
        task = previous.get("task", "conversation")
    else:
        task = "conversation"
    if personal_question and task in {"conversation", "records"} and (task == "conversation" or (interpretation and not detail_metrics)):
        # Never answer a question about the user's own sleep without records.
        just_a_value = re.search(r"多久|多长|几点|几小时|几次|\bhow (?:long|much|many)\b|\bwhat time\b", text) and not interpretation
        task = "records" if just_a_value else "combined"
        topics.update({"duration", "quality"})
        if re.search(r"醒|\b(?:wak|woke|awake)", text):
            topics.add("night_waking")
        if advice:
            topics.add("general_advice")
    if own_sleep_why and task in {"conversation", "health", "records"}:
        task = "combined"  # A cause needs both what happened and what is known.
    elif task == "conversation" and re.search(r"睡|失眠|熬夜|\b(?:sleep|sleeping|insomnia|awake|nap)", text) and re.search(
            r"吗|什么|怎么|多少|多久|为什么|[?？]|^\s*(?:how|what|why|when|is|are|does|do|can|should)\b", text):
        task = "health"  # A general sleep question still needs a source.
    if task == "health" and advice and not topics:
        topics.add("general_advice")
    ranked = bool(detail_metrics and not knowledge_only and stage_rankings(text))
    if ranked:
        detail_personal = True
    if clinical_definition and not detail_personal and task != "capability":
        task = "health"
        detail_metrics = ()
    elif detail_metrics:
        if not detail_personal and (interpretation or advice or not detail_lookup):
            task = "health"
            detail_metrics = ()
        else:
            task = "combined" if advice or interpretation else "records"
        if interpretation:
            personal_assessment = False  # Stage/count questions need their own evidence, not the duration-only template.
    metrics = []
    for name, pattern in (
        ("mean", r"平均|均值|average|mean|睡.*多久|睡了?几(?:个)?小时|\bhow (?:long|much|many hours)\b(?!.*\b(?:fall|fell|get|awake)\b).{0,12}\b(?:i|p0[1-5])\b.{0,6}\b(?:sleep|slept)\b"),
        ("coverage", r"覆盖|缺.*[天晚夜]|几[天晚夜].*(?:记录|缺)|coverage|missing|valid nights"),
        ("comparison", r"越来越|\b(?:getting|got|gotten) (?:better|worse)\b|\bimprov(?:ing|ed)\b|比较|前[一期周]|上周.*(?:比|好)|差值|变化|compare|previous|difference|change"),
        ("extrema", r"哪.*[天晚夜].*(?:短|长|少|多|差|好)|最[长短少多差好]|shortest|longest|\b(?:worst|best) (?:night|sleep)\b|\bsle(?:ep|pt) (?:the )?(?:least|most)\b|\bthe (?:least|most) sleep\b"),
        ("daily", r"逐[天夜]|每天.*(?:记录|醒|睡)|哪几[天晚夜]|各[天晚夜]|daily|night.by.night|which nights"),
    ):
        if re.search(pattern, text):
            metrics.append(name)
    if clinical_definition and task == "health":
        metrics = []
    if not metrics and followup and not detail_metrics and not comparison_request and not overview:
        metrics = list(previous.get("metrics", ()))
    if detail_metrics:
        if total_duration and "mean" not in metrics:
            metrics.append("mean")
        if not total_duration:
            metrics = [metric for metric in metrics if metric not in {"mean", "comparison"}]
        metrics.extend(detail_metrics)
        if "awakenings" in detail_metrics and interpretation and task == "combined":
            metrics.extend(metric for metric in ("awake",) if metric not in metrics)
    if "extrema" in metrics:
        if re.search(r"最[短少]|shortest|\bsle(?:ep|pt) (?:the )?least\b|\bleast sleep\b", text):
            metrics.append("shortest")
        if re.search(r"最[长多]|longest|\bsle(?:ep|pt) (?:the )?most\b|\bmost sleep\b", text):
            metrics.append("longest")
    if comparison_request and "comparison" not in metrics:
        metrics.append("comparison")
    profile = re.search(r"(?<![a-z0-9])p0[1-5](?![a-z0-9])", text)
    period = None
    # "Last week" names the requested period unless it only appears as the
    # comparison baseline ("compare this week to last week").
    named_last_week = any(not any(start <= begin and end <= stop for start, stop in baseline_spans)
                          for begin, end in (m.span() for m in re.finditer(r"上周|上一周|last week", text)))
    if today and named_last_week and not re.search(r"比上周|和上周|与上周|with last week|than last week", text):
        end = today - timedelta(days=today.weekday() + 1)
        period = ((end - timedelta(days=6)).isoformat(), end.isoformat())
    elif today and _RECENT_TWO_WEEKS.search(text):
        period = ((today - timedelta(days=13)).isoformat(), today.isoformat())
    elif today and re.search(r"最近[七7]天|过去[七7]天|(?:最近|过去|近)[一1]周|last (?:seven|7) days|past (?:week|seven days|7 days)", text):
        period = ((today - timedelta(days=6)).isoformat(), today.isoformat())
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", text)
    if len(dates) == 2:
        period = tuple(dates)
    elif followup and not period and previous.get("resolved_period"):
        period = tuple(previous["resolved_period"])
    if date_source == "tonight_waking_date" and not detail_metrics and (advice or re.search(
            r"\b(?:should|can|could|will|going to|want to|help)\b|帮我|怎么|如何|想|能不能|可以", text)):
        # "How can I sleep better tonight?" plans ahead; it is not a lookup of a
        # night that hasn't happened.
        explicit = date_source = None
        if task in {"records", "combined"} and not profile:
            task = "health"
    if explicit or date_error:
        period = explicit
        if not knowledge_only and task not in {"definition", "capability"}:
            task = "combined" if advice or interpretation or overview else "records"
    if task == "combined" and interpretation and "awakenings" in metrics:
        topics.add("night_waking")
        metrics.extend(metric for metric in ("awake",) if metric not in metrics)
    if personal_assessment and "mean" not in metrics:
        metrics.append("mean")
    recap = bool(re.search(r"一句话.*(?:回顾|概括|总结)|one sentence.*recap", text))
    unavailable = unavailable_measurement(text)
    if unavailable:
        task = "capability"
    comparison = True if comparison_request or "comparison" in metrics else None
    if record_reference and followup and previous.get("resolved_period") and not explicit and not knowledge_only:
        comparison = previous.get("compare_previous", comparison)
    if re.search(r"不(?:用|要|需要)?(?:再)?比较|只看本期|without comparison|do not compare", text, re.I):
        comparison = False
        metrics = [metric for metric in metrics if metric != "comparison"]
    # After a question about one night, "more or less than last week?" is about
    # the week ending that night; a single night has no weekly comparison.
    night = period or ((selected_query or {}).get("start_date"), (selected_query or {}).get("end_date"))
    about_a_week = baseline_spans or comparison_request or two_weeks or (report and not re.search(r"[这那当]一?[晚天]|日报|\b(?:that|this|the|one) (?:night|day)\b|\bdaily\b", text)) or re.search(r"这周|本周|这一周|哪[天晚]|越来越|\b(?:this|the) week\b|\bwhich night\b|\b(?:worst|best|shortest|longest) night\b|\b(?:lately|recently)\b|\bgetting (?:better|worse)\b", text)
    if (about_a_week or ranked) and task in {"records", "combined"} and not explicit and not knowledge_only and night[0] and night[0] == night[1]:
        try:
            last = date.fromisoformat(night[0])
            if today and re.search(r"这周|本周|这一周|\bthis week\b", text) and 0 <= (today - last).days < 7:
                last = today  # "This week" runs up to last night, even after a question about an earlier one.
            period = ((last - timedelta(days=6)).isoformat(), last.isoformat())
        except (TypeError, ValueError):
            pass
    if period and period[0] == period[1]:
        comparison = False
    # While viewing the 14-day window, "compare with the previous week" means
    # its newer week against its older week, both of which are in the window.
    window = period or ((selected_query or {}).get("start_date"), (selected_query or {}).get("end_date"))
    try:
        window_days = (date.fromisoformat(window[1]) - date.fromisoformat(window[0])).days + 1
    except (TypeError, ValueError):
        window_days = None
    if window_days == 14:
        if comparison and not explicit:
            period = ((date.fromisoformat(window[1]) - timedelta(days=6)).isoformat(), window[1])
        else:
            comparison = False
    if experience_reply and not knowledge_only and not explicit and not profile:
        if previous.get("resolved_period"):
            task = "combined"
            period = tuple(previous["resolved_period"])
            # Feedback is an update, not a request for the previous metric list.
            supporting = ["awake"] if "return_to_sleep" in reply_fields else []
            if requested_detail_metrics(text) and (detail_lookup or interpretation or advice):
                metrics = list(dict.fromkeys((*metrics, *supporting)))
            elif not analysis_request:
                metrics = supporting
            # Keep explicit risk topics; an ordinary report of falling asleep
            # easily must not acquire an insomnia workflow from the word 入睡.
            if not re.search(r"失眠|insomnia|睡不着|can't sleep|cannot sleep", text):
                topics.discard("insomnia")
            topics.update({"night_waking"} if "return_to_sleep" in reply_fields else {"quality", "daytime"})
        else:
            task = "conversation"
    selected_profile = (selected_query or {}).get("profile_id")
    named_profile = profile.group().upper() if profile else (previous.get("profile_id") if followup and not knowledge_only else None)
    subject = answer_subject(text, previous, followup)
    if task in {"records", "combined"} and not knowledge_only:
        if mine:
            named_profile = OWN_PROFILE_ID if selected_profile != OWN_PROFILE_ID else named_profile
            subject = None
    return QueryPlan(task=task, metrics=tuple(metrics), topics=tuple(sorted(topics)), no_caffeine=no_caffeine,
                     experience_reply=experience_reply, experience_fields=reply_fields,
                     include_rule_explanation=compound_rule,
                     include_detail_means=bool("daily" in metrics and re.search(r"平均|均值|\bmean\b|\baverage\b", text)),
                     date_error=date_error, date_source=date_source,
                     no_coffee=no_coffee, caffeine_question=caffeine_question,
                     profile_id=named_profile, period=period,
                     compare_previous=comparison,
                     subject=subject,
                     exact_values=bool(re.search(r"精确|准确(?:的)?(?:数|差|分钟|时长)|确切|具体(?:差|多少|数)|\bexact(?:ly)?\b|\bprecise(?:ly)?\b", text)),
                     brief=bool(re.search(r"一句话|简短|简单说|one sentence|brief|short answer", text)) and not recap,
                     followup=followup, focus_citations=focus,
                     special_population=population_scope(text) == "special",
                     population_scope=population_scope(text),
                     knowledge_only=knowledge_only, compare_sources=compare_sources, brief_record_recap=recap,
                     lead_change=bool(re.search(r"先.*变化|lead with.*change", text)),
                     personal_assessment=personal_assessment, wants_improvement=advice,
                     wants_analysis=analysis_request,
                     sleep_overview=overview, report=report and task == "combined",
                     unavailable_measurement=unavailable,
                     causality_question=bool(own_sleep_why) or bool(re.search(r"(?:记录|数据).*(?:能不能|能否|是否).*(?:判断|证明)|是不是.*造成|caused|causal", text)))


def population_scope(question):
    """Bind a mentioned population to the sleep subject within its clause."""
    text = re.sub(r"没有怀孕|未怀孕|不是孕妇|非孕期|\bnot pregnant\b", "", question.lower())
    special = r"孩子|儿童|宝宝|孕期|怀孕|孕妇|青少年|\bchild(?:ren)?\b|\bbaby\b|\bpregnan\w*|\bteen\w*"
    if not re.search(special, text):
        return "adult"
    if re.search(r"我(?:正在|已经|目前|现在)?(?:怀孕|处于孕期)|我是(?:青少年|儿童)|\bi (?:am|'m) (?:pregnant|a teen)", text):
        return "special"
    # "Do these adult targets apply to a child?" is about the child, even though
    # adults are named first.
    if (re.search(r"\b(?:apply|applies|suitable|valid|okay|ok|safe|work|works|same)\b.{0,30}\b(?:to|for|with)\b.{0,40}(?:" + special + ")", text)
            or re.search(r"(?:适用|适合|套用|用在|用到|用于).{0,12}(?:" + special + ")|(?:" + special + ").{0,10}(?:适用|适合|能用|可以用)", text)):
        return "special"
    sleep = r"睡|失眠|夜醒|sleep|insomnia|awaken|nap"
    adult = r"我自己|我本人|本人|成年人|成人|我的睡眠|我(?!(?:家|的)?(?:孩子|宝宝))|my own|my sleep|\bi\b|\badults?\b"
    adult_target = special_target = False
    for clause in re.split(r"[，,。.!！？?；;\n]|但是|不过|而是|但|\bbut\b", text):
        concern = re.search(sleep + r"|也一样|也有同样问题", clause)
        if not concern:
            continue
        subject_text = clause[:concern.start()]
        special_mentions = list(re.finditer(special, subject_text))
        adult_mentions = list(re.finditer(adult, subject_text))
        has_special = bool(special_mentions)
        has_adult = bool(adult_mentions)
        joint = bool(re.search(r"(?:我|成人).{0,4}(?:和|与|跟|及).{0,4}(?:孩子|宝宝|儿童)|(?:孩子|宝宝).{0,4}(?:和|与|跟).{0,4}我|\b(?:i and my child|my child and i)\b", clause))
        if joint:
            adult_target = special_target = True
        elif has_special and has_adult:
            if adult_mentions[-1].start() > special_mentions[-1].start():
                adult_target = True
            else:
                special_target = True
        elif has_special:
            special_target = True
        elif has_adult:
            adult_target = True
    if adult_target and special_target:
        return "mixed"
    if adult_target:
        return "adult"
    if special_target:
        return "special"
    return "unclear"


def unavailable_measurement(question):
    """Recognize factual clock-time/latency lookups, not general sleep advice."""
    text = question.lower()
    if re.search(r"建议|改善|怎么办|应该|合适|正常|为什么|原因|什么意思|是什么(?:意思|含义)|定义|区别|"
                 r"advice|recommend|should|improve|why|what does.*mean|definition|difference between", text):
        return None
    if not re.search(r"我的?|上周|这周|本周|昨晚|记录|平均|p0[1-5]|几点|my|last week|last night|average|what time|when did", text):
        return None
    # A mixed question still goes through the model, which can answer its
    # supported part and explain the missing fields from the supplied B rules.
    if re.search(r"睡眠时长|睡了多久|睡多久|sleep duration|how (?:long|much).*(?:did i sleep|i slept)", text):
        return None
    if re.search(r"入睡潜伏期|多久.{0,6}(?:入睡|睡着)|(?:入睡|睡着).{0,6}(?:多久|多长)|sleep latency|how long.*(?:fall|fell).*asleep", text):
        return "sleep_latency"
    if re.search(r"就寝时间|上床时间|几点.{0,4}上床|(?:average|my) bedtime|(?:what time|when).*(?:go|went).*bed", text):
        return "bedtime"
    if re.search(r"起床时间|几点.{0,4}起床|(?:average|my) (?:get.up time|rise time)", text):
        return "get_up_time"
    return None


def requested_detail_metrics(text):
    patterns = {
        "sleep_onset": r"入睡(?:时间|时刻)|几点.{0,4}(?:入睡|睡着|睡觉)|sleep.onset|(?:what time|when).*(?:fall|fell).*asleep",
        "wake_time": r"(?:醒来|醒觉)(?:时间|时刻)|几点.{0,4}醒来|wake.up time|wake time|(?:what time|when).*(?:wake|woke).*up",
        "awakenings": r"夜间醒来|夜醒|醒了几次|醒来次数|night.*awakenings|awakening count|\bawakenings\b|\bwake-?ups\b|how many times.*(?:wake|woke)",
        "awake": r"夜间清醒|清醒时长|awake (?:minutes|time|duration)",
    }
    return tuple(name for name, pattern in patterns.items() if re.search(pattern, text, re.I)) + named_stage_metrics(text)


def explain_unavailable_measurement(measurement, language):
    labels = {"bedtime": ("几点上床", "bedtime"),
              "sleep_latency": ("平均需要多久才能入睡", "average time taken to fall asleep"),
              "get_up_time": ("几点离床起床", "get-up time")}
    if measurement not in labels:
        return None
    zh = language == "Chinese"
    label = labels[measurement][0 if zh else 1]
    if zh:
        return (f"“{label}”这一项我算不出来：记录里有睡着和醒来的时刻，但没有上床和离床的时间，而躺下不等于睡着，醒了也不等于起床。[B1:Fields]\n\n"
                "平均几点睡着、几点醒来、夜里醒几次，还有深睡、浅睡和 REM 的时长，这些我都能查。")
    return (f"I can't work out your {label}. The records show when you fell asleep and woke up, but not when you went to bed or got up, and those aren't the same thing. [B1:Fields]\n\n"
            "What I can tell you is when you usually fall asleep and wake up, how often you wake in the night, and how much deep, light and REM sleep you get.")


def search_query(question, plan):
    """Search the user's topic, never the rejected model's invented claims."""
    topics = set(plan.topics)
    if plan.exclude_caffeine:
        topics.discard("caffeine")
    if plan.task in {"health", "combined"} and not topics:
        topics.add("general_advice")
    # Canonical topics work with both Chinese and English source metadata.
    terms = {"general_advice": "sleep advice routine relaxation", "night_waking": "night waking return to sleep daytime impact",
             "persistent_insomnia": "persistent insomnia CBT-I seek help", "breathing": "sleep apnea breathing pauses",
             "medication": "medication melatonin sleep aids", "cbti": "CBT-I", "duration": "how much sleep", "quality": "sleep quality",
             "sleep_stages": "sleep stages", "deep_sleep": "deep sleep", "light_sleep": "light sleep",
             "rem_sleep": "REM", "stage_distribution": "stage distribution", "wearables": "wearable tracker",
             "circadian": "circadian body clock", "sleep_diary": "sleep diary", "naps": "nap",
             "screens": "screen", "relaxation": "relax wind down", "routine": "routine schedule",
             "daytime": "daytime sleep tired", "help": "seek help",
             "activity": "exercise", "weight": "body weight"}
    if topics:
        return " ".join(terms.get(topic, topic.replace("_", " ")) for topic in sorted(topics))[:500]
    return question[:500]
