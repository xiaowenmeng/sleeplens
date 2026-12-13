"""Observable answer requirements; never hidden reasoning or tool authority.

An application plan exists before the first request. The model can refine it
inside its first evidence-tool call without an extra model round trip.
"""
import copy
import json
import re
from datetime import date
from dataclasses import replace

from sleeplens.query_policy import requested_detail_metrics
from sleeplens.reply_policy import stage_response_scope, application_composes


METRICS = ("mean", "coverage", "comparison", "extrema", "shortest", "longest", "daily",
           "sleep_onset", "wake_time", "awakenings", "awake", "deep", "light", "rem", "stages")
INTENTS = ("lookup", "nightly", "comparison", "interpretation", "explanation", "advice", "followup", "clarification")
FORMATS = ("short", "table", "summary_with_nights", "comparison", "explanation", "advice")
REVIEW_OPERATIONS = ("patterns", "outlier", "priority", "first_action")
PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "metrics": {"type": "array", "items": {"type": "string", "enum": list(METRICS)}, "maxItems": len(METRICS)},
        "evidence": {"type": "array", "items": {"type": "string", "enum": ["records", "knowledge"]}, "maxItems": 2},
        "answer_format": {"type": "string", "enum": list(FORMATS)},
        "operations": {"type": "array", "items": {"type": "string", "enum": list(REVIEW_OPERATIONS)},
                       "maxItems": len(REVIEW_OPERATIONS), "minItems": 1,
                       "description": "Optional for a broad personal sleep review. Include every requested part: "
                       "patterns across nights, outlier, priority to investigate, first_action to try. "
                       "Do not use for a named metric lookup, a multi-day plan or a general health question."},
    }, "required": ["intent", "metrics", "evidence", "answer_format"],
}


def review_operations(question, goal=None):
    """Collect independent outputs, including when the subject is shared between clauses."""
    text = question.lower()
    if goal and goal.operation not in {"priority", "outlier", "association", "actions", "schedule"}:
        return ()
    if not re.search(r"sleep|nights?|records?|my data|bedtime|睡|作息|夜间|记录|每晚|哪晚", text):
        return ()
    if re.search(r"in general|generally|一般人|通用|正常人|成人通常|compare.*week|相比|上周对比", text):
        return ()
    if not goal and requested_detail_metrics(text):
        return ()  # Preserve specific requests for their metric-specific engines.
    patterns = re.search(r"\b(?:patterns?|recurring|tendencies|consistent themes?|trends?|breakdown|recurs?|repeats?)\b|"
                         r"规律|模式|共同点|反复出现|经常出现|变化趋势", text)
    if goal and goal.operation in {"actions", "schedule"}:
        return ("patterns", "priority", goal.operation) if patterns else ()
    first = re.search(r"\b(?:first|prioriti[sz]\w*|start with|begin with|one thing|first step)\b|先|优先|第一步|一件事", text)
    change = re.search(r"\b(?:change|improve|adjust|fix|try|work on|should i do|start|tweak|action|prioriti[sz]e|"
                       r"steps?|recommend\w*|suggest\w*|advice)\b|改进|改善|先改|该改|要改|调整|先做|建议|行动|尝试|入手", text)
    action = change and (first or patterns or (goal and goal.operation == "outlier")) and not re.search(
        r"no (?:advice|tips|suggestions)|without (?:advice|tips)|不要建议|不用建议|只分析", text)
    if not patterns and not action:
        return ()
    tasks = []
    if patterns:
        tasks.append("patterns")
    if goal and goal.operation in {"outlier", "association"}:
        tasks.append(goal.operation)
    if action or (goal and goal.operation == "priority"):
        tasks.append("priority")
    if action:
        tasks.append("first_action")
    return tuple(tasks)


def answer_goal(plan, intent, records):
    """What a useful answer to this kind of question contains, in plain words."""
    rule = ("The first sentence must answer the question exactly as asked, in everyday words. "
            "Every later sentence must add something the user can use; cut the rest. ")
    if plan.experience_reply:
        return rule + "Say what their new report changes about the picture."
    if plan.causality_question:
        return rule + (
            "Say plainly what the records do show about that night or period that bears on the reason (timing, time awake, "
            "how it differs from their other nights) and that records alone cannot prove a cause. Then name at most two "
            "possibilities the supplied passages support, worded as possibilities, and ask about the likeliest one.")
    if plan.wants_improvement or intent == "advice":
        return rule + (
            "Name the one thing to try first, specific enough to do tonight, and say briefly why it fits what they told you "
            "or what their record shows. Add a second only if it is clearly useful. No general list of sleep tips.")
    if plan.personal_assessment:
        return rule + (
            "Give the closest supported judgment, not just numbers: how their average sits against the general adult "
            "reference if H1:AdultDuration was supplied, with its daily scope kept, plus what would matter more "
            "(how rested they feel). Say in one clause what this cannot settle.")
    if records and "comparison" in plan.metrics and plan.compare_previous is not False:
        return rule + "Follow comparison_goal."
    if plan.sleep_overview or (records and intent == "interpretation"):
        return rule + (
            "Give an overall read in words first (a steady week, a short night, a lot of time awake), then the one or two "
            "values that justify it, then the single most noteworthy night or detail. Do not walk through every metric, and "
            "do not use {{sleep_summary}} as the whole answer.")
    if records:
        return rule + "Give just the value or values asked for, with the date. No commentary unless something is missing or odd."
    if plan.task in {"health", "combined"}:
        return rule + (
            "Explain it the way you would to a friend: what it means for them, one concrete detail from the supplied passage, "
            "and what to do with it if that helps. If they mentioned how they feel, respond to that first.")
    return rule + "If the question needs their records or a source, get it before answering."


def build_response_plan(question, plan, selection=None, *, source="application", intent=None, answer_format=None):
    selection = selection or {}
    records = plan.task in {"records", "combined"}
    knowledge = plan.task in {"health", "combined", "sources"}
    stage_scope = stage_response_scope(question, plan)
    closed_stage = application_composes(question, plan)
    if closed_stage:
        knowledge = False
        intent = "lookup" if stage_scope and stage_scope.intent == "lookup" else "explanation"
    metrics = list(dict.fromkeys(plan.metrics))
    if intent is None:
        if plan.application_dialogue:
            intent = "explanation"
        elif plan.experience_reply:
            intent = "followup" if plan.period else "clarification"
        elif plan.task == "combined" and not plan.wants_improvement:
            intent = "interpretation"
        elif plan.wants_improvement and knowledge:
            intent = "advice"
        elif "daily" in metrics:
            intent = "nightly"
        elif "comparison" in metrics:
            intent = "comparison"
        elif plan.task in {"health", "definition", "sources", "capability"}:
            intent = "explanation"
        elif plan.followup:
            intent = "followup"
        else:
            intent = "lookup"
    if answer_format is None:
        answer_format = ("short" if plan.application_dialogue else
                         "summary_with_nights" if intent == "interpretation" and "daily" in metrics else
                         "table" if "daily" in metrics else
                         "comparison" if intent == "comparison" else
                         "advice" if intent == "advice" else
                         "explanation" if intent in {"interpretation", "explanation", "clarification"} else "short")
    if records and "daily" in metrics and answer_format not in {"table", "summary_with_nights"}:
        answer_format = "summary_with_nights" if intent == "interpretation" else "table"
    period = plan.period or ((selection["start_date"], selection["end_date"]) if records and selection else None)
    single_day = bool(period and period[0] == period[1])
    two_weeks = bool(period and (date.fromisoformat(period[1]) - date.fromisoformat(period[0])).days == 13)
    if single_day:
        answer_format = ("advice" if intent == "advice" else
                         "explanation" if intent == "interpretation" or plan.wants_analysis else "short")
    profile = plan.profile_id or (selection.get("profile_id") if records else None)
    missing = []
    if records:
        if not profile:
            missing.append("profile_id")
        if not period:
            missing.append("period")
    time_scope = ("single_day" if single_day else
                  "last_14_days" if re.search(r"(?:最近|过去|近)(?:两|二|2)(?:个)?(?:周|星期)|(?:最近|过去|近)(?:十四|14)天|(?:last|past) (?:two weeks|2 weeks|fortnight|fourteen days|14 days)", question, re.I) else
                  "last_7_days" if re.search(r"(?:最近|过去|近)[一1]周|(?:最近|过去)[七7]天|last (?:seven|7) days|past (?:week|seven days|7 days)", question, re.I) else
                  "last_calendar_week" if plan.period and re.search(r"上周|上一周|last week", question, re.I) else
                  "explicit_dates" if plan.period and len(re.findall(r"\d{4}-\d{2}-\d{2}", question)) == 2 else
                  "confirmed_history" if plan.period else "selected_week" if period else "unspecified")
    result = {
        "version": "response-plan-v1", "source": source, "intent": intent,
        "task": plan.task, "metrics": metrics,
        "profile_id": profile, "period": list(period) if period else None,
        "period_source": "question_or_confirmed_history" if plan.period else "page_selection" if period else "unspecified",
        "time_scope": time_scope,
        "evidence": (["records"] if records else []) + (["knowledge"] if knowledge else []),
        "granularity": "day" if single_day else "two_weeks" if two_weeks else "week" if period else None,
        "answer_format": answer_format, "include_nightly": records and (single_day or "daily" in metrics),
        "needs_interpretation": not closed_stage and (intent == "interpretation" or (records and plan.wants_analysis)), "missing": missing,
        "requirements": (["requested_facts", "actual_dates"] if records else []) +
                        (["coverage"] if records and "coverage" in metrics else []) +
                        (["nightly_records"] if records and "daily" in metrics else []) +
                        (["grounded_interpretation"] if intent == "interpretation" or (records and plan.wants_analysis) else []) +
                        (["product_rule_explanation"] if plan.include_rule_explanation else []) +
                        (["supporting_sources"] if knowledge else []),
    }
    if not plan.application_dialogue and not closed_stage:
        result["answer_goal"] = answer_goal(plan, intent, records)
    if "comparison" in metrics and records and (plan.compare_previous is not False):
        result["requirements"].append("direction_and_amount")
        result["comparison_goal"] = (
            "Answer the question directly in the first sentence: say whether the selected period's mean sleep was "
            "more, less, or the same as the previous period, and by how many minutes per night, from difference_min. "
            "Then give both means and their dates. If comparison_state is not available, say plainly that the "
            "comparison cannot be made and why, instead of implying a direction.")
    if closed_stage:
        result["requirements"] = [item for item in result["requirements"] if item != "grounded_interpretation"]
        result["stage_goal"] = (
            "The application writes this answer itself from validated records and sourced references. "
            "Query the required records. A pure lookup has no health disclaimer or advice. An unsupported normality judgment "
            "ends with the current evidence gap and at most one feasible next step; do not add causes, grading or general stage theory. "
            "Only an explicit full distribution requests all stages. Independent knowledge requests remain separate.")
    if plan.include_rule_explanation:
        result["rule_goal"] = ("Explain the requested product rule from supplied B passages and obtain the requested "
                               "personal records in this turn. Preserve explicit dates, profile and metrics; "
                               "do not ask the user to repeat them. State any unfinished part specifically.")
    if plan.experience_reply:
        result["followup_goal"] = (
            "First acknowledge what the new user report adds and update the prior understanding. "
            "Use only the few record facts needed for this update; omit onset, wake time and stages unless newly requested. "
            "User experience is not a device measurement: do not infer minutes or that every awakening was the same. "
            "Distinguish good daytime recovery from continued fatigue without diagnosis or inferring a long-term pattern. "
            "Ask at most one useful unanswered question, only if it changes interpretation or next steps. "
            "When the user is done, requests only a summary or declines more questions, end naturally. "
            "An unreported subjective feeling is not a failed record lookup or unfinished record analysis. "
            "If no confirmed record scope exists, clarify which night instead of assigning page defaults.")
    if result["needs_interpretation"]:
        result["interpretation_goal"] = (
            "Answer in one or two short paragraphs by default, including for weekly overviews. "
            "Choose one to three useful record-linked observations; metrics are available evidence, not mandatory sections. "
            "Check source population, profile_age, time scope and applicability internally; "
            "state only conditions that affect the requested conclusion. "
            "Lead with the overall picture, then a noteworthy record and, when helpful, one modest concrete next step; "
            "adapt to the question rather than enforcing a layout or follow-up. "
            "Explain what the observations mean; include only uncertainty that affects this conclusion. "
            "Omit mismatched reference comparisons instead of appending routine daily-sleep or unknown-nap caveats; "
            "explain a scope gap briefly only if needed to answer an explicit reference question. "
            "Do not infer overall quality from duration. "
            "Sleep stages are optional unless asked; do not mechanically grade a single night's deep sleep or REM. "
            "Do not introduce insomnia or disease screening for routine analysis without an explicit question or relevant risk. "
            "Ask at most one core question, only when its answer would materially change interpretation or next steps; "
            "do not ask an answered question or continue after the user declines. "
            "A list of values or a generic limitation alone is not an interpretation. "
            "Do not append an unrequested habit-change program.")
    if intent == "advice":
        result["advice_goal"] = (
            "Give one or two concrete, feasible actions supported by the supplied passages. "
            "For a record-specific request, connect each action to a relevant observation instead of repeating all fields. "
            "State missing context briefly and conditionally; do not assume unreported habits or prescribe personal treatment. "
            "A record recap or a generic limitation alone does not answer a request for advice.")
    return result


def planned_tools(schemas):
    schemas = copy.deepcopy(schemas)
    for schema in schemas:
        schema["function"]["parameters"]["properties"]["response_plan"] = {
            **copy.deepcopy(PLAN_SCHEMA),
            "description": "Optional answer requirements, not reasoning. If used, attach once in the FIRST tool batch; copies in that batch must be identical. Later calls should omit it (an identical accepted plan may be repeated). Do not first introduce or revise a plan after tool events. Omission uses the application plan.",
        }
    return schemas


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate argument or plan field")
        obj[key] = value
    return obj


def unpack_arguments(arguments):
    args = json.loads(arguments, object_pairs_hook=_unique) if isinstance(arguments, str) else copy.deepcopy(arguments)
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be an object")
    proposed = args.pop("response_plan", None)
    if proposed is not None:
        if (not isinstance(proposed, dict) or not set(PLAN_SCHEMA["required"]) <= set(proposed)
                or not set(proposed) <= set(PLAN_SCHEMA["properties"])):
            raise ValueError("Missing or unknown response plan fields")
        if "operations" in proposed:
            ops = proposed["operations"]
            if (not isinstance(ops, list) or not ops or any(op not in REVIEW_OPERATIONS for op in ops)
                    or len(ops) != len(set(ops))):
                raise ValueError("Invalid review operations")
        if proposed["intent"] not in INTENTS or proposed["answer_format"] not in FORMATS:
            raise ValueError("Unknown intent or presentation")
        for key, allowed in (("metrics", METRICS), ("evidence", ("records", "knowledge"))):
            values = proposed[key]
            if not isinstance(values, list) or any(type(v) is not str or v not in allowed for v in values) or len(values) != len(set(values)):
                raise ValueError("Unknown or repeated plan metric/evidence")
    return args, proposed


def refine_query_plan(plan, proposal, question):
    """Refinement cannot remove explicit facts, dates, constraints or scope gates."""
    if plan.application_dialogue:
        return plan
    required = set(proposal["evidence"])
    intent = proposal["intent"]
    if proposal.get("operations"):
        if "first_action" in proposal["operations"] and re.search(
                r"no (?:advice|tips|suggestions)|without (?:advice|tips)|不要建议|不用建议|只分析", question, re.I):
            raise ValueError("User declined advice")
        if "records" not in required or intent not in {"advice", "interpretation"}:
            raise ValueError("A personal review requires records and interpretation")
        if {"priority", "first_action"}.intersection(proposal["operations"]) and "knowledge" not in required:
            raise ValueError("A priority or action requires evidence")
    if plan.wants_analysis and plan.task in {"records", "combined"} and intent == "lookup":
        raise ValueError("An explicit analysis request must retain an interpretation, not become a fact-only lookup")
    if "records" in required and (plan.knowledge_only or (plan.task == "health" and not plan.period and not plan.followup and not re.search(r"我|所选|这周|本周|上周|\bmy\b|\bselected\b|p0[1-5]", question, re.I))):
        raise ValueError("A general knowledge question must not silently become a personal-record lookup")
    if re.search(r"只(?:要|说|看).*(?:平均|均值)|only.*(?:mean|average)", question, re.I) and (intent != "lookup" or "daily" in proposal["metrics"]):
        raise ValueError("Preserve the explicit request for the average alone")
    if intent in {"nightly", "comparison", "interpretation"} and not required:
        raise ValueError("This intent needs evidence")
    if intent in {"nightly", "comparison"} and "records" not in required:
        raise ValueError("A nightly/comparison request needs record evidence")
    if intent == "advice" and "knowledge" not in required:
        raise ValueError("Advice needs supporting knowledge")
    if intent == "interpretation" and "records" not in required:
        raise ValueError("Personal interpretation requires record evidence")
    explicit_records = bool(plan.period or plan.profile_id or plan.wants_analysis or plan.personal_assessment or plan.sleep_overview or re.search(r"查|平均|均值|逐夜|逐晚|比较|compare|average|show.*records", question, re.I))
    if plan.task in {"records", "combined"} and explicit_records and "records" not in required:
        raise ValueError("Cannot drop requested record evidence")
    stage_scope = stage_response_scope(question, plan)
    closed_stage = application_composes(question, plan)
    if not closed_stage and (plan.personal_assessment or plan.wants_improvement or re.search(r"正常|健康|标准|normal|healthy|standard", question, re.I)) and "knowledge" not in required:
        raise ValueError("Cannot drop requested interpretation evidence")
    metrics = tuple(dict.fromkeys(proposal["metrics"]))
    requested = requested_detail_metrics(question)
    if plan.task == "records" and intent == "lookup" and requested:
        metrics = tuple(dict.fromkeys((*plan.metrics, *requested)))
    if intent == "nightly" and "daily" not in metrics:
        metrics += ("daily",)
    if intent == "comparison" and not set(metrics) & {"awakenings", "deep", "light", "rem", "stages"}:
        metrics = tuple(dict.fromkeys((*metrics, "comparison")))
    # Explicitly named detailed metrics must survive a model's abstraction.
    if required & {"records"}:
        metrics = tuple(dict.fromkeys((*metrics, *requested_detail_metrics(question))))
    if stage_scope and "stages" not in stage_scope.metrics:
        metrics = tuple(m for m in metrics if m not in {"deep", "light", "rem", "stages"} or m in stage_scope.metrics)
    task = "combined" if required == {"records", "knowledge"} else "records" if required == {"records"} else "health" if required == {"knowledge"} else plan.task
    topics = set(plan.topics)
    if "knowledge" in required:
        mapping = {"awakenings": "night_waking", "awake": "night_waking", "deep": "deep_sleep",
                   "light": "light_sleep", "rem": "rem_sleep", "stages": "sleep_stages", "sleep_onset": "circadian"}
        topics.update(mapping[metric] for metric in metrics if metric in mapping)
        if intent == "interpretation" and set(metrics) & {"deep", "light", "rem", "stages"}:
            topics.add("stage_distribution")
    return replace(plan, task=task, metrics=metrics, topics=tuple(sorted(topics)))
