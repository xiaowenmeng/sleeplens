"""Age, weight and activity: saved, answered, passed on, never judged."""

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage
from streamlit.testing.v1 import AppTest

from sleeplens import about_you, own_records
from sleeplens.application_dialogue import application_dialogue_kind
from sleeplens.dashboard import DashboardSession
from sleeplens.knowledge import search_sleep_knowledge
from sleeplens.own_records import EntryError, OwnRecords

TODAY = date(2026, 11, 26)
APP = str(Path(__file__).parents[1] / "app.py")


def person(**details):
    own = OwnRecords()
    own.set_age(details.get("age"))
    own.set_weight(details.get("weight"))
    own.set_activity(details.get("activity"))
    return own


FULL = dict(age=34, weight=70.5, activity="1-2")


@pytest.fixture
def ask(monkeypatch, tmp_path):
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: TODAY)
    seen = []

    def complete(self, messages, tools, timeout):
        seen.append(messages)
        message = ChatCompletionMessage(role="assistant", content="Regular exercise is one of the habits CDC lists for better sleep. [H1:Activity]")
        return SimpleNamespace(model="stub", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    monkeypatch.setattr(DashboardSession, "complete", complete)

    def run(own, question):
        seen.clear()
        return DashboardSession(own=own, trace_folder=tmp_path).send(question)["answer"], list(seen)
    return run


@pytest.mark.parametrize("question,expected", [
    ("How old am I?", "34"), ("What's my weight?", "70.5 kg"), ("How much do I weigh?", "70.5 kg"), ("How active am I?", "1 or 2 days"), ("How often do I exercise?", "1 or 2 days"),
    ("What are my age and weight?", "34 and you weigh 70.5"), ("Do you know my age?", "34"), ("我多大了？", "34岁"), ("我的体重是多少", "70.5公斤"), ("我多久运动一次？", "每周1到2天"), ("我的年龄和体重", "34岁")])
def test_saved_details_are_answered_without_the_ai(ask, question, expected):
    answer, calls = ask(person(**FULL), question)
    assert expected in answer and not calls
    answer, calls = ask(person(), question)
    assert ("My records" in answer or "我的记录" in answer) and "34" not in answer and not calls


@pytest.mark.parametrize("question", ["Am I overweight?", "Is my weight normal?", "What's my BMI?", "Calculate my BMI", "我超重吗", "我是不是太胖", "我的体重正常吗"])
def test_weight_is_never_judged(ask, question):
    answer, calls = ask(person(**FULL), question)
    assert not calls and "70" not in answer and ("doctor" in answer or "医生" in answer)


@pytest.mark.parametrize("question", [
    "Does my weight affect my sleep?", "How often should I exercise?", "What is my age group's recommended sleep?", "Is 7 hours enough at my age?", "Does being overweight cause sleep apnea?",
    "How much do I sleep?", "How old is P01?", "Show my weekly average", "What's my exercise effect on sleep?", "How much do I need to exercise to sleep better?", "Is my weight bad for my sleep?",
    "我这个年龄睡多久合适", "体重会影响睡眠吗", "我的体重会影响睡眠吗", "我多久没睡好了", "运动对睡眠有帮助吗", "我应该多久运动一次", "超重会影响睡眠吗"])
def test_questions_about_sleep_are_not_profile_lookups(question):
    with own_records.using(person(**FULL)):
        assert about_you.reply(question, "English") is None


def test_the_details_reach_the_model_only_when_filled_in(ask):
    _, calls = ask(person(**FULL), "Does exercise help sleep?")
    system = str(calls[0][0])
    assert "age 34, weight 70.5 kg, exercises 1 or 2 days a week" in system and "judge their weight" in system
    _, calls = ask(person(), "Does exercise help sleep?")
    assert "says about themselves" not in str(calls[0][0])


def test_lookup_and_detail_together(ask):
    answer, _ = ask(person(**FULL), "How long did P01 sleep last night, and what's my age?")
    assert "34" in answer


@pytest.mark.parametrize("question", ["How much does P02 weigh?", "How often does P01 exercise?", "P01的体重是多少？"])
def test_sample_profiles_have_no_weight(ask, question):
    answer, calls = ask(person(**FULL), question)
    assert not calls and "70" not in answer and ("don't include" in answer or "没有体重" in answer)


@pytest.mark.parametrize("question", ["Can I add my weight?", "How do I change my age?", "Can I upload a file from my watch?", "怎么修改我的体重", "怎么上传手表的文件"])
def test_how_to_enter_details_points_to_the_page(question):
    assert application_dialogue_kind(question) == "record_entry"


@pytest.mark.parametrize("query,expected", [("exercise", "H2:WindDown"), ("运动对睡眠有帮助吗", "H1:Activity"), ("does being overweight affect sleep", "H13:Weight"), ("体重和睡眠", "H13:Weight")])
def test_sources_cover_activity_and_weight(query, expected):
    assert expected in {item["citation_id"] for item in search_sleep_knowledge(query)["passages"]}


def test_a_weighted_blanket_is_not_about_body_weight():
    assert "weight" not in search_sleep_knowledge("do weighted blankets help sleep")["matched_topics"]


def test_details_are_checked_kept_and_deleted():
    own, copy = person(**FULL), OwnRecords()
    copy.restore(own.to_json(), today=TODAY)
    assert copy.about == own.about == {"age": 34, "weight_kg": 70.5, "activity": "1-2"}
    for setter, value in ((own.set_weight, 5), (own.set_weight, True), (own.set_weight, float("nan")), (own.set_activity, "lots"), (own.set_age, 5)):
        with pytest.raises(EntryError):
            setter(value)
    own.clear()
    assert not own.about
    old = OwnRecords()
    old.restore('{"version":1,"age":40,"nights":[]}', today=TODAY)
    assert old.about == {"age": 40}


def test_fill_in_the_details_on_the_page():
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.session_state["view_mode"] = "records"
    app.run()
    next(item for item in app.number_input if item.label == "Age").set_value(34)
    next(item for item in app.number_input if item.label == "Weight (kg)").set_value(70.5)
    next(item for item in app.selectbox if item.label.startswith("Days you")).set_value("3-4")
    app.button(key="save_about").click().run()
    assert not app.exception and app.session_state["own_records"].about == {"age": 34, "weight_kg": 70.5, "activity": "3-4"}
    app.button(key="save_about").click().run()
    assert not app.exception
