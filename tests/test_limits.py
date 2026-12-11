"""Questions SleepLens can't answer get the real reason, and answers name their source."""

import importlib
from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from sleeplens import limits
from sleeplens.agent import ChatSession
from sleeplens.config import ConfigError
from sleeplens.llm import ModelError, ModelNotConfigured
from sleeplens.own_records import OwnRecords, build_record, using
from sleeplens.reply_policy import TEXT, record_sources

WEEK = {"profile_id": "P01", "start_date": "2026-11-20", "end_date": "2026-11-26", "compare_previous": False}
OLD_APOLOGY = ("didn't manage to finish", "没能把这个问题答完")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    for module in ("agent", "analysis", "dashboard", "onboarding", "web"):
        if hasattr(importlib.import_module("sleeplens." + module), "berlin_today"):
            monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: date(2026, 11, 26))


class Offline:
    def __init__(self, error=ModelError):
        self.error, self.calls = error, 0

    def complete(self, messages, tools, timeout):
        self.calls += 1
        raise self.error("SECRET detail")


def talk(*questions, error=ModelError):
    client = Offline(error)
    session = ChatSession(client)
    results = [session.ask(question, selected_query=WEEK) for question in questions]
    assert all("SECRET" not in r["answer"] and not any(old in r["answer"] for old in OLD_APOLOGY) for r in results)
    return results[-1], client


def shown(result):
    return result.get("verified_record_facts", "") + "\n" + result["answer"]


@pytest.mark.parametrize("question,limit", [
    ("give me my report of the last 20 days", "14 days is the most"), ("Show my sleep for the last 30 days", "14 days is the most"),
    ("last 3 weeks", "14 days is the most"), ("my monthly report", "14 days is the most"), ("how did I sleep in November?", "14 days is the most"),
    ("How did I sleep over the past six months?", "14 days is the most"), ("最近30天我睡得怎么样？", "最多能看14天"), ("过去三周的睡眠报告", "最多能看14天"),
    ("我的月报", "最多能看14天"), ("过去半年的数据", "最多能看14天"), ("How did I sleep in the past 10 days?", "1, 7 or 14 days"), ("最近5天平均睡多久", "1天、7天或14天"),
])
def test_a_stretch_that_is_too_long_says_so_and_still_answers(question, limit):
    result, _ = talk(question)
    assert result["status"] == "answered" and limit in shown(result)
    nights = 7 if "5天" in question else 14
    lookup = [event["result"] for event in result["tool_events"] if event["tool"] == "analyze_sleep"][-1]
    assert lookup["current"]["expected_nights"] == nights


@pytest.mark.parametrize("question", [
    "How did I sleep last week?", "last two weeks", "最近两周睡得怎么样", "How did I sleep on November 20?", "昨晚睡了多久",
    "I've slept badly for the last 3 months, what can I do?", "我失眠三个月了怎么办", "My baby is 3 months old", "I'm on night shift this month, how do I cope?"])
def test_supported_dates_and_stories_are_not_treated_as_long_stretches(question):
    assert limits.span_request(question) is None


def test_a_range_of_the_wrong_length_explains_the_length():
    result, _ = talk("How did I sleep from November 1 to November 20?")
    assert "7 days in a row" in result["answer"]


@pytest.mark.parametrize("question,words", [
    ("give me my report of the last 14 days", ("Sleep report", "REM sleep", "Fell asleep")),
    ("give me a summary of this week", ("Sleep report", "Light sleep")), ("最近两周的睡眠总结", ("睡眠报告", "浅睡", "醒来时间"))])
def test_a_report_covers_everything_even_after_a_narrow_question(question, words):
    result, client = talk("What was my deep sleep last night?", question)
    assert result["status"] == "answered" and all(word in result["answer"] for word in words)
    assert client.calls == 1  # Only the first question needed the model.


def test_a_report_about_one_measure_stays_about_it():
    result, _ = talk("give me a report of my deep sleep this week")
    assert "deep sleep" in result["answer"] and "Sleep report" not in result["answer"]


@pytest.mark.parametrize("first,then,expected,absent", [
    ("What was my deep sleep last night?", "if not deep sleep then its what ?", ("light sleep", "REM"), "84 minutes of deep"),
    ("What was my deep sleep last night?", "what's the rest?", ("light sleep", "REM"), None),
    ("昨晚深睡多少", "剩下的是什么？", ("浅睡", "REM"), None), ("昨晚REM多少", "不是REM那是什么", ("深睡", "浅睡"), None)])
def test_asking_about_the_rest_gives_the_other_stages(first, then, expected, absent):
    result, _ = talk(first, then)
    assert result["status"] == "answered" and all(word in result["answer"] for word in expected)
    assert not absent or absent not in result["answer"]


def test_the_rest_without_an_earlier_night_explains_the_stages():
    result, client = talk("if not deep sleep then its what ?")
    assert "three stages" in result["answer"] and client.calls == 0


@pytest.mark.parametrize("question,word", [
    ("What was my heart rate last night?", "heart rate"), ("Did I nap yesterday?", "naps"), ("Did I snore last night?", "snoring"),
    ("What's my sleep score this week?", "a sleep score"), ("昨晚我的血氧是多少", "血氧"), ("我昨晚做梦了吗", "梦")])
def test_things_the_records_lack_are_named_instead_of_answered_with_other_numbers(question, word):
    result, client = talk(question)
    assert word in result["answer"] and not any(c.isdigit() for c in result["answer"].replace("[B1:Fields]", ""))
    assert client.calls == 0 and result["reply_policy"]["reason"] == "not_in_records"


def test_the_supported_half_of_a_mixed_question_is_still_answered():
    result, _ = talk("What was my deep sleep and heart rate last night?")
    assert "minutes of deep sleep" in result["answer"] and "don't include heart rate" in result["answer"]


@pytest.mark.parametrize("question", [
    "Should I nap in the afternoon?", "Does snoring affect my sleep quality?", "How can I stop snoring?", "打鼾怎么办", "我午睡会影响晚上睡觉吗",
    "Will a nap today hurt my sleep tonight?", "What does deep sleep do for my heart rate?", "Why do I have nightmares?"])
def test_advice_and_general_questions_are_not_refused_as_missing_data(question):
    assert limits.unrecorded(question) is None


def test_an_unknown_profile_is_never_answered_with_someone_elses_data():
    for question in ("How long did P09 sleep last night?", "P12昨晚睡了多久"):
        result, client = talk(question)
        assert "P01" in result["answer"] and not result["tool_events"] and client.calls == 0


@pytest.mark.parametrize("question", ["I'm 72, is 6 hours enough?", "is my 70-year-old dad getting enough sleep with 6 hours?", "我爸70岁，睡6小时够吗", "I'm 16, is 7 hours enough?"])
def test_ages_outside_the_references_are_not_judged(question):
    result, _ = talk("How long did I sleep last night?", question)
    assert "18" in result["answer"] and "60" in result["answer"] and "[H1:AdultDuration]" not in result["answer"]


def test_ordinary_ages_and_clock_times_are_not_mistaken_for_old_age():
    assert not any(map(limits.beyond_reference_age, ("I'm 35, is 6 hours enough?", "I went to bed at 11, is that ok?", "Are 10 awakenings normal?", "I'm 65 minutes short, is that normal?")))


@pytest.mark.parametrize("error,key", [(ModelError, "ai_unreachable"), (ModelNotConfigured, "ai_not_set_up")])
def test_an_outage_is_called_an_outage(error, key):
    assert talk("How can I sleep better next to a snoring dog?", error=error)[0]["answer"] == TEXT[key][1]
    assert talk("室友打呼噜，怎么改善睡眠？", error=error)[0]["answer"] == TEXT[key][0]


@pytest.mark.parametrize("question", ["asdf qwer", "Who won the match?", "book report please", "你好厉害"])
def test_nothing_about_sleep_is_called_unclear_or_out_of_scope(question):
    result, _ = talk(question)
    assert result["reply_policy"]["reason"] == "unclear_or_outside"


def test_sources_name_the_record_even_when_an_earlier_lookup_is_reused():
    result, _ = talk("What was my deep sleep last night?", "Is that normal?")
    assert record_sources(result, "English") == ["P01 sleep records (sample data), November 26, 2026, 1 of 1 night recorded"]
    assert record_sources(result, "Chinese") == ["P01的睡眠记录（示例数据），2026年11月26日，1晚里有1晚的记录"]


def test_own_records_are_named_as_the_visitors():
    own = OwnRecords()
    own.save(build_record(date(2026, 11, 26), time(23), time(7), today=date(2026, 11, 26)))
    with using(own):
        session = ChatSession(Offline())
        result = session.ask("give me my report", selected_query={**WEEK, "profile_id": "ME"})
    assert record_sources(result, "English") == ["Sleep records you entered, November 20–26, 2026, 1 of 7 nights recorded"]


def test_the_page_lists_sources_inside_the_details_dropdown(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def missing_key():
        raise ConfigError("no key")

    monkeypatch.setattr("sleeplens.dashboard.create_model", missing_key)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=15).run()
    app.chat_input[0].set_value("give me my report of the last 20 days").run()
    assert not app.exception
    dropdown = next(e for e in app.expander if e.label == "Calculation & tool details")
    text = "\n".join(m.value for m in dropdown.markdown)
    assert "P01 sleep records (sample data), November 13–26, 2026, 14 of 14 nights recorded" in text
    assert "https://www.cdc.gov" in text and dropdown.json
