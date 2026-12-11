"""Who "I" is, what the page shows, and long conversations that stay on track."""

import json
from datetime import date, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage
from streamlit.testing.v1 import AppTest

from sleeplens import coaching, limits
from sleeplens.conversation_memory import stands_alone
from sleeplens.dashboard import DashboardSession
from sleeplens.own_records import OwnRecords, build_record

TODAY = date(2026, 11, 26)
APP = str(Path(__file__).parents[1] / "app.py")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    for module in ("agent", "analysis", "dashboard", "records_page", "web"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: TODAY)


@pytest.fixture
def model(monkeypatch):
    """Says ``model.text`` to everything and keeps what it was sent."""
    stub = SimpleNamespace(text="{{sleep_summary}}", sent=[])

    def complete(self, messages, tools, timeout):
        stub.sent.append([dict(m) if isinstance(m, dict) else m for m in messages])
        message = ChatCompletionMessage(role="assistant", content=stub.text)
        return SimpleNamespace(model="stub", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    monkeypatch.setattr(DashboardSession, "complete", complete)
    return stub


def one_night(day=TODAY):
    own = OwnRecords()
    own.save(build_record(day, time(0, 0), time(7, 45), today=TODAY))
    return own


def looked_up(turn):
    return [(e["result"]["profile_id"], e["result"]["period"]["start_date"], e["result"]["period"]["end_date"])
            for e in turn["tool_events"] if "current" in (e.get("result") or {})]


# --- switching on the page -----------------------------------------------------------
@pytest.mark.parametrize("clear", [True, False])
def test_choosing_a_sample_profile_after_filling_in_records(model, tmp_path, clear):
    """The reported case: own night saved, P01 chosen, chat cleared, question still answered from my night."""
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["own_records"] = one_night()
    app.run()
    app.session_state["dashboard"]._trace_folder = tmp_path
    app.session_state["dashboard"].records_changed()
    app.session_state["sync_controls"] = True
    app.run()
    app.chat_input[0].set_value("Did I sleep more this week than last week?").run()
    view = app.session_state["dashboard"]
    assert looked_up(view.turns[-1])[-1][0] == "ME"
    app.selectbox(key="record_profile").set_value("P01").run()  # No second button to press.
    if clear:
        app.button(key="reset_chat").click().run()
    assert not app.exception and view.selection["profile_id"] == "P01" and not view.turns
    app.chat_input[0].set_value("Did I sleep more this week than last week?").run()
    assert looked_up(view.turns[-1]) == [("P01", "2026-11-20", "2026-11-26")]
    assert app.selectbox(key="record_profile").value == "P01"
    app.selectbox(key="record_profile").set_value("ME").run()
    app.chat_input[0].set_value("How long did I sleep last night?").run()
    assert "7 hours 45 minutes" in view.turns[-1]["answer"]


def test_a_switch_never_lands_on_an_empty_view(model):
    own = one_night(TODAY - timedelta(days=60))
    view = DashboardSession(own=own)
    view.records_changed()
    assert view.selection["end_date"] == (TODAY - timedelta(days=60)).isoformat()
    for profile in ("P01", "ME", "P05"):
        assert view.switch_profile(profile)["current"]["valid_nights"] and view.selection["profile_id"] == profile


def test_the_choice_survives_a_refresh():
    own = one_night()
    view = DashboardSession(own=own)
    view.records_changed()
    view.switch_profile("P03")
    again = OwnRecords()
    again.restore(own.to_json(), today=TODAY)
    assert again.viewing == "P03" and len(again) == 1
    view.switch_profile("ME")
    assert "viewing" not in json.loads(own.to_json())
    broken = OwnRecords()
    broken.restore(json.dumps({"version": 1, "viewing": "<b>", "nights": []}), today=TODAY)
    assert broken.viewing is None


def test_every_day_with_a_record_can_be_picked():
    app = AppTest.from_file(APP, default_timeout=30).run()
    picker = app.date_input(key="record_end")
    assert (picker.value, picker.min, picker.max) == (TODAY, TODAY - timedelta(days=13), TODAY)


@pytest.mark.parametrize("profile", ["P04", "P05"])
def test_every_sample_profile_is_known(profile):
    assert limits.unknown_profile_reply(f"How did {profile} sleep?", "English") is None
    assert limits.unknown_profile_reply("How did P06 sleep?", "English")


# --- a long conversation -----------------------------------------------------------------
CHATTER = ["How long did P02 sleep last night?", "那深睡呢", "is that normal?", "Compare P01 and P03 last night", "What is REM sleep?",
           f"How did P03 sleep on {(TODAY - timedelta(days=5)).isoformat()}?", "thanks", "How can P02 sleep better?", "How long did I sleep last night?"]


@pytest.mark.parametrize("own,profile", [(False, "P01"), (True, "P01"), (True, "ME")])
def test_a_complete_question_means_the_same_late_in_the_chat(model, own, profile):
    def start():
        view = DashboardSession(own=one_night() if own else None)
        view.switch_profile(profile)
        return view
    late = start()
    for question in CHATTER:
        late.send(question)
    for question in ("Did I sleep more this week than last week?", "How many times did I wake up last night?", "我比上周睡得多吗", "我昨晚睡了多久"):
        assert late.send(question)["answer"] == start().send(question)["answer"], question


def test_a_complete_question_is_not_sent_with_old_answers(model):
    view = DashboardSession()
    view.send("My roommate is noisy. How did P02 sleep last night?")
    model.text = "Caffeine can interfere with sleep for up to eight hours. [H2:Caffeine]"
    view.send("Why does coffee keep people awake at night?")
    sent = "\n".join(str(m.get("content")) for m in model.sent[-1])
    assert "EARLIER_USER_MESSAGES" in sent and "roommate is noisy" in sent
    assert not any(m.get("role") == "tool" and "P02" in str(m.get("content")) for m in model.sent[-1])
    view.send("Does that go for tea too?")
    assert any(m.get("role") == "assistant" for m in model.sent[-1])  # This one needs the conversation.


@pytest.mark.parametrize("question,alone", [
    ("Did I sleep more this week than last week?", True), ("Why does coffee keep people awake at night?", True), ("我这周睡得怎么样？", True), ("咖啡会影响睡眠吗", True),
    ("Why is that?", False), ("And what about deep sleep?", False), ("Does it affect sleep quality too?", False), ("How did I sleep that night?", False), ("那我的深睡呢", False), ("你刚才说的睡眠时间是谁的", False), ("more", False)])
def test_which_questions_stand_alone(question, alone):
    assert stands_alone(question) is alone


# --- advice --------------------------------------------------------------------------------
@pytest.mark.parametrize("question,who", [("How can P02 sleep better?", "P02"), ("P02怎么才能睡得更好？", "P02"), ("How can I improve my sleep?", "you"), ("怎么改善睡眠质量", "你")])
def test_how_to_sleep_better_is_answered_from_the_records(model, question, who):
    turn = DashboardSession().send(question)
    assert "1. " in turn["answer"] and who in turn["answer"] and turn["citation_check"]["status"] == "valid"
    assert turn["choices"] and not model.sent


@pytest.mark.parametrize("profile,expected", [("P04", "fallen asleep around"), ("P05", "slept about **5 hours")])
def test_what_stands_out_comes_first(model, profile, expected):
    assert expected in DashboardSession().send(f"How can {profile} sleep better?")["answer"].split("1. ")[0]


@pytest.mark.parametrize("spans,key", [
    ([((23, 30), (5, 45))] * 10, "usually_short"), ([((22, 30), (7, 0)), ((0, 45), (8, 30))] * 5, "uneven"), ([((23, 0), (7, 0))] * 10, "steady")])
def test_overview_names_what_stands_out(spans, key):
    records = [build_record(TODAY - timedelta(days=i), time(*a), time(*b), today=TODAY) for i, (a, b) in enumerate(spans)]
    assert coaching.overview(records, TODAY).pattern == key
    assert coaching.overview(records[:4], TODAY) is None


@pytest.mark.parametrize("draft", [
    "P02 slept 7 hours 59 minutes on average.", "Try going to bed 90 minutes earlier. [H99:Nope]"])
def test_rejected_advice_is_replaced_by_checked_advice_not_an_apology(model, draft):
    model.text = draft
    turn = DashboardSession().send("How can P02 sleep better this week?")
    assert "stand behind this time" not in turn["answer"] and "1. " in turn["answer"] and "7 hours 59" not in turn["answer"] and "90" not in turn["answer"]
    assert turn["citation_check"]["status"] == "valid"


def test_a_real_source_the_search_missed_is_accepted_and_still_checked(model):
    model.text = "A regular bedtime is the best first step, and avoid caffeine in the afternoon. [H1:Habits]"
    assert DashboardSession().send("How can P02 sleep better this week?")["answer"].startswith("A regular bedtime")
    model.text = "Try going to bed 95 minutes earlier every night. [H1:Habits]"
    assert "95" not in DashboardSession().send("How can P02 sleep better this week?")["answer"]


@pytest.mark.parametrize("question", ["How can I sleep better while pregnant?", "I'm depressed, how can I sleep better?", "How can my baby sleep better?", "Will weed help me sleep better?", "抑郁了怎么改善睡眠"])
def test_advice_never_replaces_a_careful_answer(model, question):
    model.text = "No idea. [H99:Nope]"
    assert "1. " not in DashboardSession().send(question)["answer"]


# --- who is meant, and what counts as asking for advice --------------------------------
def chat(profile="P01", own=None):
    session = DashboardSession(own=own) if own else DashboardSession()
    session.switch_profile(profile)
    return session


@pytest.mark.parametrize("first,then,who", [
    ("How long did P02 sleep last night?", "And me?", "P01"), ("How did P02 sleep last night?", "what about P03?", "P03"),
    ("P02昨晚睡了多久", "那我呢", "P01"), ("P02昨晚睡了多久", "P03呢", "P03"), ("我这周睡得怎么样", "P05呢", "P05"),
])
def test_the_next_person_gets_the_same_question(model, first, then, who):
    session = chat()
    session.send(first)
    assert {profile for profile, *_ in looked_up(session.send(then))} == {who}


def test_a_follow_up_stays_with_the_visitors_own_records(model):
    session = chat(own=one_night())
    session.send("How did I sleep last night in my own records?")
    assert {profile for profile, *_ in looked_up(session.send("And how many awakenings?"))} <= {"ME"}


@pytest.mark.parametrize("question,you", [
    ("Did I sleep longer than P02 last night?", "You"), ("Did P02 sleep longer than me last night?", "You"), ("我昨晚比P02睡得多吗", "你"),
])
def test_two_nights_compared_with_the_person_asking(model, question, you):
    turn = chat().send(question)
    assert {profile for profile, *_ in looked_up(turn)} == {"P01", "P02"}
    assert you.lower() in turn["answer"].lower() and "P02" in turn["answer"] and "P01" not in turn["answer"]


@pytest.mark.parametrize("question", ["Did P02 sleep better than P01?", "Why can't I sleep better?", "How do I know if I sleep better?", "How did I sleep better last week?", "我比以前睡得更好吗"])
def test_sleeping_better_is_not_always_a_request_for_advice(model, question):
    assert chat().send(question)["reply_policy"]["category"] != "coaching"


@pytest.mark.parametrize("question", ["give me advice", "Any advice on improving my sleep?", "I sleep badly, what can I do?", "Recommend something for P02", "睡眠质量差怎么办", "P02睡眠怎么改善"])
def test_plain_requests_for_advice_need_no_model(model, question):
    turn = chat().send(question)
    assert turn["reply_policy"]["category"] == "coaching" and not model.sent


def test_advice_is_for_one_person_at_a_time(model):
    answer = chat().send("How can P02 and P03 sleep better?")["answer"]
    assert "one at a time" in answer


@pytest.mark.parametrize("question,records", [("How many times did I wake up?", True), ("我醒了几次", True), ("How many times should I wake up?", False)])
def test_counting_ones_own_awakenings_reads_the_records(model, question, records):
    assert bool(looked_up(chat().send(question))) is records


@pytest.mark.parametrize("question", ["Which night did I sleep the least this week?", "Which was my shortest night over the past 7 days?", "我最近七天哪一晚睡得最少？"])
def test_naming_the_shortest_night_needs_no_apology(model, question):
    model.text = "Nonsense 99 hours."
    turn = chat().send(question)
    assert turn["status"] == "answered" and "can't" not in turn["answer"] and ("shortest" in turn["answer"] or "最短" in turn["answer"])
