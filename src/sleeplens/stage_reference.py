"""Place a deep-sleep or REM share within the published range for healthy adults.

The numbers live in knowledge passage H12:StageShares; a test keeps the two in
step. They are 95% prediction intervals (an individual's range), not the much
narrower confidence interval of the average, which must never be used to judge
one person. There is deliberately no entry for light sleep: the source gives
no combined N1+N2 range.
"""

CITATION = "H12:StageShares"
QUALITY_CITATION = "H1:Quality"
HELP_CITATION = "H4:WhenToSeekHelp"
AGES = (20, 60)
RANGES = {"deep": (10, 33), "rem": (16, 27)}


def position(metric, percentage, age):
    """"typical", "low" or "high", or None when no range applies."""
    if metric not in RANGES or type(age) is not int or not AGES[0] <= age <= AGES[1]:
        return None
    low, high = RANGES[metric]
    return "low" if percentage < low else "high" if percentage > high else "typical"


def verdict(metric, place, language):
    """Opening sentence. Never yes/no: the question may be "normal?" or "abnormal?"."""
    if language == "Chinese":
        name = {"deep": "深睡", "rem": "REM"}[metric]
        return {"typical": f"{name}占比挺常见的。", "low": f"{name}占比比一般人低一些。", "high": f"{name}占比比一般人高一些。"}[place]
    name = {"deep": "deep sleep", "rem": "REM sleep"}[metric]
    return {"typical": f"That looks like a typical share of {name}.", "low": f"That's a lower share of {name} than most people get.",
            "high": f"That's a higher share of {name} than most people get."}[place]


def reference_sentence(metric, language):
    low, high = RANGES[metric]
    return (f"在睡眠实验室的研究里，健康成年人大多在{low}%到{high}%之间。[{CITATION}]" if language == "Chinese" else
            f"In sleep-lab studies, most healthy adults fall between about {low}% and {high}%.[{CITATION}]")


def closing(places, subject, language, *, one_night=True):
    """One short caveat that fits the verdict; returns (text, citation)."""
    if any(place != "typical" for place in places):
        return ((f"{'偶尔一晚这样' if one_night else '光看这个比例'}说明不了什么。如果经常如此，白天也明显受影响，可以问问医生。[{HELP_CITATION}]" if language == "Chinese" else
                 f"{'One night like this' if one_night else 'A percentage alone'} doesn't mean much. If it keeps happening and the days get hard, it's worth asking a doctor.[{HELP_CITATION}]"), HELP_CITATION)
    who = subject or ("你" if language == "Chinese" else "you")
    return ((f"单看{'一晚的' if one_night else ''}比例说明不了睡得好不好，{who}白天精不精神更重要。[{QUALITY_CITATION}]" if language == "Chinese" else
             f"{'One night' + chr(39) + 's' if one_night else 'A'} percentage doesn't say how good the sleep was; how rested {who} {'feels' if subject else 'feel'} matters more.[{QUALITY_CITATION}]"), QUALITY_CITATION)
