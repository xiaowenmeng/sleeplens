"""Rules, not single questions: every kind of question under every kind of model mistake."""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletionMessage

from sleeplens.agent import ChatSession
from sleeplens.analysis import analyze_sleep
from sleeplens.date_resolution import explicit_period
from sleeplens.judgment import AWAKE_LIMITS, judged_measure, reading_hints
from sleeplens.knowledge import load_knowledge
from sleeplens.llm import ModelError
from sleeplens.query_policy import plan_query
from sleeplens.response_planning import build_response_plan


TODAY = date(2026, 11, 26)  # A Thursday; matches the pinned display window.
WEEK = dict(profile_id="P01", start_date="2026-11-20", end_date="2026-11-26", compare_previous=False)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: TODAY)
    monkeypatch.setattr("sleeplens.analysis.berlin_today", lambda: TODAY)


def say(text):
    return ChatCompletionMessage(role="assistant", content=text)


def call(arguments):
    return ChatCompletionMessage(role="assistant", tool_calls=[{"id": "1", "type": "function", "function": {
        "name": "analyze_sleep", "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}}])


def ask(question, messages=(), selection=WEEK):
    """A scripted model that stops working once its messages run out."""
    messages = list(messages)

    class Client:
        def complete(self, *args, **kwargs):
            if not messages:
                raise ModelError("down")
            return SimpleNamespace(model="offline", usage=None, choices=[SimpleNamespace(message=messages.pop(0), finish_reason="stop")])
    return ChatSession(Client()).ask(question, selected_query=selection)


@pytest.mark.parametrize("question, expected", [
    ("What is my worse night in terms of deep sleep %?”", "lowest"),
    ("What was my worst night in terms of deep sleep percentage?", "lowest"),
    ("哪晚深睡占比最低？", "最低"),
    ("Which night had the highest deep sleep %?", "highest"),
])
def test_rank_stage_share_by_night(monkeypatch, question, expected):
    from sleeplens.data import SleepDataset, SleepProfile, SleepRecord

    pairs = [(70, 481), (92, 458), (82, 456), (72, 339), (71, 402), (70, 454), (87, 474)]
    rows = tuple(SleepRecord("P01", date(2026, 12, day), total, True,
                             deep_sleep_min=deep, light_sleep_min=total - deep - 90, rem_sleep_min=90)
                 for day, (deep, total) in enumerate(pairs, 6))
    dataset = SleepDataset("test", rows, (SleepProfile("P01", 30),))
    monkeypatch.setattr("sleeplens.analysis.current_dataset", lambda: dataset)
    monkeypatch.setattr("sleeplens.agent.berlin_today", lambda: date(2026, 12, 12))
    monkeypatch.setattr("sleeplens.analysis.berlin_today", lambda: date(2026, 12, 12))
    result = ask(question, selection=dict(WEEK, start_date="2026-12-06", end_date="2026-12-12"))
    lead = result["answer"].splitlines()[0]
    day, share = ("2026-12-09", "21.2%") if expected == "highest" else ("2026-12-06", "14.6%")
    assert expected in lead and day in lead and share in lead
    assert result["status"] == "answered" and "people in general" not in result["answer"]


@pytest.mark.parametrize("question, expected", [
    ("Which night had the lowest and highest deep sleep percentage?", ("lowest", "14.4%", "highest", "21.2%")),
    ("哪天深睡占比最低和最高？", ("最低", "14.4%", "最高", "21.2%")),
    ("Which night had the lowest deep sleep % and the highest REM %?", ("lowest deep sleep", "14.4%", "highest REM", "26.0%")),
    ("Top 3 nights by deep sleep %", ("21.2%", "20.0%", "18.3%")),
    ("Bottom 3 REM percentages", ("15.1%", "18.1%", "20.7%")),
    ("深睡占比最低的三晚", ("14.4%", "15.4%", "17.7%")),
    ("Which night had the lowest deep sleep ratio? Was that normal?", ("14.4%", "typical share")),
])
def test_compound_stage_answers_precede_the_table(question, expected):
    result = ask(question)
    lead = result["answer"].split("|")[0]
    assert result["status"] == "answered"
    for phrase in expected:
        assert phrase in lead
        lead = lead.split(phrase, 1)[1]


def test_stage_ranking_includes_exact_ties_only():
    from sleeplens.reply_policy import ranked_stage_facts
    rows = [dict(stage="Deep sleep", waking_date=str(day), stage_minutes=60,
                 sleep_minutes=total, percentage=15.0) for day, total in enumerate([399, 400, 400])]
    _, selected = ranked_stage_facts(rows, [("deep", "lowest", 1)], "English")
    assert selected == rows[1:]


QUESTIONS = {
    "Switch to P03 for yesterday only, give duration and awakenings.": ("P03", "2026-11-26"),
    "How long did P02 sleep on November 24?": ("P02", "2026-11-24"), "P03昨晚几点睡着，醒了几次？": ("P03", "2026-11-26"),
    "Show P01's REM minutes for last night": ("P01", "2026-11-26"), "What was P03's average sleep this week?": ("P03", "2026-11-20"),
    "Did P03 sleep more than last week?": ("P03", "2026-11-20"), "What was P02's shortest night this week?": ("P02", "2026-11-20"),
    "List P01's deep sleep night by night this week": ("P01", "2026-11-20"), "P02昨晚的深睡占比是多少？": ("P02", "2026-11-26"),
    "When did I wake up on 2026-11-23?": ("P01", "2026-11-23"), "How did P03 sleep on Monday?": ("P03", "2026-11-23"),
    "How long did P03 sleep two days ago?": ("P03", "2026-11-24"), "这周平均睡多久？": ("P01", "2026-11-20"),
}


def mistakes(question):
    plan = build_response_plan(question, plan_query(question, today=TODAY, selected_query=WEEK), WEEK)
    start, end = plan["period"]
    right = dict(profile_id=plan["profile_id"], start_date=start, end_date=end, compare_previous="comparison" in plan["metrics"])
    summary, refusal = say("{{sleep_summary}}"), "I can't access that record."
    return {
        "none": [call(right), summary],
        "wrong date": [call({**right, "start_date": "2026-11-18", "end_date": "2026-11-18", "compare_previous": False}), summary],
        "wrong profile": [call({**right, "profile_id": "P02" if right["profile_id"] != "P02" else "P01"}), summary],
        "unknown profile": [call({**right, "profile_id": "Person 3"}), summary],
        "unsupported range": [call({**right, "start_date": "2026-11-15"}), summary],
        "wrong comparison": [call({**right, "compare_previous": not right["compare_previous"]}), summary],
        "missing argument": [call({key: value for key, value in right.items() if key != "compare_previous"}), summary],
        "broken arguments": [call('{"profile_id":'), summary, summary],
        "invalid plan": [call({**right, "response_plan": {"intent": "lookup", "metrics": ["nonsense"], "evidence": ["records"], "answer_format": "short"}})] * 3,
        "answers without looking": [say("You slept well."), summary, summary],
        "refuses": [say(refusal), say(refusal), say(refusal)],
        "invents a number": [call(right), say("You slept 999 minutes."), say("You slept 999 minutes.")],
        "empty reply": [call(right), say("")],
        "service down": [],
        "service fails after the lookup": [call(right)],
    }


@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("mistake", list(mistakes("这周平均睡多久？")))
def test_the_right_data_arrives_whatever_the_model_does(question, mistake):
    profile, start = QUESTIONS[question]
    result = ask(question, mistakes(question)[mistake])
    records = [event["result"] for event in result["tool_events"] if event["result"] and event["result"].get("current")]
    assert records and records[-1]["profile_id"] == profile and records[-1]["period"]["start_date"] == start
    shown = result["answer"] + result.get("verified_record_facts", "")
    assert any(character.isdigit() for character in shown.replace(profile, "").replace("2026", "")) and "999" not in shown
    assert "can't look up that profile" not in shown and "didn't manage to finish" not in shown


JUDGMENTS = {
    "duration": ("Did P03 sleep long enough on November 23?", "P03在11月23日睡得够吗？"),
    "awakenings": ("Did P03 wake up too often on November 23?", "P03在11月23日醒的次数正常吗？"),
    "awake": ("Was P03 awake too long on November 23?", "P03在11月23日清醒时间是不是太长？"),
    "sleep_onset": ("Did P03 fall asleep too late on November 23?", "P03在11月23日入睡是不是太晚？"),
    "wake_time": ("Was P03's wake-up time normal on November 23?", "P03在11月23日醒来时间正常吗？"),
    "deep": ("Was P03's deep sleep percentage normal on November 23?", "P03在11月23日的深睡占比正常吗？"),
    "rem": ("Was P03's REM too low on November 23?", "P03在11月23日的REM占比是不是太低？"),
    "light": ("Was P03's light sleep too high on November 23?", "P03在11月23日的浅睡占比正常吗？"),
}
OPENINGS = ("That's", "That looks", "For P03", "这", "有点短", "比一般人", "对P03", "深睡占比", "REM占比")


@pytest.mark.parametrize("measure, question", [(m, q) for m, questions in JUDGMENTS.items() for q in questions])
def test_every_judgment_follows_the_same_order_with_the_service_down(measure, question):
    result = ask(question)
    answer = result["answer"]
    assert result["status"] == "answered" and answer.startswith(OPENINGS)  # Verdict first.
    assert "13" in answer  # Compared with the other 13 nights.
    assert "P03" in answer and "你" not in answer and not {"you", "your"} & set(answer.lower().replace(",", " ").split())
    assert result["citation_check"]["references"] and not result["citation_check"]["unavailable"] and not result["citation_check"]["invalid"]
    assert "enough evidence" not in answer and "依据不足" not in answer and "足够依据" not in answer
    assert not any(word in answer for word in ("abnormal", "insomnia", "异常", "失眠"))


@pytest.mark.parametrize("question", ["Do I wake up too much?", "Am I getting enough sleep?", "我睡够了吗？", "我这周入睡是不是太晚？"])
def test_weekly_judgments_lead_with_something_useful(question):
    answer = ask(question)["answer"]
    assert "enough evidence" not in answer and "足够依据" not in answer and "[H" in answer


@pytest.mark.parametrize("question", [
    "Did I sleep well last night?", "Why was I awake so long last night?", "How can I stop waking up too early?",
    "Is 6 hours of sleep enough?", "How long did P03 sleep last night?", "Is P01's sleep quality normal?",
])
def test_broader_questions_stay_with_the_model(question):
    assert judged_measure(question, plan_query(question, today=TODAY, selected_query=WEEK)) is None


def test_awake_limits_match_the_cited_passage():
    passage = next(r["text"] for r in load_knowledge().references if r["citation_id"] == "H12:AwakeTime")
    for age, limit in AWAKE_LIMITS:
        assert f"{limit} at {age}" in passage or f"{limit} minutes a night at age {age}" in passage


def test_the_model_gets_the_same_readings_without_extra_numbers():
    hints, cited = reading_hints(analyze_sleep("P03", "2026-11-23", "2026-11-23", False))
    assert set(hints) == {"deep", "rem", "light", "duration", "awakenings", "awake", "sleep_onset", "wake_time"}
    assert hints["light"]["compared_with_healthy_adults"] == "no reference available"
    assert not any(character.isdigit() for character in json.dumps(hints)) and "H12:StageShares" in cited


@pytest.mark.parametrize("question, waking", [
    ("on Monday", "2026-11-23"), ("Monday night", "2026-11-24"), ("on Thursday", "2026-11-26"), ("two days ago", "2026-11-24"),
    ("2 nights ago", "2026-11-25"), ("周一睡得怎么样", "2026-11-23"), ("上周五睡了多久", "2026-11-20"), ("三天前", "2026-11-23"),
])
def test_weekdays_and_days_ago_resolve_to_one_night(question, waking):
    assert explicit_period(question, today=TODAY)[0] == (waking, waking)


@pytest.mark.parametrize("question", ["Monday to Friday", "周一到周五平均", "每周一", "Mondays are hard", "the sun woke me", "I woke 3 times"])
def test_ranges_and_lookalikes_are_not_one_night(question):
    assert explicit_period(question, today=TODAY)[0] is None
