from __future__ import annotations

from datetime import date

from agents.models import EstimatorResult, KernelResult, TripSpec
from core.db import KnowledgeBase
from core.home_currency import in_home_currency
from core.loyalty.catalog_loader import kb_with_current_transfer_rates
from core.models import AwardTarget, Recommendation, RecommendationKind, TransferAdvice
from core.optimizer import optimize
from core.transfer.pathfinder import find_transfer_plans


def _flight_cash_price_minor(estimate: EstimatorResult) -> int:
    for line in estimate.costed_trip.lines:
        if line.id.startswith("flight:"):
            return line.amount_minor
    return 0


def _award_target(spec: TripSpec, home_currency: str) -> AwardTarget:
    return AwardTarget(
        origin=spec.origin_city,
        destination=spec.destination_city,
        cabin="business",
        trip_type="round_trip",
        travelers=spec.travelers,
        home_currency=home_currency,
    )


def _baseline_valuations(
    spec: TripSpec, kb: KnowledgeBase
) -> tuple[dict[str, int], list[str]]:
    valuations: dict[str, int] = {}
    missing: list[str] = []
    for currency_id in sorted(spec.wallet.points_balances):
        best = kb.best_valuation_obj(currency_id)
        if best is not None and best.provenance.source_url:
            valuations[currency_id] = best.value_micro_major_per_point
        else:
            missing.append(currency_id)
    return valuations, missing


def run_kernel(
    spec: TripSpec,
    estimate: EstimatorResult,
    kb: KnowledgeBase,
    *,
    booking_date: date,
) -> KernelResult:
    kb = kb_with_current_transfer_rates(kb, booking_date)
    kb, notes = in_home_currency(kb, estimate.costed_trip.home_currency, spec.wallet.card_ids)
    optimizer_result = optimize(
        estimate.costed_trip,
        spec.wallet,
        kb,
        spec.optimization,
    )
    baseline, missing_valuations = _baseline_valuations(spec, kb)
    extra_notes = list(notes)
    if spec.wallet.points_balances and missing_valuations and baseline:
        extra_notes.append(
            "No sourced baseline value for "
            + ", ".join(missing_valuations)
            + "; excluded from transfer comparison."
        )
    if extra_notes:
        optimizer_result = optimizer_result.model_copy(
            update={"assumptions": [*optimizer_result.assumptions, *extra_notes]}
        )

    cash_price = _flight_cash_price_minor(estimate)
    if not spec.wallet.points_balances or cash_price <= 0:
        return KernelResult(
            optimizer_result=optimizer_result,
            transfer_advice=None,
        )
    if not baseline:
        reason = (
            "No transfer advice: no sourced baseline value for "
            + ", ".join(missing_valuations)
            + "."
        )
        return KernelResult(
            optimizer_result=optimizer_result,
            transfer_advice=TransferAdvice(
                plans=[],
                infeasible=[],
                recommendation=Recommendation(
                    kind=RecommendationKind.NO_DATA,
                    reason=reason,
                ),
            ),
        )

    transfer_advice = find_transfer_plans(
        _award_target(spec, estimate.costed_trip.home_currency),
        spec.wallet,
        kb,
        baseline,
        cash_price,
        booking_date,
    )
    return KernelResult(optimizer_result=optimizer_result, transfer_advice=transfer_advice)
