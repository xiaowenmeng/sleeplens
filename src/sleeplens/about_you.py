"""What visitors tell us about themselves: age, weight and usual activity.

Asking what is saved is answered here, without the AI. For everything else the
details are passed along as facts the visitor stated, never as a cause and
never as something to judge.
"""

import re

from sleeplens import own_records

ACTIVITY_TEXT = {
    "none": ("rarely or never", "很少或从不"), "1-2": ("1 or 2 days a week", "每周1到2天"),
    "3-4": ("3 or 4 days a week", "每周3到4天"), "5+": ("5 or more days a week", "每周5天或更多"),
}
_FIELD = r"(?P<{0}>age|(?:body ?)?weight|(?:physical )?activity(?: level)?|exercise(?: level| habits?| routine)?)"
_END = r"(?=\s*(?:[?？!.,;]|$|and\b|right now|now\b|again\b|saved|on file|in my (?:profile|records)))"
_ASKS = (
    ("age", re.compile(r"\bhow old am i\b(?! (?:supposed|allowed))|我(?:今年|现在)?(?:多大|几岁|多少岁)(?:了|呢|啊|来着)*\W*$", re.I)),
    ("weight_kg", re.compile(r"\b(?:how much|what) do i weigh\b|\bhow heavy am i\b|我(?:现在)?(?:有)?多重(?:了|呢|啊|来着)*\W*$", re.I)),
    ("activity", re.compile(r"\bhow (?:physically )?active am i\b|\bhow (?:often|much|many (?:days|times)(?: (?:a|per) week)?) do i (?:usually )?(?:exercise|work ?out|train)\b|"
                            r"我(?:平时|一般|通常)?(?:多久|每周|一周|一星期|每星期)(?:会)?(?:运动|锻炼|健身)(?:多少|几)?(?:一?次|天)\W*$", re.I)),
)
_NAMED_EN = re.compile(r"\b(?:what(?:'s|’s|s| is| are| was)|do you (?:know|have|remember)|show(?: me)?|tell me|check|see) my " + _FIELD.format("a")
                       + r"(?:(?:,| and|, and) (?:my )?" + _FIELD.format("b") + r")?(?:(?:,| and|, and) (?:my )?" + _FIELD.format("c") + r")?" + _END, re.I)
_NAMED_ZH = re.compile(r"我(?:的)?((?:(?:年龄|体重|运动量|活动量|运动情况|运动习惯)(?:和|、|跟|以及)?)+)(?:是|有|是不是)?(?:多少|多大|什么|几岁|怎么样|呢)?(?:公斤|千克)?[\s?？。！呢啊]*$")
_JUDGES_WEIGHT = re.compile(
    r"\bam i (?:\w+ )?(?:overweight|underweight|obese|fat|too (?:heavy|thin|fat|skinny))\b|\bis my weight (?:\w+ )?(?:ok|okay|normal|healthy|too \w+|bad|good|fine)\b(?!.*\bsleep)|"
    r"\b(?:my|calculate) (?:my )?bmi\b|我(?:是不是|算不算|是否)?(?:太|偏|超)?(?:超重|肥胖|太胖|太瘦|偏胖|偏瘦|胖不胖|胖吗|瘦吗)|我的?体重(?:正常|健康|标准|超标)吗?|我的?bmi", re.I)


def _asked(question):
    fields = [name for name, pattern in _ASKS if pattern.search(question)]
    words = ""
    if match := _NAMED_EN.search(question):
        words = " ".join(value.lower() for value in match.groups() if value)
    elif match := _NAMED_ZH.search(question):
        words = match[1]
    for name, pattern in (("age", r"\bage\b|年龄"), ("weight_kg", r"weight|体重"), ("activity", r"activity|exercise|运动|活动")):
        if name not in fields and re.search(pattern, words):
            fields.append(name)
    return fields


def _kilograms(value):
    return f"{value:g} kg"


def reply(question, language):
    """An answer about the visitor's own saved details, or None for any other question."""
    zh = language == "Chinese"
    if _JUDGES_WEIGHT.search(question):
        return ("体重合不合适我没法判断，这个问医生更合适。我能做的是看看你的睡眠，或者讲讲体重和睡眠一般有什么关系。" if zh else
                "I can't judge whether a weight is healthy; a doctor is the right person for that. "
                "What I can do is look at your sleep, or explain how weight and sleep are generally linked.")
    fields = _asked(question)
    if not fields:
        return None
    about = own_records.about_visitor()
    known, missing = [name for name in fields if name in about], [name for name in fields if name not in about]
    if zh:
        parts = {"age": lambda v: f"{v}岁", "weight_kg": lambda v: f"体重{v:g}公斤", "activity": lambda v: f"平时运动{ACTIVITY_TEXT[v][1]}"}
        text = f"你填的是：{'，'.join(parts[name](about[name]) for name in known)}。" if known else ""
        if missing:
            text += f"你还没有填{'和'.join({'age': '年龄', 'weight_kg': '体重', 'activity': '运动情况'}[name] for name in missing)}，可以在“我的记录”里补上。"
        return text
    parts = {"age": lambda v: f"you're {v}", "weight_kg": lambda v: f"you weigh {_kilograms(v)}",
             "activity": lambda v: f"you exercise {ACTIVITY_TEXT[v][0]}"}
    said = [parts[name](about[name]) for name in known]
    text = f"You told me {', '.join(said[:-1]) + ' and ' if said[1:] else ''}{said[-1]}." if said else ""
    if missing:
        names = [{"age": "age", "weight_kg": "weight", "activity": "physical activity"}[name] for name in missing]
        text += f"{' ' if text else ''}You haven't filled in your {' or '.join(names) if len(names) < 3 else 'age, weight or physical activity'} yet. You can add it under **My records**."
    return text


def runtime_facts():
    """Lines for the model's instructions; empty when nothing is filled in."""
    about = own_records.about_visitor()
    if not about:
        return ""
    parts = {"age": lambda v: f"age {v}", "weight_kg": lambda v: f"weight {_kilograms(v)}", "activity": lambda v: f"exercises {ACTIVITY_TEXT[v][0]}"}
    return (f"Runtime fact: the user says about themselves: {', '.join(parts[name](value) for name, value in about.items())}. This is not about P01-P04. "
            "Use it only where it changes the answer, for example so general sleep advice fits how active they already are. "
            "Don't recite it, judge their weight, work out a BMI, suggest losing weight, or say it caused their sleep.\n")
