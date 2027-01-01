"""Deterministic post-plan execution (CP4).

Hosts the pieces that turn an approved action into a new report. This module has no
model, provider, or network dependency: every number comes from the frozen kernel run
over the report's own final cost lines.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from agents.confirmed_trip import (
    brief_currency,
    build_inventory_requests,
    build_rental_inventory_request,
    compile_confirmed_input,
)
from agents.estimator import per_diem_lines, poi_lines
from agents.explainer import _template_explainer, build_final_report
from agents.gateway_estimator import estimate_confirmed_inventory
from agents.kernel import run_kernel
from agents.models import (
    DraftItinerary,
    EstimatorResult,
    FinalReport,
    FlightSelectionRecord,
    HotelSelectionRecord,
    SectionFreshness,
    SectionState,
)
from agents.no_model import RULE_CHECK_CAVEAT, notes_after_change
from agents.refinements import check_refinement_allowed
from agents.retrieval import retrieve_candidates
from core.db import KnowledgeBase
from core.itinerary.balanced import STOPS_PER_DAY, BalancedComposer
from core.itinerary.compose import ScheduleWarning, build_final_schedule
from core.itinerary.edits import apply_edit
from core.models import CostedTrip, OptimizationPrefs, SpendCategory, SpendLineItem
from core.travel_taxonomy import TravelCategory, canonical_travel_category
from core.trip_models import ItineraryDay, ItineraryEdit, RetrievalContext, TripSpec
from gateway.travel.contracts import FlightSearchRequest
from gateway.travel.product import (
    TravelInventorySnapshot,
    TravelInventorySummary,
    refresh_inventory_freshness,
)
from gateway.travel.service import TravelInventoryService
from planning.answers import QuestionId
from planning.contracts import ConfirmedBriefSnapshot, TripBrief
from planning.post_plan import (
    ProviderInvalidatingChange,
    ScopedItineraryReplan,
    apply_brief_patch,
)

_ADMITTED_CATEGORIES = (SpendCategory.FLIGHTS, SpendCategory.HOTELS)


@dataclass(frozen=True)
class PostPlanExecutionResult:
    report: FinalReport
    brief: TripBrief
    inventory_snapshot: TravelInventorySnapshot | None = None


def _inventory_with_choice(
    inventory: TravelInventorySummary | None,
    record: HotelSelectionRecord | FlightSelectionRecord,
    line: SpendLineItem,
) -> TravelInventorySummary | None:
    """Name the chosen quote as the one the plan is costed from; the old one stays an option."""
    if inventory is None or record.source != "inventory_quote":
        return inventory
    domain = "hotel" if isinstance(record, HotelSelectionRecord) else "flight"
    chosen = next(
        (q for q in inventory.alternatives if q.domain == domain and q.quote_id == record.quote_id),
        None,
    )
    if chosen is None:
        return inventory
    previous = inventory.hotel if domain == "hotel" else inventory.flight
    return inventory.model_copy(
        update={
            domain: chosen.model_copy(
                update={
                    "selected": True,
                    "alternative": False,
                    "converted_amount_minor": line.amount_minor,
                }
            ),
            "alternatives": [
                *(
                    [previous.model_copy(update={"selected": False, "alternative": True})]
                    if previous is not None
                    else []
                ),
                *(q for q in inventory.alternatives if q is not chosen),
            ],
        }
    )


def _with_choice(lines: list[SpendLineItem], chosen: SpendLineItem) -> list[SpendLineItem]:
    """The plan's lines with ``chosen`` as the only one of its kind, added if there was none."""
    if any(line.category is chosen.category for line in lines):
        return [chosen if line.category is chosen.category else line for line in lines]
    flights = [line for line in lines if line.category is SpendCategory.FLIGHTS]
    return [*flights, chosen, *(line for line in lines if line not in flights)]


def _notes_without_choice(report: FinalReport, domain: Literal["hotel", "flight"]) -> list[str]:
    """The plan's own notes, minus those about the hotel or flight that is being replaced."""
    record = report.hotel_selection if domain == "hotel" else report.flight_selection
    if record is not None:
        about_it = [*record.assumptions, *record.limitations]
    else:  # still the one the planner picked, whose notes came with its price
        inventory = report.travel_inventory
        quote = getattr(inventory, domain) if inventory is not None else None
        about_it = list(quote.limitations) if quote is not None else []
    return _without(_without(report.assumptions, report.optimizer_result.assumptions), about_it)


def recompute_hotel_selection(
    report: FinalReport,
    *,
    hotel_line: SpendLineItem,
    record: HotelSelectionRecord,
    kb: KnowledgeBase,
    now: datetime,
) -> FinalReport:
    """Re-run the frozen financial engine with one explicitly selected hotel line."""
    lines = _with_choice(report.costed_trip.lines, hotel_line)
    costed_trip = report.costed_trip.model_copy(update={"lines": lines})
    previous_assumptions = _notes_without_choice(report, "hotel")
    estimate = EstimatorResult(
        costed_trip=costed_trip,
        flight=report.flights_pick,
        hotel=report.hotel_pick,
        assumptions=[*previous_assumptions, *record.assumptions, *record.limitations],
    )
    kernel = run_kernel(report.trip_spec, estimate, kb, booking_date=costed_trip.booking_date)
    retrieval = retrieve_candidates(report.trip_spec, kb)
    rebuilt = build_final_report(
        report.trip_spec,
        report.itinerary,
        estimate,
        kernel,
        retrieval,
        critic_caveats=report.caveats,
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id=report.trace_id,
        region_capability=report.region_capability,
        freshness=SectionFreshness(
            budget=SectionState.RECOMPUTED,
            payment_strategy=SectionState.RECOMPUTED,
            itinerary=report.freshness.itinerary,
            prose=SectionState.STALE,
            critic_verdict=report.freshness.critic_verdict,
            edit_count=report.freshness.edit_count + 1,
        ),
        kb=kb,
    )
    return rebuilt.model_copy(
        update={
            "travel_inventory": _inventory_with_choice(report.travel_inventory, record, hotel_line),
            "weather_context": report.weather_context,
            "hotel_selection": record,
            "flight_selection": report.flight_selection,
        }
    )


def recompute_flight_selection(
    report: FinalReport,
    *,
    flight_line: SpendLineItem,
    record: FlightSelectionRecord,
    kb: KnowledgeBase,
    now: datetime,
) -> FinalReport:
    """Re-run the frozen financial engine with one explicitly selected flight line."""
    lines = _with_choice(report.costed_trip.lines, flight_line)
    previous_assumptions = _notes_without_choice(report, "flight")
    estimate = EstimatorResult(
        costed_trip=report.costed_trip.model_copy(update={"lines": lines}),
        flight=report.flights_pick,
        hotel=report.hotel_pick,
        assumptions=[*previous_assumptions, *record.assumptions, *record.limitations],
    )
    kernel = run_kernel(
        report.trip_spec, estimate, kb, booking_date=report.costed_trip.booking_date
    )
    rebuilt = build_final_report(
        report.trip_spec,
        report.itinerary,
        estimate,
        kernel,
        retrieve_candidates(report.trip_spec, kb),
        critic_caveats=report.caveats,
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id=report.trace_id,
        region_capability=report.region_capability,
        freshness=SectionFreshness(
            budget=SectionState.RECOMPUTED,
            payment_strategy=SectionState.RECOMPUTED,
            itinerary=report.freshness.itinerary,
            prose=SectionState.STALE,
            critic_verdict=report.freshness.critic_verdict,
            edit_count=report.freshness.edit_count + 1,
        ),
        kb=kb,
    )
    return rebuilt.model_copy(
        update={
            "travel_inventory": _inventory_with_choice(
                report.travel_inventory, record, flight_line
            ),
            "weather_context": report.weather_context,
            "hotel_selection": report.hotel_selection,
            "flight_selection": record,
        }
    )


def spec_for_brief(base: TripSpec, brief: TripBrief) -> TripSpec:
    """Project a confirmed brief onto the existing kernel request shape."""
    essentials = brief.trip_essentials
    budget = brief.budget_and_objective
    rhythm = brief.daily_rhythm
    objective_map = {
        "lowest_cash": "min_cash_outlay",
        "highest_value": "max_savings",
        "balanced": "max_savings",
        "convenience": "simplicity",
    }
    return base.model_copy(
        update={
            "home_country": brief.home.home_country,
            "origin_city": essentials.origin,
            "destination_city": essentials.destination,
            "start_date": essentials.start_date,
            "end_date": essentials.end_date,
            "travelers": essentials.travelers,
            "budget_minor": budget.budget_minor if budget else None,
            "budget_currency": brief_currency(brief),
            "style": budget.travel_style if budget else "balanced",
            "interests": (
                brief.experiences_and_food.interests if brief.experiences_and_food else []
            ),
            "pace": rhythm.pace if rhythm and rhythm.pace != "no_preference" else "moderate",
            "dietary": (
                brief.hard_constraints.dietary if brief.hard_constraints.has_constraints else []
            ),
            "wallet": brief.wallet,
            "optimization": OptimizationPrefs(objective=objective_map[budget.objective])
            if budget
            else base.optimization,
        }
    )


def _report_from_estimate(
    report: FinalReport,
    *,
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult,
    kb: KnowledgeBase,
    now: datetime,
    inventory: TravelInventorySummary | None = None,
) -> FinalReport:
    del now
    retrieval = retrieve_candidates(spec, kb)
    kernel = run_kernel(spec, estimate, kb, booking_date=report.costed_trip.booking_date)
    rebuilt = build_final_report(
        spec,
        itinerary,
        estimate,
        kernel,
        retrieval,
        critic_caveats=_notes_for(
            report,
            spec=spec,
            itinerary=itinerary,
            warnings=build_final_schedule(itinerary, spec, retrieval).warnings,
            estimate=estimate,
            retrieval=retrieval,
            kb=kb,
        ),
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id=report.trace_id,
        region_capability=report.region_capability,
        freshness=report.freshness,
        kb=kb,
    )
    weather_context = (
        report.weather_context
        if (
            spec.destination_city == report.trip_spec.destination_city
            and spec.start_date == report.trip_spec.start_date
            and spec.end_date == report.trip_spec.end_date
        )
        else rebuilt.weather_context
    )
    return rebuilt.model_copy(
        update={
            "travel_inventory": inventory,
            "weather_context": weather_context,
            "hotel_selection": report.hotel_selection,
            "flight_selection": report.flight_selection,
        }
    )


def _only_slows_down(action: ScopedItineraryReplan, spec: TripSpec) -> bool:
    return (
        action.day_theme is None
        and action.patch is not None
        and all(e.question_id is QuestionId.DAILY_RHYTHM for e in action.patch.entries)
        and spec.pace == "relaxed"
    )


def _lighter_day(
    day: ItineraryDay, action: ScopedItineraryReplan, spec: TripSpec, retrieval: RetrievalContext
) -> ItineraryDay:
    """Fewer of the stops this day already has, never other ones and never an empty day."""
    places = {poi.id: poi for poi in retrieval.pois}
    own = [places[item.poi_id] for item in day.items if item.poi_id in places]
    most = STOPS_PER_DAY[spec.pace]
    if action.scope == "dates":  # this very day was asked to be lighter
        most = min(most, max(1, len(day.items) - 1))
    if len(day.items) <= most:
        return day
    planned = BalancedComposer().plan_days(spec, own, [day.date], max_stops=most)[0]
    return planned if planned.items else day


def replan_scoped_itinerary(
    report: FinalReport,
    action: ScopedItineraryReplan,
    *,
    brief: TripBrief,
    kb: KnowledgeBase,
    now: datetime,
) -> PostPlanExecutionResult:
    """Build a local deterministic candidate and splice only approved dates."""
    spec = spec_for_brief(report.trip_spec, brief)
    retrieval = retrieve_candidates(spec, kb)
    candidate_spec = spec
    if action.scope == "dates" and action.patch is not None:
        # A day-local preference leaves the brief alone, so it has to shape the new day here.
        candidate_spec = spec_for_brief(spec, apply_brief_patch(brief, action.patch))
        retrieval = retrieve_candidates(candidate_spec, kb)
    if action.day_theme:
        theme_interests = [
            token
            for token in action.day_theme.split()
            if canonical_travel_category(token) != TravelCategory.OTHER
        ]
        if theme_interests:
            candidate_spec = candidate_spec.model_copy(update={"interests": theme_interests})
            retrieval = retrieve_candidates(candidate_spec, kb)
    affected = set(action.affected_dates)
    # A stop that stays on another day must not be planned a second time.
    kept = {
        item.poi_id
        for day in report.itinerary.days
        if day.date not in affected
        for item in day.items
    }
    unused = [poi for poi in retrieval.pois if poi.id not in kept]
    if unused:
        retrieval = retrieval.model_copy(update={"pois": unused})
    changing = [day for day in report.itinerary.days if day.date in affected]
    if _only_slows_down(action, candidate_spec):
        planned = [_lighter_day(day, action, candidate_spec, retrieval) for day in changing]
    else:
        planned = BalancedComposer().plan_days(
            candidate_spec, retrieval.pois, [day.date for day in changing]
        )
    planned_by_date = {day.date: day for day in planned}
    days = [planned_by_date.get(day.date, day) for day in report.itinerary.days]
    itinerary = report.itinerary.model_copy(update={"days": days})
    rebuilt = recompute_confirmed_report(report, itinerary=itinerary, spec=spec, kb=kb, now=now)
    return PostPlanExecutionResult(report=rebuilt, brief=brief)


def refresh_provider_inventory(
    report: FinalReport,
    action: ProviderInvalidatingChange,
    *,
    brief: TripBrief,
    retained_snapshot: TravelInventorySnapshot | None,
    kb: KnowledgeBase,
    now: datetime,
    inventory_service: TravelInventoryService,
    requested_domains: set[str],
) -> PostPlanExecutionResult:
    """Refresh only server-derived invalidated domains through the sample gateway."""
    del action
    spec = spec_for_brief(report.trip_spec, brief)
    itinerary = report.itinerary
    expected_dates = [spec.start_date + timedelta(days=offset) for offset in range(spec.nights)]
    if [day.date for day in itinerary.days] != expected_dates:
        itinerary = BalancedComposer().compose(spec, retrieve_candidates(spec, kb)).itinerary
    confirmed = ConfirmedBriefSnapshot(revision=1, brief=brief, confirmed_at=now)
    compiled = compile_confirmed_input(confirmed)
    flight_request, hotel_request = build_inventory_requests(compiled, itinerary)
    # The route supplies a sample-only TravelInventoryService. The object protocol
    # keeps this module independent from API construction and makes raising test
    # transports straightforward.
    requested = set(requested_domains)
    if not requested <= {"flight", "hotel"} or not requested:
        raise ValueError("provider invalidation must name at least one inventory domain")
    if retained_snapshot is not None:
        if "flight" not in requested and flight_request != retained_snapshot.flight_request:
            raise ValueError("retained flight evidence does not match the confirmed request")
        if "hotel" not in requested and hotel_request != retained_snapshot.hotel_request:
            raise ValueError("retained hotel evidence does not match the confirmed request")
        if not retained_snapshot.is_current(now) and requested != {"flight", "hotel"}:
            raise ValueError("retained inventory evidence has expired")
        if flight_request == retained_snapshot.flight_request and "flight" not in requested:
            requested.discard("flight")
        if hotel_request == retained_snapshot.hotel_request and "hotel" not in requested:
            requested.discard("hotel")
    # With nothing kept from the last search, the other half has to be looked up again too.
    searched = requested if retained_snapshot is not None else {"flight", "hotel"}
    rental_request = (
        build_rental_inventory_request(compiled, hotel_request) if "hotel" in searched else None
    )
    fresh = asyncio.run(
        inventory_service.search(
            flight_request, hotel_request, domains=searched, rental=rental_request
        )
    )
    if retained_snapshot is not None:
        fresh = fresh.model_copy(
            update={
                "flights": fresh.flights if "flight" in requested else retained_snapshot.flights,
                "flight_observations": fresh.flight_observations
                if "flight" in requested
                else retained_snapshot.flight_observations,
                "hotels": fresh.hotels if "hotel" in requested else retained_snapshot.hotels,
                "rental_discoveries": fresh.rental_discoveries
                if "hotel" in requested
                else retained_snapshot.rental_discoveries,
                "flight_scopes": fresh.flight_scopes
                if "flight" in requested
                else retained_snapshot.flight_scopes,
                "hotel_scopes": fresh.hotel_scopes
                if "hotel" in requested
                else retained_snapshot.hotel_scopes,
            }
        )
    fresh = fresh.model_copy(
        update={
            "inventory_revision": (
                retained_snapshot.inventory_revision + 1 if retained_snapshot else 1
            )
        }
    )
    estimate_result = estimate_confirmed_inventory(
        spec, itinerary, kb, fresh, booking_date=report.costed_trip.booking_date
    )
    rebuilt = _report_from_estimate(
        report,
        spec=spec,
        itinerary=itinerary,
        estimate=estimate_result.estimate,
        kb=kb,
        now=now,
        inventory=_keep_award_note(report, estimate_result.summary, flight_request),
    )
    # A refreshed search domain has different server-owned evidence.  A previously
    # accepted estimate must not silently survive an incompatible request.
    if "flight" in requested_domains:
        rebuilt = rebuilt.model_copy(update={"flight_selection": None})
    elif report.flight_selection is not None:
        # Rebuilding a hotel-only refresh selects the gateway default flight. Put
        # the already accepted line back through the same frozen kernel instead of
        # retaining a selection record that no longer matches the budget.
        accepted_flight = next(
            line for line in report.costed_trip.lines if line.category is SpendCategory.FLIGHTS
        )
        rebuilt = recompute_flight_selection(
            rebuilt,
            flight_line=accepted_flight,
            record=report.flight_selection,
            kb=kb,
            now=now,
        )
    if "hotel" in requested_domains:
        rebuilt = rebuilt.model_copy(update={"hotel_selection": None})
    elif report.hotel_selection is not None:
        accepted_hotel = next(
            line for line in report.costed_trip.lines if line.category is SpendCategory.HOTELS
        )
        rebuilt = recompute_hotel_selection(
            rebuilt,
            hotel_line=accepted_hotel,
            record=report.hotel_selection,
            kb=kb,
            now=now,
        )
    return PostPlanExecutionResult(report=rebuilt, brief=brief, inventory_snapshot=fresh)


def _keep_award_note(
    report: FinalReport, refreshed: TravelInventorySummary, flight: FlightSearchRequest
) -> TravelInventorySummary:
    """Carry award seats seen earlier into a refreshed report, without searching again.

    Seats seen for another date, route, cabin or party size would mislead, so those are
    dropped and the report says so.
    """
    before = report.travel_inventory
    if before is None:
        return refreshed
    party = max(1, flight.travelers.adults + flight.travelers.children)
    kept = [
        row
        for row in before.award_sightings
        if (row.origin, row.destination, row.depart_date, row.cabin, row.travelers)
        == (flight.origin, flight.destination, flight.depart_date, flight.cabin, party)
        and (not flight.nonstop_only or row.stops == 0)
    ]
    if before.award_sightings and not kept:
        note = "Award seats were not checked again after your change."
        return refreshed.model_copy(update={"limitations": [*refreshed.limitations, note]})
    return refreshed.model_copy(update={"award_sightings": kept})


def _without(items: list[str], remove: list[str]) -> list[str]:
    """``items`` minus one occurrence per entry of ``remove`` (order preserved)."""
    pending = Counter(remove)
    kept: list[str] = []
    for item in items:
        if pending[item] > 0:
            pending[item] -= 1
        else:
            kept.append(item)
    return kept


def _notes_for(
    report: FinalReport,
    *,
    spec: TripSpec,
    itinerary: DraftItinerary,
    warnings: list[ScheduleWarning],
    estimate: EstimatorResult,
    retrieval: RetrievalContext,
    kb: KnowledgeBase,
) -> list[str]:
    """The report's notes for a changed plan: nothing about stops or dates it no longer has."""
    previous = build_final_schedule(
        report.itinerary, report.trip_spec, retrieve_candidates(report.trip_spec, kb)
    ).warnings
    kept = _without(report.caveats, [warning.message for warning in previous])
    if RULE_CHECK_CAVEAT in kept:  # planned without a model, so every check can run again
        return notes_after_change(kept, spec, itinerary, warnings, estimate, retrieval)
    return [*kept, *(warning.message for warning in warnings)]


def recompute_confirmed_report(
    report: FinalReport,
    *,
    itinerary: DraftItinerary,
    spec: TripSpec,
    kb: KnowledgeBase,
    now: datetime,
) -> FinalReport:
    """Rebuild a confirmed report for an edited itinerary from its admitted evidence.

    The admitted flight and hotel cost lines are carried over byte for byte (their ids,
    amounts, scopes and channels were fixed when the evidence was admitted). Activity and
    per-diem lines are rebuilt for the edited itinerary. The kernel then runs **once, on
    that final costed trip**, and every total, payment allocation and transfer
    recommendation is assembled from its result. Nothing is replaced after assembly.

    ``now`` is the caller's one injected clock. It only ages the shown prices, so one that has
    run out stops being called live; whether an expired price may be chosen is decided by the
    service layer before this function runs.
    """
    retrieval = retrieve_candidates(spec, kb)
    scheduled = build_final_schedule(itinerary, spec, retrieval)

    admitted: list[SpendLineItem] = [
        line for line in report.costed_trip.lines if line.category in _ADMITTED_CATEGORIES
    ]
    activity_lines, activity_assumptions = poi_lines(spec, scheduled.itinerary, kb)
    per_diem, per_diem_assumptions = per_diem_lines(spec, kb)
    costed_trip = CostedTrip(
        id=f"{spec.origin_city}-{spec.destination_city}-{spec.start_date.isoformat()}",
        origin=spec.origin_city,
        destination=spec.destination_city,
        home_currency=report.costed_trip.home_currency,
        booking_date=report.costed_trip.booking_date,
        trip_start_date=spec.start_date,
        lines=[*admitted, *activity_lines, *per_diem],
    )

    # Assumptions: keep the evidence-derived ones the report already carried and replace
    # only those this module regenerates (activity and per-diem) for the edited itinerary.
    previous_estimate_assumptions = _without(
        report.assumptions, report.optimizer_result.assumptions
    )
    previous_dynamic = [
        *poi_lines(report.trip_spec, report.itinerary, kb)[1],
        *per_diem_lines(report.trip_spec, kb)[1],
    ]
    estimate = EstimatorResult(
        costed_trip=costed_trip,
        flight=report.flights_pick,
        hotel=report.hotel_pick,
        assumptions=[
            *_without(previous_estimate_assumptions, previous_dynamic),
            *activity_assumptions,
            *per_diem_assumptions,
        ],
    )
    kernel = run_kernel(spec, estimate, kb, booking_date=report.costed_trip.booking_date)

    caveats = _notes_for(
        report,
        spec=spec,
        itinerary=scheduled.itinerary,
        warnings=scheduled.warnings,
        estimate=estimate,
        retrieval=retrieval,
        kb=kb,
    )
    freshness = SectionFreshness(
        budget=SectionState.RECOMPUTED,
        payment_strategy=SectionState.RECOMPUTED,
        itinerary=SectionState.RECOMPUTED,
        prose=SectionState.STALE,
        critic_verdict=SectionState.STALE,
        edit_count=report.freshness.edit_count + 1,
    )
    rebuilt = build_final_report(
        spec,
        scheduled.itinerary,
        estimate,
        kernel,
        retrieval,
        critic_caveats=caveats,
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id=report.trace_id,
        region_capability=report.region_capability,
        freshness=freshness,
        kb=kb,
    )
    inventory = report.travel_inventory
    if inventory is not None:
        # The report's edit counter, independent of evidence generation and expiry.
        inventory = refresh_inventory_freshness(inventory, now=now).model_copy(
            update={"inventory_revision": inventory.inventory_revision + 1}
        )
    weather_context = (
        report.weather_context
        if (
            spec.destination_city == report.trip_spec.destination_city
            and spec.start_date == report.trip_spec.start_date
            and spec.end_date == report.trip_spec.end_date
        )
        else rebuilt.weather_context
    )
    return rebuilt.model_copy(
        update={
            "travel_inventory": inventory,
            "weather_context": weather_context,
            "hotel_selection": report.hotel_selection,
            "flight_selection": report.flight_selection,
        }
    )


def recompute_confirmed_edit(
    report: FinalReport,
    edit: ItineraryEdit,
    *,
    kb: KnowledgeBase,
    now: datetime,
) -> FinalReport:
    """Apply one typed itinerary edit to a confirmed report and recompute it."""
    check_refinement_allowed(report.freshness.edit_count)
    retrieval = retrieve_candidates(report.trip_spec, kb)
    edited = apply_edit(
        report.itinerary,
        edit,
        candidate_pois=retrieval.pois,
        poi_evidence=retrieval.poi_provenance,
    )
    return recompute_confirmed_report(
        report, itinerary=edited, spec=report.trip_spec, kb=kb, now=now
    )
