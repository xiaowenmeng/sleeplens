"""The overview behind "give me my report": composed from the record, no model."""

import re
from dataclasses import replace

from sleeplens.presentation import friendly_range, render_facts, sleep_length
from sleeplens.relevance import overview_reply

# Reports about something else, or a one-sentence recap, are handled elsewhere.
_REPORT = re.compile(r"\b(?:report|summar(?:y|ies|i[sz]e)|overview|rundown)\b|报告|总结|汇总|概况|概览|小结|周报|月报|日报|年报", re.I)
_OTHER_REPORT = re.compile(
    r"\b(?:book|weather|lab|school|work|expense|news|course|project|research|essay|paper|police|bug|medical|blood)\b.{0,12}\b(?:report|summary|overview)\b|"
    r"\b(?:report|summary|overview|summari[sz]e)\b.{0,20}\b(?:of what|sources?|stud(?:y|ies)|research|articles?|you said|our (?:chat|conversation)|rules?|how sleeplens|insomnia|apnea|advice|tips|guidelines?|sleep stages?|rem|deep sleep|light sleep)\b|"
    r"(?:工作|实验|课程|论文|读书|研究|年终|学习|项目|天气|体检|医学).{0,4}(?:报告|总结|小结)|(?:总结|汇总).{0,8}(?:资料|来源|建议|规则|对话|刚才|你说|失眠|方法)|一句话", re.I)
# Nothing but a stretch of time, such as "last 14 days" or "最近两周呢？".
_ONLY_DATES = re.compile(
    r"\W*(?:(?:and|so|ok|okay|please|then|now|what about|how about|show me|give me|for|over|in|the|my|me|sleep|records?|data|那|请|看看|我的|我|看|睡眠|记录|数据)\W*)*"
    r"(?:(?:last|past|this|previous) (?:\w+ )?(?:weeks?|days?|nights?)|(?:最近|过去|近|这|上|本)(?:一|两|二|7|14|七|十四)?(?:个)?(?:周|天|晚|星期|礼拜))\W*(?:(?:的)?(?:睡眠|记录|数据)|sleep|records?|data)?\W*(?:呢|吧)?\W*", re.I)
_ALSO = re.compile(r"\b(?:why|advice|advise|suggest\w*|recommend\w*|improve|normal|healthy|enough|explain|analy[sz]e|better|worse|compared?|versus|vs|than)\b|为什么|建议|改善|改进|正常|健康|够|解释|分析|解读|怎么办|比", re.I)


def asks_report(question):
    return bool((_REPORT.search(question) and not _OTHER_REPORT.search(question)) or _ONLY_DATES.fullmatch(question))


def only_report(question):
    """The report is the whole request, so the application can write it."""
    return asks_report(question) and not _ALSO.search(question)


_ROWS = (("mean_sleep_min", "睡眠时长", "Sleep", "length"), ("mean_sleep_onset", "入睡时间", "Fell asleep", "clock"),
         ("mean_wake_time", "醒来时间", "Woke up", "clock"), ("mean_night_awakenings", "夜里醒来", "Times awake", "count"),
         ("mean_awake_min", "夜里清醒", "Time awake", "length"), ("mean_deep_sleep_min", "深睡", "Deep sleep", "length"),
         ("mean_light_sleep_min", "浅睡", "Light sleep", "length"), ("mean_rem_sleep_min", "REM", "REM sleep", "length"))


def report_reply(record, plan, language):
    """(text, citations) covering every recorded measure, or None without records."""
    overview = overview_reply(record, language, subject=plan.subject, caveat=True, dated=record["period"]["start_date"] == record["period"]["end_date"])
    if not overview:
        return None
    zh = language == "Chinese"
    text, cites = overview
    period, stats = record["period"], record["current"]
    if period["start_date"] == period["end_date"]:
        facts = render_facts(record, replace(plan, metrics=()), language)
        return text.split("。" if zh else ". ", 1)[0] + ("。" if zh else ".") + "\n\n" + facts, []
    nights = (f"{stats['expected_nights']}晚里有{stats['valid_nights']}晚的记录" if zh else
              f"{stats['valid_nights']} of {stats['expected_nights']} nights recorded")
    title = (f"**睡眠报告：{friendly_range(period['start_date'], period['end_date'], language)}**（{nights}）" if zh else
             f"**Sleep report: {friendly_range(period['start_date'], period['end_date'], language)}** ({nights})")
    rows = ["| 指标 | 平均每晚 |" if zh else "| Measure | Nightly average |", "| --- | --- |"]
    for field, cn, en, kind in _ROWS:
        value = stats.get(field)
        if value is None:
            continue
        shown = (value if kind == "clock" else sleep_length(value, language) if kind == "length" else
                 f"{value:.1f}次" if zh else f"{value:.1f}")
        rows.append(f"| {cn if zh else en} | {shown} |")
    parts = [title, text, "\n".join(rows)]
    if stats["valid_nights"] > 1:
        parts.append(render_facts(record, replace(plan, metrics=("extrema",)), language))
    counted = stats.get("stage_nights", stats.get("detail_nights"))
    if counted and counted < stats["valid_nights"]:
        parts.append(f"睡眠阶段只按填了的{counted}晚来算。" if zh else f"Sleep stages are averaged over the {counted} {'night that includes' if counted == 1 else 'nights that include'} them.")
    return "\n\n".join(parts), cites
