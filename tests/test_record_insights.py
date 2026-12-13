"""Offline end-to-end checks and counterfactual tests for record analysis."""
from datetime import date
import re

import pytest

from sleeplens.agent import ChatSession
from sleeplens.record_insights import association, priority, unusual
from sleeplens.query_policy import plan_query


TODAY = date(2026, 11, 26)
WEEK = dict(profile_id="P01", start_date="2026-11-20", end_date="2026-11-26", compare_previous=False)


class NoModel:
    def complete(self, *args, **kwargs):
        pytest.fail("The requested operation should be computed from the evidence")


@pytest.fixture
def ask(monkeypatch):
    for module in ("agent", "analysis"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: TODAY)
    chat = ChatSession(NoModel())
    def send(question):
        result = chat.ask(question, selected_query=WEEK)
        assert result["status"] == "answered", result["answer"]
        assert not result["citation_check"]["invalid"]
        assert not result["citation_check"]["unavailable"]
        assert not result.get("verified_record_facts")
        return result
    return send


@pytest.mark.parametrize("question,measures", [
    ("Does going to bed later affect my deep sleep?", ("sleep_onset", "deep")),
    ("How does bedtime relate to my deep sleep?", ("sleep_onset", "deep")),
    ("Is there a relationship between my total sleep duration and REM sleep percentage?", ("duration", "rem_share")),
    ("Is there a link between how long I sleep and my REM percentage?", ("duration", "rem_share")),
    ("Are higher REM percentages associated with longer sleep?", ("rem_share", "duration")),
    ("晚睡和深睡占比有什么关系？", ("sleep_onset", "deep_share")),
    ("我的夜醒次数和睡眠时长有关系吗？", ("awakenings", "duration")),
])
def test_uses_matched_nights_instead_of_overall_averages(ask, question, measures):
    result = ask(question)
    insight = result["insight"]
    assert tuple(insight["measures"]) == measures
    assert insight["paired_nights"] == 7
    assert "cause and effect" in result["answer"] or "因果" in result["answer"]


def test_midnight_ties_missing_stage_and_direction():
    rows = [dict(record_date=str(i), sleep_onset="2026-11-01T" + clock, sleep_min=400, deep_sleep_min=v)
            for i, (clock, v) in enumerate([("23:20", 40), ("23:40", 80), ("00:05", 100),
                                            ("00:05", 120), ("00:30", None)])]
    def compare():
        return association(rows, ("sleep_onset", "deep_share"), False)
    answer, trace = compare()
    assert trace["paired_nights"] == 4 and trace["split"] == 2
    assert trace["lower_mean"] == 15 and trace["upper_mean"] == 27.5
    assert trace["spearman_rho"] == pytest.approx(.949)
    assert "higher" in answer
    for row in rows[:4]:
        row["deep_sleep_min"] = 150 - row["deep_sleep_min"]
    assert "lower" in compare()[0] and compare()[1]["spearman_rho"] < 0
    rows.pop(1)
    assert "at least four" in compare()[0]


def test_constant_measures_cannot_establish_a_relationship():
    rows = [dict(record_date=str(i), sleep_min=360+i, night_awakenings=2) for i in range(6)]
    text, detail = association(rows, ("duration", "awakenings"), False)
    assert "undefined" in text and "spearman_rho" not in detail


@pytest.mark.parametrize("question", ["Which aspect of my sleep should I be most concerned about?",
                                      "What is the biggest problem with my sleep?", "我的睡眠最需要注意什么？"])
def test_priority_explains_a_choice_without_duplicate_summary(ask, question):
    result = ask(question)
    assert result["insight"]["focus"] == "timing"
    assert "79" in result["answer"]


def test_priority_and_unusual_night_follow_the_data():
    rows = [dict(record_date=str(i), sleep_min=460, awake_min=5) for i in range(6)]
    assert priority(rows, 30, False)[0] == "steady"
    for r in rows:
        r["sleep_min"] = 350
    assert priority(rows, 30, False)[0] == "short"
    for r in rows:
        r.update(sleep_min=460, awake_min=58)
    assert priority(rows, 30, False)[0] == "broken"
    rows[3]["sleep_min"] = 220
    for i in (3, 1):
        rows[3], rows[i] = rows[i], rows[3]
        for j, row in enumerate(rows):
            row["record_date"] = str(j)
        _, detail = unusual(rows, (), False)
        assert max(detail["scores"], key=detail["scores"].get) == str(i)


def test_outlier_date_and_baseline(ask):
    result = ask("Which night was the most unusual compared with my other nights?")
    assert "2026-11-23" in result["answer"] and "median" in result["answer"]
    assert len(result["insight"]["scores"]) == 7


@pytest.mark.parametrize("question,count", [("Give me three practical suggestions for tonight.", 3),
                                            ("Give me two tips for tonight", 2), ("今晚给我四条睡眠建议", 4)])
def test_actions_do_not_fetch_a_future_night(ask, question, count):
    assert plan_query(question, today=TODAY, selected_query=WEEK).period is None
    result = ask(question)
    assert len(set(result["insight"]["actions"])) == count
    assert len(re.findall(r"^\d+\. ", result["answer"], re.M)) == count
    assert result["query_plan"]["period"][-1] <= TODAY.isoformat()


@pytest.mark.parametrize("question,days", [
    ("Can you create a personalized sleep improvement plan for the next seven days?", 7),
    ("Based on the last 14 days, make me a sleep plan for the next 5 days", 5),
    ("请给我未来三天的睡眠计划", 3)])
def test_day_by_day_schedule(ask, question, days):
    result = ask(question)
    assert result["insight"]["days"] == days
    assert len(re.findall(r"^(?:Day \d+|第\d+天) ", result["answer"], re.M)) == days
    if days == 5:
        assert result["insight"]["valid_nights"] == 14


def test_user_constraints_guide_actions(ask):
    ask("I have trouble falling asleep. What should I do?")
    ask("I don't drink coffee or tea.")
    ask("I also exercise regularly.")
    result = ask("Based on everything I told you, give me some personalized suggestions.")
    assert "difficulty falling asleep" in result["answer"]
    assert "get_up" in result["insight"]["actions"]
    assert not {"coffee", "move"} & set(result["insight"]["actions"])


def test_fatigue_uses_matching_nights_without_claiming_a_cause(ask):
    answer = ask("Why do I still feel tired after sleeping for eight hours?")
    assert len(answer["insight"]["matching_dates"]) == 5
    assert "8 hours" in answer["answer"] and "H1:Quality" in answer["answer"]
