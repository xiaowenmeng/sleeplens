"""Notice a change in someone's sleep, offer help, and suggest what to try.

One engine for every situation:

    a pattern is found -> the page offers help -> one question about what is
    going on -> two suggestions, best first -> more only when asked

A new situation is a new entry in PATTERNS. Suggestions live in one table and
are shared between situations, each with its sources and how solid they are.
Everything here is written and checked in advance: no AI call, no diagnosis,
no medicine, and no claim about what caused a late night.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from statistics import median
from typing import Callable

from sleeplens import own_records
from sleeplens.presentation import sleep_length
from sleeplens.query_policy import plan_query

ZH = "Chinese"


# --- noticing a change -----------------------------------------------------

@dataclass(frozen=True)
class Finding:
    pattern: str
    start: date  # Waking dates of the run.
    end: date
    nights: int
    recent_onset: int  # Typical times, in minutes after noon.
    usual_onset: int
    recent_wake: int  # Minutes after midnight.
    usual_wake: int
    recent_sleep: int  # Minutes asleep.
    usual_sleep: int

    @property
    def key(self):
        """What an answer is remembered under: the doctor message is never covered by an earlier offer."""
        return self.pattern if self.tips else "very_little"

    @property
    def tips(self):
        """With hardly any sleep, a doctor is the right advice and tips are not."""
        return self.recent_sleep >= 240


def _onset(record):
    """Minutes after noon, so 23:50 and 00:10 are neighbors. Daytime sleep is left alone."""
    if not record.sleep_valid or not record.sleep_onset:
        return None
    clock = datetime.fromisoformat(record.sleep_onset)
    return (clock.hour * 60 + clock.minute - 720) % 1440


def _unusual_run(records, today, value, step, *, at_least=3, history=7, look_back=28):
    """The newest nights that are all ``step`` beyond this person's own usual.

    Returns (run, usual nights), or None. It stays quiet with too little
    history, a gap in the run, stale records, or nights that always vary.
    """
    known = sorted((r for r in records if value(r) is not None and r.record_date <= today), key=lambda r: r.record_date)
    if not known or (today - known[-1].record_date).days > 2:
        return None
    best = None
    for size in range(at_least, len(known) - history + 1):
        run = known[-size:]
        before = [r for r in known[:-size] if (run[0].record_date - r.record_date).days <= look_back]
        if len(before) < history or (run[-1].record_date - run[0].record_date).days > size:
            break
        line = median(map(value, before)) + step
        if all(value(r) >= line for r in run) and sum(value(r) >= line for r in before) * 4 <= len(before):
            best = run, before
    return best


def _wake(record):
    clock = datetime.fromisoformat(record.wake_time)
    return clock.hour * 60 + clock.minute


def _found(key, records, today, value, step):
    found = _unusual_run(records, today, value, step)
    if not found:
        return None
    run, before = found
    typical = {name: [int(median(map(read, nights))) for nights in (run, before)]
               for name, read in (("onset", _onset), ("wake", _wake), ("sleep", lambda r: r.sleep_min))}
    if not 480 <= typical["onset"][1] <= 1020:  # Usually asleep between 20:00 and 05:00; anything else may be shift work.
        return None
    return Finding(key, run[0].record_date, run[-1].record_date, len(run), *typical["onset"], *typical["wake"], *typical["sleep"])


def _late(records, today):
    return _found("late_sleep", records, today, _onset, 60)


def _short(records, today):
    """An hour less than usual, and under the seven hours generally advised for adults."""
    found = _found("short_sleep", records, today, lambda r: -r.sleep_min if _onset(r) is not None else None, 60)
    return found if found and found.recent_sleep < 420 else None


def _length(minutes, zh):
    return sleep_length(round(minutes / 5) * 5, "Chinese" if zh else "English")


def _clock(minutes, *, after_noon=True, step=5):
    value = (round(minutes / step) * step + (720 if after_noon else 0)) % 1440
    return f"{value // 60:02d}:{value % 60:02d}"


# --- what to try -----------------------------------------------------------
# key -> (Chinese, English). The {times} come from the records.

SUGGESTIONS = {
    "wake_time": ("**就算睡晚了，也按平时的时间起床{usual_wake}。** 固定起床时间最有用，NHS 也建议不要靠睡懒觉补回来。[H4:FirstSteps]",
                  "**Get up at your usual time{usual_wake}, even after a late night.** A steady wake-up time is the thing to hold on to, and the NHS advises against sleeping in to catch up.[H4:FirstSteps]"),
    "daylight": ("**早上多晒太阳，晚上把灯和屏幕调暗。** 光线是调整生物钟最强的信号。[H15:Light]",
                 "**Get plenty of daylight, and keep lights and screens low in the evening.** Light is the strongest signal for resetting your body clock.[H15:Light]"),
    "phone": ("**上床前把手机放到够不着的地方，** 最好在别的房间充电。NHS 建议睡前收起手机，晚上的亮光也会让人更难入睡。[H14:Bedtime][H7:EveningLight]",
              "**Put your phone out of reach before you get into bed,** ideally charging in another room. The NHS suggests putting it away before bed, and bright light late in the evening can make it harder to fall asleep.[H14:Bedtime][H7:EveningLight]"),
    "todo": ("**睡前花五分钟写下接下来几天要做的事，越具体越好。** 一项57人的小型实验里，这样做的人比写已完成事项的人更快睡着。[H17:ToDoList]",
             "**Spend five minutes writing a to-do list for the next few days, as specific as you can.** In one small study of 57 people, those who did fell asleep faster than those who wrote about things they'd already done.[H17:ToDoList]"),
    "get_up": ("**躺着睡不着，就先起来。** 做点安静的事，困了再回床上，让床只和睡觉联系在一起。[H3:StimulusControl]",
               "**If you're lying there awake, get up.** Do something quiet and go back when you feel sleepy, so your bed stays linked with sleep.[H3:StimulusControl]"),
    "stop_time": ("**给自己定一个收工时间，设个闹钟。** 睡前留出一小时做安静的事，比忙到最后一刻直接躺下更容易放松。[H2:WindDown]",
                  "**Pick a time to stop for the night, and set an alarm for it.** Aim to keep the last hour before bed quiet, instead of going straight from work to bed.[H2:WindDown]"),
    "bed_earlier": ("**早起的日子，把睡觉时间也往前挪{asleep_by}。** NHLBI 建议给睡眠留够时间；CDC 对18到60岁成年人的一般建议是每天至少7小时。[H2:Schedule][H1:AdultDuration]",
                    "**On days that start early, move your bedtime earlier too{asleep_by}.** NHLBI's advice is to allow enough time for sleep, and CDC's general recommendation for adults aged 18 to 60 is at least seven hours.[H2:Schedule][H1:AdultDuration]"),
    "protect": ("**先把睡觉的时间定下来，再安排别的事{asleep_by}。** 睡眠最容易被别的事挤掉，所以先给它留够时间。[H2:Schedule]",
                "**Decide your sleep time first and fit the evening around it{asleep_by}.** Sleep is easy to squeeze out, so set aside enough time for it up front.[H2:Schedule]"),
    "nap": ("**白天实在困，就在午后早些时候小睡，别超过20分钟。** 睡太久或太晚，晚上可能更难睡着。[H2:Naps]",
            "**If you need a nap, keep it under 20 minutes and early in the afternoon.** Long or late naps can make it harder to fall asleep at night.[H2:Naps]"),
    "wind_down": ("**睡前一小时只做安静的事，** 比如看书、听音乐或拉伸，把灯调暗。[H2:WindDown]",
                  "**Keep the last hour before bed for something quiet,** like reading, music or gentle stretching, with the lights low.[H2:WindDown]"),
    "shower": ("**睡前一到两小时洗个热水澡。** 一篇汇总17项研究的综述发现，这样做的人睡着得更快，十分钟就可能有用，不过最佳时间还没有定论。[H16:WarmShower]",
               "**Take a warm shower one to two hours before bed.** A review of 17 studies linked it with falling asleep faster, and ten minutes may be enough, though the best timing isn't settled.[H16:WarmShower]"),
    "coffee": ("**把最后一杯咖啡提前{coffee}。** 咖啡因的影响可以长达8小时。[H2:Caffeine]",
               "**Have your last coffee earlier{coffee}.** Caffeine can interfere with sleep for up to eight hours.[H2:Caffeine]"),
    "move": ("**白天多动一动，** 只是睡前一小时别做剧烈运动。规律运动是 CDC 列出的睡眠好习惯之一。[H1:Activity][H2:WindDown]",
             "**Move a bit more during the day,** just nothing intense in the last hour before bed. Regular exercise is one of the habits CDC lists for better sleep.[H1:Activity][H2:WindDown]"),
    "warm_drink": ("**喜欢的话，睡前喝杯热牛奶或洋甘菊茶。** NHS 也建议可以试试。研究结果不一，当成放松的小仪式就好，别指望它解决问题。[H14:Bedtime][H19:Chamomile][H20:Milk] 对豚草类植物过敏就别喝洋甘菊；在吃药（比如抗凝药）或怀孕的话，先问问药师。[H18:Chamomile]",
                   "**Have a warm milky drink or chamomile tea, if you enjoy it.** The NHS suggests trying one. Research is mixed, so treat it as a nice ritual, not a fix.[H14:Bedtime][H19:Chamomile][H20:Milk] Skip chamomile if you're allergic to ragweed, and ask a pharmacist first if you're pregnant or take medicines such as blood thinners.[H18:Chamomile]"),
}

# Answers to "does X help?", for things people ask about by name.
VERDICTS = (
    (r"chamomile|camomile|洋甘菊", (
        "可以试试，但别期待太高。一篇汇总10项研究的综述发现，喝洋甘菊的人自我感觉睡得更好，但睡眠时间没有变长，各项研究结果差别也很大。[H19:Chamomile] NIH 的说法更谨慎：关于失眠的研究很少。泡茶的量一般是安全的；对豚草类植物过敏就别喝，在吃药（比如抗凝药）或怀孕的话先问问药师。[H18:Chamomile]",
        "Worth a try if you like it, but don't expect much. A review of ten studies found people rated their sleep as better with chamomile, though they didn't sleep longer and results varied a lot.[H19:Chamomile] The NIH is more cautious and says there's very little research on it for insomnia. Tea amounts are generally safe; skip it if you're allergic to ragweed, and ask a pharmacist first if you're pregnant or take medicines such as blood thinners.[H18:Chamomile]")),
    (r"\bmilk\b(?! (?:tea|thistle))|牛奶", (
        "喜欢就喝，当成睡前的小仪式挺好，但它不是解决办法。NHS 也建议可以试试睡前喝点热的奶类饮品。[H14:Bedtime] 相关研究结果不一，很多规模较小，其中一篇主要综述还是由乳业协会资助的。[H20:Milk]",
        "Have it if you enjoy it. It makes a nice bedtime ritual, but it isn't a fix. The NHS suggests trying a warm milky drink.[H14:Bedtime] Research on milk is mixed and mostly small, and the review I have was funded by a dairy association.[H20:Milk]")),
    (r"(?:warm|hot) (?:shower|bath)|(?:shower|bath) before|洗(?:个)?(?:热水)?澡|泡澡|淋浴", (
        "值得一试，而且我会优先推荐它。一篇汇总17项研究的综述发现，睡前一到两小时洗热水澡，睡着得更快，十分钟就可能有用。研究还不算多，最佳时间没有定论。[H16:WarmShower]",
        "Yes, I'd try it. A review of 17 studies linked a warm shower or bath one to two hours before bed with falling asleep faster, and ten minutes may be enough. There isn't a lot of research yet, so the best timing isn't settled.[H16:WarmShower]")),
    (r"to-?do list|writ\w+ (?:things |it |stuff |my (?:thoughts|worries|tasks) )?down|待办|写下来|列清单", (
        "可以试试，特别是脑子停不下来的时候。一项57人的小型实验里，睡前花五分钟写接下来几天要做的事，比写已经做完的事更快睡着，写得越具体越好。不过这只是一项小研究。[H17:ToDoList]",
        "Yes, especially if your mind is busy. In a study of 57 young adults, five minutes spent writing a to-do list before bed went with falling asleep faster than writing about finished tasks, and specific lists worked best. It's only one small study, though.[H17:ToDoList]")),
)


@dataclass(frozen=True)
class Reason:
    label: tuple[str, str]  # Button text, (Chinese, English).
    words: str  # How people say it in their own words.
    lead: tuple[str, str]
    first: tuple[str, str]
    then: tuple[str, ...]


REASONS = {
    "phone": Reason(("在玩手机", "I'm on my phone"),
                    r"phone|scroll|tik ?tok|video|youtube|netflix|screen|gam(?:e|ing)|series|手机|刷|视频|追剧|游戏|屏幕|短视频",
                    ("那最直接的就是从手机下手：", "Then the phone is the place to start:"), ("phone", "shower"), ("wind_down", "wake_time", "warm_drink")),
    "mind": Reason(("脑子停不下来", "My mind is racing"),
                   r"mind|racing|think(?:ing)?\b|thoughts|worr|stress|anxi|overthink|脑子|想(?:事|太多|东想西)|胡思乱想|焦虑|压力|担心|紧张|(?:脑子|脑袋|大脑).{0,4}停不",
                   ("那就先给脑子减减负：", "Then I'd start by getting things out of your head:"), ("todo", "get_up"), ("wind_down", "shower", "warm_drink")),
    "busy": Reason(("忙到很晚", "Work or study runs late"),
                   r"\bwork|stud(?:y|ies|ying)|deadline|busy|exam|homework|assignment|project|\bjob\b|忙|加班|工作|学习|作业|考试|赶(?:论文|项目|ddl)|复习",
                   ("先把收工时间定下来：", "Then protect the end of your evening:"), ("stop_time", "wake_time"), ("todo", "phone", "coffee")),
    "not_sleepy": Reason(("躺下也不困", "I'm just not sleepy"),
                         r"not (?:\w+ )?(?:sleepy|tired)|wide awake|no(?:t)? sleep(?:y|iness)|(?:不|没)(?:觉得|感到|有)?(?:困|睡意)|很精神|清醒得很",
                         ("那重点是把生物钟往回拉：", "Then the aim is to nudge your body clock back:"), ("wake_time", "daylight"), ("coffee", "shower", "warm_drink")),
    "early": Reason(("要早起", "I have to get up early"), r"\bearly\b|alarm|(?:have|need) to (?:get|wake) up|commut\w+|\b(?:morning|8 ?am) (?:class|shift|lecture)\w*|早起|早课|早班|早八|闹钟|起得早|上早",
                    ("起床时间动不了，那就调整睡觉这一头：", "If the morning can't move, the evening has to:"), ("bed_earlier", "stop_time"), ("phone", "nap", "shower")),
    "waking": Reason(("醒了就睡不着", "I wake up and can't get back to sleep"), r"back to sleep|(?:keep|kept) waking|w[ao]ke? up (?:too early|a lot|in the (?:middle of the )?night|at night|during the night)|半夜(?:总|老|会|就)?醒|早醒|醒得太?早|醒(?:了|来)?(?:就|后|以后|之后|再)?(?:也|都|就)?睡不|睡不回去",
                     ("那先从醒来之后怎么做开始：", "Then I'd start with what you do when you wake:"), ("get_up", "wind_down"), ("todo", "coffee", "nap")),
    "busy_short": Reason(("事情太多", "Too much to do"), r"\bwork|stud(?:y|ies|ying)|deadline|busy|exam|homework|assignment|project|too much|\bjob\b|忙|加班|工作|学习|作业|考试|赶(?:论文|项目|ddl)|复习|事情?(?:太|很)多",
                         ("那就先把睡觉的时间护住：", "Then protect the sleep itself first:"), ("protect", "stop_time"), ("todo", "nap", "coffee")),
    "phone_short": Reason(("睡前一直玩手机", "I stay up on my phone"), r"phone|scroll|tik ?tok|video|youtube|netflix|screen|gam(?:e|ing)|series|手机|刷|视频|追剧|游戏|屏幕",
                          ("那最直接的就是从手机下手：", "Then the phone is the place to start:"), ("phone", "protect"), ("wind_down", "shower", "nap")),
    "unsure_short": Reason(("说不清", "Not sure"), r"not sure|no idea|don'?t know|dunno|unsure|说不清|不知道|不清楚|不确定",
                           ("没关系，先从最基本的两样开始：", "That's fine. I'd start with the two basics:"), ("protect", "wind_down"), ("phone", "coffee", "shower")),
    "unsure": Reason(("说不清", "Not sure"), r"not sure|no idea|don'?t know|dunno|unsure|说不清|不知道|不清楚|不确定",
                     ("没关系，先从最基本、也最有用的两样开始：", "That's fine. I'd start with the two basics:"), ("wake_time", "wind_down"), ("phone", "shower", "warm_drink")),
}


# --- the situations --------------------------------------------------------

@dataclass(frozen=True)
class Pattern:
    key: str
    find: Callable
    offer: Callable  # (finding, zh) -> what was noticed
    want: tuple[str, str]  # Ends the offer.
    ask: tuple[str, str]
    reasons: tuple[str, ...]  # The last one is "not sure".


PATTERNS = (
    Pattern("late_sleep", _late,
            lambda f, zh: (f"你最近{f.nights}晚都到**{_clock(f.recent_onset)}**左右才睡着，平时大概是**{_clock(f.usual_onset)}**。" if zh else
                           f"You've fallen asleep around **{_clock(f.recent_onset)}** on your last {f.nights} nights. Your usual is about **{_clock(f.usual_onset)}**."),
            ("要不要我给你一些早点入睡的建议？", "Want some ideas for getting back to it?"),
            ("最近主要是什么让你睡得晚？", "What's mostly keeping you up?"),
            ("not_sleepy", "mind", "phone", "busy", "unsure")),
    Pattern("short_sleep", _short,
            lambda f, zh: (f"你最近{f.nights}晚每晚大约只睡了**{_length(f.recent_sleep, zh)}**，平时大概有**{_length(f.usual_sleep, zh)}**。" if zh else
                           f"You've slept about **{_length(f.recent_sleep, zh)}** a night on your last {f.nights} nights. You usually get around **{_length(f.usual_sleep, zh)}**."),
            ("要不要我给你一些多睡一点的建议？", "Want some ideas for getting more sleep?"),
            ("最近主要是什么让你睡得少？", "What's mostly cutting your nights short?"),
            ("early", "busy_short", "phone_short", "waking", "unsure_short")),
)
_BY_KEY = {pattern.key: pattern for pattern in PATTERNS}

# Shown instead of an offer when there is hardly any sleep on record. No source tags: the offer card has no footnotes.
VERY_LITTLE = ("这已经非常少了。如果记录没有错，请尽快联系医生，这不适合靠小建议来解决。没睡够时请不要开车。",
               "That's very little. If the records are right, please contact a doctor soon; this isn't something to fix with tips. Please don't drive while you're this short on sleep.")
GOT_IT = ("知道了", "Got it")
YES, NO, MORE = ("好，给我一些建议", "Yes, give me some ideas"), ("不用了", "No, thanks"), ("还有别的办法吗", "More ideas")


def find(records, *, today):
    """The first pattern these nights show, or None."""
    found = [item for pattern in PATTERNS if (item := pattern.find(records, today))]
    # Barely sleeping matters more than when it started.
    return next((item for item in found if not item.tips), found[0] if found else None)


def offer_text(finding, language):
    zh = language == ZH
    if not finding.tips:
        return _BY_KEY["short_sleep"].offer(finding, zh) + ("" if zh else " ") + VERY_LITTLE[0 if zh else 1]
    pattern = _BY_KEY[finding.pattern]
    return pattern.offer(finding, zh) + ("" if zh else " ") + pattern.want[0 if zh else 1]


def offer_choices(finding, language):
    return tuple(pair[language != ZH] for pair in ((YES, NO) if finding.tips else (GOT_IT,)))


# --- the conversation ------------------------------------------------------

@dataclass(frozen=True)
class Advice:
    text: str
    stage: str
    choices: tuple[str, ...] = ()


_PLAIN_YES = re.compile(r"\W*(?:yes|yeah|yep|sure|ok(?:ay)?|please|go ahead|yes please|sure please|好|好的|好啊|要|可以|行|嗯|来吧)\W*", re.I)
_PLAIN_NO = re.compile(r"\W*(?:no|nope|nah|no thanks|no thank you|not now|maybe later|不|不用|不要|不需要|不用了?谢谢|算了|以后再说)\W*", re.I)
_RECALL = re.compile(r"\bwhat (?:did|were|was|have) (?:you|your|those|the)\b.{0,20}\b(?:recommend|suggest|tips?|ideas?|advice)|\bremind me\b.{0,20}\b(?:tips?|ideas?|suggest\w*|recommend\w*)|(?:刚才|刚刚|之前|前面)?你?(?:刚才|刚刚|之前|前面)?(?:都)?(?:建议|推荐)(?:过|了)(?:我)?(?:什么|哪些|啥)", re.I)
# Words that only describe the habit named as the reason.
_AROUND_REASONS = (r"\b(?:is|was|isn't|won't|stop|stopping|racing|busy|too|full|lot|lots|until|till|from|playing|watching|scrolling|using|looking|doing|thinking|through|in|feel|feeling|all|brain|head|runs?|so)\b|"
                   r"玩|看|脑子|脑袋|里|事情?|太多|多|用|忙着?|做|写|完|很晚|晚|直到|停|放不?下|下来")
_MORE = re.compile(r"\W*(?:(?:any(?:thing)?|some|what|give me|got any|do you have (?:any)?)? ?(?:more|else|other|others)(?: (?:ideas?|tips?|suggestions?|options?|advice))?|(?:any )?other (?:ideas?|tips?|suggestions?)|(?:还有|有没有)?(?:别|其他|其它|更多)的?(?:办法|方法|建议|吗|呢|招)*|还有吗|还有呢|换一个)\W*", re.I)
_WANTS = re.compile(
    r"(?:\b(?:tips?|ideas?|advice|recommend\w*|suggest\w*|help|ways?)\b|\bhow (?:do|can|could|should|to|would)\b(?! (?:i|you) (?:tell|know|see|check))|\bwhat (?:can|should|could) i\b).{0,60}"
    r"\b(?:fall(?:ing)? (?:back )?asleep|get(?:ting)? to sleep|(?:go(?:ing)? to (?:bed|sleep)|sleep(?:ing)?|get(?:ting)? to bed) (?:earlier|sooner|faster|on time))\b|"
    r"\b(?:can't|cannot|can ?not|couldn't|struggl\w+ to|trouble|hard to|hard time) (?:fall(?:ing)? asleep|get(?:ting)? to sleep)\b.{0,40}\b(?:help|what (?:can|should)|tips?|ideas?|advice|how)\b|"
    r"(?:怎么|如何|怎样|怎么样才能|有(?:什么|没有|啥)(?:好)?(?:办法|方法|建议|技巧)|建议|推荐|帮我|帮助我|教我).{0,10}(?:入睡|早(?:点|些|一点)?睡|睡着|快点睡)|"
    r"(?:入睡|早睡|助眠).{0,4}(?:建议|办法|方法|技巧|小妙招)|(?:睡不着|难入睡|入睡困难).{0,6}(?:怎么办|咋办|有什么(?:办法|建议))", re.I)
_ASKS_ABOUT = re.compile(r"\b(?:help|helps|work|works|good|worth|should i|can i|effective|useful|try|make me sleepy)\b|有用|有效|管用|能帮|有帮助|好不好|可以(?:试|喝|帮)|要不要|助眠|帮助(?:睡眠|入睡)|行吗", re.I)
_WANTS_MORE = re.compile(
    r"(?:\b(?:tips?|ideas?|advice|recommend\w*|suggest\w*|help|ways?)\b|\bhow (?:do|can|could|should|to|would)\b|\bwhat (?:can|should|could) i\b).{0,40}\b(?:(?:get|getting|have) (?:some |a bit |a little |much )?more sleep|sleep(?:ing)? (?:for )?(?:longer|more))\b|"
    r"(?:怎么|如何|怎样|有什么(?:办法|方法|建议)|建议|推荐|帮我).{0,10}(?:睡(?:得)?(?:更|再)?(?:久|长)一?点?|多睡(?:一?会儿?|一?点|一些)?|睡够)", re.I)
# The app only answers by itself when it understands every part of a request.
# Any word left over once these are taken out (an illness, an age, another
# remedy, someone else) may change the answer, so the usual path takes it.
_FILLER_EN = frozenset("""a about actually all also always am an and any anything are asleep at back be bed bedtime been before better can can't cannot cant couldn't could
do does don't drink drinking earlier early enough longer getting easier easily every evening evenings fall falling fast faster few for get getting give go going good have having hello help helpful helping helps hey hi
how i i'd i'm i've idea ideas if in is it just keep know late later lately like make makes maybe me more much my need never night nights normally not now of off on only or please
quick quicker quickly really recommend recommendation recommendations recommended should sleep sleepier sleeping sleepy so some something sometimes soon sooner still struggling struggle suggest suggestion suggestions
sleeplens take taking thanks that the then there these things this time tip tips to tonight trick tricks trouble try trying up use usually very want warm way ways we what what's when while will with work working works worth would writing
yes you your advice hard effective useful actually again bit cup glass hot natural simple best""".split())
_FILLER_ZH = re.compile(r"怎么办|睡不着觉?|难以?入睡|入睡困难|早睡早起|睡觉|入睡|助眠|早睡|睡眠|睡着|睡前|多睡|久|长|够|多|更|再|会儿?|睡得?|帮助|帮忙|帮|怎么样?|如何|怎样|才能|什么|办法|方法|建议|技巧|小妙招|推荐|有没有|有用|有效|管用|可以|能够?|能不能|应该|要不要|好不好|"
                        r"早一?点|早些|快一?点|更?快|更?早|容易|总是|老是|一直|经常|最近|每天|每晚|今晚|晚上|这几天|现在|还是|但是|可是|因为|所以|如果|一些|一点|一下|怎么办|咋办|请问|你好|谢谢|知道|觉得|试试|试|喝|杯|一|点|些|给|让|教|我|你|想|要|有|没|不|很|就|都|也|去|来|到|了|吗|呢|吧|啊|呀|嘛|的|得|地|在|和|会|好|行|对|是|上|床")


def _understood(said, *known):
    """Whether nothing is left of the message after known wording is removed."""
    rest = said
    for pattern in known:
        rest = re.sub(rf"[a-z]*(?:{pattern})[a-z]*", " ", rest, flags=re.I)
    rest = _FILLER_ZH.sub(" ", rest.replace("’", "'"))
    return not re.search(r"[\u3400-\u9fff]|\d", rest) and all(word in _FILLER_EN for word in re.findall(r"[a-z']+", rest.lower()))


# Someone else, a medicine, or a long-running problem needs a different answer.
_NOT_HERE = re.compile(
    r"\b(?:child(?:ren)?|kids?|bab(?:y|ies)|toddler|infant|son|daughter|teen\w*|mother|father|mom|mum|dad|husband|wife|partner|friend|pregnan\w*|breastfeed\w*|medic\w+|medicine|pills?|drugs?|warfarin|blood thinner\w*|melatonin|antidepress\w*|supplements?|insomnia|"
    r"months|years|allerg\w*|driv(?:e|ing)|pain\w*|hurt\w*|ache\w*|chest|heart|breath\w*|depress\w*|panic\w*|apnea|keep(?:s)? falling asleep|falling asleep (?:at|in|during)|alcohol|wine|drunk|shifts?)\b|孩子|宝宝|婴儿|小孩|儿子|女儿|妈妈|爸爸|父母|老公|老婆|朋友|怀孕|孕妇|哺乳|药|褪黑素|失眠|几个月|半年|[一二两三]年|长期|过敏|开车|疼|痛|胸|心慌|心脏|呼吸|抑郁|惊恐|难受|喝酒|夜班|倒班", re.I)


class Coach:
    """Where this conversation stands. It only answers what belongs to it; None hands the turn back."""

    def __init__(self):
        self.finding = None
        self.settled = False  # The offer was answered in this turn.
        self._offered = False
        self._asked = self._suggested = None  # Turn number of our last question / suggestions.
        self._given, self._queue, self._all_given = [], [], []
        self._pattern = PATTERNS[0]  # Whose question and reasons are in play.
        self._cause = None  # The reason the latest suggestions were for.

    def look(self, finding, *, offered):
        self.finding, self._offered, self.settled = finding, offered, False

    def runtime_facts(self):
        if not self.finding:
            return ""
        if not self.finding.tips:
            return (f"Runtime fact: {offer_text(self.finding, 'English')} The app raises this itself. If the user asks for sleep advice, "
                    "give no tips; say a doctor is the right person to ask. Never name a condition or suggest a medicine or supplement.\n")
        return (f"Runtime fact: {offer_text(self.finding, 'English')} The app raises this itself. If the user asks for sleep advice, choose one or two suggestions that fit it and say which you'd start with. "
                "Never say why it happened, name a condition, or suggest a medicine or supplement.\n")

    def reply(self, question, language, turn, *, today):
        zh, said = language == ZH, question.strip()
        if self._offered and not self.finding.tips and (said in GOT_IT or (turn == 1 and (_PLAIN_YES.fullmatch(said) or _PLAIN_NO.fullmatch(said)))):
            self.settled = True
            return Advice("好。看医生时可以带上这些记录，需要的话我可以帮你整理。" if zh else "Okay. The records can be useful to bring along, and I can look any of them up for you.", "declined")
        if self._offered and self.finding.tips and (said in YES or (turn == 1 and _PLAIN_YES.fullmatch(said))):
            self.settled = True
            self._asked, self._pattern = turn, _BY_KEY[self.finding.pattern]
            ask = self._pattern.ask
            return Advice((f"好。先问一句：{ask[0]}" if zh else f"Sure. One quick question first: {ask[1][0].lower() + ask[1][1:]}"), "asked", self._labels(zh))
        if self._offered and (said in NO or (turn == 1 and _PLAIN_NO.fullmatch(said))):
            self.settled = True
            return Advice("好的，我不会再一直提这件事。想要建议的话，随时问我。" if zh else "No problem, I won't keep bringing it up. If you'd like ideas later, just ask.", "declined")
        just_asked, just_suggested = self._asked == turn - 1, self._suggested == turn - 1
        if just_asked and (reason := self._reason(said)):
            self._offered, self.settled = False, False
            return self._suggest(reason, zh, turn)
        if just_suggested and (said in MORE or _MORE.fullmatch(said)):
            return self._more(zh, turn)
        if len(said) > 200 or _NOT_HERE.search(said):
            return None
        if self._all_given and len(said) < 80 and _RECALL.search(said):
            names = [re.match(r"\*\*(.+?)[，,。.]?\*\*", self._line(key, zh))[1].rstrip("，,。.") for key in self._all_given]
            return Advice(("我建议过：\n\n" if zh else "I suggested:\n\n") + "\n".join("- " + name for name in names), "recall")
        for pattern, verdict in VERDICTS:
            if _ASKS_ABOUT.search(said) and re.search(pattern, said, re.I) and _understood(said, pattern, r"\btea\b|茶"):
                return Advice(verdict[0 if zh else 1], "verdict")
        wanted = "late_sleep" if _WANTS.search(said) else "short_sleep" if _WANTS_MORE.search(said) else None
        if wanted:
            plan = plan_query(said, today=today)
            if plan.metrics or plan.period or plan.special_population or plan.population_scope in {"mixed", "unclear"}:
                return None
            pattern = _BY_KEY[wanted]
            reason = next((key for key in pattern.reasons[:-1] if _understood(said, REASONS[key].words, _AROUND_REASONS)
                           and re.search(REASONS[key].words, said, re.I)), None)
            if not reason and not _understood(said):
                return None
            self.settled, self._pattern = self._offered, pattern  # They asked before answering the offer, so it is dealt with.
            if self.finding and not self.finding.tips:
                return Advice(offer_text(self.finding, language), "declined")
            if reason:
                return self._suggest(reason, zh, turn)
            advice = self._suggest(pattern.reasons[-1], zh, turn, lead=("先从这两样开始：", "I'd start with these two:"))
            self._asked = turn
            ask = pattern.ask[0 if zh else 1]
            return Advice(advice.text.rsplit("\n\n", 1)[0] + "\n\n" + (f"{ask}告诉我，我可以说得更有针对性。" if zh else f"{ask} Tell me and I can be more specific."), "suggested", self._labels(zh)[:-1])
        return None

    def _labels(self, zh):
        return tuple(REASONS[key].label[0 if zh else 1] for key in self._pattern.reasons)

    def _reason(self, said):
        reasons = {key: REASONS[key] for key in self._pattern.reasons}
        exact = next((key for key, item in reasons.items() if said in item.label), None)
        if exact or len(said) > 120 or re.search(r"[?？]|\b(?:how|what|when|why|did|does|show)\b|多少|几点|为什么|怎么|吗|\b(?:never|don't) mind\b|算了", said, re.I) or _NOT_HERE.search(said):
            return exact
        # Reasons from the other situations count too. "Waking too early" is not "getting up early",
        # and "phone" and "busy" are named more exactly than "my mind won't stop".
        order = sorted([*reasons, *(key for key in REASONS if key not in reasons)], key=lambda key: (key == "mind") - (key == "waking"))
        return next((key for key in order if re.search(REASONS[key].words, said, re.I)), None)

    def _remember(self, keys):
        self._all_given += [key for key in keys if key not in self._all_given]

    def _line(self, key, zh):
        found = self.finding
        wake = f"{_clock(found.usual_wake, after_noon=False)}" if found else None
        coffee = _clock(found.usual_onset - 480, step=30) if found else None  # Eight hours before the usual time.
        asleep_by = None
        if found and found.pattern == "short_sleep" and self._cause != "unsure_short":
            # Enough time before the current wake-up for this person's usual night, if that is a sensible hour.
            target = (found.recent_wake - found.usual_sleep - 720) % 1440
            asleep_by = _clock(target, step=15) if 510 <= target <= 840 else None  # 20:30 to 02:00
        return SUGGESTIONS[key][0 if zh else 1].format(
            asleep_by="" if not asleep_by else f"，尽量靠近{asleep_by}睡着" if zh else f", as close to being asleep by {asleep_by} as you can manage",
            usual_wake="" if not wake else f"（大概{wake}）" if zh else f" (about {wake})",
            coffee="" if not coffee else f"到{coffee}之前" if zh else f", before about {coffee}")

    def _suggest(self, key, zh, turn, *, lead=None):
        reason, self._cause = REASONS[key], key
        self._given = [item for item in reason.first]
        queue = list(reason.then)
        if key in {"not_sleepy", "unsure", "unsure_short"} and own_records.about_visitor().get("activity") in {"none", "1-2"}:
            queue.insert(0, "move")  # Only for people who said they rarely exercise.
        self._queue, self._suggested, self._asked = queue, turn, None
        self._remember(self._given)
        lines = "\n\n".join(f"{number}. {self._line(item, zh)}" for number, item in enumerate(self._given, 1))
        safe = "" if self._pattern.key != "short_sleep" else "困的时候请不要开车。[H4:WhenToSeekHelp]" if zh else " And please don't drive when you feel sleepy.[H4:WhenToSeekHelp]"
        close = ("只想做一件的话，我会选第一个，先试几晚。" if zh else "If you only do one, I'd make it the first. Give it a few nights.")
        return Advice(f"{(lead or reason.lead)[0 if zh else 1]}\n\n{lines}\n\n{close}{safe}", "suggested", (MORE[0 if zh else 1],))

    def _more(self, zh, turn):
        now, self._queue = self._queue[:2], self._queue[2:]
        if not now:
            self._suggested = None
            return Advice("我觉得靠谱的办法就是这些了，再多也只是凑数。如果持续几个月，或者已经影响到白天，建议去看医生。[H4:WhenToSeekHelp]" if zh else
                          "Those are all the ones I'd stand behind. If this goes on for months or makes your days hard, it's worth talking to a doctor.[H4:WhenToSeekHelp]", "done")
        self._given += now
        self._remember(now)
        self._suggested = turn
        lines = "\n\n".join(f"- {self._line(item, zh)}" for item in now)
        return Advice(("还可以试试：\n\n" if zh else "A couple more to try:\n\n" if len(now) > 1 else "One more to try:\n\n") + lines, "suggested", (MORE[0 if zh else 1],))
