"""Judging a stage share: sourced range, honest limits, and the right person."""

from datetime import date
from types import SimpleNamespace

import pytest

from sleeplens import stage_reference
from sleeplens.analysis import analyze_sleep
from sleeplens.failure_display import stage_assessment
from sleeplens.knowledge import load_knowledge, search_sleep_knowledge
from sleeplens.query_policy import plan_query


TODAY = date(2026, 11, 26)


def assess(metric_label, percentage, *, age=35, language="English", subject=None, day="2026-11-20"):
    value = {"waking_date": day, "stage": metric_label, "stage_minutes": percentage * 4, "sleep_minutes": 400, "percentage": percentage}
    return stage_assessment([value], {"profile_age": age, "as_of_date": "2026-11-26"}, SimpleNamespace(subject=subject), language)


def test_ranges_match_the_cited_passage():
    passages = {r["citation_id"]: r["text"] for r in load_knowledge().references}
    for metric, name in (("deep", "deep sleep"), ("rem", "REM")):
        low, high = stage_reference.RANGES[metric]
        assert f"{low}% to {high}% for {name}" in passages[stage_reference.CITATION]
    assert "aged {} to {}".format(*stage_reference.AGES) in passages[stage_reference.CITATION]
    assert {stage_reference.QUALITY_CITATION, stage_reference.HELP_CITATION} <= set(passages)


@pytest.mark.parametrize("label, percentage, opening", [
    ("Deep sleep", 20.4, "That looks like a typical share of deep sleep."), ("Deep sleep", 10.0, "That looks like a typical"),
    ("Deep sleep", 9.9, "That's a lower share of deep sleep than most people get."), ("Deep sleep", 33.1, "That's a higher share"),
    ("REM", 15.9, "That's a lower share of REM sleep"), ("REM", 27.0, "That looks like a typical share of REM sleep."),
])
def test_verdict_comes_first_and_follows_the_range(label, percentage, opening):
    text, citations, _ = assess(label, percentage)
    assert text.startswith(opening) and stage_reference.CITATION in citations


def test_outside_the_range_is_not_called_abnormal_and_suggests_a_doctor_only_if_it_persists():
    for language, label in (("English", "Deep sleep"), ("Chinese", "深睡")):
        text = assess(label, 6.0, language=language)[0]
        assert not any(word in text for word in ("abnormal", "unhealthy", "异常", "不健康", "缺乏"))
        assert ("If it keeps happening" in text and "doctor" in text) or ("经常如此" in text and "医生" in text)


@pytest.mark.parametrize("label, age", [("Light sleep", 35), ("Deep sleep", 18), ("Deep sleep", 61), ("Deep sleep", None)])
def test_no_verdict_without_an_applicable_range(label, age):
    assert assess(label, 20.0, age=age) is None


@pytest.mark.parametrize("question, subject", [
    ("Was P03's deep sleep percentage normal on 2026-11-20?", "P03"), ("P02昨晚睡了多久？", "P02"), ("Can I see P01's night?", "P01"),
    ("How did I sleep last night?", None), ("I'm P03, how did I sleep last night?", None), ("我是P01，昨晚睡了多久？", None),
])
def test_replies_are_about_whoever_the_question_is_about(question, subject):
    assert plan_query(question, today=TODAY).subject == subject


def test_follow_up_keeps_the_subject_until_the_user_talks_about_themselves():
    previous = {"task": "records", "metrics": ("deep",), "profile_id": "P03", "subject": "P03", "resolved_period": ["2026-11-20", "2026-11-20"]}
    assert plan_query("What about that night's REM?", previous=previous, today=TODAY).subject == "P03"
    assert plan_query("What about my REM that night?", previous=previous, today=TODAY).subject is None


@pytest.mark.parametrize("language, question", [("English", "P03's records"), ("Chinese", "P03的记录")])
def test_no_fixed_reply_says_you_about_a_profile(language, question):
    from dataclasses import replace
    from sleeplens.presentation import render_facts
    plan = plan_query(question, today=TODAY)
    night = analyze_sleep("P03", "2026-11-20", "2026-11-20", False, today=TODAY)
    week = analyze_sleep("P03", "2026-11-20", "2026-11-26", True, today=TODAY)
    for record, metrics in ((night, ()), (night, ("mean",)), (night, ("deep", "rem")), (night, ("awake",)), (week, ("comparison",)), (week, ("mean", "coverage")),
                            (week, ("extrema",)), (week, ("sleep_onset", "awakenings")), (week, ())):
        text = render_facts(record, replace(plan, metrics=metrics), language)
        assert "P03" in text and "你" not in text and not {"you", "your"} & set(text.lower().replace(",", " ").split()), text


def test_rem_is_recognized_between_chinese_characters():
    from sleeplens.reply_policy import named_stage_metrics
    assert named_stage_metrics("我昨晚REM占比正常吗？") == ("rem",)
    assert named_stage_metrics("I can't remember my sleep") == ()


@pytest.mark.parametrize("query", ["Is my deep sleep percentage normal?", "深睡占比正常吗"])
def test_the_model_can_find_the_range_too(query):
    assert "H12:StageShares" in {p["citation_id"] for p in search_sleep_knowledge(query)["passages"]}


def test_source_titles_have_no_broken_characters():
    assert not [r["title"] for r in load_knowledge().references if "?" in r["title"] or "\ufffd" in r["title"]]


def test_profile_name_does_not_run_into_rem_in_chinese():
    from dataclasses import replace
    from sleeplens.presentation import render_facts
    assert "P02的REM 80分钟" in assess("REM", 20, language="Chinese", subject="P02")[0]
    night = analyze_sleep("P03", "2026-11-20", "2026-11-20", False, today=TODAY)
    assert "P03的REM " in render_facts(night, replace(plan_query("P03的记录", today=TODAY), metrics=("rem",)), "Chinese")
