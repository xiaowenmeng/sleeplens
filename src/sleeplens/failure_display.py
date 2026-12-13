"""Render scoped evidence with current-lookup priority and valid history reuse."""

from dataclasses import replace
from copy import deepcopy
from datetime import date, timedelta
import re

from sleeplens import analysis, judgment, limits, stage_reference
from sleeplens.query_policy import requested_detail_metrics
from sleeplens.presentation import comparison_answer, render_facts
from sleeplens.relevance import cause_reply, overview_reply
from sleeplens.reply_policy import (
    message, policy_trace, record_issue, unanswered_key, stage_facts, stage_question,
    stage_values, unavailable_period_reply, field_labels,
    stage_response_scope, stage_limitation, comparison_available,
    stage_record_gap,
    stage_display_values, stage_rankings, ranked_stage_facts, STAGES, application_judgment,
)


def period_limit_text(output, language):
    today = date.fromisoformat(output["as_of_date"])
    period = output.get("period") or {}
    return unavailable_period_reply((period.get("start_date"), period.get("end_date")), today, language)


def expected_record_scope(plan, selection):
    profile = plan.profile_id or selection.get("profile_id")
    period = plan.period or ((selection.get("start_date"), selection.get("end_date")) if selection else None)
    comparison = plan.compare_previous
    if comparison is None and "comparison" in plan.metrics:
        comparison = True
    if period and (period[0] == period[1]
                   or (date.fromisoformat(period[1]) - date.fromisoformat(period[0])).days == 13):
        comparison = False  # Single nights and two-week windows are not compared.
    return {"profile_id": profile, "period": list(period) if period else None, "compare_previous": comparison}


def scoped_record(output, plan, selection):
    """Reuse only a usable matching scope; a failed lookup is never evidence."""
    expected = expected_record_scope(plan, selection)
    period = expected["period"]
    if (plan.task not in {"records", "combined"} or not output or not output.get("current")
            or output.get("status") not in {"ok", "partial_data", "no_data"}
            or not period or output.get("profile_id") != expected["profile_id"]
            or output.get("period") != {"start_date": period[0], "end_date": period[1]}):
        return None
    if expected["compare_previous"] is True:
        start = date.fromisoformat(period[0])
        prior = {"start_date": (start-timedelta(days=7)).isoformat(), "end_date": (start-timedelta(days=1)).isoformat()}
        if not output.get("previous") or output.get("previous_period") != prior:
            return None
    if expected["compare_previous"] is False and output.get("previous_period"):
        output = deepcopy(output)
        output.update(previous=None, previous_period=None, difference_min=None, comparison_state="not_requested")
        output["daily_records"]["previous"] = None
    return output


def stage_assessment_reply(plan, language, *, record=None, lookup=None, selection=None, today=None):
    """Compatibility entry for the centralized stage and data reply policy."""
    if not stage_question(plan):
        return None
    period = expected_record_scope(plan, selection or {})["period"] if plan.task == "combined" else plan.period
    if today is None and lookup and lookup.get("as_of_date"):
        today = date.fromisoformat(lookup["as_of_date"])
    if not record and period and today and date.fromisoformat(period[1]) > today:
        return unavailable_period_reply(period, today, language)
    issue = record_issue(record, lookup, plan, language)
    values = stage_values(plan, record, language)[0] if record else []
    facts = stage_facts(values, language, as_of=(record or {}).get("as_of_date"), subject=plan.subject)
    if issue:
        return "\n\n".join(part for part in (facts, issue[2]) if part)
    if not record and not plan.knowledge_only:
        return message("unqueried", language)
    limitation = stage_limitation(language, can_compare=bool(record and comparison_available(record)))
    return "\n\n".join(part for part in (facts, limitation) if part)


MIN_OTHER_NIGHTS = 5


def own_night_comparison(values, record, language, *, subject=None, judged=None):
    """Place one night's stage share among the person's other recent nights.

    This describes the person's own records, never a medical range. ``judged`` is
    the result against the published range, when there is one, so that the two
    sentences read naturally together.
    Returns (sentence, calculation) or None when there is too little to compare.
    """
    if len(values) != 1 or "–" in values[0]["waking_date"]:
        return None
    night, available = values[0], record.get("available_period") or {}
    try:
        end = date.fromisoformat(available["end_date"])
        window = analysis.analyze_sleep(record["profile_id"], (end - timedelta(days=13)).isoformat(), end.isoformat(), False,
                                        today=date.fromisoformat(record["as_of_date"]))
    except (KeyError, TypeError, ValueError):
        return None
    if window.get("status") not in {"ok", "partial_data"}:
        return None
    field = next((key for metric, key, cn, en in STAGES if night["stage"] in {cn, en}), None)
    rows = [row for row in window["daily_records"]["current"] if row["record_date"] != night["waking_date"]
            and row.get("sleep_valid") and row.get(field) is not None and row.get("sleep_min")]
    if field is None or len(rows) < MIN_OTHER_NIGHTS:
        return None
    others = sorted(row[field] / row["sleep_min"] * 100 for row in rows)
    share = night["percentage"]
    below = sum(other < share for other in others) / len(others)
    position = "low" if below <= .2 else "high" if below >= .8 else "usual"
    low, high, count = others[0], others[-1], len(others)
    agrees = judged == {"usual": "typical"}.get(position, position)
    if language == "Chinese":
        place = {"low": "偏低", "high": "偏高", "usual": "跟平时差不多"}[position]
        lead = "" if judged is None or agrees else "不过"
        text = f"{lead}跟{subject or '你'}自己比，这晚{'也' if agrees else ''}{place}：最近另外{count}晚在{low:.1f}%到{high:.1f}%之间。"
    else:
        place = {"low": "on the low side", "high": "on the high side", "usual": "a fairly usual night"}[position]
        text = (f"It's {'also ' if agrees else ''}{place} for {subject or 'you'}{'' if judged is None or agrees else ', though'}: "
                f"the other {count} recent nights ranged from {low:.1f}% to {high:.1f}%.")
    return text, {"stage": night["stage"], "other_nights": count, "lowest_percentage": round(low, 1),
                  "highest_percentage": round(high, 1), "position": position}


def stage_assessment(values, record, plan, language):
    """Answer "is this share normal?": verdict, value, published range, own nights.

    Returns (text, citations, own-night calculation), or None when no published
    range applies (light sleep, or an age the source does not cover).
    """
    metric_of = {label: metric for metric, _, cn, en in STAGES for label in (cn, en)}
    age, zh, gap = record.get("profile_age"), language == "Chinese", "" if language == "Chinese" else " "
    places = [(value, metric_of[value["stage"]],
               stage_reference.position(metric_of[value["stage"]], value["percentage"], age)) for value in values]
    judged = [item for item in places if item[2]]
    if not judged:
        return None
    facts = stage_facts(values, language, as_of=record.get("as_of_date"), subject=plan.subject)
    single_period = len({value["waking_date"] for value in values}) == 1
    one_night = single_period and "–" not in values[0]["waking_date"]
    citations, personal, lines = [stage_reference.CITATION], None, []
    if len(values) == 1:
        (value, metric, place), = judged
        personal = own_night_comparison(values, record, language, subject=plan.subject, judged=place)
        lines = [stage_reference.verdict(metric, place, language), facts, stage_reference.reference_sentence(metric, language)]
        if personal:
            lines.append(personal[0])
    else:
        metrics = list(dict.fromkeys(metric for _, metric, _ in judged))
        if single_period and len(metrics) == 2 and all(place == "typical" for _, _, place in judged):
            (a, b), (c, d) = stage_reference.RANGES["deep"], stage_reference.RANGES["rem"]
            lines.append(f"深睡和REM都挺常见的：在睡眠实验室的研究里，健康成年人的深睡大多在{a}%到{b}%之间，REM大多在{c}%到{d}%之间。[{stage_reference.CITATION}]" if zh else
                         f"Deep and REM sleep both look typical. In sleep-lab studies, most healthy adults get about {a}% to {b}% deep sleep and {c}% to {d}% REM.[{stage_reference.CITATION}]")
            metrics = []
        for metric in metrics:
            own = [place for _, name, place in judged if name == metric]
            label = ({"deep": "深睡", "rem": "REM"} if zh else {"deep": "Deep sleep", "rem": "REM sleep"})[metric]
            low, high = stage_reference.RANGES[metric]
            inside = own.count("typical")
            if single_period:
                state = ({"typical": "挺常见的", "low": "比一般人低一些", "high": "比一般人高一些"} if zh else
                         {"typical": "looks typical", "low": "is lower than most people get", "high": "is higher than most people get"})[own[0]]
            else:
                state = f"{len(own)}晚里有{inside}晚在常见范围内" if zh else f"is in the typical range on {inside} of {len(own)} nights"
            lines.append(f"{label}{state}，健康成年人大多在{low}%到{high}%之间。[{stage_reference.CITATION}]" if zh else
                         f"{label} {state}: most healthy adults fall between about {low}% and {high}% in sleep-lab studies.[{stage_reference.CITATION}]")
        if any(metric == "light" for _, metric, _ in places):
            lines.append("浅睡我没有可靠的参考范围，就不评价了。" if zh else "I don't have a reliable range for light sleep, so I'll leave that one.")
    note, source = stage_reference.closing([place for _, _, place in judged], plan.subject, language, one_night=one_night)
    citations.append(source)
    text = gap.join(lines + [note])
    return (facts + "\n\n" + text if len(values) > 1 else text), citations, personal and personal[1]


def overview_facts(output, plan, language):
    """Keep a failed broad interpretation's record recap readable and scoped."""
    zh = language == "Chinese"
    lines = (["| 日期 | 有效记录 | 平均睡眠 |", "| --- | --- | --- |"] if zh else
             ["| Dates | Recorded nights | Mean sleep |", "| --- | --- | --- |"])
    for scope, period_key in (("current", "period"), ("previous", "previous_period")):
        stats, period = output.get(scope), output.get(period_key)
        if not stats or not period:
            continue
        value = stats["mean_sleep_min"]
        mean = (f"{value:.1f}" + ("分钟" if zh else " min")) if value is not None else ("无记录" if zh else "Unavailable")
        lines.append(f"| {period['start_date']}–{period['end_date']} | {stats['valid_nights']}/{stats['expected_nights']} | {mean} |")
    if output.get("previous"):
        lines.append("\n" + comparison_answer(output, language, subject=plan.subject))
    details = [("sleep_onset", "mean_sleep_onset", "入睡时刻", "Sleep onset", "", ""),
               ("wake_time", "mean_wake_time", "最终醒来", "Final wake-up", "", ""),
               ("awakenings", "mean_night_awakenings", "夜醒次数", "Awakenings", "次", " / night"),
               ("awake", "mean_awake_min", "中途清醒", "Awake time", "分钟", " min"),
               ("deep", "mean_deep_sleep_min", "深睡", "Deep sleep", "分钟", " min"),
               ("light", "mean_light_sleep_min", "浅睡", "Light sleep", "分钟", " min"),
               ("rem", "mean_rem_sleep_min", "REM", "REM", "分钟", " min")]
    metrics = set(plan.metrics)
    if "stages" in metrics:
        metrics.update(("deep", "light", "rem"))
    selected = [item for item in details if item[0] in metrics and output["current"].get(item[1]) is not None]
    if selected:
        lines += (["\n| 所选期间的详细指标 | 每晚平均 |", "| --- | --- |"] if zh else
                  ["\n| Selected period details | Nightly mean |", "| --- | --- |"])
        for _, key, cn, en, cn_unit, en_unit in selected:
            value = output["current"][key]
            formatted = value if isinstance(value, str) else f"{value:.1f}"
            lines.append(f"| {cn if zh else en} | {formatted}{cn_unit if zh else en_unit} |")
        count, staged = output["current"].get("detail_nights", 0), analysis.stage_nights(output["current"])
        if count != output["current"]["valid_nights"]:
            lines.append(f"\n详细指标依据{count}晚记录。" if zh else f"\nDetail means use {count} nights.")
        if staged != count and metrics & {"deep", "light", "rem"}:
            lines.append(f"\n睡眠阶段依据{staged}晚记录。" if zh else f"\nSleep stage means use {staged} nights.")
    elif metrics.intersection(item[0] for item in details):
        lines.append("\n这些日期没有可用的详细指标记录。" if zh else "\nDetailed metrics are unavailable for these dates.")
    return "\n".join(lines)


def add_verified_fallback(result, plan, *, health_available, history_record=None, today=None):
    language = result["answer_language"]
    zh = language == "Chinese"
    lookups = [event["result"] for event in result["tool_events"]
               if event["tool"] == "analyze_sleep" and isinstance(event.get("result"), dict)]
    raw = lookups[-1] if lookups else history_record
    selection = result.get("selected_query") or {}
    latest = scoped_record(raw, plan, selection)
    result["record_context"] = {
        "source": "current_tool" if lookups else "history" if history_record else "none",
        "status": raw.get("status") if raw else None,
        "scope_matches": latest is not None,
        "scope": expected_record_scope(plan, selection),
    }
    availability = {"state": "not_queried", "message": None}
    if raw and latest is None:
        availability["state"] = ("lookup_failed" if lookups and raw.get("status") not in {"ok", "partial_data", "no_data"}
                                 else "scope_unavailable")
    if latest:
        stats = latest["current"]
        # Stages are optional in self-entered nights; only mention them when asked.
        asks_stages = bool(set(plan.metrics) & {"deep", "light", "rem", "stages"})
        if stats["valid_nights"] == 0:
            availability.update(state="no_records", message=(
                "这些日期没有可用的睡眠记录，所以这部分没法解读。" if zh else
                "No usable sleep records are available for these dates."))
        elif any((analysis.stage_nights(s) if asks_stages else s.get("detail_nights", 0)) < s["valid_nights"]
                 for s in (latest["current"], latest.get("previous")) if s):
            order = ("sleep_onset", "wake_time", "night_awakenings", "awake_min", "deep_sleep_min", "light_sleep_min", "rem_sleep_min")
            missing = [name for name in order if any(row.get("sleep_valid") and row.get(name) is None
                       for rows in (latest.get("daily_records") or {}).values() for row in rows or [])]
            labels = ("、" if zh else ", ").join(field_labels(missing, language)) or ("详细指标" if zh else "detailed metrics")
            availability.update(state="missing_details", message=(
                f"有些记录缺少{labels}，下面只用了已有的部分。" if zh else
                f"Some records are missing {labels}; this answer uses what's there."))
        elif any(s["valid_nights"] < s["expected_nights"]
                 for s in (latest["current"], latest.get("previous")) if s):
            availability.update(state="partial_records", message=(
                "有几晚没有记录，下面只说有记录的晚上。" if zh else
                "A few nights have no record, so this only covers the ones that do."))
        else:
            availability["state"] = "available"
    result["record_availability"] = availability
    if result.get("insight") or result["answer_validation"].get("status") in limits.LIMIT_STATUSES:
        return
    issue = record_issue(latest, raw if lookups else None, plan, language)
    if result.get("error"):
        result["recovered_error"] = dict(result["error"])  # Outages stay visible in logs.
    measure = application_judgment(result["question"], plan)
    if measure and latest and latest["current"]["valid_nights"]:
        assessed = judgment.assess(measure, latest, language, subject=plan.subject)
        if assessed:
            result.update(status="answered", answer=assessed[0], error=None, application_citations=assessed[1])
            if assessed[2]:
                result["own_night_comparison"] = assessed[2]
        else:
            facts = render_facts(latest, replace(plan, metrics=({"duration": "mean"}.get(measure, measure),)), language)
            result.update(status="answered", error=None, answer=facts + ("" if zh else " ") + message("stage_limit", language))
        result.pop("verified_record_facts", None)
        result["answer_validation"]["fallback"] = "measure_judgment"
        result["reply_policy"] = policy_trace("record_answer", "measure_judgment")
        return
    scope = stage_response_scope(result["question"], plan)
    # Compose known calculations and the requested judgment as separate parts.
    # Model prose about the same unresolved judgment has no continuation slot.
    if scope and latest:
        focused = replace(plan, metrics=scope.metrics)
        issue = record_issue(latest, raw if lookups else None, focused, language)
        values, _, _ = stage_values(focused, latest, language)
        ranks = stage_rankings(result["question"])
        lead = ""
        if ranks and values and not issue:
            lead, selected = ranked_stage_facts(values, ranks, language)
        elif not ranks:
            values = stage_display_values(values, result["question"])
        facts = stage_facts(values, language, as_of=latest.get("as_of_date"), subject=plan.subject)
        if issue:
            notice = issue[2]
            if issue[1] in {"no_records", "unavailable_record"}:
                notice = stage_record_gap(latest, scope.metrics, language, issue[1])
            tail = notice
            category, reason = issue[:2]
        else:
            targets = selected if lead else values
            assessed = stage_assessment(targets, latest, plan, language) if scope.intent == "assessment" else None
            if scope.intent == "assessment" and not assessed and not ranks and set(scope.metrics) == {"light"}:
                assessed = judgment.assess("light", latest, language, subject=plan.subject)
            personal = own_night_comparison(targets, latest, language, subject=plan.subject) if scope.intent == "assessment" and not assessed else None
            tail = ("" if scope.intent != "assessment" else
                    message("stage_limit", language) + ("" if zh else " ") + personal[0] if personal else
                    stage_limitation(language, can_compare=comparison_available(latest)))
            if personal:
                result["own_night_comparison"] = personal[1]
            category, reason = ("knowledge_insufficient", "stage_normality") if tail else ("record_answer", "stage_lookup")
            if assessed:
                facts, tail = "", assessed[0]
                category, reason = "record_answer", "stage_typical_range"
                result["application_citations"] = assessed[1]
                if assessed[2]:
                    result["own_night_comparison"] = assessed[2]
        counted = {day for value in values for day in value.get("contributing_dates", [value["waking_date"]])}
        valid_nights = latest["current"]["valid_nights"]
        if values and latest["current"]["expected_nights"] > 1 and len(counted) < valid_nights:
            tail += ("" if not tail or zh else " ") + (f"有记录的{valid_nights}晚里，只有{len(counted)}晚填了睡眠阶段，其余的没算进去。" if zh else
                     f"Only {len(counted)} of the {valid_nights} recorded nights include sleep stages; the rest aren't counted.")
        base = ((facts + (" " if not zh else "") + tail) if facts and tail and "|" not in facts else
                "\n\n".join(part for part in (facts, tail) if part))
        parts = [part for part in (lead, base, result.get("independent_stage_answer")) if part]
        extra_metrics = tuple(m for m in requested_detail_metrics(result["question"]) if m in {"sleep_onset", "wake_time", "awakenings", "awake"})
        if extra_metrics:
            parts.append(render_facts(latest, replace(plan, metrics=extra_metrics), language))
        result["answer"] = "\n\n".join(parts)
        result["calculations"] = values
        result["stage_response"] = {"intent": scope.intent, "metrics": list(scope.metrics)}
        result.pop("verified_record_facts", None)
        if (not latest["current"]["valid_nights"] and plan.compare_previous is True
                and (latest.get("previous") or {}).get("valid_nights")):
            previous_values = stage_values(focused, {"daily_records": {"current": latest["daily_records"]["previous"]}}, language)[0]
            if previous_values:
                result["verified_record_facts"] = ("前一周是有记录的：\n\n" if zh else "The week before does have records:\n\n") + stage_facts(previous_values, language, subject=plan.subject)
                result["calculations"] += previous_values
        result["answer_validation"]["fallback"] = "stage_assessment" if scope.intent == "assessment" else "stage_lookup"
        result["reply_policy"] = policy_trace(category, reason, partial=bool(tail and values and reason != "stage_typical_range"))
        if values and not scope.independent_question:
            result["status"] = "answered"
        return
    failed = result["status"] != "answered"
    if (not failed and plain_lookup(plan) and latest and latest["current"]["valid_nights"] and lookups
            and not re.search(r"\d|[一二两三四五六七八九十]|\b(?:once|twice|one|two|three|four|five|six|seven|eight|nine|ten|no|none|never|zero)\b|没有", result["answer"], re.I)):
        failed = True  # The records were found, but the reply contains none of them.
    if not failed and latest and latest["current"]["valid_nights"] and lookups and _FALSE_NO_ACCESS.search(result["answer"]) and not re.search(r"\d", result["answer"]):
        failed = True  # "I can't access that record" is untrue: it was just fetched.
    partial = result["answer_validation"].get("status") == "partial"
    record_missing = result.get("record_part_missing")
    searches = [e.get("result") or {} for e in result["tool_events"] if e["tool"] == "search_sleep_knowledge"]
    requested_health = plan.task in {"health", "combined"} and (
        plan.wants_improvement or plan.causality_question or plan.wants_analysis or stage_question(plan))
    explicit_gap = re.search(r"(?:无法|不能|还没有|没有|缺少|不足).{0,25}(?:判断|解释|原因|建议|依据|确定)|"
                             r"\b(?:cannot|can't|could not|couldn't|no evidence|insufficient)\b", result["answer"], re.I)
    health_gap = (not failed and requested_health and searches and not health_available and not explicit_gap
                  and any(s.get("status") in {"no_results", "tool_error"} for s in searches))
    if health_gap:
        partial = True
        result["answer_validation"]["status"] = "partial"
    if not failed and not partial and not record_missing and not issue:
        return
    # Input/scope clarification already has a specific, safe response. Do not
    # replace it with a service or knowledge failure.
    code = (result.get("error") or {}).get("code")
    if code in {"invalid_question", "invalid_fixture_flag", "date_clarification"}:
        return
    prior_facts = ""
    if latest and not latest["current"]["valid_nights"] and (latest.get("previous") or {}).get("valid_nights"):
        prior = deepcopy(latest)
        prior.update(period=latest["previous_period"], current=latest["previous"], previous=None, previous_period=None,
                     difference_min=None, comparison_state="not_requested")
        prior["daily_records"] = {"current": latest["daily_records"]["previous"], "previous": None}
        prior_plan = replace(plan, compare_previous=False, metrics=tuple(m for m in plan.metrics if m != "comparison"))
        prior_facts = (stage_facts(stage_values(prior_plan, prior, language)[0], language, subject=plan.subject) if stage_question(plan) else
                       render_facts(prior, prior_plan, language))
        if prior_facts:
            result["verified_record_facts"] = ("前一周是有记录的：\n\n" if zh else "The week before does have records:\n\n") + prior_facts
    if stage_question(plan) and (failed or partial or issue):
        reply = stage_assessment_reply(plan, language, record=latest, lookup=raw if lookups else None,
                                       selection=selection, today=today)
        if reply:
            values = stage_values(plan, latest, language)[0] if latest else []
            supported = result.get("independent_stage_answer", "")
            if supported and result.get("record_failure_notice"):
                supported = supported.removeprefix(result["record_failure_notice"]).strip()
            result["calculations"] = values
            if issue:
                category, reason = issue[:2]
            elif code:
                category, reason = "tool_failure", unanswered_key(code)
                if not latest:
                    reply = message(reason, language)
            elif not latest and not plan.knowledge_only:
                category, reason = "data_missing", "record_not_obtained"
            else:
                category, reason = "knowledge_insufficient", "stage_normality"
            result["answer"] = reply + ("\n\n" + supported if supported else "")
            if not prior_facts:
                result.pop("verified_record_facts", None)
            result["answer_validation"]["fallback"] = "stage_assessment"
            result["reply_policy"] = policy_trace(category, reason, partial=bool(values or supported or prior_facts))
            return
    # A successful local lookup is independent of the quality of model prose.
    if latest and latest["current"]["valid_nights"] and (failed or record_missing or (issue and issue[1] in {"missing_fields", "invalid_fields"})):
        metrics = plan.metrics
        if plan.wants_improvement and plan.compare_previous is True and "comparison" not in metrics:
            metrics += ("comparison",)
        if "mean" in metrics and "coverage" not in metrics:
            metrics += ("coverage",)
        if plan.sleep_overview and latest["period"]["start_date"] != latest["period"]["end_date"] and "daily" not in metrics:
            result["verified_record_facts"] = overview_facts(latest, plan, language)
        else:
            result["verified_record_facts"] = render_facts(latest, replace(plan, metrics=metrics), language)
        result["answer_validation"]["fallback"] = "verified_current_records"
        if plain_lookup(plan) and not issue:
            # The question was only for data, and here it is. An apology for the
            # model's wording would make a complete answer look like a failure.
            result.update(status="answered", answer=result.pop("verified_record_facts"), error=None)
            result["reply_policy"] = policy_trace("record_answer", "application_lookup")
            return
    if issue:
        category, reason, notice = issue
        if not failed and record_missing:
            if not prior_facts:
                result["verified_record_facts"] = notice
            result["reply_policy"] = policy_trace(category, reason, partial=True)
            return
        if not failed and result.get("record_failure_notice"):
            # accept() already prepended this notice to checked health content.
            pass
        elif not failed and re_has_health_citation(result["answer"]):
            result["answer"] = notice + "\n\n" + result["answer"]
        else:
            result["answer"] = notice
        if latest and not latest["current"]["valid_nights"]:
            result["answer_validation"]["fallback"] = "no_current_records"
        result["reply_policy"] = policy_trace(category, reason, partial=not failed or bool(result.get("verified_record_facts")))
        return
    if not failed:
        # Retain revalidated paragraphs; explain the omitted health conclusion.
        # Advice that survived the checks is an answer; "I can't offer advice" after it would contradict it.
        # The same goes for "I can't say what these records mean" after a sourced explanation.
        explained = not health_gap and not plan.causality_question and re_has_health_citation(result["answer"])
        if partial and plan.task in {"health", "combined"} and not plan.wants_improvement and not explained:
            knowledge_error = health_gap and any(s.get("status") == "tool_error" for s in searches)
            key = ("knowledge_read_failure" if knowledge_error else "cause_limit" if plan.causality_question else "interpretation_limit")
            result["answer"] += "\n\n" + message(key, language)
            result["reply_policy"] = policy_trace("tool_failure" if knowledge_error else "knowledge_insufficient", key, partial=True)
        return
    if latest and latest["current"]["valid_nights"] and (plan.causality_question or plan.sleep_overview or (
            plan.task == "combined" and not plan.wants_improvement and not plan.personal_assessment and "comparison" not in plan.metrics and "extrema" not in plan.metrics)):
        # The model's answer failed, but the question still deserves an answer
        # rather than an apology or a list of data.
        named = not plan.causality_question and set(plan.metrics) & {"deep", "light", "rem", "stages", "sleep_onset", "wake_time", "awakenings", "awake"}
        if named and result.get("verified_record_facts") and not issue:
            # "How was my deep sleep?" is about that measure, not the whole night.
            result.update(status="answered", answer=render_facts(latest, plan, language), error=None)
            result.pop("verified_record_facts")
            result["reply_policy"] = policy_trace("record_answer", "application_lookup")
            return
        written = (cause_reply(result["question"], latest, language, subject=plan.subject) if plan.causality_question else
                   overview_reply(latest, language, subject=plan.subject, caveat=True))
        if written and not issue:
            result.update(status="answered", answer=written[0], error=None, application_citations=written[1])
            if plan.causality_question or latest["period"]["start_date"] == latest["period"]["end_date"]:
                result.pop("verified_record_facts", None)  # A week keeps its table.
            result["answer_validation"]["fallback"] = "application_cause" if plan.causality_question else "application_overview"
            result["reply_policy"] = policy_trace("record_answer", result["answer_validation"]["fallback"])
            return
    if "extrema" in plan.metrics and result.get("verified_record_facts") and not plan.wants_improvement and not plan.personal_assessment:
        # "Which night was shortest?" is settled by naming the night.
        result.update(status="answered", answer=result.pop("verified_record_facts"), error=None)
        result["reply_policy"] = policy_trace("record_answer", "application_lookup")
        return
    if code:
        key = ("knowledge_read_failure" if code in {"skill_unavailable", "knowledge_unavailable"} else
               "answer_unavailable" if result.get("verified_record_facts") else
               unanswered_key(code, off_topic=limits.off_topic(result["question"], plan)))
        result["answer"] = message(key, language)
        result["reply_policy"] = policy_trace("out_of_scope" if key == "unclear_or_outside" else "tool_failure", key, partial=bool(result.get("verified_record_facts")))
    else:
        record_only = plan.task == "records" and not plan.wants_analysis and not plan.wants_improvement
        key = ("answer_unavailable" if record_only else "advice_limit" if plan.wants_improvement else "interpretation_limit") if result.get("verified_record_facts") else "knowledge_insufficient"
        result["answer"] = message(key, language)
        result["reply_policy"] = policy_trace("tool_failure" if key == "answer_unavailable" else "knowledge_insufficient",
                                             "answer_unavailable" if key == "answer_unavailable" else None,
                                             partial=bool(result.get("verified_record_facts")))


_FALSE_NO_ACCESS = re.compile(
    r"\b(?:can't|cannot|unable to|couldn't|don't have|do not have)\b.{0,20}\b(?:access|see|view|find|retrieve|open|any)\b.{0,30}\b(?:records?|data|that|night|information)\b|"
    r"(?:无法|不能|没法|没有办法|没能).{0,6}(?:访问|读取|查看|找到|取得|获取|看到).{0,12}(?:记录|数据)", re.I)


def plain_lookup(plan):
    """The user asked for values only: no reason, judgment or advice."""
    return (plan.task == "records" and not plan.wants_analysis and not plan.wants_improvement
            and not plan.causality_question and not plan.include_rule_explanation)


def re_has_health_citation(text):
    return bool(re.search(r"\[H\d+:[A-Za-z0-9_-]+\]", text))
