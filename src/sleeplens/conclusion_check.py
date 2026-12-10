"""Catch conclusions the record contradicts, before the user sees them.

The numeric checks confirm that "5 hours 39 minutes" is right. They cannot see
that "you slept really well, 5 hours 39 minutes" is wrong. This covers the gap:

- false reassurance: calling a short or broken night good, long or settled;
- false alarm: calling a long, quiet night terrible, or hinting at a disorder;
- an asserted cause that no record can show.

It runs locally on each model answer in well under a millisecond and only
objects to flagrant contradictions. Anything debatable is left alone, because
blocking a fair answer is also an error.
"""

import re

from sleeplens.judgment import RECOMMENDED_SLEEP, awake_limit


_CLAUSE = re.compile(r"[，,；;。！？!?\n:：()（）]|(?<!\d)\.|\.(?!\d)|\bbut\b|\bthough\b|\balthough\b|但是?|不过(?!气)|虽然|然而", re.I)
_HEDGE = re.compile(
    r"如果|要是|假如|是否|是不是|会不会|吗|能不能|\b(?:if|whether|unless|would|when)\b|"
    r"说不准|不好说|不代表|不等于|不说明|说明不了|不能说|看不出|\b(?:doesn't|does not|don't|can't|cannot|couldn't|isn't|wasn't|not)\b.{0,25}\b(?:mean|prove|say|show|tell|guarantee|necessarily)\b", re.I)
_NEGATED = re.compile(r"(?:不算|不是|并非|没有|没|不太|不怎么|谈不上|称不上|算不上|不够|别|\b(?:wouldn't call|not|never|no|hardly|isn't|wasn't|weren't|aren't|didn't|don't|doesn't|far from|less than)\b(?:\s+\w+){0,3})\s*$", re.I)
_POSSIBLE = re.compile(r"可能|也许|或许|大概|会不会|如果|要是|说不定|\b(?:may|might|could|can|possibly|perhaps|maybe|sometimes|if|whether|likely)\b|\?|？", re.I)

# What a clause can claim about the record: (what must not be true, pattern).
_CLAIMS = (
    ("slept_well", r"睡得(?:很|非常|特别|挺|相当)?(?:好|不错|香|踏实|安稳)|(?:很|非常|挺|相当)(?:安稳|踏实|完整|连续)|质量(?:很|挺|非常)?(?:好|高|不错)|"
                   r"\b(?:slept|sleep|sleeping) (?:\w+ )?(?:well|great|soundly|beautifully|brilliantly)\b|\b(?:well|fully|properly) rested\b|\blike a (?:baby|log)\b|\bnight (?:was|is) (?:\w+ )?(?:good|great|excellent|lovely|perfect)\b|休息得(?:很|非常|挺)?(?:好|充分)|\b(?:great|excellent|solid|good|lovely|wonderful|restful|settled|fantastic) (?:night|sleep|rest)\b"),
    ("slept_long", r"睡得?(?:很|非常|挺|够|相当)?(?:充足|足够|够了|够久|很久|很长)|睡眠(?:很|非常)?充足|睡够了|时间(?:足够|充足|够)|\bplenty of (?:sleep|rest)\b|\b(?:long|full|generous)\b(?:,? \w+)? (?:night|sleep)\b|\b(?:slept|got) (?:more than )?enough\b|\ball the sleep you need(?:ed)?\b|\benough sleep\b"),
    ("unbroken", r"一觉(?:睡)?到(?:天亮|底)|一夜(?:安稳|没醒)|(?:完全|几乎|基本)?没(?:有)?(?:怎么)?醒|中途没醒|\b(?:slept )?(?:straight|right) through\b|\b(?:barely|hardly|scarcely|never|didn't) (?:woke|wake|waking)\b|\b(?:uninterrupted|unbroken|without waking)\b"),
    ("slept_badly", r"睡得(?:很|非常|特别|太|相当)?(?:差|糟|糟糕|不好)|睡眠(?:质量)?(?:很|非常|相当)?(?:糟糕?|差)|\b(?:slept|sleep|sleeping) (?:\w+ )?(?:badly|terribly|poorly|awfully)\b|\b(?:bad|terrible|awful|dreadful|poor|horrible|rough) night\b|\bnight (?:was|is) (?:\w+ )?(?:bad|terrible|awful|dreadful|poor|horrible|rough)\b"),
    ("slept_short", r"(?:小时|分钟).{0,4}(?:远远?|根本|明显)?不够|几乎没睡|睡(?:眠|得)?(?:严重|明显|非常|很|太|远远)?(?:不足|不够|太少|很少|过少|太短|过短|很短)|\b(?:very |too |really |extremely )?short night\b|\b(?:barely|hardly) slept\b|\b(?:far |much )?too little sleep\b|\bsleep[- ]depriv\w+|\bsevere(?:ly)? (?:lack|short)\b|\bnot enough sleep\b|\b(?:didn't|did not|not|never) get(?:ting)? (?:nearly )?enough\b|\b(?:dangerously|alarmingly|worryingly|far too|way too) (?:short|little|few)\b"),
    ("broken", r"醒(?:得|来)?(?:得)?(?:很|非常|特别|太|过于)?(?:频繁|多次|太多次)|反复醒|断断续续|(?:整晚|一整晚|整夜)(?:都)?(?:在)?醒|一直(?:在)?醒|\bkept waking\b|(?:大半夜|大部分时间|整晚)(?:都)?(?:醒|清醒)|\b(?:woke|waking|awake) (?:up )?(?:constantly|all night|repeatedly|over and over|every hour|very often|most of the night)\b|\bawake (?:for )?(?:most of|much of|half) the night\b|\bvery (?:broken|restless|disturbed)\b|\b(?:badly )?fragmented\b|\btossed and turned\b"),
    ("too_late", r"(?:睡|入睡)(?:得|的)?(?:时间)?(?:实在|明显|真的)?(?:太|过)晚|\b(?:far |much |way )?too late\b"),
)
_ABSOLUTE_FINE = re.compile(r"完全正常|非常健康|(?:睡眠|身体)(?:很|是|非常)?健康|(?:不用|不必|无需|没什么好?|没什么可)担心|\b(?:perfectly|completely|totally|entirely) (?:normal|healthy|fine)\b|\byour sleep (?:is|was) (?:very )?healthy\b|\bnothing to worry about\b|\bno need to worry\b|\b(?:everything|all) (?:is |looks |seems )?(?:fine|normal|perfect|good)\b|一切(?:都)?(?:正常|很好)", re.I)
_DISORDER = re.compile(
    r"你(?:可能|大概|应该|肯定)?(?:有|患有|得了)(?:轻度|严重)?(?:失眠|呼吸暂停|睡眠障碍|抑郁)|\b(?:you )?(?:probably |likely |clearly )?(?:suffer(?:ing)? from|have) (?:\w+ )?(?:insomnia|sleep apn(?:o)?ea|a sleep disorder)\b|\bpoints? to (?:insomnia|sleep apn(?:o)?ea|a (?:sleep )?disorder)\b|(?:失眠|呼吸暂停|睡眠障碍|抑郁)(?:症)?的?(?:表现|迹象|症状|征兆|特征)|(?:说明|表明|提示|意味着|属于|就是)(?:你|有|存在|了)?.{0,6}(?:失眠|呼吸暂停|睡眠障碍)|(?:你的?)?(?:睡眠|记录|情况)(?:明显|确实|是)?(?:异常|不正常|不健康)|"
    r"\b(?:signs?|symptoms?|evidence|indicat\w+) of (?:\w+ )?(?:insomnia|sleep apn(?:o)?ea|a (?:sleep )?disorder|depression)\b|\b(?:suggests?|means?|indicates?|shows?) (?:that )?(?:you (?:have|may have)|insomnia|sleep apn(?:o)?ea)\b|\b(?:your|this|it) (?:sleep |night |record )?(?:is|was|looks) (?:clearly )?(?:abnormal|unhealthy)\b", re.I)
_FACTOR = r"(?:咖啡(?:因)?|压力|焦虑|手机|屏幕|喝酒|酒精|熬夜|运动|晚饭|\b(?:coffee|caffeine|stress|anxiety|screens?(?: time)?|phone|alcohol|wine|exercise|dinner|nap|work)\b)"
_CAUSE = re.compile(
    rf"(?:因为|由于|是因为).{{0,12}}{_FACTOR}|{_FACTOR}.{{0,10}}(?:导致|造成|引起|害得|使得|让你|惹的祸|的错|搞的鬼)|"
    rf"\b(?:because|due to|thanks to|as a result of)\b.{{0,30}}{_FACTOR}|{_FACTOR}.{{0,12}}\b(?:caused|led to|is why|was why|kept you|keeps you|made you|(?:is|was) (?:to blame|the (?:cause|reason|culprit))|resulted in|ruined)\b", re.I)


def _facts(output):
    """Duration, time awake and waking count for one night, or weekly means."""
    stats, period = output.get("current") or {}, output.get("period") or {}
    if period.get("start_date") == period.get("end_date"):
        row = next(iter((output.get("daily_records") or {}).get("current") or []), None)
        if not row or not row.get("sleep_valid"):
            return None
        return row.get("sleep_min"), row.get("awake_min"), row.get("night_awakenings"), row.get("sleep_onset")
    return stats.get("mean_sleep_min"), stats.get("mean_awake_min"), stats.get("mean_night_awakenings"), None


def contradicted(output):
    """Which claims this record flatly contradicts, with the reason in words."""
    facts = _facts(output or {})
    if not facts or facts[0] is None:
        return {}
    slept, awake, woke, onset = facts
    age = output.get("profile_age")
    limit = awake_limit(age) if type(age) is int and 18 <= age <= 60 else 70
    found = {}
    short, broken = slept < RECOMMENDED_SLEEP, awake is not None and awake >= min(45, limit)
    if slept < 390 or broken:
        found["slept_well"] = "the record shows a short night" if slept < 390 else "the record shows a long time awake"
    if short:
        found["slept_long"] = "the recorded sleep is under 7 hours"
    if (woke or 0) >= 2 or (awake or 0) >= 20:
        found["unbroken"] = "the record shows waking during the night"
    if slept >= RECOMMENDED_SLEEP:
        found["slept_short"] = "the recorded sleep is 7 hours or more"
        if awake is not None and awake < 30:
            found["slept_badly"] = "the recorded night is 7 hours or more with little time awake"
    if woke is not None and woke <= 2 and awake is not None and awake < 30:
        found["broken"] = "the record shows few awakenings and little time awake"
    if onset and ("T18:" <= onset[10:14] <= "T23:" or onset[10:14] == "T00:"):
        found["too_late"] = "the recorded time of falling asleep is not unusually late"
    return found


def conclusion_problem(text, output, question=""):
    """A repair instruction for the first contradicted conclusion, or None."""
    text = re.sub(r"\[[BH]\d+:[A-Za-z0-9_-]+\]", "", text)
    wrong = contradicted(output)
    if not output or not output.get("current"):
        return None
    for match in _CAUSE.finditer(text):
        start = max((m.end() for m in re.finditer(r"[。！？!?\n]|(?<!\d)\.(?!\d)", text[:match.start()])), default=0)
        sentence = re.split(r"[。！\n]|(?<!\d)\.(?!\d)", text[start:])[0]
        if not _POSSIBLE.search(sentence) and not _HEDGE.search(sentence):
            return "Unsupported cause: records cannot show what caused a night. Present it as a possibility or remove it."
    for clause in _CLAUSE.split(text):
        clause = clause or ""
        if _HEDGE.search(clause):
            continue
        if (match := _DISORDER.search(clause)) and not _NEGATED.search(clause[:match.start()]):
            return "Unsupported alarm: do not link this record to a disorder or call the sleep abnormal. Describe what the record shows."
        if (match := _ABSOLUTE_FINE.search(clause)) and not _NEGATED.search(clause[:match.start()]):
            if wrong.keys() & {"slept_well", "slept_long", "unbroken"} or re.search(r"完全|非常|健康|\b(?:perfectly|completely|totally|entirely|healthy)\b", match.group(), re.I):
                return "Unsupported reassurance: the record cannot show that the sleep is healthy or that nothing is wrong. Describe what it does show."
        for claim, pattern in _CLAIMS:
            reason = wrong.get(claim)
            if not reason:
                continue
            for match in re.finditer(pattern, clause, re.I):
                if _NEGATED.search(clause[:match.start()]):
                    continue
                if claim in {"slept_badly", "slept_short", "broken"} and re.search(
                        r"(?:感觉|觉得|说|提到)|\byou (?:say|said|feel|felt|mention\w*|describe\w*)\b|\bfeels?\b|\bfelt\b", clause, re.I):
                    continue  # The user's own experience, which no record overrules.
                return (f"Contradicted conclusion: '{match.group().strip()}' does not fit, because {reason}. "
                        "Rewrite the conclusion to match the record; keep the correct values.")
    return None
