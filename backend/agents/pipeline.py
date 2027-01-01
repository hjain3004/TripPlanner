from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any
from uuid import uuid4

from agents.config import load_agent_config
from agents.confirmed_trip import (
    ConfirmedTripInput,
    build_award_request,
    build_inventory_requests,
    build_rental_inventory_request,
    validate_confirmed_intake,
)
from agents.critic import run_critic
from agents.estimator import estimate_costed_trip
from agents.explainer import run_explainer
from agents.gateway_estimator import (
    GatewayEstimateResult,
    LiveGatewayEstimate,
    choose_window_dates,
    estimate_confirmed_inventory,
    estimate_costed_trip_with_live_gateway,
    evaluate_live_awards,
    reprice_live_estimate_for_itinerary,
)
from agents.intake import run_intake
from agents.kernel import run_kernel
from agents.llm import LLMClient
from agents.models import PipelineStatus, PlannerResult, PlanResponse, RegionCapability
from agents.no_model import DeterministicLLMClient, check_without_model
from agents.planner import run_brief_planner, run_planner
from agents.retrieval import (
    resolve_destination_city,
    retrieve_candidates,
)
from agents.structured_input import PREFERENCE_FIELDS, apply_authoritative_fields
from agents.trace import TraceRecorder
from core.db import KnowledgeBase
from core.models import UserWallet
from core.trip_models import TripSpec
from gateway.catalog.activate import active_catalog_summary
from gateway.catalog.regions import get_region
from gateway.travel.live_orchestrator import GatewayProviderFactories
from gateway.travel.product import TravelInventorySnapshot
from gateway.travel.registry import gateway_live_enabled_from_env
from gateway.travel.service import TravelInventoryService
from gateway.weather.planning import WeatherContextService

DESTINATION_DATA_MISSING = "DESTINATION_DATA_MISSING"
MAX_CRITIC_REPLAN_LOOPS = load_agent_config().llm["critic"].max_replan_loops or 2


def build_region_capability(destination_iata: str, catalog_root: Path) -> RegionCapability | None:
    """Honest, request-time capability report for a destination.

    Reads the small activation summary sidecar rather than the full catalog
    (which can run tens of megabytes) just to learn a place count.
    """
    region = get_region(destination_iata)
    if region is None:
        return None

    summary = active_catalog_summary(catalog_root, catalog_id=region.catalog_id)
    if summary is None:
        from gateway.live_places import places_root

        summary = active_catalog_summary(places_root(), catalog_id=region.catalog_id)

    if summary is not None:
        catalog_status = "active"
        place_count = summary.place_count
    elif (catalog_root / f".provisioning_{region.catalog_id}").exists():
        catalog_status = "provisioning"
        place_count = 0
    else:
        catalog_status = "absent"
        place_count = 0

    gaps: list[str] = []
    if not region.budget_supported:
        gaps.append(f"We have no exchange rate or daily costs for {region.currency} yet.")

    return RegionCapability(
        region=region.iata,
        catalog_status=catalog_status,
        place_count=place_count,
        budget_supported=region.budget_supported,
        known_gaps=gaps,
    )


def _no_destination_data(destination: str) -> str:
    return (
        f"We could not get any places or prices for {resolve_destination_city(destination)} just "
        "now, so a plan could not be made. Please try again in a few minutes."
    )


def run_pipeline(
    raw_request: str,
    kb: KnowledgeBase,
    llm: LLMClient,
    registry: Any = None,
    *,
    booking_date: date,
    trace_dir: Path | None = None,
    on_stage: Callable[[int, str], None] | None = None,
    confirmed_input: ConfirmedTripInput | None = None,
    inventory_service: TravelInventoryService | None = None,
    on_inventory: Callable[[GatewayEstimateResult], None] | None = None,
    weather_service: WeatherContextService | None = None,
    authority: TripSpec | None = None,
    wallet_override: UserWallet | None = None,
    gateway_factories: GatewayProviderFactories | None = None,
    gateway_budget_db_path: Path | str | None = None,
    two_call: bool = False,
    destination: str | None = None,
) -> PlanResponse:
    trace_id = uuid4().hex
    trace = TraceRecorder(trace_id, trace_dir)
    without_model = isinstance(llm, DeterministicLLMClient)
    model_label = "rules" if without_model else "llm"
    # Without a model both paths are the same rules, so there is nothing to choose.
    two_call = two_call and not without_model

    if on_stage is not None:
        on_stage(1, "intake")
    intake = run_intake(
        raw_request,
        kb,
        llm,
        authority=confirmed_input.authority if confirmed_input is not None else authority,
        today=booking_date,
        wallet_supplied=wallet_override is not None,
        skip_model_when_known=two_call,
        destination=destination,
    )
    trace.record("intake", intake, model=f"{model_label}:intake")
    if intake.runtime_error is not None:
        return PlanResponse(
            status=PipelineStatus.ERROR,
            trace_id=trace_id,
            error=intake.runtime_error,
            error_code=intake.runtime_error_code,
        )
    if intake.needs_clarification or intake.trip_spec is None:
        return PlanResponse(
            status=PipelineStatus.NEEDS_CLARIFICATION,
            trace_id=trace_id,
            unresolved=intake.unresolved,
            destination_ideas=intake.destination_ideas,
        )

    spec = intake.trip_spec
    if confirmed_input is not None:
        try:
            spec = validate_confirmed_intake(spec, confirmed_input)
        except ValueError as exc:
            return PlanResponse(
                status=PipelineStatus.NEEDS_CLARIFICATION,
                trace_id=trace_id,
                unresolved=[str(exc)],
            )
        authority = confirmed_input.authority

    # Server-owned facts beat the model's reading: identity fields must agree, and the
    # preference fields (interests, pace, dietary) are replaced silently but traced.
    if authority is not None:
        before = spec
        spec, mismatched = apply_authoritative_fields(spec, authority)
        if mismatched:
            return PlanResponse(
                status=PipelineStatus.NEEDS_CLARIFICATION,
                trace_id=trace_id,
                unresolved=["Trip facts do not match intake: " + ", ".join(mismatched)],
            )
        trace.record(
            "authority",
            {name: getattr(spec, name) for name in PREFERENCE_FIELDS},
            attributes={
                "overridden": [
                    name
                    for name in PREFERENCE_FIELDS
                    if getattr(before, name) != getattr(spec, name)
                ]
            },
        )

    # A wallet supplied with the request replaces the model's reading; unknown cards are refused.
    if wallet_override is not None:
        unknown = [card for card in wallet_override.card_ids if not kb.has_card(card)]
        if unknown:
            return PlanResponse(
                status=PipelineStatus.NEEDS_CLARIFICATION,
                trace_id=trace_id,
                unresolved=[f"unknown card id: {card}" for card in sorted(set(unknown))],
            )
        spec = spec.model_copy(update={"wallet": wallet_override.model_copy(deep=True)})
        trace.record("wallet", wallet_override, attributes={"source": "request"})

    # "A week in March": leave on the cheapest day found before anything is planned on dates.
    date_notes: list[str] = []
    if spec.date_window_end is not None and confirmed_input is None:
        spec, date_notes = choose_window_dates(
            spec,
            plan_id=trace_id,
            live=gateway_live_enabled_from_env(),
            provider_factories=gateway_factories,
            budget_db_path=gateway_budget_db_path,
        )
        trace.record("window", spec, attributes={"start_date": spec.start_date.isoformat()})

    region_cap = build_region_capability(spec.destination_city, Path("catalogs"))

    # Sorted so that two trips differing only in the order of their interests share one place list.
    ranked_for = (
        spec.model_copy(update={"interests": sorted(spec.interests, key=str.casefold)})
        if two_call
        else spec
    )
    retrieval = retrieve_candidates(ranked_for, kb)
    trace.record("retrieval", retrieval)

    if on_stage is not None:
        on_stage(2, "itinerary")
    planner: PlannerResult
    reuse: dict[str, str] = {}
    if two_call:
        planner = brief_result = run_brief_planner(spec, retrieval, llm)
        reuse = {
            "reuse_key": brief_result.reuse_key,
            "prompt_version": brief_result.prompt_version,
        }
    else:
        planner = run_planner(spec, retrieval, llm)
    trace.record(
        "planner",
        planner,
        model=f"{model_label}:planner",
        attributes={
            "used_fallback": planner.used_fallback,
            "repair_attempted": planner.repair_attempted,
            **reuse,
        },
    )
    itinerary = planner.itinerary
    planner_caveats = list(planner.caveats)

    if on_stage is not None:
        on_stage(3, "costing")
    confirmed_snapshot: TravelInventorySnapshot | None = None
    gateway_estimate: GatewayEstimateResult | None = None
    live_estimate: LiveGatewayEstimate | None = None
    live_gateway_active = gateway_live_enabled_from_env()
    if confirmed_input is not None and inventory_service is not None:
        import asyncio

        flight_request, hotel_request = build_inventory_requests(confirmed_input, itinerary)
        rental_request = build_rental_inventory_request(confirmed_input, hotel_request)
        confirmed_snapshot = asyncio.run(
            inventory_service.search(
                flight_request,
                hotel_request,
                rental=rental_request,
                award=build_award_request(flight_request),
            )
        )
        confirmed_snapshot = inventory_service.revalidate(confirmed_snapshot)
        gateway_estimate = estimate_confirmed_inventory(
            spec, itinerary, kb, confirmed_snapshot, booking_date=booking_date
        )
        estimate = gateway_estimate.estimate
    elif live_gateway_active:
        live_estimate = estimate_costed_trip_with_live_gateway(
            spec,
            itinerary,
            kb,
            booking_date=booking_date,
            plan_id=trace_id,
            provider_factories=gateway_factories,
            budget_db_path=gateway_budget_db_path,
        )
        estimate = live_estimate.estimate
    else:
        estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=booking_date)
    trace.record("estimator", estimate)
    if (
        (without_model or two_call)
        and not estimate.costed_trip.lines
        and not any(day.items for day in itinerary.days)
    ):
        # No places, no prices and no model to add any: an empty, zero-cost report would look
        # like a plan.
        return PlanResponse(
            status=PipelineStatus.ERROR,
            trace_id=trace_id,
            error=_no_destination_data(spec.destination_city),
            error_code=DESTINATION_DATA_MISSING,
        )
    if on_stage is not None:
        on_stage(4, "optimizing")
    kernel = run_kernel(spec, estimate, kb, booking_date=booking_date)
    if live_estimate is not None and live_estimate.award_quotes:
        merged_advice = evaluate_live_awards(
            spec,
            estimate,
            kb,
            kernel.transfer_advice,
            live_estimate.award_quotes,
            booking_date=booking_date,
            cash_flight_is_round_trip=live_estimate.flight_is_round_trip,
        )
        if merged_advice is not None:
            kernel = kernel.model_copy(update={"transfer_advice": merged_advice})
    trace.record("optimizer", kernel)

    critic_caveats: list[str] = []
    for loop_index in range(MAX_CRITIC_REPLAN_LOOPS):
        if on_stage is not None:
            on_stage(5, "critic")
        if two_call:
            # The planner already repaired what these checks can find before anything was priced.
            critic = check_without_model(spec, itinerary, estimate, retrieval)
        else:
            critic = run_critic(spec, itinerary, estimate, kb, llm, retrieval)
        trace.record(
            "critic",
            critic,
            model="rules:critic" if two_call else f"{model_label}:critic",
            attributes={"loop_index": loop_index, "critic_skipped": critic.skipped},
        )
        critic_caveats.extend(critic.caveats)
        blocking = critic.verdict.blocking_issues
        if not blocking:
            break
        if loop_index == MAX_CRITIC_REPLAN_LOOPS - 1:
            critic_caveats.extend(issue.message for issue in blocking)
            break

        planner = run_planner(
            spec,
            retrieval,
            llm,
            revision_notes=[issue.message for issue in blocking],
        )
        trace.record(
            "planner",
            planner,
            model=f"{model_label}:planner",
            attributes={
                "used_fallback": planner.used_fallback,
                "repair_attempted": planner.repair_attempted,
                "revision_count": loop_index + 1,
            },
        )
        itinerary = planner.itinerary
        planner_caveats.extend(planner.caveats)
        if confirmed_snapshot is not None and gateway_estimate is not None:
            assert inventory_service is not None
            confirmed_snapshot = inventory_service.revalidate(confirmed_snapshot)
            gateway_estimate = estimate_confirmed_inventory(
                spec, itinerary, kb, confirmed_snapshot, booking_date=booking_date
            )
            estimate = gateway_estimate.estimate
        elif live_estimate is not None:
            live_estimate = reprice_live_estimate_for_itinerary(
                spec,
                itinerary,
                kb,
                live_estimate,
                booking_date=booking_date,
            )
            estimate = live_estimate.estimate
        else:
            estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=booking_date)
        trace.record("estimator", estimate, attributes={"revision_count": loop_index + 1})
        kernel = run_kernel(spec, estimate, kb, booking_date=booking_date)
        if live_estimate is not None and live_estimate.award_quotes:
            merged_advice = evaluate_live_awards(
                spec,
                estimate,
                kb,
                kernel.transfer_advice,
                live_estimate.award_quotes,
                booking_date=booking_date,
                cash_flight_is_round_trip=live_estimate.flight_is_round_trip,
            )
            if merged_advice is not None:
                kernel = kernel.model_copy(update={"transfer_advice": merged_advice})
        trace.record("optimizer", kernel, attributes={"revision_count": loop_index + 1})

    if on_stage is not None:
        on_stage(6, "explaining")
    report = run_explainer(
        spec,
        itinerary,
        estimate,
        kernel,
        retrieval,
        critic_caveats=[*planner_caveats, *critic_caveats],
        trace_id=trace_id,
        llm=llm,
        region_capability=region_cap,
        kb=kb,
        two_call=two_call,
    )
    if intake.assumptions or date_notes:
        report = report.model_copy(
            update={"assumptions": [*intake.assumptions, *date_notes, *report.assumptions]}
        )
    if gateway_estimate is not None:
        report = report.model_copy(update={"travel_inventory": gateway_estimate.summary})
        if on_inventory is not None:
            on_inventory(gateway_estimate)
    elif live_estimate is not None:
        merged_warnings = sorted({*report.provenance_warnings, *live_estimate.provenance_flags})
        report = report.model_copy(
            update={
                "travel_inventory": live_estimate.inventory_summary,
                "provenance_warnings": merged_warnings,
            }
        )
    if weather_service is not None:
        report = report.model_copy(
            update={
                "weather_context": weather_service.get_context_sync(
                    destination_iata=spec.destination_city,
                    trip_start=spec.start_date,
                    trip_end=spec.end_date,
                    plan_id=trace_id,
                )
            }
        )
    trace.record("explainer", report, model=f"{model_label}:explainer")
    return PlanResponse(status=PipelineStatus.OK, trace_id=trace_id, report=report)
