"""Explain deterministic product rules without asking an LLM to infer gates."""

import re
from dataclasses import dataclass

from sleeplens.analysis import MIN_COMPARISON_NIGHTS


NUMBERS = {**{str(i): i for i in range(8)}, **dict(zip("零一二三四五六七", range(8))),
           "两": 2, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
NUMBER = r"(?:[0-7零一二两三四五六七]|zero|one|two|three|four|five|six|seven)"


@dataclass(frozen=True)
class RuleExplanation:
    text: str
    current_valid_nights: int | None
    previous_valid_nights: int | None
    comparison_allowed: bool | None


def _single_count(patterns, question):
    values = {NUMBERS[match.lower()] for pattern in patterns for match in re.findall(pattern, question, re.I)}
    return next(iter(values)) if len(values) == 1 else None


def explain_product_rules(question, language):
    """Only pure rule questions; never replace requested personal analysis."""
    if not re.search(r"计算规则|展示规则|显示规则|分母|门槛|医学标准|四夜|four.night|calculation rule|comparison rule|denominator|threshold", question, re.I):
        return None
    if re.search(r"诊断|用药|剂量|diagnos|dosage|medication", question, re.I):
        return None
    if not re.search(r"有效|分母|均值|平均|比较|四夜|valid nights?|denominator|mean|average|comparison|four.night", question, re.I):
        return None
    if re.search(r"(?<![a-z0-9])P0[123](?![a-z0-9])|\d{4}-\d{2}-\d{2}|我的记录|my records", question, re.I):
        return None
    mean = bool(re.search(r"平均|均值|分母|mean|average|denominator", question, re.I))
    comparison = bool(re.search(r"比较|变长|变短|前期|前一期|门槛|四夜|医学标准|compare|comparison|previous|threshold|four.night", question, re.I))
    if not mean and not comparison:
        return None
    current_question = re.sub(r"(?:前期|前一期|previous)[^，。;；\n]*", "", question, flags=re.I)
    current = _single_count([
        r"(?:只有|仅有|本期(?:只有|有)?)\s*(" + NUMBER + r")\s*(?:个)?(?:有效)?(?:晚|夜)",
        r"(?:only|current(?: period)? (?:has|contains))\s+(" + NUMBER + r")\s+(?:(?:valid|recorded)\s+)?nights?\b",
    ], current_question)
    previous = _single_count([
        r"(?:前期|前一期)(?:只有|有)?\s*(" + NUMBER + r")\s*(?:个)?(?:有效)?(?:晚|夜)",
        r"previous(?: period)? (?:has|contains)\s+(" + NUMBER + r")\s+(?:(?:valid|recorded)\s+)?nights?\b",
    ], question)
    if previous is None and re.search(r"前(?:一)?期(?:的)?(?:记录)?(?:是|为)?(?:完整|齐全)|previous(?: period)?(?: records)? (?:is |are )?(?:complete|has all seven)", question, re.I):
        previous = 7
    counts = [count for count in (current, previous) if count is not None]
    allowed = False if any(count < MIN_COMPARISON_NIGHTS for count in counts) else (
        True if current is not None and previous is not None else None)
    zh = language == "Chinese"
    parts = []
    if mean:
        text = ("平均时长是把有记录的晚上加起来，再除以有记录的晚数。缺的那几晚不算零，所以不一定除以7。" if zh
                else "The average adds up the nights that have a record and divides by how many there are. Missing nights don't count as zero, so it isn't always divided by seven. ")
        if current == 0:
            text += "一晚记录都没有时，就没有平均值，而不是0。" if zh else "With no recorded nights at all, there's simply no average, rather than zero. "
        elif current is not None:
            text += (f"按你说的这一期有{current}晚记录，就除以{current}，结果也只代表这{current}晚。" if zh
                     else f"In your example with {current} recorded nights, you'd divide by {current}, and the result only speaks for those nights. ")
        parts.append(text + " [B2:Coverage]")
    if comparison:
        text = (f"两周都至少有{MIN_COMPARISON_NIGHTS}晚记录，我才会拿来比；不够的话，就不说差多少，也不说是变长还是变短。" if zh
                else f"I only compare two weeks when both have at least {MIN_COMPARISON_NIGHTS} recorded nights. With fewer, I won't say how much they differ or which was longer. ")
        if allowed is False:
            text += "你说的这种情况还不够，所以没法比。" if zh else "Your example falls short of that, so the weeks can't be compared. "
        elif allowed is True:
            text += "你说的这种情况两边都够了，可以比。" if zh else "Your example has enough on both sides, so they can be compared. "
        text += "这是 SleepLens 自己定的规则，不是医学标准。" if zh else "That's SleepLens's own rule, not a medical standard."
        parts.append(text + " [B2:Comparison]")
    return RuleExplanation("\n\n".join(parts), current, previous, allowed)


def asks_blank_or_zero(question):
    """Does a night without a usable record count as zero?"""
    return bool(re.search(r"\b(?:blank|missing|unavailable|unrecorded|empty|skipped)\b|\b(?:no|without a?) (?:record|data)\b|空白|缺失|缺(?:了|的|一)|没(?:有)?(?:记录|数据)|不可用|没戴", question, re.I)
                and re.search(r"\bzero\b|(?<![\d.:])0(?![\d.:%])|零", question, re.I)
                and re.search(r"\b(?:count|average|coverage|treat|mean|same|include|record|consider)|算|当|等于|平均|覆盖|一样|计", question, re.I))


def explain_blank_and_valid_zero(question, language):
    if not asks_blank_or_zero(question):
        return None
    if not re.search(r"average|coverage|平均|均值|覆盖", question, re.I):
        return ("不会。没有可用记录，只说明那晚没有数据，不代表你睡了0分钟。算平均时我会直接跳过它，所以缺得多的话，平均值就只代表有记录的那几晚。[B1:Validity][B2:Coverage]" if language == "Chinese" else
                "No. It just means there's no data for that night, not that you slept 0 minutes. I skip it when working out averages, so if a lot of nights are missing, the average only speaks for the ones that were recorded. [B1:Validity][B2:Coverage]")
    if language == "Chinese":
        return ("不一样。空白的晚上完全不参与计算：既不加进总时长，也不算进晚数，只会让这一周的覆盖率变低。[B1:Validity][B2:Coverage]\n\n"
                "标记为有效的0则会算进去：时长加0，但晚数多一晚，所以平均值会被拉低，覆盖率也会把它算上。[B1:Validity][B2:Coverage]\n\n"
                "不过看到0最好核实一下，它不能证明那晚真的一点没睡。[B1:Validity]")
    return ("No, they work differently. A blank night is left out completely: it isn't added to the total or counted as a night, and it only lowers that week's coverage. [B1:Validity][B2:Coverage]\n\n"
            "A zero that's marked valid does count. It adds 0 minutes but one more night, so it pulls the average down and is included in coverage. [B1:Validity][B2:Coverage]\n\n"
            "A zero is still worth double-checking, since it doesn't prove you didn't sleep at all that night. [B1:Validity]")
