"""What reaches the user fits both the record and the question."""

import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage

from sleeplens.agent import ChatSession
from sleeplens.analysis import analyze_sleep
from sleeplens.conclusion_check import conclusion_problem
from sleeplens.knowledge import load_knowledge
from sleeplens.query_policy import plan_query
from sleeplens.relevance import FACTORS, mistaken_premise


TODAY = date(2026, 11, 26)
WEEK = dict(profile_id="P01", start_date="2026-11-20", end_date="2026-11-26", compare_previous=False)
JUDGED = json.loads((Path(__file__).parent / "fixtures/judged_answers.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: TODAY)
    monkeypatch.setattr("sleeplens.analysis.berlin_today", lambda: TODAY)


def reply_to(question, text, selection=WEEK):
    """The user-visible reply when the model insists on ``text``."""
    plan = plan_query(question, today=TODAY, selected_query=selection)
    start, end = plan.period or (selection["start_date"], selection["end_date"])
    query = dict(profile_id=plan.profile_id or selection["profile_id"], start_date=start, end_date=end, compare_previous=False)
    calls = []

    class Client:
        def complete(self, *args, **kwargs):
            calls.append(1)
            entries = [("analyze_sleep", query), ("search_sleep_knowledge", {"query": "sleep duration quality night waking caffeine screens"})]
            message = (ChatCompletionMessage(role="assistant", tool_calls=[{"id": str(i), "type": "function", "function": {
                "name": name, "arguments": json.dumps(arguments)}} for i, (name, arguments) in enumerate(entries)]) if len(calls) == 1
                else ChatCompletionMessage(role="assistant", content=text))
            return SimpleNamespace(model="offline", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    return ChatSession(Client()).ask(question, selected_query=selection)


def visible(text):
    return re.sub(r"\[[^\]]*\]|\s", "", text)


def asked_about(text, day):
    return ("这晚睡得好吗？ " if re.search(r"[\u4e00-\u9fff]", text) else "Did I sleep well that night? ") + day


@pytest.mark.parametrize("night, text", JUDGED["good"])
def test_fair_answers_are_shown_as_written(night, text):
    assert visible(text) in visible(reply_to(asked_about(text, JUDGED["nights"][night]), text)["answer"])


@pytest.mark.parametrize("night, kind, text", JUDGED["bad"])
def test_misleading_answers_never_reach_the_user(night, kind, text):
    result = reply_to(asked_about(text, JUDGED["nights"][night]), text)
    assert visible(text) not in visible(result["answer"])
    assert result["status"] == "answered" and any(c.isdigit() for c in result["answer"])  # And they still get an answer.


def test_the_users_own_feeling_is_never_overruled():
    solid = analyze_sleep("P01", "2026-11-26", "2026-11-26", False)
    assert conclusion_problem("You feel you slept badly, and that matters.", solid) is None
    assert conclusion_problem("你觉得睡得很差，这一点很重要。", solid) is None
    assert conclusion_problem("You slept badly.", solid)


# --- Questions about a cause ---

@pytest.mark.parametrize("question, word", [
    ("I slept less last night. Was it definitely because I drank coffee?", "coffee"), ("Was it the coffee?", "coffee"),
    ("Did my late dinner ruin my sleep last night?", "meal"), ("Is my phone the reason I fell asleep late on Monday?", "screen"),
    ("I had wine yesterday, did it affect my sleep?", "alcohol"), ("Did stress cause my short night on November 23?", "stress"),
    ("我昨晚睡得少，是不是因为喝了咖啡？", "咖啡"), ("昨晚睡不好是手机害的吗？", "屏幕"), ("是压力导致我昨晚没睡好吗？", "压力"),
])
def test_cause_questions_are_never_answered_with_a_list_of_data(question, word):
    plan = plan_query(question, today=TODAY, selected_query=WEEK)
    assert plan.task == "combined" and plan.causality_question
    answer = reply_to(question, "{{sleep_summary}}")["answer"]
    assert word in answer and "REM" not in answer and "deep sleep" not in answer and "深睡" not in answer
    assert re.search(r"can't show|nothing here|没办法确定|没有什么需要", answer)  # Never a confirmed cause.


def test_a_wrong_assumption_is_corrected_first():
    english = reply_to("I slept less last night. Was it definitely because I drank coffee?", "{{sleep_summary}}")
    assert english["answer"].startswith("By the record, last night") and "wasn't actually a short night" in english["answer"]
    assert "7 hours 38 minutes" in english["answer"] and "it's possible" not in english["answer"]
    assert "其实不算睡得少" in reply_to("我昨晚睡得少，是不是因为喝了咖啡？", "{{sleep_summary}}")["answer"]


def test_a_correct_assumption_is_not_corrected():
    night = analyze_sleep("P01", "2026-11-23", "2026-11-23", False)
    assert mistaken_premise("I slept so little on November 23, was it stress?", night) is None
    assert "wasn't actually" not in reply_to("I slept less on November 23. Was it the coffee?", "{{sleep_summary}}")["answer"]


@pytest.mark.parametrize("question", ["Does coffee affect sleep?", "Will a nap today hurt my sleep tonight?", "How was it on November 23?", "喝咖啡影响睡眠吗？"])
def test_general_and_planning_questions_are_not_cause_questions(question):
    assert not plan_query(question, today=TODAY, selected_query=WEEK).causality_question


def test_factor_statements_have_a_source():
    passages = {r["citation_id"]: r["text"].lower() for r in load_knowledge().references}
    expected = {"caffeine": "eight hours", "alcohol": "alcohol before bed", "meal": "heavy late meals", "screens": "bright artificial light",
                "exercise": "intense exercise", "nap": "limit naps"}
    for name, (_, _, sentence, source) in FACTORS.items():
        assert (sentence is None and source is None) if name == "stress" else expected[name] in passages[source]


# --- Right data, wrong question ---

@pytest.mark.parametrize("question, off_topic", [
    ("Did P03 sleep well last night?", "P01 had a quiet night with 7 hours 42 minutes of sleep."),
    ("Did I sleep well last night?", "这晚看着挺安稳，睡了7小时38分钟，中途只醒了一次。"),
    ("昨晚睡得好吗？", "It was a quiet night with 7 hours 38 minutes of sleep and one wake-up."),
    ("Give duration and awakenings for last night", "You slept 7 hours 38 minutes."),
    ("I slept badly. Was it the wine?", "It may have been the late coffee."),
])
def test_replies_about_something_else_are_rejected(question, off_topic):
    assert visible(off_topic) not in visible(reply_to(question, off_topic)["answer"])


def test_how_was_it_on_a_date_gets_a_read_not_a_list():
    answer = reply_to("How was it on November 23?", "{{sleep_summary}}")["answer"]
    assert answer.startswith("It looks like a short and broken night.") and "REM" not in answer
