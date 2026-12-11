"""Definition questions are answered from the sources, with or without the AI service."""

import pytest

from sleeplens.agent import ChatSession
from sleeplens.glossary import TERMS, defined_terms, definition_reply
from sleeplens.knowledge import load_knowledge
from sleeplens.llm import ModelError

WEEK = {"profile_id": "P01", "start_date": "2026-11-20", "end_date": "2026-11-26", "compare_previous": False}


class Offline:
    calls = 0

    def complete(self, messages, tools, timeout):
        self.calls += 1
        raise ModelError("offline")


@pytest.mark.parametrize("question,terms", [
    ("what is deep sleep", ["deep"]), ("What's REM?", ["rem"]), ("what does REM stand for", ["rem"]), ("Can you explain light sleep in simple terms?", ["light"]),
    ("What are the sleep stages?", ["stages"]), ("What's the difference between deep sleep and REM?", ["deep", "rem"]), ("deep vs light sleep", ["deep", "light"]),
    ("how is light sleep different from deep sleep?", ["light", "deep"]), ("what is non-REM sleep", ["nrem"]), ("define insomnia", ["insomnia"]),
    ("tell me about sleep apnea", ["apnea"]), ("what is a circadian rhythm?", ["clock"]), ("what does wake-up time mean?", ["wake_time"]),
    ("深睡是什么？", ["deep"]), ("什么是深度睡眠", ["deep"]), ("REM是什么意思", ["rem"]), ("深睡和浅睡有什么区别？", ["deep", "light"]),
    ("请解释一下生物钟", ["clock"]), ("失眠是什么意思", ["insomnia"]), ("覆盖率是什么意思", ["coverage"])])
def test_definitions_are_given_with_a_source_and_no_model(question, terms):
    assert defined_terms(question) == terms
    client = Offline()
    result = ChatSession(client).ask(question, selected_query=WEEK)
    assert result["status"] == "answered" and client.calls == 0 and not result["tool_events"]
    assert result["citation_check"]["status"] == "valid" and result["citation_check"]["references"]


@pytest.mark.parametrize("question", [
    "What is my deep sleep?", "what is the deep sleep?", "what is the wake-up time?", "What is deep sleep good for?", "What is a good amount of deep sleep?",
    "What is REM sleep behavior disorder?", "Do I have insomnia?", "explain my deep sleep", "deep sleep vs light sleep last night",
    "深睡是什么时候", "我的深睡是什么水平", "什么是好的睡眠", "深睡和浅睡哪个多", "What is sleep debt?"])
def test_lookups_advice_and_unknown_terms_are_not_definitions(question):
    assert defined_terms(question) == []


def test_a_definition_inside_a_mixed_question_survives_an_outage():
    result = ChatSession(Offline()).ask("How much deep sleep did I get on 2026-11-26, and what is deep sleep?", selected_query=WEEK)
    assert result["status"] == "answered" and "minutes of deep sleep" in result["answer"] and "N3 stage" in result["answer"]
    assert "H6:NREM" in [ref["citation_id"] for ref in result["citation_check"]["references"]]


def test_every_definition_cites_a_real_passage_in_both_languages():
    known = {ref["citation_id"] for ref in load_knowledge().references}
    for name, (_, _, zh, en) in TERMS.items():
        assert zh and en, name
    for question in ("深睡和REM有什么区别", "what is the difference between deep sleep and REM sleep?"):
        for language in ("Chinese", "English"):
            text, cites = definition_reply(question, language)
            assert cites and set(cites) <= known
    import re
    for entry in TERMS.values():
        for text in entry[2:]:
            cites = set(re.findall(r"\[([BH]\d+:[A-Za-z0-9_-]+)\]", text))
            assert cites and cites <= known
