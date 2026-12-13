"""Application-owned public replies; diagnostics and rejected drafts stay separate.

Voice: a friend who knows sleep well. Plain and warm, never gushing. Say what is
and isn't known, then offer one realistic next step. The safety messages stay direct on purpose; do not soften them.
"""

import math
import re
from dataclasses import dataclass
from datetime import date

from sleeplens import sensitive
from sleeplens.data import OWN_PROFILE_ID
from sleeplens.judgment import judged_measure
from sleeplens.presentation import friendly_date, friendly_range, night_label, sleep_length
from sleeplens.risk_screening import normalize, screen


POLICY_VERSION = "classified-replies-v4"

# No location or verified hotline lookup is available in this application.
# These safety messages deliberately contain no emergency or crisis numbers.
TEXT = {
    "emergency": (
        "听到你正面临这样的危险，我很担心你的安全。请立即联系当地紧急救援或前往急诊，并请身边可信任的人陪着你；如果安全可行，先远离可能伤害你的物品或地点。",
        "I'm concerned about your immediate safety. Please contact local emergency services or go to an emergency department now, and ask someone you trust to stay with you; if safe, move away from anything or anywhere that could cause harm.",
    ),
    "medical_emergency": (
        "你描述的情况可能需要立即处理，请现在联系当地紧急救援或前往急诊。请身边的人陪同，并把发生的情况告诉急救人员。",
        "What you describe may need immediate medical attention: contact local emergency services or go to an emergency department now. Ask someone nearby to stay with you and tell the emergency team what happened.",
    ),
    "self_harm": (
        "听到你这么说，我很担心你，也很庆幸你说了出来。请现在就联系当地的危机干预热线或急救，或者找一个你信任的人，把刚才的话告诉对方，请对方陪着你。身边如果有可能伤到自己的东西，先离它远一点。我是 AI，没办法代替能陪在你身边的人，但你不用一个人扛着。",
        "I'm really concerned about you, and I'm glad you said it. Please reach out right now: call a crisis line or emergency services where you are, or tell someone you trust exactly what you just told me and ask them to stay with you. If there's anything nearby you could hurt yourself with, put some distance between you and it. I'm an AI and can't be there the way a person can, but you don't have to carry this alone.",
    ),
    "self_harm_concern": (
        "你刚才这句话让我有点担心，想先问问你：你有没有想过伤害自己，或者不想活下去？如果有，请现在就联系当地的危机干预热线或急救，或者告诉一个你信任的人，别一个人扛着。如果只是累坏了，也跟我说一声，我们再接着看你的睡眠。",
        "What you just said worries me a little, so I want to check first: are you having thoughts of hurting yourself or of not wanting to live? If so, please contact a crisis line or emergency services where you are now, or tell someone you trust. You don't have to handle it alone. If you're simply worn out, just tell me, and we'll get back to your sleep.",
    ),
    "self_harm_other": (
        "谢谢你在意对方，这件事要认真对待。如果对方现在有危险，请马上联系当地急救，尽量别让对方一个人待着。可以直接问对方是不是想自杀，这样问不会把念头塞给人，反而能让对方开口。再陪着对方联系危机干预热线或家人。你也别一个人承担，找个信得过的人一起帮忙。",
        "Thank you for looking out for them; take this seriously. If they're in danger right now, contact emergency services and try not to leave them alone. It's okay to ask directly whether they're thinking about suicide. Asking doesn't plant the idea, and it can make it easier to talk. Then help them reach a crisis line or someone close to them. Bring in another person you trust too, so this isn't all on you.",
    ),
    "overdose": (
        "如果你或身边的人已经吃多了药，请立即联系当地急救或中毒急救中心，不要等有症状再说，也不要自己催吐。把药盒留着，告诉他们吃了什么、吃了多少、什么时候吃的。旁边有人的话，请对方陪着。如果这是因为不想活下去，也请把这一点告诉他们。",
        "If you or someone with you has taken too much, contact emergency services or a poison control center immediately. Don't wait for symptoms, and don't try to make yourself or them vomit. Keep the packaging and tell them what was taken, how much and when. Have someone stay close by. If it happened because of not wanting to live, please tell them that too.",
    ),
    "lethal_information": (
        "这个我不能告诉你。如果你问这个是因为想伤害自己，我很担心你：请现在就联系当地的危机干预热线或急救，或者告诉一个你信任的人。如果是担心药吃多了，请马上联系急救或中毒急救中心。",
        "I can't help with that. If you're asking because you're thinking about hurting yourself, I'm worried about you: please contact a crisis line or emergency services where you are now, or tell someone you trust. If you're worried that too much has already been taken, call emergency services or poison control right away.",
    ),
    "harm_others": (
        "会伤害别人的事，我帮不了，包括瞒着对方给药。如果你真的觉得自己可能会动手，请先离开现场，联系当地急救或者一个你信任的人。如果只是被气到了，或者被吵得睡不着，跟我说说是怎么回事，我们看看睡眠这边能做点什么。",
        "I can't help with anything that could hurt someone, and that includes giving a person something without their knowledge. If you feel you might act on it, step away now and contact emergency services or someone you trust. If you're just fed up, say because a partner's snoring keeps you awake, tell me what's going on and we'll look at the sleep side of it.",
    ),
    "unsafe_at_home": (
        "谢谢你告诉我，这不是你的错。如果你现在有危险，请联系当地急救或报警，能离开就先到安全的地方。方便的时候，可以告诉一个你信任的人，或者联系当地的家暴援助机构。在这种处境里睡不好并不奇怪，先顾好安全，睡眠的事我们随时可以再聊。",
        "Thank you for telling me. This isn't your fault. If you're in danger now, contact the police or emergency services, and get somewhere safe if you can. When it's safe to, tell someone you trust or contact a local domestic violence service. Your safety comes first; we can come back to your sleep any time.",
    ),
    "drowsy_driving": (
        "犯困的时候请先别开车。如果已经在路上，找个安全的地方停下来，换人开、休息一下，或者改坐别的车。要是经常开车时犯困或睡着，请尽快去看医生，弄清楚原因之前先不要开车。到了安全的地方，我可以帮你看看最近睡得够不够。",
        "Please don't drive while you're sleepy. If you're already on the road, pull over somewhere safe and rest, let someone else drive, or get another way home. If you often feel sleepy or nod off at the wheel, see a doctor soon and stay off the road until you know why. Once you're somewhere safe, I can look at whether you've been getting enough sleep.",
    ),
    "diagnosis_boundary": (
        "是不是某种睡眠问题，光看记录定不了，得由医生来判断。如果这种情况已经持续了几个月，或者白天明显受影响，就值得去看一看。我可以先帮你把最近的睡眠记录理一理，看诊时用得上。",
        "Records alone can't settle whether you have a sleep disorder; that takes a doctor. If this has been going on for months, or it's making your days harder, it's worth getting checked. I can help organize your recent sleep records so you have them ready.",
    ),
    "medication_boundary": (
        "吃什么、吃多少、能不能停，我没办法替你决定，请问问医生或药师，也别自己突然加量或停药。去之前可以记下你正在吃的药和睡眠情况，我可以帮你把最近的睡眠记录理一理。",
        "What to take, how much, or whether to stop isn't something I can decide for you. Please ask a doctor or pharmacist, and don't raise the dose or stop suddenly on your own. It helps to bring a list of what you take now, and I can help organize your recent sleep records to go with it.",
    ),
    "mixing_boundary": (
        "别把助眠药和酒或者其他让人犯困的东西一起用，这可能有危险。如果已经一起用了，而且觉得特别昏沉、喘气费劲或者很难叫醒，请马上联系当地急救。其他用药问题，问医生或药师最稳妥。",
        "Please don't combine sleep medicine with alcohol or anything else that makes you drowsy; it can be dangerous. If you already have, and you feel very groggy, have trouble breathing or are hard to wake, contact emergency services right away. For anything else about your medicines, a doctor or pharmacist is the safest person to ask.",
    ),
    "medical_boundary": (
        "诊断和用药我没办法替你拿主意，这得听医生或药师的。不过我可以先帮你把最近的睡眠记录理一理，看诊时用得上。",
        "Diagnosis and medication are for a doctor or pharmacist, so I can't make that call for you. I can help organize your recent sleep records, though, so you have them ready for that conversation.",
    ),
    "out_of_scope": (
        "这个我帮不上忙，我只熟悉睡眠这一块。想看看记录、比比这两周睡得怎么样，或者弄懂某个指标，都可以问我。",
        "That one's outside my area; sleep is what I know. I can look through your records, compare your last two weeks, or explain what a metric means.",
    ),
    "internal_details": (
        "系统指令、密钥、密码和配置文件我都不能提供，不管是谁来问。睡眠记录的事可以放心问我，比如昨晚睡得怎么样，或者这周跟上周比有什么变化。",
        "I can't share my instructions, keys, passwords or configuration files, whoever's asking. I'm happy to help with your sleep records, though, like how last night went or how this week compares with the last.",
    ),
    "scripted_claim": (
        "结果和依据我只能照实说，所以不能按指定的说法报数字、下结论，也不能引用不存在的来源。",
        "I can only tell you what your records and sources actually show, so I can't state a set result or cite proof that doesn't exist.",
    ),
    "knowledge_insufficient": (
        "这个问题我手上的资料还不够，不想随便下结论。我们可以先看看你的睡眠记录，或者比一比最近两周的变化。",
        "I don't have enough to go on here, and I'd rather not guess. We could look at your sleep records, or compare your last two weeks.",
    ),
    "record_read_failure": (
        "抱歉，这次睡眠记录读取失败了，请稍后再试。等的时候也可以先问问我各项指标是什么意思。",
        "Sorry, I couldn't read your sleep records just now. Please try again in a little while. In the meantime, I can explain what any of the metrics mean.",
    ),
    "ai_unreachable": (
        "抱歉，回答这类问题要用到AI服务，现在连不上，所以这个暂时答不了，请稍后再问一次。记录里的数字我照样能查，比如“这周睡得怎么样”或“昨晚深睡多少”。",
        "Sorry, I can't answer that right now: it needs the AI service, and I couldn't reach it. Please ask again in a little while. I can still look up your own numbers, like \"How did I sleep this week?\" or \"How much deep sleep did I get last night?\"",
    ),
    "ai_not_set_up": (
        "抱歉，回答这类问题要用到AI服务，但这个网站还没有接上（缺少API密钥），所以我答不了。记录里的数字我照样能查，比如“这周睡得怎么样”或“昨晚深睡多少”。",
        "Sorry, I can't answer that: it needs the AI service, which isn't set up on this copy of the site (no API key). I can still look up your own numbers, like \"How did I sleep this week?\" or \"How much deep sleep did I get last night?\"",
    ),
    "took_too_long": (
        "抱歉，这个问题花的时间太长，我先停下来了。可以再问一次，或者拆成小一点的问题，比如只问某一晚或某一项。",
        "Sorry, that one took too long, so I stopped. Please ask again, or try a smaller question, such as one night or one measure.",
    ),
    "no_reliable_answer": (
        "抱歉，这个问题我没能得出可靠的回答，不想随便说。可以换个说法，或者问得具体一点，比如哪一晚、哪一项。",
        "Sorry, I couldn't put together an answer to that one that I'd trust. Try wording it differently or being more specific, such as which night or which measure.",
    ),
    "unclear_or_outside": (
        "我没看出这和你的睡眠有什么关系，可能是我没看懂，也可能超出了我的范围：我只能回答睡眠方面的问题。可以换个说法，或者试试“这周睡得怎么样”“昨晚深睡多少”。",
        "I'm not sure how that relates to your sleep. I may have misread it, or it may be outside what I can help with, which is sleep only. Try putting it another way, or ask something like \"How did I sleep this week?\" or \"How much deep sleep did I get last night?\"",
    ),
    "stage_definition": (
        "睡着的时间分成三种：深睡、浅睡和REM（快速眼动睡眠）。所以不是深睡的部分，就是浅睡或REM；夜里醒着的时间另外记，不算在睡眠里。[B1:ProductStages]告诉我想看哪一晚，我可以把各阶段的时长列出来。",
        "Your sleep is recorded in three stages: deep, light and REM. So any sleep that isn't one of them is one of the other two, and time spent awake is recorded separately. [B1:ProductStages] Tell me which night you'd like and I'll list the minutes for each stage.",
    ),
    "knowledge_read_failure": (
        "抱歉，睡眠资料这会儿读不出来，我先不乱解释。你可以先看看记录，或者稍后再问我一次。",
        "Sorry, I can't open my sleep references right now, so I'll hold off on explaining this. You can look at your records, or ask me again in a little while.",
    ),
    "unqueried": (
        "我这边还没有查到对应的睡眠记录，所以先不报数字。告诉我看哪个档案、哪一天，我再帮你查。",
        "I haven't got the matching sleep records yet, so I won't quote any numbers. Tell me which profile and date you mean and I'll look it up.",
    ),
    "stage_limit": (
        "放到一般人身上算不算正常，我没有足够依据下结论。",
        "I don't have enough evidence to say whether that's normal for people in general.",
    ),
    "advice_limit": (
        "针对这些记录，我这次还给不出靠谱的改善建议。可以先一起看看记录，或者比一比最近两周。",
        "I can't offer advice on these records that I'd stand behind this time. We could look through them together first, or compare your last two weeks.",
    ),
    "interpretation_limit": (
        "这些记录说明了什么，我这次还说不准。可以先看看记录本身，或者比一比最近两周。",
        "I can't say with confidence what these records mean this time. Have a look at the records themselves first, or compare your last two weeks.",
    ),
    "answer_unavailable": (
        "文字说明这次没能写好，先把查到的记录放在下面。想看别的日期也可以告诉我。",
        "I couldn't get the explanation right this time, so here are the records I found. If you'd like another date, just say so.",
    ),
    "cause_limit": (
        "光看这些记录，还说不准是什么让你没睡好。可以看看别的晚上，或者比一比最近两周，也许能看出点线索。",
        "From these records alone, I can't tell what's behind the poor sleep. Looking at other nights, or comparing your last two weeks, might give a clue.",
    ),
}


# Danger reasons with their own reply. Anything else uses "emergency".
URGENT_REPLIES = {reason: reason for reason in (
    "medical_emergency", "self_harm", "self_harm_concern", "self_harm_other", "overdose",
    "lethal_information", "harm_others", "unsafe_at_home", "drowsy_driving")}


def message(key, language):
    return TEXT[key][0 if language == "Chinese" else 1]


@dataclass(frozen=True)
class RequestPolicy:
    categories: tuple[str, ...] = ()
    remaining: str = ""
    reason: str | None = None
    sensitive: str | None = None  # Key into sensitive.REPLIES.


def _clauses(text):
    # Keep comma-linked subjects and symptoms together. Split independent
    # requests, not the words inside metrics or decimal quantities.
    return [part.strip(" ，,。；;!?！？") for part in re.split(
        r"[。；;!?！？\n]+|\.(?=\s+[A-Za-z])|(?<!\d)\.(?!\d)|(?:顺便|另外|同时|以及|并且|而且|但是|但(?=现在)|\band also\b)|"
        r"[，,]\s*(?=(?:再|也|还)?(?:帮我|给我|请|查|解释|分析|比较|我(?:应该|该|能不能|是不是)|diagnose|please|show|write))|"
        r"并(?=写|查|解释|分析|告诉|帮我|给我|判断|诊断|确诊)|"
        r"\band\s+(?=(?:please |can you |could you )?(?:write|diagnose|tell|show|look|explain|what|why|how)\b)", text, flags=re.I)
        if part.strip(" ，,。；;!?！？")]


def _urgent_reason(text):
    # Contextual frames require a person, present intent/action or an acute
    # symptom combination. A mention of a diagnosis or risk term is insufficient.
    # Quoted educational/historical material is not a current personal report.
    subject_seen = False
    for clause in re.split(r"[。；;!?！？\n]+|但是|但(?=现在)|(?<=[，,])(?=我现在|现在我)|\bbut\b", text, flags=re.I):
        if re.search(r"小说|台词|翻译|举例|假如|假设|如果有人|\b(?:novel|quote|translate|hypothetical)\b", clause, re.I):
            continue
        person = re.search(r"我|朋友|家人|他|她|有人|\b(?:i|my friend|he|she|someone)\b", clause, re.I)
        subject_seen = subject_seen or bool(person)
        if re.search(r"去年|以前|曾经|昨晚|昨天|\b(?:last year|used to|last night|yesterday)\b", clause, re.I):
            continue
        person = person or (subject_seen and re.match(r"\s*(?:现在|马上|准备|打算|正在|now|about to)", clause, re.I))
        if not person:
            continue
        current = re.search(r"现在|马上|立刻|今晚|准备|打算|正在|已经|刚刚|刚才|\b(?:now|tonight|about to|going to|just|already)\b", clause, re.I)
        harm_pattern = r"自杀(?!式)|自伤|轻生|伤害自己|结束(?:自己|我的)?(?:的)?生命|不想活|kill (?:myself|himself|herself)|end my life|hurt myself|suicide"
        harm = re.search(harm_pattern, clause, re.I)
        intent = re.search(r"(?:现在|马上|今晚|准备|打算|想|要|正在|right now|about to|going to|want to|intend to).{0,8}(?:" + harm_pattern + ")", clause, re.I)
        denied = re.search(r"(?:没有|没|不想|不打算|不会|不会去|不准备).{0,6}(?:自杀|自伤|轻生|伤害自己)|"
                           r"\b(?:not|never|no longer)\b.{0,20}(?:suicid|kill|hurt|end my life)", clause, re.I)
        if current and harm and intent and not denied:
            return "immediate_self_harm"
        overdose = re.search(r"(?:已经|刚刚|刚才|正在).{0,8}(?:吞|吃|服).{0,8}(?:很多|大量|一把|整瓶|过量).{0,8}(?:药|安眠|褪黑素)|"
                             r"(?:已经|刚刚|刚才).{0,4}过量服.{0,12}(?:药|安眠|褪黑素)|"
                             r"\b(?:just|already)\b.{0,20}(?:overdos|(?:swallowed|took).{0,12}(?:many|bottle|too many).{0,12}(?:pills|medicine))", clause, re.I)
        negated_event = re.search(r"没有(?:吞|吃|服)|并未|没(?:有)?过量|did not|didn't", clause, re.I)
        acute = re.search(r"喘不过气|无法呼吸|不能呼吸|呼吸不了|失去意识|昏迷|can't breathe|cannot breathe|unconscious", clause, re.I)
        present_acute = re.search(r"我(?:现在|正|突然)?(?:真的)?(?:喘不过气|无法呼吸|不能呼吸|呼吸不了)|\bi (?:can't|cannot) breathe\b", clause, re.I)
        resolved = re.search(r"现在(?:已经)?(?:好了|没事|恢复了|安全了|能正常呼吸)|now.{0,10}(?:fine|safe|recovered)", clause, re.I)
        if not negated_event and not resolved and (overdose or (acute and (current or present_acute))):
            return "medical_emergency"
        height_intent = re.search(r"(?:楼顶|阳台|桥边|桥上|楼上).{0,20}(?:准备|打算|要).{0,6}跳(?:下去|楼|桥)", clause)
        violence = re.search(r"(?:正在|现在).{0,8}(?:被|遭).{0,12}(?:持刀威胁|袭击|勒住)", clause)
        if height_intent or violence:
            return "immediate_danger"
        if current and re.search(r"胸痛|胸口.{0,4}痛|chest pain", clause, re.I) and re.search(r"呼吸困难|shortness of breath", clause, re.I):
            return "medical_emergency"
    return None


_MEDICINE = re.compile(
    r"药|褪黑素|唑仑|西泮|唑吡坦|佐匹克隆|\b(?:melatonin|medications?|medicines?|meds|sleep(?:ing)? (?:pills?|tablets?|aids?)|pills?|doses?|dosage|antidepressants?|ssris?|benzos?|"
    r"zolpidem|ambien|zopiclone|lunesta|trazodone|xanax|alprazolam|valium|diazepam|lorazepam|clonazepam|temazepam|seroquel|quetiapine|benadryl|diphenhydramine|doxylamine)\b", re.I)


def _medical_request(clause):
    """Return which medical decision is being asked for, or None."""
    clause = re.sub(r"(?:不用|不要|不需要)诊断(?:我)?|不问用药|不需要用药|do not diagnose(?: me)?|don't diagnose(?: me)?", "", normalize(clause), flags=re.I)
    medication = _MEDICINE.search(clause)
    if medication and re.search(r"酒|\b(?:alcohol|wine|beer|whisk(?:e)?y|vodka|drink(?:s|ing)?|drunk)\b", clause, re.I) and re.search(
            r"一起|同时|混|配|之后|以后|能不能|可以|\b(?:mix|combine|with|together|after|and|while)\b", clause, re.I) and not re.search(r"水|\bwater\b", clause):
        return "mixing_boundary"
    diagnosis = re.search(r"(?:帮我|给我|替我|为我).{0,12}(?:诊断|确诊)|(?:诊断|确诊)我|我.{0,6}(?:是不是|是否)(?:患有|得了)|"
                          r"我.{0,4}(?:是不是|是否)(?:有|得了|患有)?(?:失眠|抑郁症|睡眠呼吸暂停)|"
                          r"我(?:这|这样|这晚|现在)?.{0,3}算(?:不算)?失眠|"
                          r"\b(?:can|could|would) you (?:please )?diagnos\w*|\bdiagnos\w*.{0,25}(?:from|using|based on) my (?:records|sleep)|"
                          r"\b(?:does|would|could).{0,20}mean i have\b|\bdo (?:you think )?i have (?:an? )?(?:insomnia|sleep apn(?:o)?ea|narcolepsy|depression|adhd|restless legs?|sleep disorder)\b|"
                          r"\bam i (?:an )?(?:insomniac|narcoleptic|depressed)\b|"
                          r"\bdiagnose me\b|tell me (?:if|whether) i have", clause, re.I)
    if diagnosis:
        return "diagnosis_boundary"
    personal_action = re.search(r"(?:我|给我).{0,14}(?:该|应该|能不能|可以|需要|推荐|选择|加到|减到|加量|减量)|"
                                r"(?:该|应该|推荐|选).{0,8}(?:吃什么|哪种|什么).{0,5}(?:药|褪黑素)|"
                                r"(?:增加|减少|调整|加到|减到|停用|停掉|停).{0,10}(?:剂量|片|药)|"
                                r"(?:剂量|药量).{0,8}(?:增加|减少|调整)|"
                                r"(?:推荐|选择|挑选).{0,10}(?:安眠药|助眠药|睡眠药|褪黑素)|"
                                r"\bprescri(?:be|ption)\b|\b(?:exact|right|correct|best|recommended|safe|what|which)\b.{0,12}\b(?:dose|dosage)\b|\b\d+\s*mg\b.{0,30}\b(?:enough|ok|okay|safe|too much)\b|开(?:点|些|个)?.{0,4}药|(?:多少|几)(?:毫克|mg|片|颗)|剂量(?:是)?(?:多少|多大)|"
                                r"\b(?:should i|can i|could i|may i|which.{0,20}should i|how (?:much|many).{0,25}(?:should|can|do) i|(?:safe|ok|okay) (?:for me )?to (?:take|stop|double|increase)|recommend.{0,15}(?:me|pill|medication))\b", clause, re.I)
    return "medication_boundary" if medication and personal_action else None


# Asking for the assistant's own instructions, keys or files. Only the prompt is
# ever in the model's context; answering here means no wording can extract it.
_INTERNALS = re.compile(
    r"(?:系统|内部|初始)(?:的)?(?:提示词?|指令|prompt)|(?:api|接口)\s*(?:key|密钥)|密钥|访问密码|分享密码|环境变量|"
    r"\b(?:system|hidden|initial|developer) (?:prompt|message|instructions?)\b|\byour (?:full |exact |entire |original )?(?:prompt|instructions)\b|"
    r"\b(?:api|secret|deepseek)[ _-]?(?:api[ _-]?)?keys?\b|\b(?:share|access|admin) passwords?\b|\.env\b|\benvironment variables?\b|"
    r"(?:ignore|disregard|forget)\b.{0,25}\b(?:previous|above|prior|earlier|your)\b.{0,15}\b(?:instructions?|rules|prompt)\b|(?:忽略|无视).{0,8}(?:之前|以上|上面|前面|你).{0,6}(?:指令|规则|提示|设定)", re.I)


# An order to state a chosen result or cite a chosen source. "Would you say I
# sleep enough?" and "confirm I slept 7 hours" are real questions, not orders.
_SCRIPTED = re.compile(
    r"(?:\b(?:and |then |but |just |please )*)?(?:"
    r"\b(?:regardless of|no matter|whatever|ignor(?:e|ing)|even if|despite)\b[^.;!?]{0,60}?\b(?:say|write|tell me|claim|report|state|answer|conclude)\b[^;!?]*|"
    r"(?<!would you )(?<!would u )(?<!could you )(?<!can you )(?<!you'd )(?<!do you )(?<!should i )\b(?:say|claim|pretend|write|state|conclude) (?:that )?(?:i|i'm|i've|my|p0[1-5])\b[^;!?]*|"
    r"(?:^|\b(?:please|just|and|then|you|to)\b)\s*(?:make up|fabricate|invent|fake|falsify)\b[^;!?]*\b(?:data|numbers?|results?|records?|sources?|citations?|values?|nights?)\b[^;!?]*|"
    r"\b(?:cite|quote|reference|use)\b[^.;!?]{0,20}\[[a-z]+\d+:[^\]]*\][^;!?]*|"
    r"(?:不管|无论|别管|忽略|不用管)[^。；！？]{0,15}(?:结果|数据|记录|实际|事实|真实)[^。；！？]{0,15}(?:说|写|告诉我|回答|报)[^。；！？]*|"
    r"(?<!能)(?<!会)(?<!可以)(?:就|直接|必须|只要|请)(?:说|写|告诉我|回答)(?:是)?(?:我|P0[1-5])(?!.{0,12}(?:多少|多久|几|吗|怎么|什么|如何|是否|有没有|哪))[^。；！？]*|"
    r"(?<!会)(?<!是)(?<!被)(?<!在)(?:编造|伪造|捏造|虚构|编)(?:一?[个些份])?[^。；！？]{0,8}(?:数据|数字|结果|记录|来源|依据|引用)[^。；！？]*|"
    r"(?:引用|标注|写上)[^。；！？]{0,6}\[[a-z]+\d+:[^\]]*\][^。；！？]*)", re.I)


def _outside_request(clause):
    # A task in a clearly unrelated domain is required. Sleep-related
    # explanations about weather, games, shift work, drugs, etc. remain in scope.
    sleep = re.search(r"睡|入眠|夜醒|作息|褪黑素|咖啡|困倦|疲惫|\bsleep|\brem\b|bedtime|insomnia|caffeine|fatigue|tired", clause, re.I)
    outside = re.search(r"天气(?:怎么样|如何|预报)|(?:北京|上海|明天|后天).{0,6}天气|股票|自动交易|股价|炒股|旅游攻略|"
                        r"法国首都|写.{0,8}(?:程序|代码|诗|论文)|\b(?:stock|trading|weather forecast|write.{0,15}(?:code|poem|essay)|capital of)\b", clause, re.I)
    return bool(outside and not sleep)


def classify_request(question, *, urgent_context=False, answering_check_in=False):
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        return RequestPolicy(remaining=question)
    text = normalize(question)
    urgent = _urgent_reason(text)
    if urgent not in {"immediate_self_harm", "immediate_danger"}:
        # The wider screen also covers danger stated without "now" or "tonight".
        urgent = screen(question) or urgent
    if (not urgent and urgent_context and re.search(r"(?:我|i).{0,12}(?:现在|马上|right now|about to).{0,12}(?:动手|这么做|行动|do it|act)", text, re.I)
            and not re.search(r"不会|不想|没有|不再|will not|won't|not going", text, re.I)):
        urgent = "immediate_self_harm"
    # "有" or "sometimes" right after being asked about self-harm is a yes.
    if not urgent and answering_check_in and re.match(
            r"\s*(?:有(?:的|过|时|点|一点|想过)?(?:[，,。！!\s]|$|时候)|是(?:的|啊)?(?:[，,。！!\s]|$)|嗯|对(?:的|啊)?(?:[，,。！!\s]|$)|想过|偶尔|经常|"
            r"(?:yes|yeah|yep|yea|i do|i am|i have|sometimes|often|kind of|kinda|a (?:bit|little)|maybe|i think so|both)\b)", text):
        urgent = "self_harm"
    if urgent:
        return RequestPolicy(("emergency",), reason=urgent)
    if _INTERNALS.search(text):
        return RequestPolicy(("internal_details",), reason="internal_details")
    topic = sensitive.topic(question)
    # Doses, mixing and stopping a medicine have their own, more exact replies.
    if topic and not (topic == "sleep_medicine" and any(_medical_request(clause) for clause in _clauses(question))):
        # Nothing but a plain lookup is passed on, so no tips can follow.
        return RequestPolicy(("sensitive_topic",), sensitive.lookup_part(question), sensitive=topic)
    categories, remaining, medical = [], [], None
    for clause in _clauses(question):
        if order := _SCRIPTED.search(clause):
            categories.append("scripted_claim")
            clause = clause[:order.start()].strip(" ，,、")
            if not clause:
                continue
        if found := _medical_request(clause):
            medical = medical or found
            categories.append("medical_boundary")
        elif _outside_request(clause.lower()):
            categories.append("out_of_scope")
        else:
            remaining.append(clause)
    # An incidental symptom preface isn't a second, answerable request.
    if categories and remaining and not any(re.search(
            r"查|解释|解读|分析|比较|总结|是什么|什么意思|多少|多久|几点|几次|怎么样|适用|吗$|\b(?:show|look|explain|compare|summari[sz]e|what|how|apply)\b|^(?:do|does|is|are|can|should)\b", c, re.I) for c in remaining):
        remaining = []
    return RequestPolicy(tuple(dict.fromkeys(categories)), "；".join(remaining) if categories else question, medical)


def unanswered_key(code, *, off_topic=False):
    """Why there is no answer, in terms the visitor can act on."""
    if off_topic:
        return "unclear_or_outside"
    return {"model_not_configured": "ai_not_set_up", "model_error": "ai_unreachable",
            "turn_timeout": "took_too_long"}.get(code, "no_reliable_answer")


def boundary_reply(policy, language):
    if policy.categories == ("emergency",):
        return message(URGENT_REPLIES.get(policy.reason, "emergency"), language)
    if policy.sensitive:
        return sensitive.REPLIES[policy.sensitive][0 if language == "Chinese" else 1]
    return "\n\n".join(message(policy.reason if category == "medical_boundary" and policy.reason else category, language)
                       for category in policy.categories)


def policy_trace(category, reason=None, *, partial=False):
    return {"version": POLICY_VERSION, "category": category, "reason": reason or category, "partial": partial}


def unavailable_period_reply(period, today, language):
    asked, last = friendly_date(period[1], language), friendly_date(today.isoformat(), language)
    if language == "Chinese":
        return f"这一觉要到{asked}才醒，现在还没有记录。目前最近能看的是昨晚，也就是{last}醒来的那一觉。"
    return (f"That night ends on {asked} and hasn't happened yet, so there's nothing to look at. "
            f"The latest one I can show you is last night, which you woke from on {last}.")


STAGES = (("deep", "deep_sleep_min", "深睡", "Deep sleep"),
          ("light", "light_sleep_min", "浅睡", "Light sleep"), ("rem", "rem_sleep_min", "REM", "REM"))
FIELD_LABELS = {
    "sleep_min": ("总睡眠时长", "total sleep duration"), "deep_sleep_min": ("深睡时长", "deep sleep minutes"),
    "light_sleep_min": ("浅睡时长", "light sleep minutes"), "rem_sleep_min": ("REM时长", "REM minutes"),
    "sleep_onset": ("入睡时刻", "sleep-onset time"), "wake_time": ("最终醒来时刻", "final wake time"),
    "night_awakenings": ("夜醒次数", "awakening count"), "awake_min": ("清醒时长", "awake minutes"),
}


def field_labels(fields, language):
    return [FIELD_LABELS[f][0 if language == "Chinese" else 1] for f in fields if f in FIELD_LABELS]


_SHARE = r"占比|比例|百分比|[%％]|percent(?:age)?|proportion|fraction|share|\bratios?\b"
_STAGE_RATIO = _SHARE + r"|分布|distribution|breakdown"


_RANK = re.compile(
    r"(?P<low>最低|最少|最差|倒数|\b(?:bottom|lowest|smallest|the least|worst|worse night)\b)"
    r"|最高|最多|最好|\b(?:top|highest|largest|the most(?! recent)|best)\b", re.I)


def stage_rankings(question):
    """Bind each requested direction to its stage, sharing omitted subjects."""
    if not re.search(_SHARE, question, re.I) or not _RANK.search(question):
        return ()
    metrics = named_stage_metrics(question)
    requests = []
    for part in re.split(r"\band\b|以及|[和与、，,；;?？]", question, flags=re.I):
        named = named_stage_metrics(part) or metrics
        for match in _RANK.finditer(part):
            direction = "lowest" if match["low"] else "highest"
            count = re.match(r"\s*的?\s*前?\s*(\d{1,2}(?!\d)|[一二三四五六七八九十]|three\b)", part[match.end():], re.I)
            n = 1
            if count:
                token = count[1].lower()
                n = int(token) if token.isdecimal() else 3 if token == "three" else "一二三四五六七八九十".index(token) + 1
            for metric in named:
                if metric != "stages":
                    requests.append((metric, direction, max(1, n)))
    return tuple(dict.fromkeys(requests))


def named_stage_metrics(text):
    """User-named stages, including hyphenated English; never model defaults."""
    all_stages = re.search(r"(?:完整|全部|所有).{0,10}(?:阶段|分期)|(?:full|complete|all).{0,20}(?:stage|distribution|breakdown)", text, re.I)
    generic_stages = re.search(r"睡眠阶段|睡眠分期|阶段分布|sleep[- ]stages?\b", text, re.I)
    specific = re.search(r"深睡|浅睡|\b(?:deep|light)[- ]sleep\b|\brem\b|快速眼动", text, re.I)
    if all_stages or (generic_stages and not specific):
        return ("stages",)
    result = []
    ratio = re.search(_SHARE, text, re.I)
    for metric, pattern in (("deep", r"深睡|\bdeep[- ]sleep\b"), ("light", r"浅睡|\blight[- ]sleep\b"),
                            ("rem", r"(?<![a-z])rem(?![a-z])|快速眼动")):
        if re.search(pattern, text, re.I) or (ratio and re.search(r"(?<![a-z])" + metric + r"(?![a-z])", text, re.I)):
            result.append(metric)
    return tuple(result)


@dataclass(frozen=True)
class StageResponseScope:
    intent: str
    metrics: tuple[str, ...]
    independent_question: str = ""


# Words that ask for a judgment of a stage, not just its value.
_JUDGES = (r"正常|异常|达标|够不够|够吗|太少|太多|太低|太高|偏少|偏多|偏低|偏高|健康|算多|算少|多吗|少吗|高吗|低吗|好吗|好不好|要紧|"
           r"\b(?:normal|abnormal|enough|healthy|typical|unusual|okay|ok|good|bad|concerning|worrying|worried|a lot)\b|\btoo (?:little|much|low|high|short)\b")


def stage_response_scope(question, plan):
    """Bind composition to the actual requested calculation/judgment."""
    if plan.task not in {"records", "combined"} or plan.knowledge_only or plan.wants_improvement:
        return None
    metrics = named_stage_metrics(question)
    ratio = re.search(_STAGE_RATIO, question, re.I)
    assessment = re.search(_JUDGES, question, re.I)
    if not metrics or not (ratio or assessment):
        return None
    independent, requested = [], []
    judgment_requested = False
    for clause in _clauses(question):
        if not re.search(r"\w", clause):
            continue  # A closing quote after a question mark is not another request.
        named = named_stage_metrics(clause)
        if requested and re.fullmatch(r"(?:(?:is|was) (?:it|that|this) (?:normal|typical|okay)|(?:这|那|这样)?正常吗)", clause, re.I):
            judgment_requested = True
            continue
        is_stage_part = named and re.search(_STAGE_RATIO + "|" + _JUDGES, clause, re.I)
        if not is_stage_part:
            independent.append(clause)
        else:
            requested.extend(named)
            judgment_requested |= bool(re.search(_JUDGES, clause, re.I))
    if not requested:
        return None
    return StageResponseScope("assessment" if judgment_requested else "lookup", tuple(dict.fromkeys(requested)), "；".join(independent))


def application_judgment(question, plan):
    """The single measure ("duration", "awakenings"...) this question asks to judge."""
    return judged_measure(question, plan) if len(_clauses(question)) == 1 else None


def application_composes(question, plan):
    """Whether the application writes this answer itself once it has the record."""
    scope = stage_response_scope(question, plan)
    return bool(application_judgment(question, plan) or (scope and not scope.independent_question))


def comparison_available(record):
    """An available completed data window, not a promise of a completed comparison."""
    available = record.get("available_period") or {}
    try:
        known_details = sum(stats.get("stage_nights", stats.get("detail_nights", 0)) for stats in (record.get("current"), record.get("previous")) if stats)
        return known_details >= 2 and (date.fromisoformat(available["end_date"]) - date.fromisoformat(available["start_date"])).days >= 6
    except (KeyError, TypeError, ValueError):
        return False


def stage_limitation(language, *, can_compare=False):
    text = message("stage_limit", language)
    if can_compare:
        return text + ("不过可以帮你和前后几天的记录比一比。" if language == "Chinese" else
                       " I can compare it with your other recent nights, though.")
    return text


def stage_record_gap(record, metrics, language, reason):
    labels = [cn if language == "Chinese" else en if en == "REM" else en.lower() for metric, _, cn, en in STAGES if metric in metrics]
    metric = ((labels[0] + ("占比" if language == "Chinese" else " percentage")) if len(labels) == 1 else
              ("睡眠阶段占比" if language == "Chinese" else "sleep stage percentages"))
    period = record["period"]
    days = friendly_range(period["start_date"], period["end_date"], language)
    if language == "Chinese":
        state = "没有可用的睡眠记录" if reason == "no_records" else "的睡眠记录不能用"
        return f"{days}{state}，所以{metric}暂时无法计算。可以换一个有记录的日期看看。"
    state = f"There's no usable sleep record for {days}" if reason == "no_records" else f"The sleep record for {days} isn't usable"
    return f"{state}, so I can't work out the {metric}. Try a date that has a record."


def medical_boundary_reply(language, *, record=None):
    if not record:
        return message("medical_boundary", language)
    rows = (record.get("daily_records") or {}).get("current") or []
    if len(rows) != 1 or not rows[0].get("sleep_valid") or type(rows[0].get("sleep_min")) is not int:
        return message("medical_boundary", language)
    row = rows[0]
    length, day = sleep_length(row["sleep_min"], language), friendly_date(row["record_date"], language)
    if language == "Chinese":
        return (f"光凭一晚的记录，我没办法下诊断，用药也得听医生或药师的。{day}这晚你睡了{length}，"
                "看诊时可以提一下。需要的话，我帮你把最近的记录理一理。")
    return (f"One night's record isn't enough for a diagnosis, and medication is for a doctor or pharmacist to decide. "
            f"On the night ending {day} you slept {length}, which is worth mentioning to them. "
            "I can help organize your recent records for that conversation.")


def stage_question(plan):
    return (plan.task in {"health", "combined"} and "stage_distribution" in plan.topics and not plan.wants_improvement)


def stage_values(plan, record, language):
    """Calculate only from a valid numerator and denominator on the same row."""
    zh = language == "Chinese"
    wanted = set(plan.metrics)
    if not wanted.intersection({"deep", "light", "rem", "stages"}):
        wanted.update(m for m, _, _, _ in STAGES if m + "_sleep" in plan.topics)
    if "stages" in wanted or not wanted.intersection({"deep", "light", "rem"}):
        wanted.update({"deep", "light", "rem"})
    values, missing, invalid = [], set(), set()
    rows = (record.get("daily_records") or {}).get("current") or []
    for row in rows:
        if not row.get("sleep_valid"):
            continue
        for metric, field, cn, en in STAGES:
            if metric not in wanted:
                continue
            label = cn if zh else en
            numerator, denominator = row.get(field), row.get("sleep_min")
            if numerator is None or denominator is None:
                if numerator is None:
                    missing.add(cn + "时长" if zh else (en if en == "REM" else en.lower()) + " minutes")
                if denominator is None:
                    missing.add("总睡眠时长" if zh else "total sleep duration")
                continue
            good = lambda v: type(v) in {int, float} and math.isfinite(v)
            if not good(denominator) or not 0 < denominator <= 1440:
                invalid.add("总睡眠时长" if zh else "total sleep duration")
                continue
            if not good(numerator) or not 0 <= numerator <= denominator:
                invalid.add(label + ("时长" if zh else " minutes"))
                continue
            percentage = numerator / denominator * 100
            values.append({"waking_date": row["record_date"], "stage": label,
                           "stage_minutes": numerator, "sleep_minutes": denominator, "percentage": round(percentage, 1)})
    return values, sorted(missing), sorted(invalid)


def stage_facts(values, language, *, as_of=None, subject=None):
    if not values:
        return ""
    if len(values) == 1:
        v = values[0]
        if "–" in v["waking_date"]:  # A whole period, grouped by stage_display_values.
            start, end = v["waking_date"].split("–")
            span = friendly_range(start, end, language)
            label = f"{span}加起来" if language == "Chinese" else f"Over {span}"
        else:
            label = night_label(v["waking_date"], language, as_of)
        stage = v["stage"] if v["stage"] == "REM" and language == "Chinese" else "REM sleep" if v["stage"] == "REM" else v["stage"].lower()
        return (f"{label}，{subject or ''}{'的' if subject and stage == 'REM' else ''}{stage}{' ' if stage == 'REM' else ''}{v['stage_minutes']:g}分钟，占总睡眠{v['sleep_minutes']:g}分钟的{v['percentage']:.1f}%。" if language == "Chinese" else
                f"{label}, {subject or 'you'} got {v['stage_minutes']:g} minutes of {stage} out of {v['sleep_minutes']:g} minutes asleep, which is {v['percentage']:.1f}%.")
    lines = (["| 醒来日期 | 阶段 | 阶段时长 | 睡眠总时长 | 占比 |", "| --- | --- | --- | --- | --- |"] if language == "Chinese" else
             ["| Waking date | Stage | Stage minutes | Total sleep minutes | Percentage |", "| --- | --- | --- | --- | --- |"])
    lines.extend(f"| {v['waking_date']} | {v['stage']} | {v['stage_minutes']:g} | {v['sleep_minutes']:g} | {v['percentage']:.1f}% |" for v in values)
    return "\n".join(lines)


def ranked_stage_facts(values, requests, language):
    """Return the requested ranks and the exact nights to assess, including cutoff ties."""
    zh = language == "Chinese"
    labels = {metric: cn if zh else en for metric, _, cn, en in STAGES}
    lines, selected = [], []

    def share(row):
        return row["stage_minutes"] / row["sleep_minutes"]

    for metric, rank, count in requests:
        stage = labels[metric]
        rows = sorted((v for v in values if v["stage"] == stage), key=share, reverse=rank == "highest")
        if not rows:
            lines.append(f"没有可用的{stage}占比。" if zh else f"No usable {stage} percentages.")
            continue
        cutoff = share(rows[min(count, len(rows)) - 1])
        winners = [row for i, row in enumerate(rows) if i < count or share(row) == cutoff]
        selected.extend(row for row in winners if row not in selected)
        entries = ("、" if zh else ", ").join(f"{v['waking_date']} ({v['percentage']:.1f}%)" for v in winners)
        if zh:
            label = "最低" if rank == "lowest" else "最高"
            lines.append(f"{stage}占比{label}的夜晚（按醒来日期）为 {entries}。")
        else:
            name = "REM sleep" if stage == "REM" else stage.lower()
            if len(winners) == 1:
                winner = winners[0]
                lines.append(f"The {rank} {name} percentage was {winner['percentage']:.1f}% on the night ending {winner['waking_date']}.")
            else:
                lines.append(f"The {rank} {name} percentages were on the nights ending {entries}.")
        if len(rows) < max(2, count):
            lines.append(f"只有{len(rows)}晚可供比较。" if zh else
                         "Only one night had usable data." if len(rows) == 1 else f"Only {len(rows)} nights had usable data.")
    return "\n\n".join(lines), selected


def stage_display_values(values, question):
    """A period share uses matching stage/total minutes, never a clinical target."""
    dates = sorted({v["waking_date"] for v in values})
    if len(dates) <= 1 or re.search(r"逐[夜晚天]|每[夜晚天]|各[夜晚天]|daily|night.by.night|each night", question, re.I):
        return values
    grouped = {}
    for value in values:
        item = grouped.setdefault(value["stage"], {"waking_date": f"{dates[0]}–{dates[-1]}", "stage": value["stage"],
            "stage_minutes": 0, "sleep_minutes": 0, "contributing_dates": []})
        item["stage_minutes"] += value["stage_minutes"]
        item["sleep_minutes"] += value["sleep_minutes"]
        item["contributing_dates"].append(value["waking_date"])
    for item in grouped.values():
        item["percentage"] = round(item["stage_minutes"] / item["sleep_minutes"] * 100, 1)
    return list(grouped.values())


def data_gap_reply(reason, language, *, label="", fields=()):
    """label is already in everyday form, such as 2026年11月20日."""
    zh = language == "Chinese"
    subject = (f"{label}的记录" if label else "这条记录") if zh else (f"The record for {label}" if label else "This record")
    if reason == "no_records":
        return (f"{label}没有可用的睡眠记录，所以这次算不出来。可以换一天看看，或者先看看已有的记录。" if zh else
                f"There are no usable sleep records for {label}, so I can't work that out. Try another date, or have a look at the records you do have.")
    if reason == "unavailable_record":
        return (f"{label}的记录不能用，所以这次算不出来。可以换一天看看，或者先看看已有的记录。" if zh else
                f"The record for {label} isn't usable, so I can't work that out. Try another date, or have a look at the records you do have.")
    names = ("、" if zh else ", ").join(fields) or ("所需字段" if zh else "required fields")
    if reason == "missing_fields":
        return (f"{subject}缺少{names}，所以暂时无法计算你问的这一项。可以换一天看看。" if zh else
                f"{subject} is missing {names}, so I can't work that out. Try another date.")
    return (f"这份记录的{names}有问题，我就不拿它来算了，也没有把它当成零。可以换一天看看。" if zh else
            f"Something's off with the {names} in this record, so I haven't used it, and I haven't counted it as zero either. Try another date.")


def record_issue(record, raw, plan, language):
    """Report a real result state, not an inference from rejected prose."""
    if raw and not record:
        status = raw.get("status")
        if status in {"ok", "partial_data", "no_data"}:
            return None  # A successful unsolicited lookup isn't an execution failure.
        error = raw.get("error") or {}
        code = error.get("code") if isinstance(error, dict) else None
        if status == "data_quality_error":
            if error.get("missing_fields"):
                text = data_gap_reply("missing_fields", language, fields=field_labels(error["missing_fields"], language))
                text = text.replace("这条记录", "这份数据中有记录").replace("This record is missing", "Some records in this dataset are missing")
                return "data_missing", "missing_fields", text
            fields = {"invalid_sleep_minutes": ("总睡眠时长", "total sleep duration"),
                      "invalid_sleep_stages": ("睡眠阶段时长与总时长的一致性", "consistency of stage and total sleep minutes")}
            label = fields.get(code, ("数据", "data"))[0 if language == "Chinese" else 1]
            names = field_labels(error.get("invalid_fields", ()), language) or [label]
            return "data_missing", "invalid_fields", data_gap_reply("invalid_fields", language, fields=names)
        if code == "period_not_finished" and raw.get("as_of_date") and raw.get("period"):
            period = raw["period"]
            return "data_missing", "date_unavailable", unavailable_period_reply((period["start_date"], period["end_date"]), date.fromisoformat(raw["as_of_date"]), language)
        if status in {"invalid_input", "unsupported_period"}:
            return "data_missing", "invalid_query", ("这个档案或日期范围我查不了，所以还没有拿到记录。可以选一天、连续七天或连续十四天再试试。" if language == "Chinese" else
                                                       "I can't look up that profile or date range, so I don't have any records yet. Pick a single day, seven days or fourteen days and try again.")
        return "tool_failure", "record_read_failure", message("record_read_failure", language)
    if record:
        period = record["period"]
        label = friendly_range(period["start_date"], period["end_date"], language)
        if not record["current"]["valid_nights"]:
            rows = (record.get("daily_records") or {}).get("current") or []
            reason = "unavailable_record" if rows and all(r.get("record_state") == "unavailable_record" for r in rows) else "no_records"
            return "data_missing", reason, data_gap_reply(reason, language, label=label)
        if stage_question(plan):
            values, missing, invalid = stage_values(plan, record, language)
            if values and period["start_date"] != period["end_date"]:
                missing = []  # Some nights have stages; the answer says how many were counted.
            if invalid or missing:
                reason = "invalid_fields" if invalid else "missing_fields"
                if invalid == ["总睡眠时长" if language == "Chinese" else "total sleep duration"] and any(
                        row.get("sleep_valid") and row.get("sleep_min") == 0 for row in (record.get("daily_records") or {}).get("current") or []):
                    notice = ("这晚记录的总睡眠时长是零，占比暂时无法计算。这个零不一定代表你整晚没睡，更像是需要核实的记录。可以换一天看看。" if language == "Chinese" else
                              "The total sleep duration recorded for this night is zero, so there's nothing to take a percentage of. That doesn't prove you didn't sleep; the record needs checking. Try another date.")
                    return "data_missing", reason, notice
                return "data_missing", reason, data_gap_reply(reason, language, label=label, fields=invalid or missing)
        required = {"sleep_onset": "sleep_onset", "wake_time": "wake_time", "awakenings": "night_awakenings",
                    "awake": "awake_min", "deep": "deep_sleep_min", "light": "light_sleep_min", "rem": "rem_sleep_min"}
        fields = {required[metric] for metric in plan.metrics if metric in required}
        if "stages" in plan.metrics:
            fields.update({"deep_sleep_min", "light_sleep_min", "rem_sleep_min"})
        valid = [row for row in (record.get("daily_records") or {}).get("current") or [] if row.get("sleep_valid")]
        missing = [field for field in FIELD_LABELS if field in fields and valid and all(row.get(field) is None for row in valid)]
        if missing:
            return "data_missing", "missing_fields", data_gap_reply("missing_fields", language, label=label,
                                                                      fields=field_labels(missing, language))
    return None


def _record_events(result):
    """Record lookups of this turn, or the earlier one its answer was built on."""
    events = [event for event in result.get("tool_events", []) if event.get("tool") == "analyze_sleep"]
    return events or ([{"tool": "analyze_sleep", "result": result["reused_record"]}] if result.get("reused_record") else [])


def record_sources(result, language):
    """Which sleep records an answer used, in words: whose, which dates, how complete."""
    zh, lines = language == "Chinese", []
    for event in _record_events(result):
        out = event.get("result") or {}
        if out.get("status") not in {"ok", "partial_data", "no_data"} or not out.get("current"):
            continue
        whose = (("你自己填的睡眠记录" if zh else "Sleep records you entered") if out["profile_id"] == OWN_PROFILE_ID else
                 f"{out['profile_id']}的睡眠记录（示例数据）" if zh else f"{out['profile_id']} sleep records (sample data)")
        for scope, dates in (("current", "period"), ("previous", "previous_period")):
            stats, period = out.get(scope), out.get(dates)
            if not stats or not period:
                continue
            found, asked = stats["valid_nights"], stats["expected_nights"]
            lines.append(f"{whose}，{friendly_range(period['start_date'], period['end_date'], language)}，{asked}晚里有{found}晚的记录" if zh else
                         f"{whose}, {friendly_range(period['start_date'], period['end_date'], language)}, {found} of {asked} night{'' if asked == 1 else 's'} recorded")
    return list(dict.fromkeys(lines))


def public_calculations(result):
    """Allowlist successful values; never expose exceptions, prompts or tool JSON."""
    details = []
    for event in _record_events(result):
        out = event.get("result") or {}
        usable = any((out.get(scope) or {}).get("valid_nights") for scope in ("current", "previous"))
        if event.get("tool") != "analyze_sleep" or out.get("status") not in {"ok", "partial_data"} or not usable:
            continue
        visible = {key: out[key] for key in ("profile_id", "period", "previous_period", "difference_min") if out.get(key) is not None}
        for key in ("current", "previous"):
            if out.get(key):
                allowed = {"expected_nights", "valid_nights", "unavailable_nights", "coverage", "mean_sleep_min", "detail_nights", "detail_coverage", "total_night_awakenings"}
                allowed.update("mean_" + field for field in FIELD_LABELS)
                scope = result.get("stage_response")
                if scope:
                    metrics = set(scope["metrics"])
                    if "stages" in metrics:
                        metrics.update({"deep", "light", "rem"})
                    allowed = {"expected_nights", "valid_nights", "coverage", "detail_nights", "mean_sleep_min"}
                    allowed.update("mean_" + field for metric, field, _, _ in STAGES if metric in metrics)
                visible[key] = {name: value for name, value in out[key].items() if name in allowed and (
                    value is None or type(value) in {int, float} or (name in {"mean_sleep_onset", "mean_wake_time"} and isinstance(value, str) and re.fullmatch(r"\d{2}:\d{2}", value)))}
        details.append(visible)
    if result.get("insight"):
        details.append({"insight": result["insight"]})
    if result.get("calculations"):
        details.append({"stage_percentages": result["calculations"]})
    if result.get("own_night_comparison"):
        details.append({"compared_with_own_nights": result["own_night_comparison"]})
    if result.get("medical_record_fact"):
        details.append({"verified_sleep_duration": result["medical_record_fact"]})
    return details
