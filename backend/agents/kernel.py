from __future__ import annotations

from datetime import date

from agents.models import EstimatorResult, KernelResult, TripSpec
from agents.places import main_airport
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


def _award_target(spec: TripSpec, estimate: EstimatorResult) -> AwardTarget:
    # Miles for one cabin only compare fairly with a cash fare in that same cabin.
    return AwardTarget(
        origin=main_airport(spec.origin_city),
        destination=main_airport(spec.destination_city),
        cabin=estimate.flight.cabin if estimate.flight is not None else "business",
        trip_type="round_trip",
        travelers=spec.travelers,
        home_currency=estimate.costed_trip.home_currency,
    )


def _baseline_valuations(
    spec: TripSpec, kb: KnowledgeBase, home_currency: str
) -> tuple[dict[str, int], list[str]]:
    """What each held point is worth in ``home_currency``, and the ones with no usable value."""
    valuations: dict[str, int] = {}
    missing: list[str] = []
    for currency_id in sorted(spec.wallet.points_balances):
        best = kb.best_valuation_obj(currency_id)
        if best is None or not best.provenance.source_url:
            missing.append(currency_id)
            continue
        value = best.value_micro_major_per_point
        if best.currency != home_currency:
            rate = kb.fx_rate(best.currency, home_currency)
            if rate is None or rate.rate_micro <= 0:
                missing.append(currency_id)
                continue
            # Rounded up, so a transfer has to beat the full value of the points it uses.
            value = -(-value * rate.rate_micro // 1_000_000)
        valuations[currency_id] = value
    return valuations, missing


def _program_names(program_ids: list[str], kb: KnowledgeBase) -> str:
    """Names a traveler knows; an id with no name is described, never printed."""
    known = {program.id: program.name for program in kb.programs()}
    names = [known[program_id] for program_id in program_ids if program_id in known]
    if len(names) < len(program_ids):
        names.append("a points program we do not recognize")
    return ", ".join(names)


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
    baseline, missing_valuations = _baseline_valuations(
        spec, kb, estimate.costed_trip.home_currency
    )
    extra_notes = list(notes)
    if spec.wallet.points_balances and missing_valuations and baseline:
        extra_notes.append(
            "No sourced baseline value for "
            + _program_names(missing_valuations, kb)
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
            + _program_names(missing_valuations, kb)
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
        _award_target(spec, estimate),
        spec.wallet,
        kb,
        baseline,
        cash_price,
        booking_date,
    )
    return KernelResult(optimizer_result=optimizer_result, transfer_advice=transfer_advice)
