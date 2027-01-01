from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from typing import Any

from pydantic import Field, ValidationError

from agents.discovery.contracts import SearchIntent
from agents.llm import (
    LLMCallError,
    LLMClient,
    LLMInvalidResponse,
    LLMSchemaEnforcementFailed,
    LLMTruncated,
    ModelNotUsed,
)
from agents.models import (
    DraftItinerary,
    ItineraryDay,
    PlannerResult,
    RetrievalContext,
    TripSpec,
)
from agents.no_model import check_without_model, plan_without_model, schedule_notes
from agents.planner_brief import (
    PROMPT_VERSION,
    DayPlan,
    PlannerBrief,
    build_planner_brief,
)
from core.itinerary.balanced import timed_items
from core.itinerary.compose import (
    ComposerResult,
    ScheduleWarning,
    build_final_schedule,
)

logger = logging.getLogger(__name__)

class PlannerValidationError(ValueError):
    pass


def _trip_dates(spec: TripSpec) -> set[date]:
    return {spec.start_date + timedelta(days=offset) for offset in range(spec.nights)}


def validate_itinerary(
    itinerary: DraftItinerary,
    spec: TripSpec,
    retrieval: RetrievalContext,
    discovered_poi_ids: set[str] | None = None,
) -> None:
    poi_ids = {poi.id for poi in retrieval.pois}
    if discovered_poi_ids:
        poi_ids.update(discovered_poi_ids)
    area_ids = {area.id for area in retrieval.areas}
    if itinerary.hotel_area_id not in area_ids:
        raise PlannerValidationError(f"unknown hotel area: {itinerary.hotel_area_id}")
    valid_dates = _trip_dates(spec)
    for day in itinerary.days:
        if day.date not in valid_dates:
            raise PlannerValidationError(f"day outside trip dates: {day.date.isoformat()}")
        for item in day.items:
            if item.poi_id not in poi_ids:
                raise PlannerValidationError(f"unknown poi: {item.poi_id}")





def _call_planner(
    llm: LLMClient,
    *,
    system: str,
    user: str,
    spec: TripSpec,
    registry: Any = None,
) -> tuple[DraftItinerary, set[str]]:
    from agents.discovery.controller import run_discovery
    from agents.discovery.tool import MODEL_TOOLS
    from core.trip_models import DraftItinerary
    from gateway.places.registry import get_default_place_registry
    
    def _execute(prompt: str) -> DraftItinerary | SearchIntent:
        return llm.complete_json(
            node="planner",
            system=system,
            user=prompt,
            schema=DraftItinerary,
            tools=MODEL_TOOLS,
        )
    
    reg = registry or get_default_place_registry()
    discovery_result = run_discovery(spec, reg, _execute, base_prompt=user)
    
    if discovery_result.itinerary is not None:
        discovered = {c.place_id for c in discovery_result.committed_candidates}
        return discovery_result.itinerary, discovered
        
    raise PlannerValidationError(
        "Discovery loop exhausted without producing a plan: " + discovery_result.stop_reason
    )


# Gate I1 (itinerary design §14): "no overlap, known-closed visits or
# impossible transitions." unknown_hours is deliberately excluded — design
# §5.4 requires it to surface as a visible verification task, not a rejection.
_UNSAFE_WARNING_KINDS = frozenset({"overlap", "closed_day", "travel_budget_exceeded"})


def _unsafe_warnings(result: ComposerResult) -> list[ScheduleWarning]:
    return [w for w in result.warnings if w.kind in _UNSAFE_WARNING_KINDS]


def _unsafe_warning_message(unsafe: list[ScheduleWarning]) -> str:
    return "; ".join(w.message for w in unsafe)


def run_planner(
    spec: TripSpec,
    retrieval: RetrievalContext,
    llm: LLMClient,
    revision_notes: list[str] | None = None,
) -> PlannerResult:
    system = (
        "Create DraftItinerary JSON with top-level properties `hotel_area_id` (string) "
        "and `days` (list of ItineraryDay with `date` in YYYY-MM-DD and `items` with `poi_id`). "
        "Use only listed poi_id and hotel_area_id values. "
        "Do not invent attractions or area IDs."
    )
    user = (
        f"Trip: {spec.model_dump_json()}\n"
        f"POIs:\n{chr(10).join(retrieval.poi_rows)}\n"
        f"Areas:\n{chr(10).join(retrieval.area_rows)}\n"
        f"Revision notes: {revision_notes or []}"
    )
    try:
        itinerary, discovered = _call_planner(llm, system=system, user=user, spec=spec)
        try:
            validate_itinerary(itinerary, spec, retrieval, discovered)
            result = build_final_schedule(itinerary, spec, retrieval)
            unsafe = _unsafe_warnings(result)
            if unsafe:
                raise PlannerValidationError(_unsafe_warning_message(unsafe))
            return PlannerResult(
                itinerary=result.itinerary,
                caveats=[w.message for w in result.warnings]
            )
        except PlannerValidationError as exc:
            repair_user = f"{user}\nValidation error: {exc}. Return corrected JSON only."
            repaired, repaired_discovered = _call_planner(
                llm, system=system, user=repair_user, spec=spec
            )
            validate_itinerary(repaired, spec, retrieval, repaired_discovered)
            result = build_final_schedule(repaired, spec, retrieval)
            unsafe = _unsafe_warnings(result)
            if unsafe:
                raise PlannerValidationError(
                    f"Repaired schedule still unsafe: {_unsafe_warning_message(unsafe)}"
                ) from None
            return PlannerResult(
                itinerary=result.itinerary,
                repair_attempted=True,
                caveats=[w.message for w in result.warnings]
            )
    except ModelNotUsed:
        return plan_without_model(spec, retrieval)
    except Exception as exc:

        from core.itinerary.compose import DAILY_TRAVEL_BUDGET_MIN
        from core.itinerary.contracts import ItineraryConstraints
        from core.itinerary.fallback import ComposeStrategy
        from core.itinerary.routing import build_geodesic_matrix_with_gaps
        
        matrix, _ = build_geodesic_matrix_with_gaps(retrieval.pois, "transit")
        constraints = ItineraryConstraints(max_daily_travel_min=DAILY_TRAVEL_BUDGET_MIN[spec.pace])
        
        logger.debug("Routing matrix: %s, constraints: %s", matrix, constraints)
        
        strategy = ComposeStrategy()
        result = strategy.compose(spec, retrieval, matrix, constraints)
        
        return PlannerResult(
            itinerary=result.itinerary,
            used_fallback=True,
            repair_attempted=True,
            caveats=[f"Planner fallback used: {exc}"] + [w.message for w in result.warnings],
        )


# --------------------------------------------------------------------------------------------- #
# The two-call plan (build plan 2026-12-30, step 3)                                              #
# --------------------------------------------------------------------------------------------- #

AI_PLAN_REJECTED = "The AI plan did not pass our checks, so fixed rules arranged the days."
AI_PLANNER_UNAVAILABLE = "The AI planner was not available, so fixed rules arranged the days."

# A reply we cannot use is worth one more try; a slow, refused or unpaid call is not.
_UNUSABLE_REPLY = (
    LLMInvalidResponse,
    LLMTruncated,
    LLMSchemaEnforcementFailed,
    ValidationError,
    json.JSONDecodeError,
)
_SLOT_ORDER = ("morning", "midday", "afternoon", "evening")
_SLOT_START = {"morning": "09:30", "midday": "12:30", "afternoon": "14:30", "evening": "18:30"}
_LATEST_END_MIN = 23 * 60
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class BriefPlannerResult(PlannerResult):
    reuse_key: str
    prompt_version: str = PROMPT_VERSION
    first_failure: str | None = None
    first_failure_detail: str | None = None
    first_failed_checks: list[str] = Field(default_factory=list)


def _day_problems(plan: DayPlan, brief: PlannerBrief, nights: int) -> list[str]:
    """What is wrong with the reply itself, before any place or timetable is looked at."""
    problems: list[str] = []
    if plan.hotel_area not in brief.area_ids:
        problems.append(f"{plan.hotel_area} is not an id in the area list.")
    given = [day.day for day in plan.days]
    for number in range(1, nights + 1):
        if number not in given:
            problems.append(f"Day {number} is missing.")
        elif given.count(number) > 1:
            problems.append(f"Day {number} is given more than once.")
    for number in sorted(set(given) - set(range(1, nights + 1))):
        problems.append(f"There is no day {number}: the trip has {nights} days.")
    used = {stop.place for day in plan.days for stop in day.stops}
    for place in sorted(used - brief.place_ids.keys()):
        problems.append(f"{place} is not an id in the place list.")
    if len(used) < len(brief.place_ids):
        problems.extend(f"Day {day.day} has no places." for day in plan.days if not day.stops)
    return problems


def _to_itinerary(
    plan: DayPlan, brief: PlannerBrief, spec: TripSpec, retrieval: RetrievalContext
) -> ComposerResult:
    """The reply with real ids, real dates and times set by code. Unknown ids are left out."""
    pois = {poi.id: poi for poi in retrieval.pois}
    by_number = {day.day: day for day in plan.days}
    days: list[ItineraryDay] = []
    for number in range(1, spec.nights + 1):
        planned = by_number.get(number)
        stops = [
            stop for stop in (planned.stops if planned else []) if stop.place in brief.place_ids
        ]
        stops.sort(key=lambda stop: _SLOT_ORDER.index(stop.slot))
        hints: list[str | None] = [
            None if index and stops[index - 1].slot == stop.slot else _SLOT_START[stop.slot]
            for index, stop in enumerate(stops)
        ]
        places = [pois[brief.place_ids[stop.place]] for stop in stops]
        days.append(
            ItineraryDay(
                date=spec.start_date + timedelta(days=number - 1),
                items=timed_items(places, hints),
            )
        )
    draft = DraftItinerary(
        hotel_area_id=brief.area_ids.get(plan.hotel_area, "unknown"),
        days=days,
        itinerary_quality="llm",
    )
    return build_final_schedule(draft, spec, retrieval)


def _late_days(itinerary: DraftItinerary) -> list[str]:
    late: list[str] = []
    for number, day in enumerate(itinerary.days, start=1):
        ends = [item.end_time for item in day.items if item.end_time]
        if any(int(end[:2]) * 60 + int(end[3:]) > _LATEST_END_MIN for end in ends):
            late.append(f"Day {number} runs too late: use fewer, shorter or earlier places.")
    return late


def _in_trip_days(message: str, spec: TripSpec) -> str:
    """The checks speak in calendar dates; the model is only ever told trip days."""

    def day_number(match: re.Match[str]) -> str:
        return f"day {(date.fromisoformat(match.group()) - spec.start_date).days + 1}"

    return _ISO_DATE.sub(day_number, message)


def _problems(
    plan: DayPlan,
    result: ComposerResult,
    brief: PlannerBrief,
    spec: TripSpec,
    retrieval: RetrievalContext,
) -> list[str]:
    # Interests in words we do not know were never sent, so the reply is not judged on them.
    judged = spec.model_copy(update={"interests": brief.interests})
    checks = check_without_model(judged, result.itinerary, None, retrieval, strict=True)
    return [
        *_day_problems(plan, brief, spec.nights),
        *(_in_trip_days(issue.message, spec) for issue in checks.verdict.blocking_issues),
        *_late_days(result.itinerary),
    ]


def _repair_prompt(brief: PlannerBrief, plan: DayPlan | None, problems: list[str]) -> str:
    previous = (
        f"<your_last_plan>\n{plan.model_dump_json()}\n</your_last_plan>\n" if plan else ""
    )
    listed = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"{brief.user_prompt}\n{previous}<failed_checks>\n{listed}\n</failed_checks>\n"
        "Return the whole corrected plan."
    )


def _model_and_effort(llm: LLMClient) -> tuple[str, str]:
    model_for = getattr(llm, "model_for", None)
    model = model_for("planner") if callable(model_for) else getattr(llm, "model", None)
    settings = getattr(llm, "node_settings", {}).get("planner")
    return str(model or "unknown"), str(getattr(settings, "effort", None) or "default")


# Room for the day plan's reply grows with the trip: about a week fits the smallest size.
_TOKENS_PER_NIGHT = {"planner": 1_200, "planner_repair": 2_400}
_MOST_OUTPUT_TOKENS = 64_000


def planner_output_tokens(node: str, nights: int) -> int:
    """Output room a day plan of this many nights needs, within what the model can write."""
    return min(_MOST_OUTPUT_TOKENS, _TOKENS_PER_NIGHT.get(node, 1_200) * max(nights, 1))


def run_brief_planner(
    spec: TripSpec, retrieval: RetrievalContext, llm: LLMClient
) -> BriefPlannerResult:
    """One planner call, code checks, at most one repair, then the rule-based plan.

    All of it happens before anything is priced, so a repair never repeats a price search.
    """
    # The model may only use, and is only judged on, the places it is shown.
    brief = build_planner_brief(spec, retrieval)
    shown = set(brief.place_ids.values())
    retrieval = retrieval.model_copy(
        update={"pois": [poi for poi in retrieval.pois if poi.id in shown]}
    )
    reuse_key = brief.reuse_key(*_model_and_effort(llm))
    unmatched = (
        [f"No listed place matches: {', '.join(brief.unmatched_interests)}."]
        if brief.unmatched_interests
        else []
    )

    reason = AI_PLANNER_UNAVAILABLE
    repair_attempted = False
    first_failure: str | None = None
    first_failure_detail: str | None = None
    first_failed_checks: list[str] = []
    user = brief.user_prompt
    for node in ("planner", "planner_repair") if brief.place_ids and brief.area_ids else ():
        repair_attempted = node == "planner_repair"
        plan: DayPlan | None = None
        try:
            plan = llm.complete_json(
                node=node,
                system=brief.system,
                user=user,
                schema=DayPlan,
                max_tokens=planner_output_tokens(node, spec.nights),
            )
        except _UNUSABLE_REPLY as exc:
            if not repair_attempted:
                first_failure = type(exc).__name__
            logger.warning("%s reply was unusable: %s", node, type(exc).__name__)
            problems = ["The last reply was cut off or not in the required shape."]
        except LLMCallError as exc:
            if not repair_attempted:
                first_failure = type(exc).__name__
                scope = getattr(exc, "scope", None)
                if isinstance(scope, str) and scope:
                    first_failure_detail = scope
            logger.warning("%s call failed: %s", node, type(exc).__name__)
            break
        else:
            assert plan is not None
            result = _to_itinerary(plan, brief, spec, retrieval)
            problems = _problems(plan, result, brief, spec, retrieval)
            if not problems:
                return BriefPlannerResult(
                    itinerary=result.itinerary,
                    repair_attempted=repair_attempted,
                    caveats=[
                        *schedule_notes(spec, result.itinerary, result.warnings, retrieval),
                        *unmatched,
                    ],
                    reuse_key=reuse_key,
                    first_failure=first_failure,
                    first_failure_detail=first_failure_detail,
                    first_failed_checks=first_failed_checks,
                )
            if not repair_attempted:
                first_failure = "failed_checks"
                first_failed_checks = list(problems)
            logger.info("%s plan failed %d checks", node, len(problems))
        reason = AI_PLAN_REJECTED
        user = _repair_prompt(brief, plan, problems)

    rules = plan_without_model(spec, retrieval)
    return BriefPlannerResult(
        itinerary=rules.itinerary,
        used_fallback=True,
        repair_attempted=repair_attempted,
        caveats=[reason, *rules.caveats, *unmatched],
        reuse_key=reuse_key,
        first_failure=first_failure,
        first_failure_detail=first_failure_detail,
        first_failed_checks=first_failed_checks,
    )
