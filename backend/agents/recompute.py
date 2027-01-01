from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import uuid4

from agents.estimator import estimate_costed_trip, per_diem_lines, poi_lines
from agents.explainer import _template_explainer, build_final_report, run_explainer
from agents.kernel import run_kernel
from agents.llm import LLMClient
from agents.models import EstimatorResult, FinalReport, KernelResult, SectionFreshness, SectionState
from agents.pipeline import build_region_capability
from agents.refinements import check_refinement_allowed
from agents.retrieval import retrieve_candidates
from core.db import KnowledgeBase
from core.itinerary.compose import build_final_schedule
from core.itinerary.edits import apply_edit
from core.trip_models import DraftItinerary, ItineraryEdit, TripSpec
from gateway.travel.product import refresh_inventory_freshness


def _estimate_with_retained_prices(
    spec: TripSpec,
    itinerary: DraftItinerary,
    kb: KnowledgeBase,
    booking_date: date,
    retained: FinalReport | None,
) -> EstimatorResult:
    if retained is None or retained.travel_inventory is None:
        return estimate_costed_trip(spec, itinerary, kb, booking_date=booking_date)
    if (
        spec != retained.trip_spec
        or itinerary.hotel_area_id != retained.itinerary.hotel_area_id
        or [d.date for d in itinerary.days] != [d.date for d in retained.itinerary.days]
    ):
        raise ValueError("The retained prices belong to a different trip, stay area or dates.")
    # Prices and payment channels come exclusively from the server-owned report.
    travel_lines = [
        line for line in retained.costed_trip.lines if line.category.value in {"flights", "hotels"}
    ]
    pois, poi_notes = poi_lines(spec, itinerary, kb)
    daily, daily_notes = per_diem_lines(spec, kb)
    return EstimatorResult(
        costed_trip=retained.costed_trip.model_copy(
            update={"lines": [*travel_lines, *pois, *daily]}
        ),
        flight=retained.flights_pick,
        hotel=retained.hotel_pick,
        assumptions=list(dict.fromkeys([*retained.assumptions, *poi_notes, *daily_notes])),
    )


def _retain_evidence(report: FinalReport, retained: FinalReport | None) -> FinalReport:
    if retained is not None:
        report.travel_inventory = (
            refresh_inventory_freshness(retained.travel_inventory)
            if retained.travel_inventory is not None
            else None
        )
        report.hotel_selection = retained.hotel_selection
        report.flight_selection = retained.flight_selection
        report.weather_context = retained.weather_context
        report.provenance_warnings = list(
            dict.fromkeys([*report.provenance_warnings, *retained.provenance_warnings])
        )
    return report


def recompute_itinerary(
    spec: TripSpec,
    itinerary: DraftItinerary,
    edit: ItineraryEdit,
    kb: KnowledgeBase,
    *,
    booking_date: date,
    trace_id: str | None = None,
    previous_freshness: SectionFreshness | None = None,
    retained_report: FinalReport | None = None,
) -> FinalReport:
    """Deterministically recomputes cost, card/offer allocation, and validation warnings

    after a user itinerary edit without making any LLM calls.
    """
    check_refinement_allowed(previous_freshness.edit_count if previous_freshness else 0)
    retrieval = retrieve_candidates(spec, kb)
    edited_draft = apply_edit(
        itinerary,
        edit,
        candidate_pois=retrieval.pois,
        poi_evidence=retrieval.poi_provenance,
    )
    scheduled = build_final_schedule(edited_draft, spec, retrieval)

    estimate = _estimate_with_retained_prices(
        spec, scheduled.itinerary, kb, booking_date, retained_report
    )
    kernel = run_kernel(spec, estimate, kb, booking_date=booking_date)

    region_cap = build_region_capability(spec.destination_city, Path("catalogs"))

    caveats = [w.message for w in scheduled.warnings]
    explainer = _template_explainer(kernel, estimate.costed_trip.home_currency)

    prev_count = previous_freshness.edit_count if previous_freshness else 0
    freshness = SectionFreshness(
        budget=SectionState.RECOMPUTED,
        payment_strategy=SectionState.RECOMPUTED,
        itinerary=SectionState.RECOMPUTED,
        prose=SectionState.STALE,
        critic_verdict=SectionState.STALE,
        edit_count=prev_count + 1,
    )

    report = build_final_report(
        spec,
        scheduled.itinerary,
        estimate,
        kernel,
        retrieval,
        critic_caveats=caveats,
        explainer=explainer,
        trace_id=trace_id or uuid4().hex,
        region_capability=region_cap,
        freshness=freshness,
        kb=kb,
    )
    return _retain_evidence(report, retained_report)


def refresh_prose(
    spec: TripSpec,
    itinerary: DraftItinerary,
    kernel_result: KernelResult,
    kb: KnowledgeBase,
    llm: LLMClient,
    *,
    booking_date: date,
    trace_id: str | None = None,
    previous_freshness: SectionFreshness | None = None,
    retained_report: FinalReport | None = None,
) -> FinalReport:
    """Refreshes prose by running only the explainer LLM call site."""
    retrieval = retrieve_candidates(spec, kb)
    estimate = _estimate_with_retained_prices(spec, itinerary, kb, booking_date, retained_report)
    # Always worked out here: the amounts the caller sends are never the ones described.
    kernel_result = run_kernel(spec, estimate, kb, booking_date=booking_date)
    region_cap = build_region_capability(spec.destination_city, Path("catalogs"))

    prev = previous_freshness or SectionFreshness()
    freshness = SectionFreshness(
        budget=prev.budget,
        payment_strategy=prev.payment_strategy,
        itinerary=prev.itinerary,
        prose=SectionState.FRESH,
        critic_verdict=prev.critic_verdict,
        edit_count=prev.edit_count,
    )

    report = run_explainer(
        spec,
        itinerary,
        estimate,
        kernel_result,
        retrieval,
        critic_caveats=[],
        trace_id=trace_id or uuid4().hex,
        llm=llm,
        region_capability=region_cap,
        freshness=freshness,
        kb=kb,
    )

    return _retain_evidence(report, retained_report)
