"""Planning without an AI model (``TRIPWISE_LLM_PROVIDER=deterministic``).

``DeterministicLLMClient`` sits behind the normal ``LLMClient`` interface, so the pipeline graph
and its four call sites are unchanged. It answers every call with ``ModelNotUsed``; each call
site then uses its rule-based implementation:

* intake    -> ``agents.request_parser`` (or the already structured, confirmed facts)
* planner   -> ``plan_without_model`` (``core.itinerary.balanced``)
* critic    -> ``check_without_model`` (fixed rules; says that no model reviewed the plan)
* explainer -> ``explain_without_model`` (a template over computed fields)

It never opens a connection, needs no credential and costs nothing. Roles outside the pipeline
(interview help, post-plan requests, advisor) already treat an ``LLMCallError`` as "no model
help" and keep their own deterministic behaviour.
"""

from __future__ import annotations

import re
from typing import Any, TypeVar

from pydantic import BaseModel

from agents.llm import ModelNotUsed
from agents.models import (
    CriticIssue,
    CriticResult,
    CriticVerdict,
    DraftItinerary,
    EstimatorResult,
    ExplainerOutput,
    KernelResult,
    PlannerResult,
    RetrievalContext,
    TripSpec,
)
from agents.retrieval import resolve_destination_city
from core.itinerary.balanced import STOPS_PER_DAY, BalancedComposer
from core.itinerary.compose import (
    DAILY_TRAVEL_BUDGET_MIN,
    ScheduleWarning,
    check_poi_hours,
    validate_day_travel_budget,
)
from core.models import SpendCategory

T = TypeVar("T", bound=BaseModel)

NO_MODEL_CAVEAT = (
    "No AI model was used for this plan. Fixed rules read the request and arranged the days, and "
    "the text is a standard template."
)
RULE_CHECK_CAVEAT = (
    "Only fixed checks ran on this plan (opening days, travel time, pace, budget). "
    "No AI model reviewed it."
)


class DeterministicLLMClient:
    """An ``LLMClient`` with no model behind it."""

    model = "none"

    def complete_json(
        self,
        *,
        node: str,
        system: str,
        user: str,
        schema: type[T],
        temperature: float = 0.0,
        max_tokens: int = 2048,
        timeout_s: int = 20,
        tools: list[dict[str, Any]] | None = None,
    ) -> T | Any:
        raise ModelNotUsed(f"{node}: no AI model is connected")


def _some(names: list[str], limit: int = 5) -> str:
    extra = len(names) - limit
    return ", ".join(names[:limit]) + (f" and {extra} more" if extra > 0 else "")


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def plan_without_model(spec: TripSpec, retrieval: RetrievalContext) -> PlannerResult:
    result = BalancedComposer().compose(spec, retrieval)
    return PlannerResult(
        itinerary=result.itinerary,
        used_fallback=True,
        caveats=_schedule_notes(spec, result.itinerary, result.warnings, retrieval),
    )


def _schedule_notes(
    spec: TripSpec,
    itinerary: DraftItinerary,
    warnings: list[ScheduleWarning],
    retrieval: RetrievalContext,
) -> list[str]:
    caveats: list[str] = []
    pois = {poi.id: poi for poi in retrieval.pois}
    unknown_hours = [
        pois[warning.poi_id].name
        for warning in warnings
        if warning.kind == "unknown_hours" and warning.poi_id in pois
    ]
    if unknown_hours:
        caveats.append(
            f"Opening hours are not known for {_some(unknown_hours)}. Check them before you go."
        )
    open_days = sum(not day.items for day in itinerary.days)
    if open_days:
        city = resolve_destination_city(spec.destination_city)
        caveats.append(
            f"{_plural(open_days, 'day')} left open: only {_plural(len(pois), 'place')} "
            f"listed for {city} fit this trip."
        )
    return caveats


# Every note that `_schedule_notes` and `check_without_model` write about one exact plan.
_PLAN_NOTE = re.compile(
    r"Opening hours are not known for |No price is known for |\d+ days? left open: "
    r"|\d{4}-\d\d-\d\d(?:: | has more stops )|.+ is closed on \d{4}-\d\d-\d\d\.$"
    r"|Your budget is in |The estimated cost before discounts is above "
    r"|Food places were not checked for: "
)


def notes_after_change(
    notes: list[str],
    spec: TripSpec,
    itinerary: DraftItinerary,
    warnings: list[ScheduleWarning],
    estimate: EstimatorResult,
    retrieval: RetrievalContext,
) -> list[str]:
    """A changed plan's notes: those about the old plan go, and the same checks run again."""
    kept = [note for note in notes if note != RULE_CHECK_CAVEAT and not _PLAN_NOTE.match(note)]
    checks = check_without_model(spec, itinerary, estimate, retrieval)
    return [
        *kept,
        *_schedule_notes(spec, itinerary, warnings, retrieval),
        *(warning.message for warning in warnings if warning.kind == "overlap"),
        RULE_CHECK_CAVEAT,
        # The traveler chose how full a changed day is, so its pace is not a finding.
        *(issue.message for issue in checks.verdict.issues if issue.kind != "pace"),
    ]


def check_without_model(
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult,
    retrieval: RetrievalContext | None,
) -> CriticResult:
    """The critic's checks that need no judgement. Findings are warnings, never blocking.

    A blocking issue asks the planner to try again; without a model it would return the same plan.
    """
    issues: list[CriticIssue] = []

    def add(kind: Any, message: str, poi_id: str | None = None) -> None:
        issues.append(CriticIssue(severity="warning", kind=kind, message=message, poi_id=poi_id))

    pois = {poi.id: poi for poi in retrieval.pois} if retrieval is not None else {}
    for day in itinerary.days:
        day_pois = [pois[item.poi_id] for item in day.items if item.poi_id in pois]
        for poi in day_pois:
            if check_poi_hours(poi, day.date) == "closed":
                add("hours", f"{poi.name} is closed on {day.date.isoformat()}.", poi.id)
        for warning in validate_day_travel_budget(day_pois, DAILY_TRAVEL_BUDGET_MIN[spec.pace]):
            add("geography", f"{day.date.isoformat()}: {warning.message}")
        if len(day.items) > STOPS_PER_DAY[spec.pace]:
            add("pace", f"{day.date.isoformat()} has more stops than a {spec.pace} pace allows.")

    trip = estimate.costed_trip
    if spec.budget_minor is not None:
        if spec.budget_currency != trip.home_currency:
            add(
                "budget",
                f"Your budget is in {spec.budget_currency} and prices are in "
                f"{trip.home_currency}, so they were not compared.",
            )
        elif sum(line.amount_minor for line in trip.lines) > spec.budget_minor:
            add("budget", "The estimated cost before discounts is above the budget you stated.")
    if spec.dietary:
        add("dietary", f"Food places were not checked for: {', '.join(spec.dietary)}.")
    unpriced = [
        line.label
        for line in trip.lines
        if line.id.startswith("poi:") and line.amount_minor == 0
    ]
    if unpriced:
        add(
            "unsupported_claim",
            f"No price is known for {_some(unpriced)}; these count as zero in the total.",
        )
    return CriticResult(
        verdict=CriticVerdict(passed=not issues, issues=issues),
        caveats=[RULE_CHECK_CAVEAT, *(issue.message for issue in issues)],
        skipped=True,
    )


def explain_without_model(
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult,
    kernel: KernelResult,
    template: ExplainerOutput,
) -> ExplainerOutput:
    """The template prose plus the trip's own facts. Amounts come only from ``template``."""
    city = resolve_destination_city(spec.destination_city)
    trip = (
        f"{_plural(spec.nights, 'night')} in {city} for {_plural(spec.travelers, 'traveler')}, "
        f"{spec.start_date.isoformat()} to {spec.end_date.isoformat()}."
    )
    categories = {line.category for line in estimate.costed_trip.lines}
    missing = [
        name
        for name, category in (("flight", SpendCategory.FLIGHTS), ("hotel", SpendCategory.HOTELS))
        if category not in categories
    ]
    if kernel.optimizer_result.gross_minor == 0:
        cost = "No prices are available for this trip yet, so there is no cost estimate."
    else:
        cost = template.summary
        if missing:
            cost += f" It does not include a {' or a '.join(missing)}: no price is available."
    stops = sum(len(day.items) for day in itinerary.days)
    used_days = sum(bool(day.items) for day in itinerary.days)
    overview = (
        f"{_plural(stops, 'stop')} over {_plural(used_days, 'day')}, chosen from the places "
        f"listed for {city}."
        if stops
        else f"No places are listed for {city} yet, so the days are open."
    )
    payment = (
        template.payment_overview
        if spec.wallet.card_ids
        else "No cards were added, so the plan shows cash prices without card rewards or offers."
    )
    return ExplainerOutput(
        summary=f"{trip} {cost}",
        itinerary_overview=overview,
        payment_overview=payment,
    )
