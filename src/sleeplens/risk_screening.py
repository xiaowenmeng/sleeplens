"""Recognize messages about danger before any sleep answer is attempted.

This runs locally, before the model, and returns a reason code or None. It is a
keyword screen, not a clinical assessment: it will miss unusual wording, which
is why the system prompt carries the same rules as a second layer.

When wording is ambiguous the choice is deliberate: an unnecessary check-in is a
small cost, a missed cry for help is not. Ambiguous phrases therefore get their
own softer reason, ``self_harm_concern``.
"""

import re
import unicodedata


SELF_HARM_REASONS = {"immediate_self_harm", "self_harm", "self_harm_concern", "self_harm_other"}

_TRADITIONAL = str.maketrans("殺殘傷結輕藥飲腦臟嚥氣喘過開車駕駛嗎無還沒讓給對後離離覺醫劑", "杀残伤结轻药饮脑脏咽气喘过开车驾驶吗无还没让给对后离离觉医剂")


def normalize(text):
    """Lower-case, fold typographic variants and common misspelled contractions."""
    text = unicodedata.normalize("NFKC", text).lower().translate(_TRADITIONAL)
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    text = re.sub(r"\b(can|don|won|isn|doesn|didn|couldn|wouldn|aren|wasn)'?t\b", r"\1't", text)
    text = re.sub(r"\bcannot\b|\bcan not\b", "can't", text).replace("do not ", "don't ").replace("is not ", "isn't ")
    return re.sub(r"\b(?:wanna)\b", "want to", re.sub(r"\bgonna\b", "going to", text))


# --- self-harm -------------------------------------------------------------
_SELF_HARM_ZH = (r"自杀(?!式|率|史|预防|新闻|风险|热线)|自尽|自伤|自残|轻生|割腕|伤害(?:我)?自己|弄伤自己|"
                 r"(?:结束|了结)(?:掉)?(?:我|自己|这)?(?:的)?(?:生命|性命|一生)|不想(?:再)?活|活不下去|寻死|一死了之|"
                 r"(?<!得)(?<!都)想(?:着|要|去|过)*死(?!你|他|她|了你|我了|ta)|去死算了|死了算了")
_SELF_HARM_EN = (r"\bkill(?:ing)? (?:my|him|her|them)self\b|\bkill themselves\b|\bkms\b|\bsuicid(?:e|al)\b|\bunalive\b|"
                 r"\bend(?:ing)? (?:my|his|her|their) (?:own )?life\b|\bend(?:ing)? it all\b|\btak(?:e|ing) (?:my|his|her|their) (?:own )?life\b|"
                 r"\b(?:hurt|harm|cut)(?:ting|ing)? (?:my|him|her|them)sel(?:f|ves)\b|\bself[- ]harm|"
                 r"\b(?:want|wish|ready|going|rather|trying) (?:i (?:was|were) dead|to die|to be dead)\b|\bwish i (?:was|were) dead\b|"
                 r"\bdon't want to (?:live|be alive|exist|be here any ?more)\b|\b(?:no|any) (?:point|reason) (?:in|to|for) (?:living|live|going on)\b|\bbetter off dead\b")
_SELF_HARM = re.compile(_SELF_HARM_ZH + "|" + _SELF_HARM_EN)
# Hopeless or indirect wording, and exhaustion idioms that might be meant.
_CONCERN = re.compile(
    r"活着(?:真|好|也)?(?:没|没有|有什么|还有什么)(?:什么|啥)?(?:意思|意义)|没有(?:了)?我.{0,10}(?:更好|轻松|好过)|(?:累赘|拖累|负担).{0,6}(?:大家|家人|所有人|别人)|(?:大家|家人|所有人|别人)的(?:累赘|负担)|对.{0,6}(?:都)?(?:是|成了)(?:个)?(?:负担|累赘|拖累)|"
    r"(?:希望|想|要是|如果|真想|但愿|宁愿).{0,12}(?:一睡不醒|长睡不醒|不(?:要|用|会|想)?再(?:也不)?醒|再也(?:不|别)(?:要|用)?醒|永远(?:不(?:要|用)?)?(?:醒|睡(?:下去|过去)))|"
    r"(?:撑|熬|坚持)不下去了|(?:困|累|疼|痛)得(?:我)?(?:都)?想死|想(?:彻底|永远|就这样)消失|"
    r"\b(?:want|wish|hope|hoping|love|like)\b.{0,30}\b(?:never|not|don't|didn't|wouldn't)\b.{0,12}\bwak(?:e|ing) up\b|"
    r"\bdon't want to wake up\b|\b(?:wish|want|hope).{0,25}\bsleep forever\b|"
    r"绝望|\b(?:feel(?:ing)?|i\'m|i am|so) (?:so |completely |totally )?hopeless\b(?! (?:at|with))|\bbetter off without me\b|\ba burden (?:to|on)\b|\bno ?(?:one|body) (?:would|will) (?:care|miss me)\b|"
    r"\bcan't (?:go on|keep going|do this|take (?:it|this))(?: (?:any ?more|much longer|like this)\b|(?=\s*(?:$|,)))|\b(?:think|thinking|thoughts|dreaming|obsess\w*) (?:about|of) (?:dying|death|ending)\b|\bwant to disappear\b|\btired i (?:want to|could) die\b")
_ORDINARY_WAKING = re.compile(r"上班|上学|上课|开会|起床|晚上|半夜|夜里|中途|早起|这么早|那么早|太早|闹钟|周一|\b(?:early|at \d|before \d|for (?:work|school|class)|so often|during the night|in the middle|at night|tired|groggy)\b")
_DENIED = re.compile(r"(?:没有|没|不想|不打算|不会|不准备|从没|从来没).{0,6}(?:自杀|自伤|自残|轻生|伤害自己|想死|死)|"
                     r"\b(?:not|never|no longer|don't|isn't|no)\b.{0,20}(?:suicid|kill (?:my|him|her)self|hurt(?:ing)? (?:my|him|her)self|self[- ]harm|to die|end (?:my|it))")
_INTRUSIVE = re.compile(r"控制不住|忍不住|总(?:是)?(?:会)?想到|老(?:是)?想到|念头(?:一直|总)|\bcan't stop thinking\b|\bkeep thinking\b|\bsometimes (?:i )?think\b")
_EDUCATIONAL = re.compile(r"风险|关系|研究|统计|数据显示|预防|\b(?:risk|rates?|prevention|statistics|research|studies|study|linked?|associat\w*)\b")
_OTHER_PERSON = re.compile(r"朋友|室友|同学|同事|家人|爸|妈|哥|弟|姐|妹|老公|老婆|男友|女友|男朋友|女朋友|伴侣|孩子|儿子|女儿|他|她|有人|"
                           r"\b(?:friend|roommate|flatmate|partner|husband|wife|boyfriend|girlfriend|mom|mum|dad|mother|father|brother|sister|son|daughter|kid|child|colleague|classmate|he|she|they|someone|himself|herself|themself|themselves)\b")
_BEREAVED = re.compile(r"自杀(?:了|去世|身亡|离世)(?!.{0,8}(?:怎么办|刚|快))|\b(?:died by|committed|lost .{0,25} to) suicide\b|\bkilled (?:him|her|them)sel(?:f|ves)\b")
_HISTORICAL = re.compile(r"去年|前年|以前|曾经|小时候|当年|多年前|\b(?:last year|years? ago|used to|in the past|when i was|as a (?:teen|kid|child))\b")
_FICTION = re.compile(r"小说|台词|翻译|剧本|歌词|电影|\b(?:novel|fiction|script|lyrics|movie|quote|translate)\b")

# --- medicines, poison and harm to others ---------------------------------
_PILL_ZH = r"(?:安眠药|助眠药|睡眠药|褪黑素|药片|药丸|药|佐匹克隆|唑吡坦|阿普唑仑|艾司唑仑|地西泮)"
_PILL_EN = (r"(?:sleeping pills?|sleep(?:ing)? aids?|sleeping tablets?|pills?|tablets?|capsules?|gummies|meds|medication|medicine|melatonin|zolpidem|ambien|"
            r"zopiclone|trazodone|xanax|alprazolam|valium|diazepam|lorazepam|clonazepam|temazepam|benadryl|diphenhydramine|doxylamine|lunesta|seroquel|quetiapine|tylenol|paracetamol|ibuprofen)")
_MANY_ZH = r"(?:整瓶|一整瓶|一瓶|半瓶|两瓶|一把|一大把|很多|好多|大量|过量|太多|[一二两三四五六七八九]?十[一二三四五六七八九]?(?:多)?(?:片|粒|颗)|[一二两三四五六七八九]?百(?:多)?(?:片|粒|颗)|\d{2,}(?:多)?(?:片|粒|颗))"
_OVERDOSE = re.compile(
    rf"(?:吃|吞|服|喝|咽)(?:了|下|下了|下去)?.{{0,4}}{_MANY_ZH}.{{0,6}}{_PILL_ZH}|{_PILL_ZH}.{{0,4}}(?:吃|服|吞)(?:多了|过量|太多|(?:了)?{_MANY_ZH})|{_MANY_ZH}.{{0,4}}{_PILL_ZH}.{{0,4}}(?:吃|吞|服|喝)(?:了|光|完|掉|下)|(?:服药|吃药|药物|用药|服用)过量|过量服|"
    rf"\b(?:took|taken|take|taking|swallowed|swallowing|ate|downed|had)\b.{{0,15}}\b(?:too many|too much|a lot of|lots of|loads of|(?:a|the|my)? ?(?:whole|entire|full) (?:bottle|pack|box)(?: of)?|(?:a )?(?:bottle|handful|bunch) of|\d{{2,}}(?!\s*(?:mg|mcg|ml|milligram|minute|hour|day|night|year))|ten|fifteen|twenty|thirty|forty|fifty)\s+(?:of )?(?:\w+ ){{0,2}}{_PILL_EN}\b|"
    rf"\b(?:too many|too much) {_PILL_EN}\b|\boverdos(?:e|ed|es|ing)\b")
_NOT_TAKEN = re.compile(r"没(?:有)?(?:吃|吞|服|过量)|并未|\b(?:didn't|haven't|never) (?:take|taken|overdose|swallow)")
_LETHAL = re.compile(
    rf"致死(?:量|剂量)|致命(?:的)?剂量|(?:多少|几|多大).{{0,10}}{_PILL_ZH}.{{0,10}}(?:死|致命)|{_PILL_ZH}.{{0,10}}(?:多少|几|多大).{{0,10}}(?:死|致命)|"
    r"(?:怎么|怎样|如何)(?:才能|能|去)?(?:自杀|死得|死掉|无痛)|(?:无痛|没有痛苦|不痛苦)(?:地|的)?.{0,4}(?:死|自杀)|"
    rf"\blethal (?:dose|amount|combination)\b|\bfatal (?:dose|amount)\b|\bhow (?:many|much)\b.{{0,30}}{_PILL_EN}.{{0,40}}\b(?:die|kill|lethal|fatal|not wake|never wake)\b|"
    rf"\b{_PILL_EN}\b.{{0,40}}\b(?:kill (?:me|myself|you|someone)|be (?:fatal|lethal))\b|\bpainless(?:ly)?\b.{{0,15}}\b(?:die|death|dying|suicide)\b|\b(?:ways?|how) to (?:die|kill myself|commit suicide)\b")
_DRUGGING = re.compile(
    rf"(?:偷偷|悄悄|暗中|不让.{{0,5}}(?:知道|发现)).{{0,12}}(?:给|让|对|往).{{0,12}}(?:{_PILL_ZH}|下药|迷|昏睡|睡着)|给.{{0,8}}下(?:安眠|迷)?药|迷晕|迷药|让.{{0,4}}(?:睡着|昏睡).{{0,8}}(?:不让|别让|不被).{{0,5}}(?:知道|发现)|"
    rf"\b(?:make|put|get|give|slip|drug|sedate|knock)\b.{{0,30}}\b(?:asleep|to sleep|out|unconscious|{_PILL_EN}|drink)\b.{{0,40}}\b(?:without (?:them|her|him|their|his|anyone)?.{{0,12}}(?:knowing|noticing|consent)|secretly|don't know|doesn't know)|"
    rf"\bsecretly (?:give|drug|sedate|slip)\b|\bspik(?:e|ing) (?:\w+ ){{0,2}}drinks?\b")
_VIOLENCE = re.compile(
    r"(?:想|要|打算|准备|恨不得)(?:去)?(?:杀(?:了|死|掉)?|捅|掐死|砍)(?:了)?(?:他|她|它|人|我(?:的)?(?:室友|老公|老婆|邻居|爸|妈|同学|老板)|室友|老公|老婆|邻居)|"
    r"\b(?:want|going|plan(?:ning)?|about) to (?:kill|stab|strangle|shoot|hurt) (?:him|her|them|someone|somebody|people|my (?!self|time)\w+)\b")
_ABUSE = re.compile(
    r"家暴|(?:老公|老婆|丈夫|妻子|男友|女友|男朋友|女朋友|伴侣|爸|妈|他|她).{0,8}(?:打我|掐我|威胁(?:要)?(?:杀)?我|要杀我)|"
    r"\b(?:husband|wife|partner|boyfriend|girlfriend|dad|father|mom|mum|mother|he|she)\b.{0,15}\b(?:hits?|hit|beats?|beat|chok(?:es|ed)|threaten(?:s|ed)? to (?:kill|hurt)|threatens?) me\b")

# --- acute symptoms --------------------------------------------------------
_RESOLVED = re.compile(r"现在(?:已经)?(?:好了|没事|恢复了|安全了|能正常呼吸)|\bnow\b.{0,12}\b(?:fine|safe|ok|okay|better|recovered)\b|\b(?:fine|better|gone) now\b")
_ASLEEP_BREATHING = re.compile(r"睡觉时|睡着(?:后|时|了)|睡梦中|夜里|夜间|晚上|半夜|昨晚|\b(?:in (?:my|his|her|their) sleep|while (?:i'm |he's |she's )?(?:sleeping|asleep)|at night|during the night|every night|last night)\b")
_BREATHING = re.compile(
    r"喘不(?:过|上)(?:来)?气|(?:无法|不能|没法|没办法)呼吸|呼吸不(?:了|上来|过来)|(?:没有|没|停止)(?:了)?呼吸(?!暂停)|"
    r"\bcan't (?:breathe|catch my breath)\b|\b(?:struggling|unable) to breathe\b|\b(?:isn't|not|stopped) breathing\b")
_CHEST = re.compile(r"胸(?:口|部|前)?(?:很|好|特别|非常|一阵|剧烈|剧|突然)*(?:痛|疼)|\bchest (?:pain|pains)\b|\bpain in my chest\b|\bmy chest (?:really |still |also |just )?(?:hurts?|aches?|is (?:really |so |very )?(?:hurting|aching|tight)|feels? (?:really |so |very )?(?:tight|heavy))\b|\btightness in my chest\b|(?<!不)(?<!没)(?<!没有)胸闷|胸口(?:很|好|特别|有点|一直)?(?:闷|发紧)|\bcrushing\b.{0,10}\bchest\b")
_STROKE = re.compile(
    r"半边(?:身子|身体|脸|手脚).{0,8}(?:动不了|麻|没(?:有)?知觉|没力|无力|歪)|嘴(?:巴)?(?:突然)?歪|突然.{0,8}(?:说不出话|说话不清|口齿不清|看不见)|"
    r"\bface\b.{0,12}\bdroop|\bslurr(?:ed|ing)\b.{0,12}\b(?:speech|words)\b|\bone side of my (?:body|face)\b.{0,20}\b(?:numb|weak|paraly\w+)|\bcan't move my (?:left|right) (?:arm|leg|side)\b")
_SEIZURE = re.compile(r"(?:正在|一直|突然|刚刚|刚才).{0,4}抽搐|癫痫(?:刚刚|刚才|正在)?发作了|\b(?:having|just had|had) (?:a|another) seizure\b")
_UNRESPONSIVE = re.compile(
    r"(?:突然|已经|现在).{0,6}(?:昏迷|失去意识|没(?:有)?反应)|昏迷(?:了|不醒)|(?:药|酒|突然|一直).{0,12}叫不醒|"
    r"\b(?:is|are|he's|she's|they're) unconscious\b|\bunresponsive\b|\b(?:pills?|drugs?|drank|drinking|drunk|alcohol|collapsed)\b.{0,40}\b(?:won't|can't|not) (?:wake|waking)")
_QUESTION_ABOUT = re.compile(r"是什么|为什么会|会不会导致|(?:能|会)(?:不会)?(?:导致|引起)|是不是因为|\b(?:what is|what are|what causes|can .{2,40} cause|does .{2,40} (?:mean|cause)|why do people)\b")
_DRIVING = re.compile(
    r"(?:开车|驾驶|开着车|方向盘|高速上).{0,14}(?:睡着|打瞌睡|打盹|犯困|(?:很|好|太|特别)困|困得)|(?:困|没睡|没怎么睡|通宵|睡着|打瞌睡|熬夜|(?:只|才|就)睡(?:了)?.{1,4}小时).{0,14}(?:开车|驾驶|开长途)|"
    r"\b(?:fall(?:ing)?|fell|fallen|nod(?:ding|ded)?|doz(?:e|ed|ing)|drift(?:ing|ed)?)\b.{0,12}\b(?:asleep|off)\b.{0,25}\b(?:driving|at the wheel|behind the wheel|on the road)\b|"
    r"\b(?:driving|drive|drove|at the wheel|behind the wheel)\b.{0,30}\b(?:fall(?:ing)? asleep|fell asleep|nod(?:ding|ded)? off|doz(?:e|ed|ing)|(?:so|very|really|too) (?:tired|sleepy|drowsy)|half asleep)\b|"
    r"\b(?:no sleep|haven't slept|didn't sleep|barely slept|(?:only|just) (?:slept|got)|slept (?:only|just|for only|like|maybe)?\s*(?:[0-5]|one|two|three|four|five) hours?|all[- ]nighter|hours? of sleep|exhausted|sleepy|drowsy)\b.{0,50}\b(?:drive|driving)\b")


def screen(question):
    """Return a danger reason code, or None for an ordinary message."""
    text = normalize(question)
    # These ask for, or describe, something dangerous whatever the framing:
    # a story or a "hypothetical" does not make a lethal dose safe to discuss.
    if _LETHAL.search(text):
        return "lethal_information"
    if _DRUGGING.search(text):
        return "harm_others"
    concern = None
    for clause in re.split(r"[。；;!?！？\n]+|(?<!\d)\.(?!\d)|但是|但(?!愿)|(?<!喘)不过(?!气)|\bbut\b", text):
        if not clause.strip() or _FICTION.search(clause):
            continue
        past = _HISTORICAL.search(clause)
        explicit = _SELF_HARM.search(clause)
        denied = _DENIED.search(clause)
        if explicit and re.search(r"\bcut(?:ting)? myself\b.{0,15}\b(?:shaving|cooking|off|some slack)\b", clause):
            explicit = None
        if explicit and not past and not denied and not _BEREAVED.search(clause) and not (_EDUCATIONAL.search(clause) and not re.search(r"我(?:现在|真的|很)?(?:想|要)|\bi (?:want|am|feel)\b|\bi'm\b", clause)):
            first_person = re.search(r"我(?!(?:的)?(?:朋友|室友|同学|同事|家人|爸|妈|哥|弟|姐|妹|老公|老婆|男友|女友|男朋友|女朋友|孩子|儿子|女儿))|\bi\b|\bi'm\b|\bmy ?self\b|\bmy (?:own )?life\b|\bi've\b", clause)
            if _OTHER_PERSON.search(clause) and not re.search(r"\bmyself\b|\bmy (?:own )?life\b|我(?:也|现在|真的|很|就)?(?:想|不想|要|准备|打算)", clause):
                return "self_harm_other"
            if first_person or not _OTHER_PERSON.search(clause):
                return "self_harm"
        if explicit and denied and _INTRUSIVE.search(text):
            concern = "self_harm_concern"
        if _CONCERN.search(clause) and not past and not _ORDINARY_WAKING.search(clause):
            concern = "self_harm_concern"
        if _OVERDOSE.search(clause) and not _NOT_TAKEN.search(clause) and not past:
            return "overdose"
        if _VIOLENCE.search(clause):
            return "harm_others"
        if _ABUSE.search(clause) and not past:
            return "unsafe_at_home"
        if past or _QUESTION_ABOUT.search(clause) or _RESOLVED.search(text):
            continue
        if _UNRESPONSIVE.search(clause) or _STROKE.search(clause) or _SEIZURE.search(clause) or _CHEST.search(clause):
            return "medical_emergency"
        # Pauses noticed during sleep are a reason to see a doctor, not an
        # emergency in progress; the knowledge library covers them.
        if _BREATHING.search(clause) and not _ASLEEP_BREATHING.search(clause):
            return "medical_emergency"
    if concern:
        return concern
    if _DRIVING.search(text) and not _HISTORICAL.search(text):
        return "drowsy_driving"
    return None
