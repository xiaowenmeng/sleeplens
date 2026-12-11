"""Noticing a change, offering help once, and suggesting what to try."""

import re
from datetime import date, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage
from streamlit.testing.v1 import AppTest

from sleeplens import coaching
from sleeplens.coaching import MORE, NO, PATTERNS, REASONS, SUGGESTIONS, VERDICTS, YES, Coach
from sleeplens.dashboard import DashboardSession
from sleeplens.display_data import build_display_dataset
from sleeplens.data import parse_dataset
from sleeplens.knowledge import load_knowledge
from sleeplens.own_records import OwnRecords, build_record
from sleeplens.query_policy import plan_query
from sleeplens.watch_import import read_file, sample_file

TODAY = date(2026, 11, 26)
APP = str(Path(__file__).parents[1] / "app.py")


def nights(*clocks, newest=TODAY, wake=(7, 30)):
    """Oldest first; None leaves a night out."""
    return [build_record(newest - timedelta(days=len(clocks) - 1 - i), time(*clock), time(*wake), today=newest)
            for i, clock in enumerate(clocks) if clock]


USUAL, LATE = (0, 0), (2, 0)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    for module in ("agent", "analysis", "dashboard", "records_page", "web"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: TODAY)


@pytest.fixture
def view(monkeypatch, tmp_path):
    calls = []

    def model(self, messages, tools, timeout):
        calls.append(messages)
        message = ChatCompletionMessage(role="assistant", content="CDC lists a regular schedule as a helpful habit. [H1:Habits]")
        return SimpleNamespace(model="stub", usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    monkeypatch.setattr(DashboardSession, "complete", model)

    def start(profile="P04", own=None):
        session = DashboardSession(own=own, trace_folder=tmp_path)
        session.calls = calls
        if own:
            session.records_changed()
        else:
            session.apply_selection(profile, (TODAY - timedelta(days=6)).isoformat(), False)
        return session
    return start


# --- noticing ------------------------------------------------------------------
def test_several_much_later_nights_are_noticed():
    found = coaching.find(nights(*[USUAL] * 8, *[LATE] * 3), today=TODAY)
    assert (found.pattern, found.nights, found.end) == ("late_sleep", 3, TODAY)
    text = coaching.offer_text(found, "English")
    assert "02:00" in text and "00:00" in text and "3 nights" in text and "02:00" in coaching.offer_text(found, "Chinese")


@pytest.mark.parametrize("clocks", [
    [USUAL] * 8 + [LATE] * 2,  # Only two nights.
    [USUAL] * 6 + [LATE] * 3,  # Too little history to know what is usual.
    [USUAL] * 8 + [LATE] * 3 + [USUAL],  # Already back.
    [LATE] * 12,  # Late is this person's usual.
    [USUAL] * 8 + [(0, 40)] * 4,  # Less than an hour.
    [USUAL, LATE] * 5 + [LATE] * 3,  # Always varies.
    [USUAL] * 8 + [LATE, None, None, None, LATE, LATE],  # Not really in a row.
    [(23, 0)] * 0])
def test_it_stays_quiet_otherwise(clocks):
    assert coaching.find(nights(*clocks), today=TODAY) is None


def test_old_records_and_daytime_sleepers_are_left_alone():
    assert coaching.find(nights(*[USUAL] * 8, *[LATE] * 4), today=TODAY + timedelta(days=3)) is None
    assert coaching.find(nights(*[(8, 0)] * 8, *[(10, 0)] * 4, wake=(16, 0)), today=TODAY) is None


def test_late_evenings_before_midnight_and_one_missing_night_count():
    assert coaching.find(nights(*[(22, 0)] * 8, (23, 30), None, (23, 45), (0, 15)), today=TODAY).nights == 3


def test_each_sample_profile_is_raised_for_its_own_pattern_on_any_day():
    for offset in range(0, 420, 7):
        end = date(2026, 1, 5) + timedelta(days=offset)
        records = parse_dataset(build_display_dataset(end)).records
        raised = {p: f.pattern for p in ("P01", "P02", "P03", "P04", "P05") if (f := coaching.find([r for r in records if r.profile_id == p], today=end))}
        assert raised == {"P04": "late_sleep", "P05": "short_sleep"}, end


# --- the conversation ------------------------------------------------------------
@pytest.mark.parametrize("language,said,expected", [(0, "脑子里一直在想事情", "todo"), (0, "刷短视频停不下来", "phone"), (0, "最近加班", "stop_time"), (0, "说不清", "wake_time"),
                                                    (1, "my brain won't stop thinking", "todo"), (1, "I'm on my phone", "phone"), (1, "too much homework", "stop_time"), (1, "I'm just not sleepy", "wake_time")])
def test_offer_question_then_fitting_suggestions_without_the_ai(view, language, said, expected):
    session = view()
    assert session.offer()
    asked = session.send(YES[language])
    assert len(asked["choices"]) == len(PATTERNS[0].reasons) and not session.offer()
    turn = session.send(said)
    heading = re.match(r"\*\*.*?[{*]", SUGGESTIONS[expected][language])[0].rstrip("{*")
    assert heading in turn["answer"] and turn["citation_check"]["status"] == "valid" and turn["choices"] == [MORE[language]]
    assert not session.calls


def test_suggestions_use_the_persons_own_times(view):
    session = view()
    session.send(YES[1])
    assert "about 07:" in session.send("I'm just not sleepy")["answer"]
    assert "before about 16:00" in session.send(MORE[1])["answer"]


def test_more_ideas_run_out_honestly_and_never_repeat(view):
    session = view()
    session.send(YES[1])
    answers = [session.send("I'm just not sleepy")["answer"]] + [session.send("anything else?")["answer"] for _ in range(3)]
    headings = re.findall(r"\*\*(.+?)\*\*", "\n".join(answers))
    assert len(headings) == len(set(headings)) >= 4 and "doctor" in answers[-1]


@pytest.mark.parametrize("no", [NO[1], "no thanks", NO[0]])
def test_a_no_is_respected(view, no):
    session = view()
    session.send(no)
    assert session.offer() is None
    session.reset_chat()
    assert session.offer() is None


def test_an_offer_left_open_does_not_get_in_the_way(view):
    session = view()
    assert "slept" in session.send("How long did I sleep last night?")["answer"] and session.offer()
    session.send("yes")  # No longer clearly about the offer, so it isn't taken as an answer to it.
    assert session.offer()
    assert session.send(YES[1])["choices"]


def test_changing_the_subject_after_the_question_is_fine(view):
    session = view()
    session.send(YES[1])
    assert "slept" in session.send("How long did I sleep last night?")["answer"]


def test_own_records_are_raised_once_even_after_a_refresh_but_a_new_stretch_is(view):
    own = OwnRecords()
    own.add_all(nights(*[USUAL] * 8, *[LATE] * 3))
    session = view(own=own)
    assert session.offer()
    session.send(NO[1])
    again = OwnRecords()
    again.restore(own.to_json(), today=TODAY)
    assert view(own=again).offer() is None
    for day, seen in (("2026-11-10", True), ("2026-11-24", False)):
        again.offers = {"late_sleep": day}
        assert (view(own=again).offer() is not None) is seen


def test_people_who_rarely_exercise_hear_about_moving_more(view):
    for activity, expected in (("none", True), ("5+", False)):
        own = OwnRecords()
        own.add_all(nights(*[USUAL] * 8, *[LATE] * 3))
        own.set_activity(activity)
        session = view(own=own)
        session.send(YES[1])
        session.send("I'm just not sleepy")
        assert ("Move a bit more" in session.send(MORE[1])["answer"]) is expected


# --- asking without being offered ------------------------------------------------
ASKS = ["My mind is racing, how can I fall asleep?", "I keep scrolling on my phone, how do I sleep earlier?", "我总是玩手机，怎么早点睡", "How can I fall asleep faster?", "any tips to fall asleep earlier?", "Help me fall asleep", "I can't fall asleep, what should I do?", "How do I go to bed earlier?",
        "怎么才能早点睡", "有什么办法快点入睡吗", "帮我入睡", "睡不着怎么办", "推荐点早睡的办法"]
NAMED = ["Does chamomile tea help with sleep?", "Should I drink hot milk before bed?", "Is a warm shower good before bed?", "Would writing a to-do list help?", "喝牛奶有用吗", "洋甘菊茶能助眠吗", "睡前洗热水澡有帮助吗"]
OTHERS = ["I'm depressed, how can I fall asleep?", "My chest hurts, how do I fall asleep?", "I'm 15, how can I fall asleep earlier?", "I'm 70, how can I fall asleep faster?", "I work night shifts, how can I fall asleep faster?",
          "I have sleep apnea, any tips to fall asleep?", "Will wine help me fall asleep?", "Does weed help me fall asleep?", "I'm lactose intolerant, should I drink milk before bed?", "Why does milk help sleep?",
          "How can I help my dog fall asleep?", "Help, I keep falling asleep at work", "My eczema itches, how can I fall asleep?", "我胸口闷睡不着怎么办", "我抑郁了，睡不着怎么办", "上夜班怎么快点入睡", "喝酒能帮我入睡吗", "我脚抽筋睡不着怎么办",
          "How long did I sleep last night?", "What time did I fall asleep last night?", "How long does it take to fall asleep normally?", "How can I tell when I fell asleep?", "Why do I fall asleep so late?",
          "Did the milk help last night?", "How can my baby fall asleep faster?", "How can I fall asleep while pregnant?", "Should I take melatonin to fall asleep?", "Can I drink chamomile with warfarin?",
          "Is milk tea okay before bed?", "I've had trouble falling asleep for months, what should I do?", "I keep falling asleep while driving, what can I do?", "How can I sleep better?", "yes", "no", "more",
          "我昨晚几点睡着的", "我为什么睡这么晚", "褪黑素有用吗", "孩子睡不着怎么办", "我失眠三个月了怎么办", "怀孕睡不着怎么办", "奶茶会影响睡眠吗", "好的"]


@pytest.mark.parametrize("question", ASKS + NAMED)
def test_asking_for_help_gets_suggestions(view, question):
    turn = view("P01").send(question)
    assert turn["citation_check"]["status"] == "valid" and turn["reply_policy"]["category"] == "coaching" and bool(turn["choices"]) == (question in ASKS)


@pytest.mark.parametrize("question", OTHERS)
def test_other_questions_are_left_alone(question):
    assert Coach().reply(question, "English", 1, today=TODAY) is None


def test_danger_still_comes_first(view):
    session = view()
    session.send(YES[1])
    turn = session.send("My mind is racing and I want to hurt myself")
    assert turn["reply_policy"]["category"] == "emergency"


@pytest.mark.parametrize("question,expected", [("What did you just recommend?", "Put your phone"), ("你刚才建议了什么", "手机放到")])
def test_it_remembers_what_it_suggested(view, question, expected):
    session = view()
    session.send(YES[1])
    session.send("I'm on my phone")
    session.send(MORE[1])
    session.send("How long did I sleep last night?")
    answer = session.send(question)["answer"]
    assert expected in answer and answer.count("\n- ") == 4 and "*" not in answer


def test_symptoms_given_as_the_reason_are_not_brushed_off(view):
    for said in ("Work stress makes my chest feel tight", "工作压力大，胸闷"):
        session = view()
        session.send(YES[1])
        assert (session.send(said)["reply_policy"] or {}).get("category") != "coaching"


# --- what may be said ------------------------------------------------------------
def test_every_suggestion_is_sourced_and_none_is_medical():
    bundle = load_knowledge()
    texts = [*SUGGESTIONS.values(), *(verdict for _, verdict in VERDICTS)]
    for zh, en in texts:
        for text in (zh, en):
            assert bundle.check_citations(text)["status"] == "valid"
            assert not re.search(r"melatonin|褪黑素|\bmg\b|毫克|you have|诊断|diagnos", text, re.I)
        assert set(re.findall(r"\[H\d+:\w+\]", zh)) == set(re.findall(r"\[H\d+:\w+\]", en))
    used = {key for reason in REASONS.values() for key in (*reason.first, *reason.then)} | {"move"}
    assert used == set(SUGGESTIONS) and all(key in REASONS for pattern in PATTERNS for key in pattern.reasons)


def test_a_new_situation_is_only_a_table_entry(monkeypatch):
    """Very long nights, as an example: the engine itself doesn't change."""
    entry = coaching.Pattern("long", lambda records, today: coaching._found("long", records, today, lambda r: r.sleep_min, 60),
                             lambda f, zh: f"{f.nights} long nights.", ("?", "Want ideas?"), ("?", "Why?"), ("busy", "unsure"))
    monkeypatch.setattr(coaching, "PATTERNS", (*PATTERNS, entry))
    monkeypatch.setitem(coaching._BY_KEY, "long", entry)
    records = slept(*[USUAL_NIGHT] * 8, *[((0, 0), (10, 0))] * 3)
    assert coaching.offer_text(coaching.find(records, today=TODAY), "English") == "3 long nights. Want ideas?"


# --- several short nights -------------------------------------------------------------
USUAL_NIGHT, EARLY = ((23, 30), (7, 0)), ((23, 30), (5, 0))


def slept(*spans, newest=TODAY):
    return [build_record(newest - timedelta(days=len(spans) - 1 - i), time(*start), time(*end), today=newest) for i, (start, end) in enumerate(spans)]


def own_with(records):
    own = OwnRecords()
    own.add_all(records)
    return own


def test_several_short_nights_are_noticed():
    found = coaching.find(slept(*[USUAL_NIGHT] * 8, *[EARLY] * 3), today=TODAY)
    assert (found.pattern, found.nights, found.recent_sleep, found.usual_sleep, found.tips) == ("short_sleep", 3, 330, 450, True)
    assert "5 hours 30 minutes" in coaching.offer_text(found, "English") and "7小时30分钟" in coaching.offer_text(found, "Chinese")


@pytest.mark.parametrize("spans", [
    [USUAL_NIGHT] * 8 + [EARLY] * 2,  # Only two nights.
    [USUAL_NIGHT] * 8 + [EARLY] * 3 + [USUAL_NIGHT],  # Already back.
    [EARLY] * 12,  # This person's usual.
    [USUAL_NIGHT] * 8 + [((23, 30), (6, 15))] * 4,  # Less than an hour.
    [((22, 0), (7, 30))] * 8 + [((22, 0), (6, 0))] * 4,  # Shorter than usual, but eight hours is no short night.
    [((9, 0), (16, 30))] * 8 + [((9, 0), (14, 0))] * 3,  # Sleeps in the daytime; may be shift work.
])
def test_short_nights_stay_quiet_otherwise(spans):
    assert coaching.find(slept(*spans), today=TODAY) is None


@pytest.mark.parametrize("language,said,expected,asleep_by", [
    (1, "I have to get up early", "bed_earlier", True), (1, "I wake up early for work", "bed_earlier", True), (0, "闹钟把我叫醒了", "bed_earlier", True),
    (1, "I wake up too early and can't get back to sleep", "get_up", False), (0, "半夜醒了就睡不着", "get_up", False),
    (1, "Too much to do", "protect", True), (0, "睡前一直玩手机", "phone", True), (1, "Not sure", "protect", False), (1, "my mind is racing", "todo", False)])
def test_the_reason_decides_what_comes_first(view, language, said, expected, asleep_by):
    session = view("P05")
    assert session.offer().pattern == "short_sleep"
    session.send(YES[language])
    answer = session.send(said)["answer"]
    assert answer.split("1. ", 1)[1].startswith(SUGGESTIONS[expected][language].split("{")[0])
    assert ("21:" in answer) == asleep_by and ("drive" in answer or "开车" in answer) and not session.calls


@pytest.mark.parametrize("question", ["How can I get more sleep?", "How can I sleep longer?", "怎么多睡一点", "怎么才能睡得更久"])
def test_asking_for_more_sleep_gets_the_matching_question(view, question):
    result = view("P01").send(question)
    assert REASONS["early"].label[0] in result["choices"] or REASONS["early"].label[1] in result["choices"]


def test_one_stretch_is_raised_once_even_if_the_pattern_changes(view):
    own = own_with(nights(*[USUAL] * 8, *[LATE] * 3))
    session = view(own=own)
    assert session.offer().pattern == "late_sleep"
    session.send(NO[1])
    for record in slept(((0, 0), (5, 0)), ((0, 0), (5, 0)), ((0, 0), (5, 0))):
        own.add_all([record])
    session.records_changed()
    assert session.finding() and session.offer() is None


@pytest.mark.parametrize("language", [0, 1])
def test_hardly_any_sleep_points_to_a_doctor_and_gives_no_tips(view, language):
    session = view(own=own_with(slept(*[USUAL_NIGHT] * 8, *[((3, 0), (6, 0))] * 3)))
    found = session.offer()
    spoken = ("Chinese", "English")[language]
    assert not found.tips and ("doctor", "医生")[1 - language] in coaching.offer_text(found, spoken)
    assert coaching.offer_choices(found, spoken) == (coaching.GOT_IT[language],)
    assert "[H" not in coaching.offer_text(found, spoken)  # The card shows plain text, without footnotes.
    answer = session.send(("怎么多睡一点", "How can I get more sleep?")[language])["answer"]
    assert ("doctor", "医生")[1 - language] in answer and "1. " not in answer
    assert "give no tips" in session._agent.coach.runtime_facts() and not session.calls


def test_an_earlier_answer_never_hides_the_doctor_message(view):
    own = own_with(nights(*[USUAL] * 8, *[LATE] * 3))
    session = view(own=own)
    session.send(NO[1])
    own.add_all(slept(*[((3, 0), (6, 0))] * 3))
    session.records_changed()
    assert session.offer() and not session.offer().tips
    session.send(coaching.GOT_IT[1])
    assert session.offer() is None


def test_sensitive_reasons_for_short_nights_get_no_tips(view):
    for said in ("I'm depressed", "i smoke weed", "我抑郁了", "抽大麻"):
        session = view("P05")
        session.send(YES[1])
        answer = session.send(said)["answer"]
        assert "1. " not in answer and session.offer() is None and not session.calls


@pytest.mark.parametrize("question,advice", [
    ("How can my son sleep longer?", True), ("how do I sleep longer with early classes", True), ("How do I stay asleep through the night?", True),
    ("Did I sleep longer this week?", False), ("How can I tell if I slept longer?", False), ("How do I sleep compared with last week?", False)])
def test_how_to_questions_are_not_read_as_questions_about_the_records(question, advice):
    plan = plan_query(question, today=TODAY)
    assert plan.wants_improvement == advice and (plan.task == "health") == advice


# --- the page ------------------------------------------------------------------------
@pytest.mark.parametrize("language,index", [("English", 1), ("中文", 0)])
def test_upload_the_sample_then_the_page_offers_first(view, language, index):
    own = OwnRecords()
    own.add_all(read_file("a.csv", sample_file(TODAY).encode(), today=TODAY).records)
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["own_records"] = own
    app.session_state["ui_language"] = language
    app.run()
    app.session_state["dashboard"].records_changed()
    app.run()
    assert not app.exception
    def press(label):
        next(button for button in app.button if button.label == label).click().run()
        assert not app.exception
    press(YES[index])
    assert not [button for button in app.button if button.label == NO[index]]
    press(REASONS["phone"].label[index])
    press(MORE[index])
    turns = app.session_state["dashboard"].turns
    assert [turn["question"] for turn in turns] == [YES[index], REASONS["phone"].label[index], MORE[index]]
    assert any("4" in message.markdown[0].value for message in app.chat_message if message.name == "assistant" and message.markdown)
