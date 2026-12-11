"""The friendlier voice must stay as accurate and as careful as the old one."""

from datetime import date

import pytest

from sleeplens.analysis import analyze_sleep
from sleeplens.answer_validation import is_evidence_gap_answer, validate_record_text


TODAY = date(2026, 11, 26)


@pytest.fixture
def week():
    # P01: 437.7 vs 437.1 minutes on average, so 0.6 minutes more.
    return analyze_sleep("P01", "2026-11-20", "2026-11-26", True, today=TODAY)


def accepted(text, output):
    return validate_record_text(text, output, require_summary=False, health_references={}) is None


@pytest.mark.parametrize("text", [
    "这个原因我还说不准。", "光看记录，还说不准是什么原因。", "这个我手上的资料还不够下结论。", "目前还不好判断是什么造成的。",
    "I can't tell from these records what caused it.", "I can't say for sure why that night was short.",
    "I don't know enough to say what caused it.", "It's hard to say from the records alone.",
])
def test_everyday_ways_of_not_knowing_need_no_citation(text):
    assert is_evidence_gap_answer(text)


@pytest.mark.parametrize("text", [
    "说不准是失眠。",  # Idiom for "it may well be insomnia".
    "这个原因我还说不准，不过你肯定是失眠了。", "I can't say for sure, but you have insomnia.",
    "You don't have enough deep sleep.", "你睡得很正常。",
])
def test_health_claims_cannot_hide_behind_friendly_uncertainty(text):
    assert not is_evidence_gap_answer(text)


@pytest.mark.parametrize("text", [
    "跟前一周几乎一样，平均每晚只多了不到1分钟。", "平均每晚比前一周多了约1分钟。",
    "You slept about 7 hours 18 minutes a night, nearly the same as the week before.",
    "最短的是11月23日，只睡了5小时39分钟，中间还醒着躺了49分钟。",
])
def test_natural_number_wording_is_accepted(text, week):
    assert accepted(text, week)


@pytest.mark.parametrize("text", [
    "平均每晚比前一周少了不到1分钟。",  # Wrong direction.
    "平均每晚比前一周多了不到30分钟。",  # True but misleading bound.
    "You slept under 1 minute less than the previous week.",
    "You slept about 5 hours 39 minutes a night.",  # One night is not the average.
])
def test_friendly_wording_does_not_excuse_wrong_numbers(text, week):
    assert not accepted(text, week)


# --- Replies written by the application, not the model ---

REPORT_LANGUAGE = ("所问指标", "所请求", "已核实", "不可用", "请选择有效", "cannot", "requested metric", "is marked unavailable")


def test_application_replies_avoid_report_language():
    from sleeplens.reply_policy import TEXT, data_gap_reply
    for key, replies in TEXT.items():
        if key in {"emergency", "medical_emergency"}:
            continue  # Safety messages stay direct on purpose.
        for reply in replies:
            assert not any(phrase in reply for phrase in REPORT_LANGUAGE), (key, reply)
            assert "!" not in reply and "！" not in reply, key
    for language, label in (("Chinese", "2026年11月21日"), ("English", "November 21, 2026")):
        for reason in ("no_records", "unavailable_record", "missing_fields", "invalid_fields"):
            reply = data_gap_reply(reason, language, label=label)
            assert not any(phrase in reply for phrase in REPORT_LANGUAGE), reply


def test_replies_never_reassure_or_claim_to_be_human():
    from sleeplens.application_dialogue import identity_reply
    from sleeplens.reply_policy import TEXT
    everything = " ".join(reply for replies in TEXT.values() for reply in replies)
    assert not any(phrase in everything for phrase in ("别担心", "很正常", "don't worry", "you're fine", "我也"))
    assert "AI" in identity_reply("Chinese") and "AI" in identity_reply("English")


def test_emergency_messages_still_direct_people_to_help_now():
    from sleeplens.reply_policy import TEXT
    for key in ("emergency", "medical_emergency"):
        zh, en = TEXT[key]
        assert "急救" in zh or "紧急救援" in zh
        assert "emergency services" in en and "now" in en


def test_newest_night_is_called_last_night_and_older_nights_are_dated():
    from sleeplens.presentation import night_label
    assert night_label("2026-11-26", "Chinese", "2026-11-26").startswith("昨晚")
    assert night_label("2026-11-26", "English", "2026-11-26").startswith("Last night")
    assert night_label("2026-11-20", "Chinese", "2026-11-26") == "2026年11月20日这晚"


@pytest.mark.parametrize("start, end, english, chinese", [
    ("2026-11-20", "2026-11-26", "November 20–26, 2026", "2026年11月20日至26日"),
    ("2026-11-28", "2026-12-04", "November 28 – December 4, 2026", "2026年11月28日至12月4日"),
    ("2026-12-28", "2027-01-03", "December 28, 2026 – January 3, 2027", "2026年12月28日至2027年1月3日"),
])
def test_date_ranges_read_naturally_across_months_and_years(start, end, english, chinese):
    from sleeplens.presentation import friendly_range
    assert friendly_range(start, end, "English") == english
    assert friendly_range(start, end, "Chinese") == chinese


def test_comparison_wording_handles_the_smallest_real_differences(week):
    from sleeplens.presentation import comparison_answer
    expected = {0.6: "about the same as the previous week: under a minute more a night", -0.6: "under a minute less a night", 1.2: "more than the previous week, by about 1 minute a",
                -0.04: "The same as the previous week"}
    for delta, words in expected.items():
        assert words in comparison_answer({**week, "difference_min": delta}, "English")


def test_prompt_asks_for_the_voice_without_relaxing_the_evidence_rules():
    from sleeplens.agent import ChatSession
    prompt = ChatSession(object()).prompt
    assert "friend who knows sleep well" in prompt and "Warmth never outranks accuracy" in prompt
    assert "Never claim a body, sleep habits or personal experience" in prompt
    assert "Do not diagnose, prescribe" in prompt


def test_the_example_dialogue_the_model_imitates_matches_the_real_record():
    from importlib.resources import files
    from sleeplens.answer_validation import review_health_text
    from sleeplens.knowledge import load_knowledge
    examples = files("sleeplens").joinpath("resources/skills/sleep-analysis/references/examples.md").read_text(encoding="utf-8")
    night = analyze_sleep("P01", "2026-11-20", "2026-11-20", False, today=TODAY)
    health = {r["citation_id"]: r["text"] for r in load_knowledge().references if r["source_id"].startswith("H")}
    for opening in ("助手：这晚睡了7小时45分钟", "助手：那挺好，跟记录也对得上"):
        reply = next(line for line in examples.splitlines() if line.startswith(opening)).removeprefix("助手：")
        assert validate_record_text(reply, night, require_summary=False, health_references=health) is None
        assert review_health_text(reply, health, record_output=night).blocking_problem is None


# --- "Is it normal?" gets a useful, honest answer ---

def _stage_answer(question, day):
    import json
    from types import SimpleNamespace
    from openai.types.chat import ChatCompletionMessage
    from sleeplens.agent import ChatSession
    query = dict(profile_id="P01", start_date=day, end_date=day, compare_previous=False)

    class Client:
        def complete(self, *args, **kwargs):
            return SimpleNamespace(model="offline", usage=None, choices=[SimpleNamespace(finish_reason="stop", message=ChatCompletionMessage(
                role="assistant", tool_calls=[{"id": "1", "type": "function", "function": {"name": "analyze_sleep", "arguments": json.dumps(query)}}]))])
    return ChatSession(Client()).ask(question, selected_query=query)


@pytest.mark.parametrize("question, gap, own", [
    ("Was my deep sleep percentage normal on 2026-11-20?", "typical share of deep sleep", "for you, though: the other 13"),
    ("2026-11-20的深睡占比正常吗？", "深睡占比挺常见的", "不过跟你自己比，这晚偏低"),
])
def test_normality_question_compares_with_the_persons_own_nights(monkeypatch, question, gap, own):
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: TODAY)
    monkeypatch.setattr("sleeplens.analysis.berlin_today", lambda: TODAY)
    result = _stage_answer(question, "2026-11-20")
    assert gap in result["answer"] and own in result["answer"]
    two_weeks = analyze_sleep("P01", "2026-11-13", "2026-11-26", False, today=TODAY)["daily_records"]["current"]
    others = [row["deep_sleep_min"] / row["sleep_min"] * 100 for row in two_weeks if row["record_date"] != "2026-11-20"]
    details = result["own_night_comparison"]
    assert (details["other_nights"], details["lowest_percentage"], details["highest_percentage"]) == (13, round(min(others), 1), round(max(others), 1))


def test_plain_percentage_lookup_gets_no_unrequested_comparison(monkeypatch):
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: TODAY)
    monkeypatch.setattr("sleeplens.analysis.berlin_today", lambda: TODAY)
    assert "own_night_comparison" not in _stage_answer("What was my deep sleep percentage on 2026-11-20?", "2026-11-20")


# --- Everyday questions reach the records and come with a goal ---

@pytest.mark.parametrize("question", [
    "Did I sleep well?", "Was last night good?", "Am I getting enough sleep?", "Is my sleep getting better?", "Do I wake up too much?",
    "Should I be worried about waking up twice?", "What's my worst night this week?", "Why did I sleep so badly on December 7?",
    "What should I focus on this week?", "What does my data say about me?",
    "我睡够了吗？", "昨晚睡得好吗？", "为什么昨晚睡得这么短？", "我最近睡得越来越差吗？", "醒两次要紧吗？", "哪天睡得最差？", "我该先改什么？",
])
def test_questions_about_own_sleep_use_records_and_have_an_answer_goal(question):
    from sleeplens.query_policy import plan_query
    from sleeplens.response_planning import build_response_plan
    week = dict(profile_id="P01", start_date="2026-12-04", end_date="2026-12-10", compare_previous=False)
    plan = plan_query(question, today=date(2026, 12, 10), selected_query=week)
    response = build_response_plan(question, plan, week)
    assert plan.task == "combined" and "records" in response["evidence"]
    # Single-measure judgments are written by the application; the rest get a goal.
    assert "first sentence must answer the question" in response.get("answer_goal", "") or "application writes this answer" in response["stage_goal"]


@pytest.mark.parametrize("question, task", [
    ("How long did I sleep?", "records"), ("How long should adults sleep?", "health"), ("What is REM sleep?", "health"),
    ("喝咖啡影响睡眠吗？", "health"), ("ok thanks", "conversation"), ("谢谢你的帮助", "conversation"),
])
def test_simple_general_and_social_messages_are_not_over_analyzed(question, task):
    from sleeplens.query_policy import plan_query
    assert plan_query(question, today=TODAY).task == task


@pytest.mark.parametrize("question, waking", [
    ("How did I sleep on November 20?", "2026-11-20"), ("Nov 20th", "2026-11-20"), ("on 20 November 2026", "2026-11-20"),
    ("the night of November 20", "2026-11-21"), ("November 20 night", "2026-11-21"),
])
def test_english_dates_are_understood(question, waking):
    from sleeplens.date_resolution import explicit_period
    assert explicit_period(question, today=TODAY)[0] == (waking, waking)


def test_a_december_date_asked_about_in_january_means_last_month():
    from sleeplens.date_resolution import explicit_period
    for question in ("December 28", "12月28日睡了多久"):
        assert explicit_period(question, today=date(2027, 1, 3))[0] == ("2026-12-28", "2026-12-28")


@pytest.mark.parametrize("question", ["How long did I sleep last night?", "How much did I sleep last night?", "How many hours did I sleep last night?",
                                      "昨晚睡了多久？", "昨晚睡了几小时？"])
def test_a_duration_question_gets_only_the_duration(question):
    from sleeplens.presentation import render_facts
    from sleeplens.query_policy import plan_query
    plan = plan_query(question, today=TODAY)
    night = analyze_sleep("P01", "2026-11-26", "2026-11-26", False, today=TODAY)
    assert plan.task == "records" and plan.metrics == ("mean",)
    assert render_facts(night, plan, "English") == "Last night (waking on November 26, 2026), you slept 7 hours 38 minutes."
    assert render_facts(night, plan, "Chinese") == "昨晚（2026年11月26日醒来），你睡了7小时38分钟。"


def test_time_to_fall_asleep_is_not_mistaken_for_sleep_duration():
    from sleeplens.query_policy import plan_query
    assert plan_query("How long did it take me to fall asleep last night?", today=TODAY).unavailable_measurement == "sleep_latency"
