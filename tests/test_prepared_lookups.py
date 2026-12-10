"""Settled lookups run before the first model request, so one request is enough."""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage

from sleeplens.agent import ChatSession

TODAY = date(2026, 11, 26)
WEEK = dict(profile_id="P01", start_date="2026-11-20", end_date="2026-11-26", compare_previous=False)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: TODAY)
    monkeypatch.setattr("sleeplens.analysis.berlin_today", lambda: TODAY)


def ask(question, *replies, session=None):
    requests, replies = [], list(replies)

    class Client:
        def complete(self, messages, tools, timeout):
            requests.append(json.loads(json.dumps(messages)))
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
            message = reply if not isinstance(reply, str) else ChatCompletionMessage(role="assistant", content=reply)
            return SimpleNamespace(model="offline", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    session = session or ChatSession(Client())
    session.client = Client()
    return session.ask(question, selected_query=WEEK), requests


@pytest.mark.parametrize("question, profile, start", [
    ("Show P01's sleep duration for last night.", "P01", "2026-11-26"),
    ("Switch to P03. Show only last night's awakening count, without a weekly comparison.", "P03", "2026-11-26"),
    ("Did P03 sleep more than last week?", "P03", "2026-11-20"),
    ("这周平均睡多久？", "P01", "2026-11-20"),
])
def test_one_request_answers_a_record_question(question, profile, start):
    result, requests = ask(question, "{{sleep_summary}}")
    assert result["status"] == "answered" and len(requests) == 1
    record = next(m for m in requests[0] if m["role"] == "tool")
    assert profile in record["content"] and start in record["content"]
    # The same message shape as a lookup the model asked for itself.
    asked = next(m for m in requests[0] if m.get("tool_calls"))
    assert asked["tool_calls"][0]["id"] == record["tool_call_id"]


@pytest.mark.parametrize("question", ["How can P01 sleep better, based on this week?", "How can I sleep better, based on this week?"])
def test_questions_needing_sources_get_the_record_and_the_passages_together(question):
    result, requests = ask(question, "Keep the same wake-up time every day.[H2:Schedule]")
    assert len(requests) == 1 and result["status"] == "answered"
    assert [event["tool"] for event in result["tool_events"]] == ["analyze_sleep", "search_sleep_knowledge"]


def test_the_model_can_still_search_for_something_else():
    search = ChatCompletionMessage(role="assistant", tool_calls=[{"id": "1", "type": "function", "function": {
        "name": "search_sleep_knowledge", "arguments": '{"query": "caffeine"}'}}])
    result, requests = ask("How can P01 sleep better, based on this week?", search, search, "Keep the same wake-up time every day.[H2:Schedule]")
    assert len(requests) == 3 and result["status"] == "answered" and len(result["tool_events"]) == 4


@pytest.mark.parametrize("question", ["How long did P04 sleep last night?", "我最近30天睡了多久？", "How long did I sleep the other night?"])
def test_unclear_people_or_dates_are_left_for_the_model_first(question):
    _, requests = ask(question, "Which one do you mean?")
    assert not any(message["role"] == "tool" for message in requests[0])


def test_general_questions_do_not_fetch_records():
    _, requests = ask("What is REM sleep?", "Which part would you like to know about?")
    assert not any(message["role"] == "tool" for message in requests[0])


@pytest.mark.parametrize("question", ["And how many awakenings?", "What about deep sleep?", "How many awakenings?", "那醒了几次？", "深睡呢？"])
def test_the_next_measure_is_for_the_same_record_and_needs_no_new_lookup(question):
    session = ChatSession(None)
    ask("How long did P03 sleep on November 23?", "{{sleep_summary}}", session=session)
    result, requests = ask(question, "{{sleep_summary}}", session=session)
    assert result["status"] == "answered" and len(requests) == 1 and not result["tool_events"]
    assert result["question"] == question and "P03" in result["answer"]


@pytest.mark.parametrize("question", ["How much deep sleep do adults need?", "What about caffeine?", "How long should I sleep?"])
def test_general_questions_after_a_record_stay_general(question):
    from sleeplens.conversation_memory import ConversationMemory
    memory = ConversationMemory()
    memory.add(turn=1, question="How long did P03 sleep last night?", answer="7 hours", language="English",
               record={"profile_id": "P03", "period": {"start_date": "2026-11-26", "end_date": "2026-11-26"}})
    assert memory.spell_out(question) == question


def test_a_verdict_without_any_value_is_sent_back():
    result, requests = ask("How did P03 sleep on Monday?", "P03 slept well.", "P03 slept well.", "{{sleep_summary}}")
    assert len(requests) > 1 and any(character.isdigit() for character in result["answer"])
