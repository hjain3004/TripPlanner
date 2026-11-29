"""Deterministic pure-integer buy-points evaluation (direct and 1:1 Avios bridge)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from core.awards.contracts import BuyPointsOffer

BASIS_POINTS = 10_000
FX_RATE_MICRO = 1_000_000

_ZERO_DECIMAL_CURRENCIES: frozenset[str] = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "ISK",
        "JPY",
        "KMF",
        "KRW",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)
_THREE_DECIMAL_CURRENCIES: frozenset[str] = frozenset(
    {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}
)


def minor_units_per_major(currency: str) -> int:
    """Return minor units per major currency unit per ISO 4217 (1, 100, or 1000)."""
    norm = currency.strip().upper()
    if norm in _ZERO_DECIMAL_CURRENCIES:
        return 1
    if norm in _THREE_DECIMAL_CURRENCIES:
        return 1000
    return 100


class BuyPointsEvaluation(BaseModel):
    """Result of evaluating direct or bridged buy-points funding for an award."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feasible: bool
    purchase_program_id: str | None = None
    bridge_via_program_ids: list[str] = Field(default_factory=list)
    base_points_purchased: int = 0
    bonus_points_received: int = 0
    total_points_received: int = 0
    leftover_points: int = 0
    points_purchase_cost_minor: int = 0
    total_cash_outlay_minor: int = 0
    net_savings_vs_cash_minor: int = 0
    currency: str
    explanation: list[str] = Field(default_factory=list)
    disqualification_reason: str | None = None
    provenance_warnings: list[str] = Field(default_factory=list)


def _convert_minor(
    amount_minor: int,
    from_currency: str,
    to_currency: str,
    fx_rates: Mapping[tuple[str, str], int],
) -> int:
    src = from_currency.strip().upper()
    dst = to_currency.strip().upper()
    if src == dst or amount_minor == 0:
        return amount_minor
    rate = fx_rates.get((src, dst))
    if rate is None:
        raise ValueError(f"Missing FX rate for {src}->{dst}")
    if rate < 0:
        raise ValueError(f"Negative FX rate for {src}->{dst}: {rate}")
    src_minor = minor_units_per_major(src)
    dst_minor = minor_units_per_major(dst)
    return (amount_minor * rate * dst_minor) // (FX_RATE_MICRO * src_minor)


def _round_up_increment(value: int, increment: int) -> int:
    if value <= 0:
        return 0
    rem = value % increment
    return value if rem == 0 else value + (increment - rem)


def _bridge_chain(
    offer: BuyPointsOffer,
    target_program_id: str,
    offers: Sequence[BuyPointsOffer],
) -> list[str] | None:
    if offer.program_id == target_program_id:
        return [offer.program_id]
    if target_program_id in offer.bridge_to_program_ids:
        if offer.program_id == "finnair-avios" and target_program_id == "qatar-avios":
            if "ba-avios" in offer.bridge_to_program_ids:
                return ["finnair-avios", "ba-avios", "qatar-avios"]
        return [offer.program_id, target_program_id]
    # Check 2-hop bridge via any intermediate offer's bridge_to_program_ids
    by_prog = {o.program_id: o for o in offers}
    for mid in offer.bridge_to_program_ids:
        mid_offer = by_prog.get(mid)
        if mid_offer is not None and target_program_id in mid_offer.bridge_to_program_ids:
            return [offer.program_id, mid, target_program_id]
    return None


def _evaluate_single_offer(
    offer: BuyPointsOffer,
    chain: list[str],
    points_needed: int,
    taxes_yq_minor: int,
    cash_fare_minor: int,
    target_currency: str,
    fx_rates: Mapping[tuple[str, str], int],
) -> BuyPointsEvaluation:
    warnings: list[str] = []
    if offer.provenance.needs_verification:
        warnings.append(f"buy_points:{offer.program_id}:needs_verification")

    if points_needed <= 0:
        savings = cash_fare_minor - taxes_yq_minor
        return BuyPointsEvaluation(
            feasible=True,
            purchase_program_id=offer.program_id,
            bridge_via_program_ids=chain,
            total_cash_outlay_minor=taxes_yq_minor,
            net_savings_vs_cash_minor=savings,
            currency=target_currency,
            explanation=["Zero points purchase required; pay taxes/YQ only."],
            provenance_warnings=warnings,
        )

    denom = BASIS_POINTS + offer.bonus_bp
    min_raw = (points_needed * BASIS_POINTS + denom - 1) // denom
    base_pts = _round_up_increment(
        max(min_raw, offer.min_purchase_points),
        offer.increment_points,
    )
    while base_pts + (base_pts * offer.bonus_bp) // BASIS_POINTS < points_needed:
        base_pts += offer.increment_points

    if base_pts > offer.annual_purchase_cap_points:
        return BuyPointsEvaluation(
            feasible=False,
            purchase_program_id=offer.program_id,
            bridge_via_program_ids=chain,
            base_points_purchased=base_pts,
            currency=target_currency,
            disqualification_reason=(
                f"Requires buying {base_pts:,} base points in {offer.program_id}, exceeding "
                f"annual cap {offer.annual_purchase_cap_points:,}."
            ),
            explanation=[
                f"Offer {offer.program_id} disqualified: {base_pts:,} > cap "
                f"{offer.annual_purchase_cap_points:,}."
            ],
            provenance_warnings=warnings,
        )

    bonus_pts = (base_pts * offer.bonus_bp) // BASIS_POINTS
    total_pts = base_pts + bonus_pts
    leftover = total_pts - points_needed

    eff_rate_per_1k_offer = (
        offer.base_price_per_1000_minor * (BASIS_POINTS - offer.discount_bp) // BASIS_POINTS
    )
    cost_offer_ccy = (base_pts * eff_rate_per_1k_offer + 999) // 1_000
    offer_ccy = offer.currency.strip().upper()
    if (
        offer_ccy != target_currency
        and cost_offer_ccy > 0
        and (offer_ccy, target_currency) not in fx_rates
    ):
        return BuyPointsEvaluation(
            feasible=False,
            purchase_program_id=offer.program_id,
            bridge_via_program_ids=chain,
            base_points_purchased=base_pts,
            currency=target_currency,
            disqualification_reason=f"FX rate unavailable for {offer_ccy}->{target_currency}.",
            explanation=[
                f"Offer {offer.program_id} skipped: FX rate unavailable for "
                f"{offer_ccy}->{target_currency}."
            ],
            provenance_warnings=warnings,
        )
    cost_home = _convert_minor(cost_offer_ccy, offer_ccy, target_currency, fx_rates)
    outlay = cost_home + taxes_yq_minor
    savings = cash_fare_minor - outlay

    bridge_desc = (
        f"bridge {' -> '.join(chain)}" if len(chain) > 1 else f"direct into {offer.program_id}"
    )
    notes = [
        f"Buy {base_pts:,} {offer.program_id} points (+{bonus_pts:,} bonus = {total_pts:,} total) "
        f"for {cost_home} {target_currency} minor ({bridge_desc}).",
        f"Plus taxes/YQ {taxes_yq_minor} {target_currency} minor = "
        f"{outlay} {target_currency} minor total outlay (net savings {savings}).",
    ]
    return BuyPointsEvaluation(
        feasible=True,
        purchase_program_id=offer.program_id,
        bridge_via_program_ids=chain,
        base_points_purchased=base_pts,
        bonus_points_received=bonus_pts,
        total_points_received=total_pts,
        leftover_points=leftover,
        points_purchase_cost_minor=cost_home,
        total_cash_outlay_minor=outlay,
        net_savings_vs_cash_minor=savings,
        currency=target_currency,
        explanation=notes,
        provenance_warnings=warnings,
    )


def evaluate_buy_points_path(
    target_program_id: str,
    points_needed: int,
    taxes_yq_minor: int,
    cash_fare_minor: int,
    currency: str,
    offers: Sequence[BuyPointsOffer],
    fx_rates: Mapping[tuple[str, str], int],
) -> BuyPointsEvaluation:
    """Evaluate direct and 1:1 bridged buy-points promos under exact integer caps & rounding."""
    if points_needed < 0 or taxes_yq_minor < 0 or cash_fare_minor < 0:
        raise ValueError("points_needed, taxes_yq_minor, and cash_fare_minor must be nonnegative")
    norm_ccy = currency.strip().upper()

    feasible_evals: list[BuyPointsEvaluation] = []
    rejected_evals: list[BuyPointsEvaluation] = []

    for offer in sorted(offers, key=lambda o: o.program_id):
        chain = _bridge_chain(offer, target_program_id, offers)
        if chain is None:
            continue
        ev = _evaluate_single_offer(
            offer, chain, points_needed, taxes_yq_minor, cash_fare_minor, norm_ccy, fx_rates
        )
        if ev.feasible:
            feasible_evals.append(ev)
        else:
            rejected_evals.append(ev)

    if feasible_evals:
        return max(
            feasible_evals,
            key=lambda e: (
                e.net_savings_vs_cash_minor,
                -len(e.bridge_via_program_ids),
                e.purchase_program_id or "",
            ),
        )

    if rejected_evals:
        return rejected_evals[0]

    return BuyPointsEvaluation(
        feasible=False,
        currency=norm_ccy,
        disqualification_reason=f"No buy-points or 1:1 bridge offer reaches {target_program_id}.",
        explanation=[f"No eligible buy-points promo maps to {target_program_id}."],
    )
