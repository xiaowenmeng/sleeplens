"""Nights a visitor fills in: validation, isolation, and answers that follow them."""

import json
from datetime import date, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage
from streamlit.testing.v1 import AppTest

from sleeplens import own_records
from sleeplens.analysis import analyze_sleep
from sleeplens.application_dialogue import application_dialogue_kind
from sleeplens.dashboard import DashboardSession
from sleeplens.own_records import EntryError, OwnRecords, build_record
from sleeplens.query_policy import names_own_records, plan_query
from sleeplens.records_page import ERRORS, TEXT
from sleeplens.watch_import import read_file


TODAY = date(2026, 11, 26)
APP = str(Path(__file__).parents[1] / "app.py")


def night(back=0, asleep=(23, 0), woke=(7, 0), **details):
    return build_record(TODAY - timedelta(days=back), time(*asleep), time(*woke), today=TODAY, **details)


def filled(*records, age=None):
    own = OwnRecords()
    for record in records:
        own.save(record)
    own.set_age(age)
    return own


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    for module in ("agent", "analysis", "dashboard", "records_page", "web"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: TODAY)


@pytest.fixture
def session(monkeypatch, tmp_path):
    """The stand-in model always answers wrongly, so only checked answers survive."""
    def wrong(self, messages, tools, timeout):
        message = ChatCompletionMessage(role="assistant", content="You slept 3 hours and it was great.")
        return SimpleNamespace(model="stub", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    monkeypatch.setattr(DashboardSession, "complete", wrong)

    def start(own):
        view = DashboardSession(own=own, trace_folder=tmp_path)
        view.records_changed()
        return view
    return start


def said(view, question):
    turn = view.send(question)
    return turn["answer"] + "\n" + (turn.get("verified_record_facts") or "")


# --- entering a night -------------------------------------------------------
@pytest.mark.parametrize("asleep,woke,minutes", [
    ((23, 15), (7, 5), 470), ((0, 30), (7, 30), 420), ((8, 0), (16, 0), 480), ((23, 59), (0, 1), 2)])
def test_sleep_length_is_worked_out_across_midnight(asleep, woke, minutes):
    assert night(asleep=asleep, woke=woke).sleep_min == minutes


def test_awake_time_and_light_sleep_are_worked_out():
    record = night(awakenings=2, awake_min=20, deep_min=80, rem_min=100)
    assert (record.sleep_min, record.light_sleep_min) == (460, 280)


def test_clock_changes_use_the_real_elapsed_time():
    for day, minutes in ((date(2026, 10, 25), 540), (date(2026, 3, 29), 420)):
        assert build_record(day, time(23), time(7), today=TODAY).sleep_min == minutes
    with pytest.raises(EntryError) as caught:
        build_record(date(2026, 3, 29), time(23), time(2, 30), today=TODAY)
    assert caught.value.code == "clock_change"


@pytest.mark.parametrize("change,code", [
    (dict(fell_asleep=None), "missing_times"), (dict(day=TODAY + timedelta(days=1)), "future_date"),
    (dict(fell_asleep=time(11)), "too_long"), (dict(woke_up=time(23)), "too_long"),
    (dict(awakenings=2), "awakenings_mismatch"), (dict(awake_min=9), "awakenings_mismatch"), (dict(awakenings=9, awake_min=3), "awakenings_mismatch"),
    (dict(awakenings=1, awake_min=480), "awake_too_long"), (dict(deep_min=60), "stages_incomplete"),
    (dict(deep_min=300, rem_min=300), "stages_too_long"), (dict(deep_min=-5, rem_min=10), "bad_number")])
def test_impossible_entries_are_refused_with_a_reason(change, code):
    values = {"day": TODAY, "fell_asleep": time(23), "woke_up": time(7), **change}
    with pytest.raises(EntryError) as caught:
        build_record(**values, today=TODAY)
    assert caught.value.code == code and code in ERRORS


def test_both_languages_have_the_same_texts():
    assert TEXT["English"].keys() == TEXT["中文"].keys()
    assert len(TEXT["English"]["columns"]) == len(TEXT["中文"]["columns"])


# --- files and the browser copy ---------------------------------------------
def test_download_and_browser_copy_restore_the_same_nights():
    own = filled(night(0, awakenings=1, awake_min=5), night(3, deep_min=70, rem_min=90), age=34)
    from_file, from_browser = OwnRecords(), OwnRecords()
    from_file.add_all(read_file("mine.csv", own.to_csv().encode("utf-8-sig"), today=TODAY).records)
    assert from_browser.restore(own.to_json(), today=TODAY) == 2
    assert from_file.records == from_browser.records == own.records and from_browser.age == 34


@pytest.mark.parametrize("text", ["", "{", "[]", "null", '{"version":1}', '{"version":1,"nights":5}', '{"version":1,"age":"x","nights":[[1],{"a":1},["2026-11-20","x","y",0,0,"",""]]}', None])
def test_a_damaged_browser_copy_is_ignored(text):
    own = OwnRecords()
    assert own.restore(text, today=TODAY) == 0 and own.age is None


def test_restoring_does_not_replace_what_was_just_entered():
    own = filled(night(0, woke=(6, 0)))
    own.restore(filled(night(0), night(1)).to_json(), today=TODAY)
    assert len(own) == 2 and own.get(TODAY).sleep_min == 420


# --- isolation ---------------------------------------------------------------
def test_one_visitor_never_reads_anothers_records():
    query = ("ME", TODAY.isoformat(), TODAY.isoformat(), False)
    with own_records.using(filled(night())):
        assert analyze_sleep(*query)["current"]["mean_sleep_min"] == 480
        with own_records.using(filled(night(woke=(5, 0)))):
            assert analyze_sleep(*query)["current"]["mean_sleep_min"] == 360
        assert analyze_sleep(*query)["current"]["mean_sleep_min"] == 480
    assert analyze_sleep(*query)["status"] == "no_data"


def test_sample_profiles_are_unaffected():
    query = ("P01", (TODAY - timedelta(days=6)).isoformat(), TODAY.isoformat(), True)
    before = analyze_sleep(*query)
    with own_records.using(filled(night())):
        assert analyze_sleep(*query) == before


# --- answers follow the records ---------------------------------------------
def test_answers_use_the_entry_and_then_the_correction(session):
    view = session(filled(night(0)))
    assert "8 hours" in said(view, "How long did I sleep last night?")
    view.own.save(night(0, woke=(5, 0)))
    view.records_changed(TODAY)
    for question, expected in (("How long did I sleep last night?", "6 hours"), ("昨晚我睡了多久？", "6小时")):
        answer = said(view, question)
        assert expected in answer and "8 hours" not in answer and "8小时" not in answer


def test_a_follow_up_after_a_correction_does_not_reuse_old_figures(session):
    view = session(filled(night(0, awakenings=3, awake_min=30)))
    said(view, "How long did I sleep last night?")
    view.own.save(night(0))
    view.records_changed(TODAY)
    answer = said(view, "And how many awakenings?")
    assert "no recorded awakenings" in answer


@pytest.mark.parametrize("question,expected", [("How long did P01 sleep last night?", "P01 slept"), ("P01昨晚睡了多久？", "P01")])
def test_a_named_sample_profile_is_not_the_visitor_and_back_again(session, question, expected):
    view = session(filled(night(0)))
    assert expected in said(view, question)
    assert "you slept 8 hours" in said(view, "And how long did I sleep last night?")


@pytest.mark.parametrize("question", ["How long did I sleep last night?", "我昨晚睡了多久？"])
def test_i_is_the_profile_chosen_on_the_page(session, question):
    """Choosing P01 after filling in records must really switch to P01, and back."""
    view = session(filled(night(0)))
    mine = said(view, question)
    view.apply_selection("P01", (TODAY - timedelta(days=6)).isoformat(), False)
    view.reset_chat()
    theirs = said(view, question)
    assert ("8 hours" in mine or "8小时" in mine) and "8 hours" not in theirs and "8小时" not in theirs
    assert view.turns[-1]["tool_events"][-1]["result"]["profile_id"] == "P01"
    assert "8 hours" in said(view, "How long did I sleep last night in the records I entered?")  # Still there when asked for.
    view.apply_selection("ME", (TODAY - timedelta(days=6)).isoformat(), False)
    assert said(view, question) == mine


def test_a_question_never_changes_what_was_chosen_on_the_page(session):
    view = session(OwnRecords())
    chosen = dict(view.selection)
    said(view, "How long did P02 sleep last night?")
    said(view, f"How did P03 sleep on {(TODAY - timedelta(days=5)).isoformat()}?")
    assert view.selection == chosen
    for question in ("Did I sleep more this week than last week?", "我这周睡得怎么样？", "How many times did I wake up last night?"):
        view.send(question)
        looked_up = [event["result"]["profile_id"] for event in view.turns[-1]["tool_events"] if "current" in event["result"]]
        assert set(looked_up) <= {"P01"}, question
        fresh = session(OwnRecords())
        assert view.turns[-1]["answer"].split(".")[0].split("。")[1 if "。" in question else 0] in fresh.send(question)["answer"], question


def test_is_that_normal_keeps_the_person_just_asked_about(session):
    view = session(OwnRecords())
    said(view, "How did P03 sleep last night?")
    answer = said(view, "is that normal?")
    assert "you slept" not in answer.lower() and "P03" in answer


def test_comparing_yourself_with_a_sample_profile_uses_both_records(session):
    view = session(filled(night(0)))
    answer = said(view, "Did I sleep longer than P01 last night?")
    assert "8 hours" in answer and "P01" in answer and "3 hours" not in answer


@pytest.mark.parametrize("question,hint", [
    ("How much deep sleep did I get last night?", "deep and REM minutes"), ("昨晚深睡占比正常吗？", "补填"),
    ("Did I sleep enough last night?", "your age"), ("How long did I sleep two nights ago?", "fill that in")])
def test_what_was_not_filled_in_is_named_not_invented(session, question, hint):
    answer = said(session(filled(night(0))), question)
    assert hint in answer and "3 hours" not in answer


@pytest.mark.parametrize("age,expected", [(None, "add your age"), (30, "typical share")])
def test_an_age_unlocks_the_published_range(session, age, expected):
    view = session(filled(night(0, deep_min=96, rem_min=96), age=age))
    assert expected in said(view, "Was my deep sleep normal last night?")


def test_stage_shares_count_only_the_nights_that_have_them(session):
    view = session(filled(*(night(i) for i in range(3)), *(night(i, deep_min=96, rem_min=96) for i in range(3, 6))))
    answer = said(view, "What was my deep sleep percentage this week?")
    assert "20.0%" in answer and "Only 3 of the 6" in answer


def test_optional_stages_are_not_mentioned_when_nobody_asked(session):
    turn = session(filled(night(0))).send("How long did I sleep last night?")
    assert turn["record_availability"]["message"] is None


def test_deleting_everything_returns_to_the_sample_profiles(session):
    view = session(filled(night(0)))
    view.own.clear()
    view.records_changed()
    assert view.selection["profile_id"] == "P01"


# --- wording ------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "How do I add my sleep?", "Change last night's record to 8 hours", "Can I upload my data?", "Record my sleep for last night",
    "把昨晚的记录改成8小时", "怎么录入我的睡眠数据", "帮我记录一下昨晚的睡眠", "可以修改记录吗"])
def test_requests_to_write_records_point_to_the_page(question, session):
    assert application_dialogue_kind(question) == "record_entry"
    assert any(name in said(session(OwnRecords()), question) for name in ("My records", "我的记录"))


@pytest.mark.parametrize("question", [
    "How can I change my sleep schedule?", "How can I improve my sleep?", "Can you show my records?", "What changed in my sleep this week?",
    "Can you update me on my sleep last night?", "根据我的记录怎么改善睡眠", "这周的记录有什么变化", "请改用英文回答记录里的问题"])
def test_habits_and_lookups_are_not_mistaken_for_editing(question):
    assert application_dialogue_kind(question) != "record_entry"


def test_first_person_follows_the_page():
    page = {"profile_id": "P01", "start_date": "2026-11-20", "end_date": "2026-11-26", "compare_previous": False}
    assert not names_own_records("How did I sleep?")
    assert plan_query("How long did I sleep last night?", today=TODAY, selected_query=page).profile_id is None
    assert plan_query("Show my own records for last night", today=TODAY, selected_query=page).profile_id == "ME"
    with own_records.using(filled(night())), own_records.speaking_as("P01"):
        assert plan_query("How long did I sleep last night?", today=TODAY, selected_query=page).profile_id is None
        assert plan_query("我自己填的记录昨晚睡了多久", today=TODAY, selected_query=page).profile_id == "ME"


# --- the page -----------------------------------------------------------------
def test_fill_in_a_night_on_the_page_then_ask(session):
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.session_state["view_mode"] = "records"
    app.run()
    assert not app.exception and app.title[0].value == "My sleep records"
    app.button(key="save_entry").click().run()
    assert app.error[0].value == ERRORS["missing_times"][0]
    app.time_input[0].set_value(time(22, 30))
    app.time_input[1].set_value(time(6, 45))
    app.button(key="save_entry").click().run()
    assert not app.exception and "8 hours 15 minutes" in app.success[0].value
    app.button(key="open_chat").click().run()
    app.chat_input[0].set_value("How long did I sleep last night?").run()
    assert not app.exception
    assert "8 hours 15 minutes" in app.session_state["dashboard"].turns[-1]["answer"]


def test_shared_mode_logs_hold_no_entries(session, tmp_path, monkeypatch):
    monkeypatch.setattr("sleeplens.dashboard.load_share_settings", lambda: SimpleNamespace(enabled=True, log_days=7))
    view = session(filled(night(0, asleep=(22, 37), woke=(6, 41))))
    said(view, "What time did I fall asleep last night?")
    logs = [path.read_text(encoding="utf-8") for path in tmp_path.glob("*.json")]
    assert logs
    for text in logs:
        kept = {key: value for key, value in json.loads(text).items() if key not in {"session_id", "created_at", "logged_at"}}
        assert not any(private in json.dumps(kept) for private in ("22:37", "06:41", "484", "sleep_min", "fall asleep"))


@pytest.mark.parametrize("question", ["What was my average this week?", "这周我平均睡多久？"])
def test_this_week_includes_last_night_after_asking_about_an_earlier_one(question):
    page = {"profile_id": "P01", "start_date": "2026-11-25", "end_date": "2026-11-25", "compare_previous": False}
    assert plan_query(question, today=TODAY, selected_query=page).period == ("2026-11-20", "2026-11-26")
    older = {**page, "start_date": "2026-11-15", "end_date": "2026-11-15"}
    assert plan_query(question, today=TODAY, selected_query=older).period == ("2026-11-09", "2026-11-15")
