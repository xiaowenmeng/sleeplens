"""The agent can look back at what it said, whoever and whichever night it was."""

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from openai.types.chat import ChatCompletionMessage
from streamlit.testing.v1 import AppTest

from sleeplens.agent import ChatSession
from sleeplens.conversation_memory import recall_kind
from sleeplens.dashboard import DashboardSession
from sleeplens.presentation import usage_line

END = "2026-11-26"  # Pinned by conftest.
WEEK = {"profile_id": "P01", "start_date": "2026-11-20", "end_date": END, "compare_previous": False}


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    for module in ("agent", "analysis"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: date(2026, 11, 26))


def lookup(profile, day=END):
    return ChatCompletionMessage(role="assistant", tool_calls=[{"id": "1", "type": "function", "function": {
        "name": "analyze_sleep", "arguments": json.dumps({"profile_id": profile, "start_date": day, "end_date": day, "compare_previous": False})}}])


def say(text):
    return ChatCompletionMessage(role="assistant", content=text)


class Model:
    def __init__(self):
        self.replies, self.requests = [], []

    def complete(self, messages, tools, timeout):
        self.requests.append(messages)
        message = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return SimpleNamespace(model="test", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])


def ask(session, question, *replies):
    session.client.replies = list(replies) or [say("I don't know.")]
    return session.ask(question, selected_query=dict(WEEK))


@pytest.fixture
def chat():
    """P01's sleep length, then P03's awakenings, as in the reported conversation."""
    session = ChatSession(Model())
    first = ask(session, "Show P01's sleep duration for last night.", lookup("P01"), say("Not usable."))
    second = ask(session, "Switch to P03. Show only last night's awakening count, without a weekly comparison.", lookup("P03"), say("Not usable."))
    assert first["tool_events"] and second["tool_events"]
    return session


def shown(result):
    return result["answer"] + "\n" + result.get("verified_record_facts", "")


@pytest.mark.parametrize("question", [
    "Which profile and waking date does the awakening count you just gave belong to?",
    "Who was that for?", "What date was that?", "Whose data is that?", "Which night are you talking about?",
    "Was that for P01 or P03?", "Where did you get that number?", "Which date was that number for?",
])
def test_says_whose_record_and_which_night(chat, question):
    result = ask(chat, question)
    assert result["status"] == "answered" and not result["model_calls"]
    assert "P03" in result["answer"] and "November 26, 2026" in result["answer"]
    assert "P01" not in result["answer"]


@pytest.mark.parametrize("question", ["刚才那个醒来次数是谁的，哪一天？", "那是谁的？", "这是哪天的数据？", "你说的是哪一天？", "这个数字哪来的？"])
def test_says_whose_record_in_chinese(chat, question):
    result = ask(chat, question)
    assert result["status"] == "answered" and "P03" in result["answer"] and "2026年11月26日" in result["answer"]


def test_the_measure_named_picks_the_answer(chat):
    assert "P01" in ask(chat, "Which profile was the sleep duration you gave for?")["answer"]


def test_yes_or_no_matches_the_record(chat):
    assert ask(chat, "Was that for P01?")["answer"].startswith("No.")
    assert ask(chat, "Was that for P03?")["answer"].startswith("Yes.")
    assert ask(chat, "刚才说的是P01吗？")["answer"].startswith("不是")


def test_repeating_twice_does_not_nest(chat):
    once, twice = ask(chat, "What did you just say?")["answer"], ask(chat, "Say that again")["answer"]
    assert once == twice and "twice" in once


def test_compares_the_two_people_already_shown(chat):
    result = ask(chat, "Which of the two slept longer?")
    assert result["status"] == "answered" and {"P01", "P03"} <= set(result["answer"].replace(",", "").replace(".", "").split())
    minutes = {}
    for profile in ("P01", "P03"):
        record = next(e.record for e in chat._conversation.entries if e.profile == profile)
        minutes[profile] = record["daily_records"]["current"][0]["sleep_min"]
    if minutes["P01"] != minutes["P03"]:
        assert result["answer"].startswith(max(minutes, key=minutes.get))
        assert ask(chat, "Who slept less, P01 or P03?")["answer"].startswith(min(minutes, key=minutes.get))


@pytest.mark.parametrize("question", ["And how long did P01 sleep again?", "你刚才说P01睡了多久？"])
def test_returns_to_an_earlier_person_even_if_the_model_is_wrong(chat, question):
    result = ask(chat, question, say("P01 slept 4 hours 2 minutes. P01睡了4小时2分钟。"))
    minutes = next(e.record for e in chat._conversation.entries if e.profile == "P01")["daily_records"]["current"][0]["sleep_min"]
    assert str(minutes % 60) in shown(result) and str(minutes // 60) in shown(result) and "4 hours 2" not in shown(result) and "4小时2" not in shown(result)


def test_remembers_questions_and_survives_many_turns(chat):
    for _ in range(6):
        ask(chat, "Thanks!")
    assert "P01's sleep duration" in ask(chat, "What was the first thing I asked?")["answer"]
    assert "P01" in ask(chat, "Which profile was the sleep duration you gave for?")["answer"]


def test_older_turns_still_reach_the_model(chat):
    for _ in range(5):
        ask(chat, "Thanks!")
    ask(chat, "And why does that matter?", say("Not usable."))
    recap = [m["content"] for m in chat.client.requests[0 - 1] if str(m.get("content")).startswith("EARLIER_CONVERSATION_DATA")]
    assert recap and "P03" in recap[0]


def test_sure_rechecks_the_record(chat):
    assert ask(chat, "Are you sure?")["answer"].startswith("Yes.")
    with patch.object(ChatSession, "_record_unchanged", return_value=False):
        assert not ask(chat, "Are you sure?", say("Let me look again."))["answer"].startswith("Yes.")


def test_unusual_wording_still_gets_the_earlier_answer(chat):
    result = ask(chat, "Please put the awakening count you just gave into context for my sleep hygiene.", say("Adults need 12 hours."))
    assert "12 hours" not in shown(result) and "P03" in shown(result)


def test_nothing_is_remembered_after_reset(chat):
    chat.reset()
    result = ask(chat, "Who was that for?", say("Which record do you mean?"))
    assert "P03" not in shown(result)


@pytest.mark.parametrize("question", [
    "What day is it?", "Which night did it take me longest to fall asleep?", "Which night did I sleep longer this week?",
    "Is this normal?", "那个醒来次数正常吗？", "Was that because of coffee?", "谁的睡眠更好？", "Who needs more sleep, adults or teenagers?",
    "这个数据是怎么算出来的？", "Are you sure coffee doesn't matter?", "How can I improve that?", "这个数字是什么意思？",
    "我这周比上周睡得更多吗？", "哪个晚上睡得更久？", "What was the total sleep on December 3?", "Who are you?", "Compare this week and last week",
])
def test_new_questions_are_not_mistaken_for_looking_back(question):
    assert recall_kind(question) is None


@pytest.mark.parametrize("first, vague, expected", [
    ("How many times did P03 wake up last night?", "Is that normal?", "woke"),
    ("How much deep sleep did P03 get last night?", "Is that a lot?", "deep sleep"),
    ("What time did P03 wake up last night?", "Is that too early?", "woke up at"),
    ("How long did P03 sleep last night?", "Was that enough?", "slept"),
    ("P03昨晚几点入睡？", "这正常吗？", "睡着"),
])
def test_is_that_normal_keeps_the_person_night_and_measure(first, vague, expected):
    session = ChatSession(Model())
    ask(session, first, say("Bananas cure it."))
    for _ in range(2):  # Asking again still means the same thing.
        result = ask(session, vague, say("Bananas cure it."))
        assert result["question"] == vague and result["status"] == "answered"
        assert "P03" in result["answer"] and expected in result["answer"] and "Bananas" not in result["answer"]


def test_sure_works_after_switching_language(chat):
    result = ask(chat, "你确定吗？")
    assert result["answer"].startswith("确定") and "P03" in result["answer"]


def test_a_failed_reply_is_not_repeated_as_an_answer(chat):
    failed = ask(chat, "Tell me something about pillows.", say("Pillows cure insomnia in 3 days."))
    assert failed["status"] != "answered"
    assert "twice" in ask(chat, "What did you just say?")["answer"]


def test_usage_line():
    call = {"total_tokens": 1200, "prompt_tokens": 1000, "completion_tokens": 200, "cost_cny": .00192}
    missing = {"total_tokens": None, "prompt_tokens": None, "completion_tokens": None}
    assert usage_line({"elapsed_seconds": 4.21, "model_calls": [call, call]}, "English") == "Thinking time: 4.2 s · Tokens: 2,400 (2,000 in, 400 out) · Cost: about CNY 0.0038"
    assert usage_line({"elapsed_seconds": 4.21, "model_calls": [call]}, "Chinese") == "思考时间：4.2秒 · Token用量：1,200（输入1,000，输出200） · 费用：约0.0019元"
    assert "at least 1,200" in usage_line({"elapsed_seconds": 2, "model_calls": [call, missing]}, "English")
    assert "Cost: at least CNY 0.0019" in usage_line({"elapsed_seconds": 2, "model_calls": [call, missing]}, "English")
    assert "Cost: not available" in usage_line({"elapsed_seconds": 2, "model_calls": [missing]}, "English")
    assert "Cost: CNY 0" in usage_line({"elapsed_seconds": 2, "model_calls": []}, "English")
    assert "not reported" in usage_line({"elapsed_seconds": 2, "model_calls": [missing]}, "English")
    assert "no AI model call" in usage_line({"elapsed_seconds": 0.004, "model_calls": []}, "English")
    assert usage_line({"elapsed_seconds": 0, "model_calls": [], "reply_policy": {"category": "emergency"}}, "English") is None


def test_the_page_shows_time_and_tokens_under_each_answer(monkeypatch):
    def complete(self, messages, tools, timeout):
        usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=50, total_tokens=1050)
        return SimpleNamespace(model="test", usage=usage, choices=[SimpleNamespace(message=say("Not usable."), finish_reason="stop")])

    monkeypatch.setattr(DashboardSession, "complete", complete)
    monkeypatch.setattr("sleeplens.dashboard.save_turn", lambda *args, **kwargs: "unused")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=15).run()
    app.chat_input[0].set_value("How long did P03 sleep last night?").run()
    app.chat_input[0].set_value("Who was that for?").run()
    lines = [c.value for c in app.caption if c.value.startswith("Thinking time")]
    assert not app.exception and len(lines) == 2
    assert "1,050" in lines[0] or "in, " in lines[0]
    assert "no AI model call" in lines[1]


def test_quoting_an_earlier_answer_does_not_lose_what_that_means(chat):
    ask(chat, "你刚才说P01睡了多久？", say("Pillows cure insomnia."))
    ask(chat, "What did you just say?", say("Pillows cure insomnia."))  # Quoted across languages.
    result = ask(chat, "Is that normal?", say("Pillows cure insomnia."))
    assert "P01" in result["answer"] and "[H1:AdultDuration]" in result["answer"]
