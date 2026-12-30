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
    haversine_km,
    validate_day_travel_budget,
)
from core.models import POI, CostedTrip, SpendCategory
from core.travel_taxonomy import canonical_overlap, spend_category_for_tags

# Straight-line day diameter cap (km). Paired with DAILY_TRAVEL_BUDGET_MIN, this replaces the
# area-name count limit so tight clusters across 3 adjacent neighbourhood labels pass while a
# 21 km cross-city day fails even when transit time stays under a packed-pace budget.
MAX_DAY_SPAN_KM = 15.0
BUDGET_BAND_TOLERANCE_NUM = 115
BUDGET_BAND_TOLERANCE_DEN = 100
_DIETARY_CONFLICTS: dict[str, tuple[str, ...]] = {
    "vegetarian": (
        "non-veg",
        "nonveg",
        "steakhouse",
        "steak",
        "pork",
        "beef",
        "bacon",
        "ham",
        "bbq",
        "barbecue",
        "seafood",
        "butcher",
    ),
    "vegan": (
        "non-veg",
        "nonveg",
        "steakhouse",
        "steak",
        "pork",
        "beef",
        "bacon",
        "ham",
        "bbq",
        "barbecue",
        "seafood",
        "butcher",
        "dairy",
        "cheese",
        "milk",
    ),
    "halal": ("pork", "bacon", "ham", "brewery", "winery", "pub", "liquor"),
}
_DIETARY_POSITIVE: dict[str, tuple[str, ...]] = {
    "vegetarian": ("vegetarian", "veg", "vegan", "jain", "plant-based", "plant_based"),
    "vegan": ("vegan", "plant-based", "plant_based"),
    "halal": ("halal",),
}

T = TypeVar("T", bound=BaseModel)

NO_MODEL_CAVEAT = (
    "No AI model was used for this plan. Fixed rules read the request and arranged the days, and "
    "the text is a standard template."
)
OVER_BUDGET_NOTE = "The estimated cost before discounts is above the budget you stated."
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
        caveats=schedule_notes(spec, result.itinerary, result.warnings, retrieval),
    )


def schedule_notes(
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


# Every note that `schedule_notes` and `check_without_model` write about one exact plan.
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
        *schedule_notes(spec, itinerary, warnings, retrieval),
        *(warning.message for warning in warnings if warning.kind == "overlap"),
        RULE_CHECK_CAVEAT,
        # The traveler chose how full a changed day is, so its pace is not a finding.
        *(issue.message for issue in checks.verdict.issues if issue.kind != "pace"),
    ]


def _is_dining(poi: POI) -> bool:
    return spend_category_for_tags(poi.tags) == SpendCategory.DINING or any(
        tag.casefold() in {"food", "restaurant", "cafe", "dining", "food_court", "hawker"}
        for tag in poi.tags
    )


def _check_dietary_strict(
    spec: TripSpec,
    scheduled_pois: list[POI],
    add: Any,
) -> None:
    dining_pois = [poi for poi in scheduled_pois if _is_dining(poi)]
    for raw_diet in spec.dietary:
        diet = raw_diet.strip().casefold()
        conflicts = _DIETARY_CONFLICTS.get(diet, ())
        positives = _DIETARY_POSITIVE.get(diet, (diet,))
        found_conflict = False
        for poi in dining_pois:
            tokens = {
                word
                for part in (poi.name, *poi.tags)
                for word in re.split(r"[^a-z0-9-]+", part.casefold())
                if word
            }
            if any(c in tokens for c in conflicts):
                found_conflict = True
                add(
                    "dietary",
                    f"{poi.name} conflicts with dietary need '{raw_diet}'.",
                    poi.id,
                    severity="blocking",
                )
        if not found_conflict:
            matched = any(
                any(pos in f"{poi.name} {' '.join(poi.tags)}".casefold() for pos in positives)
                for poi in dining_pois
            )
            if not matched:
                add(
                    "dietary",
                    f"No scheduled food place is confirmed suitable for: {raw_diet}.",
                    severity="warning",
                )


def is_over_budget(spec: TripSpec, trip: CostedTrip) -> bool:
    """Whether the cost before discounts is above the stated budget, in the same currency."""
    if spec.budget_minor is None or spec.budget_currency != trip.home_currency:
        return False
    return sum(line.amount_minor for line in trip.lines) > spec.budget_minor


def check_without_model(
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult | None,
    retrieval: RetrievalContext | None,
    *,
    strict: bool = False,
) -> CriticResult:
    """The critic's checks that need no judgement.

    With ``strict=False`` (the default used for travelers today), findings are warnings and never
    blocking. With ``strict=True`` (used for golden-trip evaluation and repair gating), hard
    constraint failures carry ``severity="blocking"`` and extra checks run for areas per day,
    interest coverage, duplicates, unknown POIs, and dietary conflicts. Without an ``estimate``
    (a plan checked before it is costed) the budget and price checks are left out.
    """
    issues: list[CriticIssue] = []

    def add(
        kind: Any,
        message: str,
        poi_id: str | None = None,
        *,
        severity: Any = "warning",
    ) -> None:
        issues.append(CriticIssue(severity=severity, kind=kind, message=message, poi_id=poi_id))

    pois = {poi.id: poi for poi in retrieval.pois} if retrieval is not None else {}
    hard_sev = "blocking" if strict else "warning"
    seen_ids: set[str] = set()
    scheduled_pois: list[POI] = []
    for day in itinerary.days:
        day_pois: list[POI] = []
        for item in day.items:
            if strict and retrieval is not None and item.poi_id not in pois:
                add(
                    "unsupported_claim",
                    f"{day.date.isoformat()}: '{item.poi_id}' is not in the candidate place list.",
                    item.poi_id,
                    severity="blocking",
                )
                continue
            if strict:
                if item.poi_id in seen_ids:
                    name = pois[item.poi_id].name if item.poi_id in pois else item.poi_id
                    add(
                        "pace",
                        f"{day.date.isoformat()}: '{name}' is scheduled more than once.",
                        item.poi_id,
                        severity="blocking",
                    )
                seen_ids.add(item.poi_id)
            if item.poi_id in pois:
                poi = pois[item.poi_id]
                day_pois.append(poi)
                scheduled_pois.append(poi)
        for poi in day_pois:
            if check_poi_hours(poi, day.date) == "closed":
                add(
                    "hours",
                    f"{poi.name} is closed on {day.date.isoformat()}.",
                    poi.id,
                    severity=hard_sev,
                )
        for warning in validate_day_travel_budget(day_pois, DAILY_TRAVEL_BUDGET_MIN[spec.pace]):
            add("geography", f"{day.date.isoformat()}: {warning.message}", severity=hard_sev)
        if strict:
            coords = [
                (poi.lat, poi.lon)
                for poi in day_pois
                if poi.lat is not None and poi.lon is not None
            ]
            max_span_km = 0.0
            for i in range(len(coords)):
                for j in range(i + 1, len(coords)):
                    span = haversine_km(coords[i][0], coords[i][1], coords[j][0], coords[j][1])
                    if span > max_span_km:
                        max_span_km = span
            if max_span_km > MAX_DAY_SPAN_KM:
                add(
                    "geography",
                    f"{day.date.isoformat()} spans {max_span_km:.1f} km straight-line "
                    f"(max {MAX_DAY_SPAN_KM:.1f} km).",
                    severity="blocking",
                )
        if len(day.items) > STOPS_PER_DAY[spec.pace]:
            add(
                "pace",
                f"{day.date.isoformat()} has more stops than a {spec.pace} pace allows.",
                severity=hard_sev,
            )

    trip = estimate.costed_trip if estimate is not None else None
    if trip is not None and spec.budget_minor is not None:
        if spec.budget_currency != trip.home_currency:
            add(
                "budget",
                f"Your budget is in {spec.budget_currency} and prices are in "
                f"{trip.home_currency}, so they were not compared.",
            )
        else:
            gross_minor = sum(line.amount_minor for line in trip.lines)
            if is_over_budget(spec, trip):
                over_band = (
                    strict
                    and gross_minor * BUDGET_BAND_TOLERANCE_DEN
                    > spec.budget_minor * BUDGET_BAND_TOLERANCE_NUM
                )
                add(
                    "budget",
                    OVER_BUDGET_NOTE,
                    severity="blocking" if over_band else "warning",
                )

    if strict and spec.interests:
        scheduled_tags = [tag for poi in scheduled_pois for tag in poi.tags]
        available_tags = [tag for poi in pois.values() for tag in poi.tags]
        missing_interests = [
            interest
            for interest in spec.interests
            if canonical_overlap(scheduled_tags, [interest]) == 0
        ]
        covered = len(spec.interests) - len(missing_interests)
        if covered * 5 < len(spec.interests) * 4:  # < 80%
            for interest in missing_interests:
                available = canonical_overlap(available_tags, [interest]) > 0
                sev = "blocking" if available else "warning"
                msg = (
                    f"Interest '{interest}' is not covered even though matching places exist."
                    if available
                    else f"Interest '{interest}' has no matching places in the candidate list."
                )
                add("unsupported_claim", msg, severity=sev)

    if spec.dietary:
        if strict:
            _check_dietary_strict(spec, scheduled_pois, add)
        else:
            add("dietary", f"Food places were not checked for: {', '.join(spec.dietary)}.")

    unpriced = [
        line.label
        for line in (trip.lines if trip is not None else [])
        if line.id.startswith("poi:") and line.amount_minor == 0
    ]
    if unpriced:
        add(
            "unsupported_claim",
            f"No price is known for {_some(unpriced)}; these count as zero in the total.",
        )
    passed = (
        not any(issue.severity == "blocking" for issue in issues) if strict else not issues
    )
    return CriticResult(
        verdict=CriticVerdict(passed=passed, issues=issues),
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
