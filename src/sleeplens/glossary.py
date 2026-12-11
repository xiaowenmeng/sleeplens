"""Sleep terms explained from the included sources, without the AI model.

Only a question that asks purely what a term means (or how two terms differ) is
answered here. "What is my deep sleep?" asks for a number and is a lookup.
Every sentence paraphrases the passage it cites; extend both together.
"""

import re

# name: (wording, is a recorded value, Chinese, English)
TERMS = {
    "nrem": (r"non[- ]?rem(?: sleep)?|nrem(?: sleep)?|非快速眼动(?:睡眠|期)?|非rem(?:睡眠)?", False,
             "**非快速眼动睡眠（非REM）**是REM以外的睡眠，分三期：N1是从清醒到睡着的过渡，N2是已经睡稳的阶段，N3就是深睡。[H6:NREM]",
             "**Non-REM sleep** is all sleep that isn't REM. It has three stages: N1, the transition from being awake; N2, established sleep; and N3, which is deep sleep. [H6:NREM]"),
    "deep": (r"deep[- ]?(?:wave )?sleep|slow[- ]wave sleep|sws|n3(?: sleep| stage)?|stage (?:3|n3)(?: sleep)?|深度?睡眠?|慢波睡眠|深睡(?:期|阶段)", True,
             "**深睡**是非快速眼动睡眠里的N3期，也叫慢波睡眠，前半夜通常比较多。[H6:NREM][H6:Pattern]",
             "**Deep sleep** is the N3 stage of non-REM sleep, also called slow-wave sleep. You tend to get more of it early in the night. [H6:NREM][H6:Pattern]"),
    "light": (r"light[- ]?sleep|浅度?睡眠?|浅睡(?:期|阶段)", True,
              "**浅睡**包括N1和N2两期：N1是刚从清醒过渡到睡着，N2是已经睡稳但还没到深睡。[H6:NREM]记录里把这两期合在一起算。[B1:ProductStages]",
              "**Light sleep** covers two stages: N1, the transition from being awake, and N2, established sleep that isn't yet deep. [H6:NREM] Your records add the two together. [B1:ProductStages]"),
    "rem": (r"rem(?:[- ]sleep| stage)?|rapid eye movement(?: sleep)?|rem(?:睡眠|期|阶段)|快速眼动(?:睡眠|期)?", True,
            "**REM**是快速眼动睡眠。这时大脑活动和清醒时相似，常常会做梦，肌肉一般是放松的；后半夜通常比较多。[H6:REM][H6:Pattern]",
            "**REM sleep** stands for rapid eye movement sleep. Your brain is about as active as when you're awake, dreaming is common, and your muscles normally relax. You tend to get more of it later in the night. [H6:REM][H6:Pattern]"),
    "stages": (r"sleep[- ]stages?|stages? of sleep|sleep (?:cycles?|phases?)|睡眠(?:阶段|分期|周期)", False,
               "**睡眠阶段**分两大类：非快速眼动睡眠（浅睡N1、N2和深睡N3）和REM（快速眼动睡眠）。它们整晚交替出现，前半夜深睡多一些，后半夜REM多一些。[H6:NREM][H6:REM][H6:Pattern]",
               "**Sleep stages** fall into two groups: non-REM sleep (light stages N1 and N2, and deep stage N3) and REM sleep. They repeat through the night, with more deep sleep early on and more REM later. [H6:NREM][H6:REM][H6:Pattern]"),
    "awakenings": (r"night[- ]?(?:time )?awakenings?|awakenings?|夜醒(?:次数)?|夜间醒来(?:次数)?", True,
                   "**夜醒次数**是睡着以后、早上最终醒来之前，中途醒来的次数，最后一次醒来不算。[B1:ProductStages]",
                   "**Awakenings** are the times you woke between falling asleep and your final wake-up. The final wake-up itself isn't counted. [B1:ProductStages]"),
    "awake": (r"awake (?:time|minutes)|time awake|waso|wake after sleep onset|(?:夜间|中途|夜里)?清醒(?:时间|时长|分钟数?)", True,
              "**夜间清醒时长**是睡着以后、最终醒来之前，中途醒着的时间加起来。[B1:ProductStages]",
              "**Time awake** is the total time you were awake between falling asleep and your final wake-up. [B1:ProductStages]"),
    "sleep_onset": (r"sleep[- ]onset(?: time)?|入睡(?:时间|时刻)", True,
                    "**入睡时间**是真正睡着的时刻，和上床的时间不是一回事。[B1:Fields][H9:Diary]",
                    "**Sleep onset** is the moment you fall asleep, which isn't the same as when you went to bed. [B1:Fields][H9:Diary]"),
    "wake_time": (r"(?:final )?wake[- ]?(?:up )?time|final (?:wake[- ]?up|awakening)|(?:最终)?醒来(?:时间|时刻)", True,
                  "**醒来时间**是这一觉最后醒来的时刻，不一定等于起床的时间。[B1:Fields][H9:Diary]",
                  "**Wake-up time** is your final awakening, which isn't necessarily when you got out of bed. [B1:Fields][H9:Diary]"),
    "latency": (r"sleep (?:onset )?latency|入睡潜伏期|入睡(?:耗时|所需时间)", False,
                "**入睡潜伏期**是从上床想睡到真正睡着花的时间。[H9:Diary]记录里没有上床时间，所以这一项我算不出来。[B1:ProductStages]",
                "**Sleep latency** is how long it takes you to fall asleep after going to bed. [H9:Diary] Your records don't include bedtime, so I can't work it out for you. [B1:ProductStages]"),
    "quality": (r"(?:good )?(?:sleep quality|quality (?:of )?sleep)|睡眠质量", False,
                "**睡眠质量**好，指的是睡得连续、醒来觉得恢复了精神。睡够了还是困、夜里反复醒，都是看质量时要留意的。[H1:Quality]它和睡了多久不是一回事，记录里也没有质量评分。[B1:Fields]",
                "**Good sleep quality** means sleep that is uninterrupted and refreshing. Still feeling tired after enough sleep, or waking repeatedly, are signs worth noticing. [H1:Quality] It isn't the same as how long you slept, and your records contain no quality score. [B1:Fields]"),
    "insomnia": (r"insomnia|失眠(?:症)?", False,
                 "**失眠**一般指睡不着、容易醒，或者醒得太早又睡不回去，白天还会觉得没休息好、犯困或难以集中精神。[H8:NightWaking]持续三个月左右算长期。[H4:WhenToSeekHelp]是不是失眠要由医生判断，光看记录定不了。",
                 "**Insomnia** generally means trouble falling or staying asleep, or waking early and not getting back to sleep, along with feeling unrefreshed, sleepy or unfocused in the day. [H8:NightWaking] It's considered long-term at around three months. [H4:WhenToSeekHelp] Only a doctor can say whether someone has it; records alone can't."),
    "apnea": (r"(?:obstructive )?sleep apn(?:o)?ea|apn(?:o)?ea|osa|(?:阻塞性)?睡眠呼吸(?:暂停|中止)(?:综合征|症)?|呼吸暂停", False,
              "**睡眠呼吸暂停**是一种和睡眠中呼吸有关的问题。常见表现有反复大声打鼾、呼吸停顿或喘气，白天还很困。有这些表现不等于就是它，但值得去问医生，可能要做睡眠检查。我这里的记录看不出来。[H5:BreathingSymptoms]",
              "**Sleep apnea** is a problem with breathing during sleep. Possible signs are repeated loud snoring, pauses in breathing or gasping, especially with daytime sleepiness. Having them doesn't prove it, but they're worth raising with a doctor, who may suggest a sleep study. Your records can't show it. [H5:BreathingSymptoms]"),
    "clock": (r"circadian (?:rhythms?|clock|cycle)|(?:body|internal|biological) clock|sleep[-/ ]wake cycle|昼夜节律|生物钟|睡眠节律|生理时钟", False,
              "**生物钟**（昼夜节律）是身体内部调节什么时候困、什么时候醒的时钟，会受光线明暗影响。每个人不一样，有人习惯早起，有人习惯晚睡。[H7:Clock]",
              "Your **body clock**, or circadian rhythm, is the internal timing that helps regulate when you sleep and wake. Light and darkness act as its cues, and people differ: some naturally wake early, others stay up later. [H7:Clock]"),
    "melatonin": (r"melatonin|褪黑素", False,
                  "**褪黑素**由身体释放，和入睡有关；晚上的强光会干扰它的释放，让人更难睡着。[H7:EveningLight]作为补充剂，目前的证据还不能说明它能有效治疗失眠，想吃的话先问医生或药师。[H3:Medicines]",
                  "**Melatonin** is something your body releases that is linked to falling asleep. Bright light late in the evening can interfere with it. [H7:EveningLight] As a supplement, it hasn't been shown to be an effective insomnia treatment, so ask a doctor or pharmacist first. [H3:Medicines]"),
    "cbti": (r"cbt[- ]?i|cognitive behaviou?ral therapy for insomnia|失眠(?:的)?认知行为(?:疗法|治疗)", False,
             "**CBT-I**是针对失眠的认知行为疗法，通常是长期失眠的首选治疗，一般做六到八周，包括调整对睡眠的想法、放松练习、睡眠知识和行为方法。最好在专业人员指导下进行。[H3:CBTI]",
             "**CBT-I** is cognitive behavioral therapy for insomnia, usually the first treatment for long-term insomnia. It runs about six to eight weeks and covers thoughts about sleep, relaxation, education and behavioral techniques, ideally guided by a professional. [H3:CBTI]"),
    "diary": (r"sleep (?:diary|log|journal)|睡眠(?:日记|日志)", False,
              "**睡眠日记**用来记下每天的睡觉和醒来时间、小睡、白天困不困，以及咖啡因、酒精和运动，看医生时很有用。[H9:Diary]",
              "A **sleep diary** is a daily note of when you slept and woke, naps, daytime sleepiness, caffeine or alcohol, and exercise. It's useful to bring to a doctor. [H9:Diary]"),
    "coverage": (r"(?:record )?coverage|(?:记录)?覆盖率", True,
                 "**记录覆盖率**是有记录的晚数除以所选的总晚数，没有记录的晚上不会当成零。[B2:Coverage]",
                 "**Coverage** is the number of nights with a record divided by the number of nights you selected. Nights without one aren't counted as zero. [B2:Coverage]"),
}
_STAGES = {"deep", "light", "rem"}
_ONE = "(?:" + "|".join(entry[0] for entry in TERMS.values()) + ")"
_LIST = rf"(?P<terms>{_ONE}(?:\s*(?:,|，|、|/|&|\band\b|\bor\b|和|与|跟|及|还有|\bvs\.?|\bversus\b|\bfrom\b|\bthan\b)+\s*{_ONE}){{0,3}})"
_LEAD = r"(?:(?:hi|hello|hey|so|and|ok|okay|please|sorry|quick question|你好|请问|那么?|想问一?下|我想知道|请|麻烦)[\s,，:：]*)*(?:(?:can|could|would) you (?:please )?(?:tell me |explain (?:to me )?)?|i (?:want|would like|'d like) to know |do you know |能不能|可以|能)?\s*"
_TAIL = r"\s*(?:exactly|actually|again|please|to me|for me|in (?:simple|plain) (?:terms|words|english)|呢|啊|呀|吗|来着)*\W*"
_ASKS = tuple(re.compile(_LEAD + body + _TAIL, re.I) for body in (
    # Says outright that the meaning is wanted.
    rf"(?:what(?:'s| is| are|s) (?:meant by|the (?:meaning|definition) of)|what do(?:es)? (?:the (?:term|word) )?(?=.*\b(?:mean|stand for|refer to)\b)|the meaning of|(?:the )?definition of|define|explain|describe|tell me (?:about|what)|what do you mean by) ?(?:an? |the )?{_LIST}(?: (?:mean|means|stands? for|is|are|refers? to|means?))?",
    rf"{_LIST} (?:meaning|definition|explained)", rf"(?=.*\b(?:vs\.?|versus)\s){_LIST}",
    rf"(?:what(?:'s| is| are) )?(?:the )?differences? between (?:the )?{_LIST}", rf"how (?:is|are|do|does) {_LIST} (?:differ|different)", rf"how (?:is|are|do|does) (?P<first>{_ONE}) (?:differ(?:ent)?) (?:from|to|than) (?P<second>{_ONE})",
    rf"(?:帮我|给我)?(?:解释|说明|介绍|讲讲|说说|讲解)(?:一下|下)?(?:什么是|什么叫)?{_LIST}(?:是什么(?:意思)?|的(?:意思|含义|定义|区别))?",
    rf"(?:什么是|什么叫|啥是|啥叫|何为){_LIST}",
    rf"{_LIST}(?:到底|究竟|具体|分别)?(?:都)?(?:是什么(?:意思|东西|概念)?|是啥(?:意思)?|什么意思|啥意思|指(?:的是)?什么|是指什么|的(?:意思|含义|定义)(?:是什么)?|怎么定义|(?:之间)?(?:的)?(?:有(?:什么|啥|何))?(?:区别|不同|差别)(?:是什么|在哪里?)?)",
))
# "What is deep sleep?" is a definition; "what is the wake-up time?" is a lookup.
_WHAT_IS = re.compile(_LEAD + rf"what(?:'s| is| are|s) (?:an? )?{_LIST}" + _TAIL, re.I)
_WHAT_IS_THE = re.compile(_LEAD + rf"what(?:'s| is| are) the {_LIST}" + _TAIL, re.I)
_LOOKUP_LIKE = {name for name, entry in TERMS.items() if entry[1]} - _STAGES


def _names(text):
    """Terms in order of mention; "non-REM" is not also "REM"."""
    found = []
    for match in re.finditer(_ONE, text, re.I):
        found.append(next(name for name, entry in TERMS.items() if re.fullmatch(entry[0], match.group(), re.I)))
    return list(dict.fromkeys(found))


def defined_terms(question):
    """The terms a pure definition question asks about, or an empty list."""
    if not isinstance(question, str) or len(question) > 160:
        return []
    text = re.sub(r"\s+", " ", question.replace("’", "'")).strip()
    # "deep and light sleep" names both stages.
    text = re.sub(r"\b(deep|light)(?=(?: sleep)?(?:,| and| or| vs\.?| versus| &) (?:deep|light|rem)\b)(?! sleep)", r"\1 sleep", text, flags=re.I)
    for pattern in _ASKS:
        if match := pattern.fullmatch(text):
            groups = match.groupdict()
            return _names(groups["terms"]) if groups.get("terms") else _names(f"{groups['first']} , {groups['second']}")
    if match := _WHAT_IS.fullmatch(text):
        names = _names(match["terms"])
        return [] if set(names) & _LOOKUP_LIKE else names
    if match := _WHAT_IS_THE.fullmatch(text):
        names = _names(match["terms"])
        return [] if any(TERMS[name][1] for name in names) else names
    return []


def definition_reply(question, language, *, tip=True):
    """(text, citations) explaining the terms asked about, or None."""
    names = defined_terms(question)
    if not names:
        return None
    zh = language == "Chinese"
    parts = [TERMS[name][2 if zh else 3] for name in names]
    if tip and set(names) & (_STAGES | {"stages", "nrem"}):
        parts.append("想看你自己的，可以问“昨晚深睡多少”。" if zh else "To see yours, try \"How much deep sleep did I get last night?\"")
    text = "\n\n".join(parts)
    return text, list(dict.fromkeys(re.findall(r"\[([BH]\d+:[A-Za-z0-9_-]+)\]", text)))
