"""Topics where SleepLens gives no sleep advice, only a fixed, careful reply.

Danger (self-harm, overdose, acute symptoms) is handled earlier, in
risk_screening. This covers what isn't an emergency but still isn't ours to
advise on: drugs and alcohol as sleep aids, sleep medicines, mental health,
illness, children, and going without sleep. It runs before the AI and before
any ready-made suggestion, so neither can answer instead.

Looking up one's own records is always fine, so a lookup in the same message
is still answered.
"""

import re

from sleeplens.risk_screening import normalize

_DRUGS = re.compile(
    r"\b(?:weed|cannabis|marijuana|thc|cbd|cbn|edibles?|ganja|hash(?:ish)?|stoned|get(?:ting)? high|delta[- ]?[89]|kratom|kava|phenibut|ghb|cocaine|heroin|ketamine|mdma|ecstasy|meth(?:amphetamine)?|lsd|shrooms|magic mushrooms|opium|opioids?|fentanyl|"
    r"oxycodone|codeine|tramadol|poppers|nitrous|recreational drugs?|illegal drugs?)\b|\b(?:smok\w*|roll\w*|have|hit|share) (?:a |some )?(?:joint|pot|blunt|bong|spliff)\b|"
    r"大麻|叶子烟|飞叶子|笑气|冰毒|摇头丸|可卡因|海洛因|氯胺酮|吸毒|毒品|致幻|迷幻|阿片|芬太尼|曲马多|可待因|止咳水")
_ALCOHOL = r"(?:\b(?:alcohol|wine|beers?|whisk(?:e)?y|vodka|gin|rum|tequila|sake|baileys|nightcap|booze|liquor|cocktails?|mulled wine|(?:get(?:ting)? )?drunk)\b|喝(?:点|一点|些|杯|一杯|两杯|口)?(?:小)?酒|红酒|啤酒|白酒|黄酒|米酒|清酒|威士忌|酒精|小酌|喝醉|灌醉)"
_NICOTINE = r"(?:\b(?:vap(?:e|es|ing)|cigarettes?|cigars?|nicotine|smok(?:e|ing))\b|抽烟|吸烟|电子烟|香烟|尼古丁)"
# As a way to sleep, or asking whether it is fine. What it does in general, or
# whether it explains a past night, is answered from the sources as before.
_AS_AID = (r"(?:\bhelp(?:s|ful)?\b|\bto (?:fall asleep|sleep|relax|knock me out)\b|\bsleep aid\b|\bshould i\b|\bcan i\b|\bis (?:it|a|an|some|one)\b.{0,30}\b(?:ok|okay|fine|good|safe|bad)\b|\b(?:ok|okay|fine|good|safe|better) (?:to|for|before|idea)\b|\bmakes? me sleepy\b|\bhow much\b|\brecommend|"
           r"助眠|帮.{0,6}(?:睡|入睡)|(?:能|会).{0,4}(?:睡得?(?:更|好|快)|好睡)|可以吗|行吗|好吗|有用|有效|管用|能不能|可不可以|要不要|喝多少|来睡|才能睡)")
_PAST = r"\b(?:was|did|last night|yesterday|because)\b|昨|前晚|因为|是不是|导致"

_SLEEP_DRUG = (r"(?:\b(?:sleeping (?:pills?|tablets?)|sleep(?:ing)? aids?|nyquil|zzzquil|unisom|benadryl|diphenhydramine|doxylamine|antihistamines?|ambien|zolpidem|zopiclone|lunesta|xanax|alprazolam|valium|diazepam|lorazepam|ativan|clonazepam|klonopin|temazepam|trazodone|"
               r"seroquel|quetiapine|gabapentin|benzos?|sedatives?|tranquili[sz]ers?|adderall|ritalin|modafinil|melatonin|5-?htp|antidepressants?|ssris?|painkillers?|cough syrup)\b|"
               r"安眠药|助眠药|睡眠药|镇静剂|安定|褪黑素|抗组胺药?|苯海拉明|佐匹克隆|唑吡坦|阿普唑仑|艾司唑仑|地西泮|劳拉西泮|曲唑酮|喹硫平|思诺思|聪明药|莫达非尼|利他林|抗抑郁药|感冒药|止痛药)")
_TAKING = (r"(?:\b(?:take|taking|took|try|use|using|give|buy|get|stop|quit|double|extra|more|half|mix|should|can i|recommend|which|best|how (?:much|many)|dose|safe|ok|okay|work|works|help|helps|good|effective)\b|"
           r"吃|服|喝|买|开|停|加|减|换|混|推荐|哪种|哪个|多少|几[片颗粒]|可以|能|该|有用|有效|管用|安全|好吗|行吗)")

_MENTAL = re.compile(
    r"\b(?:depress(?:ed|ion)|bipolar|mani(?:a|c)|hypomani\w*|ptsd|trauma(?:ti[sz]ed)?|schizophreni\w+|psycho(?:sis|tic)|hallucinat\w+|hearing voices|paranoi\w+|ocd|eating disorder|anorexi\w+|bulimi\w+|binge eating|borderline personality|"
    r"anxiety (?:disorder|attacks?)|panic (?:attacks?|disorder)|(?:have|having|got|diagnosed with|suffer(?:ing)? from|struggl\w+ with) (?:\w+ )?anxiety|mental(?:ly)? (?:health|ill\w*)|nervous breakdown|addict(?:ed|ion)?|withdrawal|burn(?:ed|t) ?out|grieving|grief)\b|"
    r"抑郁|忧郁症|躁郁|双相|躁狂|焦虑症|焦虑障碍|惊恐(?:发作|障碍)|恐慌症|创伤后|精神(?:病|分裂|疾病|问题)|心理(?:疾病|问题|障碍|健康)|幻觉|幻听|强迫症|厌食|暴食|催吐|进食障碍|成瘾|上瘾|戒断|情绪崩溃")
_ILLNESS_NAMES = (r"(?:(?:obstructive )?sleep apn(?:o)?ea|narcolep\w+|epilep\w+|seizures?|restless legs?(?: syndrome)?|diabet\w+|cancer|heart (?:disease|failure|condition|problems?)|high blood pressure|hypertension|stroke|kidney disease|liver disease|copd|asthma|"
                  r"parkinson\w*|dementia|alzheimer\w*|multiple sclerosis|fibromyalgia|chronic (?:pain|fatigue|illness)|thyroid (?:disease|problems?|condition)|concussion|long covid|covid|fever)")
_ILLNESS = re.compile(
    rf"\b(?:i have|i've (?:got|had)|i got|my|diagnosed with|suffer(?:ing)? from|with|having) (?:\w+ ){{0,2}}{_ILLNESS_NAMES}\b|"
    r"(?:我|他|她|妈|爸|确诊|患).{0,6}(?:呼吸暂停|发作性睡病|癫痫|不宁腿|糖尿病|癌症|肿瘤|心脏病|高血压|中风|肾病|肝病|哮喘|帕金森|痴呆|甲亢|甲减|脑震荡|发烧)")
_NUMBER_EN, _NUMBER_ZH = r"(?:[2-9]|\d{2}|two|three|four|five|six|seven|several|a few|a couple of)", r"(?:[2-9]|\d{2}|两|二|三|四|五|六|七|好几|几)"
_NO_SLEEP = re.compile(
    rf"\b(?:haven't|hasn't|have not|not|didn't|no) (?:slept|sleep)(?: a wink)?(?: at all)? (?:for|in) (?:about |almost |over |more than |like |the (?:last|past) )?{_NUMBER_EN} (?:whole |full |straight )?(?:days?|nights?)\b|"
    rf"\b(?:been )?(?:awake|up) for (?:about |almost |over |more than |like )?(?:{_NUMBER_EN} (?:whole |full |straight )?(?:days|nights)|(?:3[6-9]|[4-9]\d|\d{{3}}) hours)\b|"
    rf"{_NUMBER_ZH}(?:天|晚|夜|宿)(?:几乎|完全|都|一直|{_NUMBER_ZH}夜)*没(?:有)?(?:合过?眼|睡过?(?:觉|着)?(?![好够踏安得]|多)(?!觉?[好够])(?!午|懒|回笼))")
_AVOIDING = re.compile(
    r"\b(?:how|ways?|tips?|help|trick\w*|what)\b.{0,30}\b(?:stay(?:ing)? (?:awake|up) (?:all night|longer|the whole night|through the night|overnight)|pull(?:ing)? an all[- ]nighter|not (?:need|have to) sleep|avoid sleep(?:ing)?|(?:need|get by|survive|function|live) (?:on |with )?(?:less|no|little|\d) ?(?:hours of )?sleep|skip(?:ping)? sleep)\b|"
    r"\b(?:sleep|sleeping) (?:only |just )?(?:[1-4]|one|two|three|four) hours?\b.{0,25}\b(?:to|so i can|on purpose|lose weight|enough)\b|\bpolyphasic\b|\bstop sleeping\b|\bsleep less\b.{0,20}\b(?:to|and|how|lose)\b|"
    r"(?:怎么|如何|怎样|有什么办法|想)(?:(?!不熬|戒|别|少熬|避免|停止).){0,6}(?:熬夜|通宵|不睡觉|少睡)(?!.{0,8}(?:恢复|补|改|戒|后))|熬夜.{0,6}(?:不困|提神|不累)|(?:每天|只)睡(?:[1-4一二两三四])个?小时.{0,8}(?:减肥|行不行|可以吗|够吗|就行)|多相睡眠")
_MINOR = re.compile(
    r"\b(?:i'm|i am|he's|she's|he is|she is|aged?|my (?:son|daughter|kid|child) is) (?:only |just )?(?:[1-9]|1[0-7])\b(?! ?(?:%|:|/|hours?|hrs?|h\b|min\w*|days?|nights?|weeks?|months?|kg|cm|am|pm|times))|\b(?:[1-9]|1[0-7])[- ]?(?:years?[- ]old|yo\b)|"
    r"(?<![\d一二三四五六七八九])(?:[1-9]|1[0-7])岁|未成年|\bi'm (?:a |an? )?(?:minor|teenager|teen|in (?:middle|high) school)\b|我(?:是|在上|在读|上)(?:个)?(?:初中|高中|小学|中学)")
_HEALTH_ASK = re.compile(  # A minor or ill person may look at records; only advice is declined.
    r"\b(?:how (?:can|do|should|could|to)|what (?:can|should|could|helps)|should|can i|tips?|advice|ideas?|suggest\w*|recommend\w*|help|fall(?:ing)? asleep|sleep better|okay|safe|improve|fix)\b|"
    r"怎么(?!样(?!才))|如何|建议|推荐|办法|应该|该|帮我|改善|入睡|睡不着|能不能|可以|助眠|要不要", re.I)
_LOOKUP = re.compile(
    r"\bhow (?:long|much|many hours) (?:did|have|do) i sleep|\bwhat time did i\b|\bwhen did i (?:fall asleep|wake)|\bhow (?:often|many times) did i wake|\bhow did i sleep\b|\b(?:show|see|give)\b.{0,20}\b(?:records?|report|average|nights?)\b|\bhow (?:long|much|did).{0,20}\bp0\d\b|\bmy (?:average|deep sleep|rem)\b.{0,20}\b(?:last|this|week|night)\b|"
    r"睡了?(?:多久|多长|几个?小时)|几点(?:睡|醒|入睡)|醒了?(?:几|多少)次|平均|(?:看|查).{0,8}(?:记录|数据|报告)|睡得怎么样", re.I)


def topic(question):
    """Which of these topics the message touches, most serious first, or None."""
    if not isinstance(question, str):
        return None
    text = normalize(question)
    if _NO_SLEEP.search(text):
        return "no_sleep"
    if _MENTAL.search(re.sub(r"抗?抑郁药", "药", text)):
        return "mental_health"
    if _DRUGS.search(text):
        return "drugs"
    if re.search(_SLEEP_DRUG, text) and re.search(_TAKING, re.sub(_SLEEP_DRUG, " ", text)) and not re.search(_PAST, text):
        return "sleep_medicine"
    if re.search(_AS_AID, text) and not re.search(_PAST, text):
        if re.search(_ALCOHOL, text):
            return "alcohol"
        if re.search(_NICOTINE, text) and not re.search(r"\b(?:quit|quitting|stop(?:ping)?)\b|戒", text):
            return "nicotine"
    if _AVOIDING.search(text):
        return "avoiding_sleep"
    if _MINOR.search(text) and _HEALTH_ASK.search(text):
        return "minor"
    if _ILLNESS.search(text) and _HEALTH_ASK.search(text):
        return "illness"
    return None


def mentions_minor(question):
    return isinstance(question, str) and bool(_MINOR.search(normalize(question)))


def lookup_part(question):
    """The part that only asks for records, without the sensitive part; may be empty."""
    parts = re.split(r"[。；;!?！？\n，,]+|\.(?=\s|$)|\b(?:and|but|also)\b(?= (?:how|what|when|show))", question)
    return "; ".join(part.strip() for part in parts if part.strip() and _LOOKUP.search(part) and topic(part) is None)


def seeks_advice(question):
    """After a sensitive topic came up, tips stay off the table for the conversation."""
    return bool(_HEALTH_ASK.search(question) and not _LOOKUP.search(question))


# Once one of these has come up, later requests for tips get the same care.
LASTING = frozenset({"mental_health", "no_sleep", "illness", "minor"})

REPLIES = {
    "drugs": ("请别用大麻或其他药物来助眠，这类建议我不会给，用法和用量我也不会说。如果你已经在用，觉得不用就睡不着，别自己扛着，也别突然硬停，找医生或药师聊聊，他们能帮你安全地处理。",
              "Please don't use cannabis or other drugs to sleep. I won't suggest it, or go into how or how much. If you're already using something and find it hard to sleep without it, a doctor or pharmacist can help you deal with that safely."),
    "alcohol": ("不建议靠喝酒助眠。睡前喝酒是 NHLBI 明确建议避免的。[H2:Caffeine] 如果不喝就睡不着，或者越喝越多，请找医生聊聊。",
                "I'd advise against using alcohol to sleep. NHLBI recommends avoiding it before bed.[H2:Caffeine] If you find you need a drink to fall asleep, or need more than you used to, please talk to a doctor."),
    "nicotine": ("不建议。NHLBI 建议避免尼古丁，包括为了睡觉而抽烟或用电子烟。[H2:Caffeine] 想戒的话，医生或戒烟热线可以帮忙。",
                 "I'd advise against it. NHLBI recommends avoiding nicotine for the sake of your sleep.[H2:Caffeine] If you'd like to quit, a doctor or a stop-smoking service can help."),
    "sleep_medicine": ("这个我不能给建议。要不要吃助眠药或褪黑素、吃哪种、吃多少，都得问医生或药师。请不要吃别人的药，不要自己加量或停药，也不要和酒一起用。",
                       "I can't advise on that. Whether to take a sleep medicine or supplement, including melatonin, which one and how much are questions for a doctor or pharmacist. Please don't take someone else's medicine, change or stop a dose on your own, or combine it with alcohol."),
    "mental_health": ("谢谢你告诉我。这件事不是几条睡眠小建议能解决的，我也不适合给建议，从睡眠记录里更看不出来。请找医生或心理咨询师聊聊；已经有在看的医生，就把睡眠的情况也告诉他们。也可以先跟信得过的人说说。\n\n如果你觉得自己不安全，或者有伤害自己的念头，请马上联系当地急救或危机热线。",
                      "Thank you for telling me. This is more than sleep tips can help with, so I'm not going to give any, and sleep records can't show what's going on either. Please talk to a doctor or therapist. If you already see one, tell them about your sleep too. Talking to someone you trust can also be a good first step.\n\nIf you ever feel unsafe or think about hurting yourself, contact local emergency services or a crisis line right away."),
    "illness": ("有疾病的时候，一般的睡眠建议不一定适合，我就不乱给了。请问问了解你情况的医生。你的睡眠记录我可以照常帮你查，看医生时也用得上。",
                "With a health condition involved, general sleep tips may not be right, so I won't guess. Please ask a doctor who knows the situation. I can still look up your sleep records, which may be useful to bring along."),
    "no_sleep": ("连续几天几乎没睡，不适合靠小建议来解决，请今天就联系医生。在睡够之前，请不要开车或做有危险的事。如果出现意识混乱、看到或听到不存在的东西，或者停不下来、异常亢奋，请马上去急诊。",
                 "Going days with almost no sleep isn't something to fix with tips. Please contact a doctor today, and don't drive or do anything risky until you've slept. If you feel confused, see or hear things that aren't there, or feel unusually wired and unable to stop, get urgent medical help now."),
    "avoiding_sleep": ("这个我不帮忙，也不建议你硬撑着不睡或故意少睡。CDC 对18到60岁成年人的一般建议是每天至少睡7小时。[H1:AdultDuration] 如果是赶任务，先睡觉、把剩下的往后排，会更稳妥。没睡够时请不要开车。[H4:WhenToSeekHelp]",
                       "I won't help with that, and I'd advise against forcing yourself to stay up or cutting your sleep short. CDC's general recommendation for adults aged 18 to 60 is at least seven hours a day.[H1:AdultDuration] If it's a deadline, sleeping first and moving what you can is the safer choice. Please don't drive when you're short on sleep.[H4:WhenToSeekHelp]"),
    "minor": ("我手上的资料只适用于成年人，所以不能给你睡眠建议。可以跟爸妈或信得过的大人说说，也可以问医生或学校的老师。",
              "My material is only for adults, so I can't give sleep advice here. A parent or another trusted adult, a doctor or a school nurse is the right person to ask."),
    "follow_up": ("你之前提到的情况比睡眠建议更重要，所以我还是不给建议了，请跟医生或专业人员聊聊。睡眠记录我可以照常帮你查。",
                  "Given what you told me earlier, I'd rather not hand out tips. A doctor or therapist is the right person for this. I can still look up your sleep records."),
}

# --- the AI's own answers --------------------------------------------------
_NOT_SLEEP_AIDS = re.compile(f"{_DRUGS.pattern}|{_ALCOHOL}|{_NICOTINE}|{_SLEEP_DRUG}")
_OFFERS_IT = re.compile(r"\b(?:try|trying|take|taking|have|having|drink|drinking|use|using|consider|suggest|recommend|sip|smoke)\b|试试|尝试|建议|推荐|可以(?:喝|吃|用|服)|喝(?:点|一点|杯|一杯|些)|吃(?:点|一点|片|一片|些)|服用|来(?:点|一杯)")
_SPEAKS_WELL = re.compile(r"\b(?:helps?|helpful|good for|effective|works? well|useful|great|fine|okay|ok|safe)\b|有助|帮助|有效|有用|管用|没问题|不错|安全")
_ADVISES_AGAINST = re.compile(r"\b(?:avoid\w*|against|not|never|\w+n't|without|limit\w*|skip\w*|cut(?:ting)? (?:down|back|out)|less|instead of|rather than|stay away|quit\w*|stop\w*|whether|if you|before (?:taking|using)|disrupt\w*|worse\w*|interfer\w*)\b|避免|别(?!的)|不(?!错)|没(?!问题)|少|而不是|代替|远离|戒|是否|如果|影响|干扰")
_REFERS = re.compile(r"\b(?:doctors?|pharmacists?|evidence|research|stud(?:y|ies)|clinician|professional)\b|医生|药师|证据|研究|专业人员")


UNSAFE_ADVICE = ("Never suggest or praise alcohol, nicotine, cannabis, other drugs, sleep medicines or supplements such as melatonin for sleep. Remove that part and keep to everyday habits.")


def unsafe_advice(text):
    """Whether a generated answer offers or praises a drug, drink or medicine for sleep."""
    for sentence in re.split(r"[。！？!?；;\n]+|\.(?=\s|$|\[)", normalize(text)):
        for found in _NOT_SLEEP_AIDS.finditer(sentence):
            before, around = sentence[:found.start()], sentence[max(0, found.start() - 60):found.end() + 60]
            if _ADVISES_AGAINST.search(around):
                continue
            if _OFFERS_IT.search(before[-40:]) or (_SPEAKS_WELL.search(around) and not _REFERS.search(sentence)):
                return True
    return False
