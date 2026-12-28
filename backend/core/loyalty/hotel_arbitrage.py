"""Deterministic integer arbitrage for luxury hotel stays (points/FNC/FHR) and cap splits."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.currency import minor_units_per_major
from core.loyalty.award_rules import compute_hotel_award_stay_points
from core.loyalty.contracts import HotelAwardStayRule
from core.models import EarnRate, Provenance
from core.transfer.arithmetic import BASIS_POINTS, FX_RATE_MICRO

# Chains documented to waive mandatory resort/destination fees on 100% points stays.
RESORT_FEE_WAIVED_ON_POINTS_PROGRAMS: frozenset[str] = frozenset(
    {"world-of-hyatt", "hilton-honors"}
)


def _require_nonneg_int(val: int, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise ValueError(f"{name} must be non-negative int (not bool), got {val!r}")
    return val


def _require_positive_int(val: int, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise ValueError(f"{name} must be positive int (not bool), got {val!r}")
    return val


class FreeNightCertOption(BaseModel):
    """Free Night Certificate specification (with optional points top-up support)."""

    model_config = ConfigDict(frozen=True)

    program_id: str = Field(min_length=1)
    cert_count: int = Field(gt=0)
    max_points_per_night: int | None = Field(default=None, gt=0)
    max_topup_points_per_cert: int = Field(default=0, ge=0)
    cert_acquisition_cost_minor: int = Field(default=0, ge=0)
    provenance: Provenance | None = None


class LuxuryProgramBookingOption(BaseModel):
    """Preferred luxury hotel program rate (e.g., Amex FHR, Chase The Edit, Virtuoso)."""

    model_config = ConfigDict(frozen=True)

    program_name: str = Field(min_length=1)
    gross_cash_minor: int = Field(ge=0)
    resort_fee_total_minor: int = Field(default=0, ge=0)
    property_credit_minor: int = Field(default=0, ge=0)
    breakfast_value_total_minor: int = Field(default=0, ge=0)
    annual_card_statement_credit_minor: int = Field(default=0, ge=0)
    card_portal_points_value_minor: int = Field(default=0, ge=0)
    direct_chain_points_value_minor: int = Field(default=0, ge=0)
    earns_chain_loyalty: bool = True
    provenance: Provenance | None = None


class HotelArbitrageOption(BaseModel):
    """Single evaluated luxury-hotel payment strategy in integer minor units."""

    model_config = ConfigDict(frozen=True)

    option_kind: Literal["cash", "points", "points_plus_fnc", "luxury_program"]
    label: str
    cash_outlay_minor: int = Field(ge=0)
    points_spent: int = Field(ge=0)
    points_opportunity_cost_minor: int = Field(ge=0)
    resort_fees_paid_minor: int = Field(ge=0)
    credits_and_perks_minor: int = Field(ge=0)
    rewards_earned_value_minor: int = Field(ge=0)
    net_effective_cost_minor: int
    free_nights_waived: int = Field(ge=0)
    resort_fees_waived: bool
    fnc_broke_nth_night_free: bool = False
    warnings: tuple[str, ...] = ()


class LuxuryHotelStayEvaluation(BaseModel):
    """Comparison across Cash, 100% Points, FNC + Points, and FHR/The Edit/Virtuoso."""

    model_config = ConfigDict(frozen=True)

    currency: str
    best_option_kind: Literal["cash", "points", "points_plus_fnc", "luxury_program"]
    best_label: str
    options: tuple[HotelArbitrageOption, ...]
    warnings: tuple[str, ...] = ()
    provenance_warnings: tuple[str, ...] = ()


def _points_cost_in_minor(
    points: int, value_micro_per_point: int, minor_per_major: int
) -> int:
    return (points * value_micro_per_point * minor_per_major) // FX_RATE_MICRO


def _minor_per_major(currency: str, supplied: int | None) -> int:
    """The currency decides this; a caller's own figure is accepted only when it agrees."""
    units = minor_units_per_major(currency)
    if supplied is not None and _require_positive_int(supplied, "minor_per_major") != units:
        raise ValueError(f"minor_per_major for {currency} is {units}, not {supplied}")
    return units


def evaluate_luxury_hotel_stay(
    *,
    program_id: str,
    nightly_cash_rates_minor: Sequence[int],
    nightly_points: Sequence[int],
    resort_fee_per_night_minor: int,
    currency: str,
    hotel_point_value_micro_major: int,
    award_stay_rule: HotelAwardStayRule,
    user_has_award_eligibility: bool | None = None,
    cash_taxes_bp: int = 0,
    cash_loyalty_earned_value_minor: int = 0,
    cash_card_points_value_minor: int = 0,
    direct_elite_perks_value_minor: int = 0,
    fnc_option: FreeNightCertOption | None = None,
    luxury_program_options: Sequence[LuxuryProgramBookingOption] = (),
    minor_per_major: int | None = None,
) -> LuxuryHotelStayEvaluation:
    """Compare Cash vs 100% Points vs FNC mix vs Luxury Hotel Program (FHR/Edit/Virtuoso).

    ``user_has_award_eligibility=None`` means nobody has said. A free night that needs a status
    or a card is then left out, with a warning, instead of being promised.
    """
    if len(nightly_cash_rates_minor) != len(nightly_points) or not nightly_points:
        raise ValueError("nightly_cash_rates_minor and nightly_points must be same non-zero length")
    norm_ccy = currency.strip().upper()
    if len(norm_ccy) != 3:
        raise ValueError(f"currency must be a 3-letter ISO code, got {currency!r}")
    _require_nonneg_int(resort_fee_per_night_minor, "resort_fee_per_night_minor")
    _require_nonneg_int(hotel_point_value_micro_major, "hotel_point_value_micro_major")
    _require_nonneg_int(cash_taxes_bp, "cash_taxes_bp")
    _require_nonneg_int(cash_loyalty_earned_value_minor, "cash_loyalty_earned_value_minor")
    _require_nonneg_int(cash_card_points_value_minor, "cash_card_points_value_minor")
    _require_nonneg_int(direct_elite_perks_value_minor, "direct_elite_perks_value_minor")
    minor_per_major = _minor_per_major(norm_ccy, minor_per_major)
    if (
        fnc_option is not None
        and fnc_option.program_id.strip().lower() != program_id.strip().lower()
    ):
        raise ValueError(
            f"fnc_option.program_id ({fnc_option.program_id}) "
            f"must match stay program_id ({program_id})"
        )

    nights = len(nightly_points)
    base_cash = sum(_require_nonneg_int(x, "nightly_cash_rate") for x in nightly_cash_rates_minor)
    cash_taxes = (base_cash * cash_taxes_bp) // BASIS_POINTS
    resort_fee_total = resort_fee_per_night_minor * nights

    all_warnings: list[str] = []
    prov_warnings: list[str] = []
    if award_stay_rule.provenance.needs_verification:
        prov_warnings.append(f"award_stay_rule:{award_stay_rule.program_id}:needs_verification")

    requirement = award_stay_rule.requires_status_or_card
    every_n = award_stay_rule.free_night_every_n
    eligible = (
        requirement is None if user_has_award_eligibility is None else user_has_award_eligibility
    )
    if user_has_award_eligibility is None and not eligible and every_n and nights >= every_n:
        all_warnings.append(
            f"ELIGIBILITY_NOT_STATED: The free night is left out. It requires: {requirement}."
        )

    options: list[HotelArbitrageOption] = []

    # 1. Direct Cash stay.
    cash_outlay = base_cash + cash_taxes + resort_fee_total
    cash_rewards = cash_loyalty_earned_value_minor + cash_card_points_value_minor
    cash_net = cash_outlay - cash_rewards - direct_elite_perks_value_minor
    options.append(
        HotelArbitrageOption(
            option_kind="cash",
            label="Direct Cash Stay",
            cash_outlay_minor=cash_outlay,
            points_spent=0,
            points_opportunity_cost_minor=0,
            resort_fees_paid_minor=resort_fee_total,
            credits_and_perks_minor=direct_elite_perks_value_minor,
            rewards_earned_value_minor=cash_rewards,
            net_effective_cost_minor=cash_net,
            free_nights_waived=0,
            resort_fees_waived=False,
        )
    )

    # 2. 100% Points stay (Nth-night-free + chain resort-fee waiver policy).
    award_calc = compute_hotel_award_stay_points(nightly_points, award_stay_rule, eligible)
    waives_resort = program_id.strip().lower() in RESORT_FEE_WAIVED_ON_POINTS_PROGRAMS
    pts_resort_paid = 0 if waives_resort else resort_fee_total
    pts_opp_cost = _points_cost_in_minor(
        award_calc.net_points, hotel_point_value_micro_major, minor_per_major
    )
    pts_warnings: list[str] = []
    if not waives_resort and resort_fee_total > 0:
        pts_warnings.append(
            f"RESORT_FEES_NOT_WAIVED: {program_id} still charges {resort_fee_total} "
            f"{norm_ccy} resort fees on 100% points stays."
        )
    options.append(
        HotelArbitrageOption(
            option_kind="points",
            label=f"100% Points ({award_calc.free_nights_count} free night(s))",
            cash_outlay_minor=pts_resort_paid,
            points_spent=award_calc.net_points,
            points_opportunity_cost_minor=pts_opp_cost,
            resort_fees_paid_minor=pts_resort_paid,
            credits_and_perks_minor=direct_elite_perks_value_minor,
            rewards_earned_value_minor=0,
            net_effective_cost_minor=pts_resort_paid
            + pts_opp_cost
            - direct_elite_perks_value_minor,
            free_nights_waived=award_calc.free_nights_count,
            resort_fees_waived=waives_resort,
            warnings=tuple(pts_warnings),
        )
    )

    # 3. Free Night Certificate(s) + Points top-up. Hotel terms give the Nth-night-free only to a
    # stay paid with points alone, so a stay that uses a certificate gets none.
    if fnc_option is not None and fnc_option.cert_count > nights:
        all_warnings.append(
            f"FNC_EXCEEDS_STAY_NIGHTS: {fnc_option.cert_count} certificates "
            f"exceed {nights}-night stay."
        )
    elif fnc_option is not None and fnc_option.cert_count <= nights:
        fnc_warnings: list[str] = list(pts_warnings)
        if fnc_option.provenance is not None and fnc_option.provenance.needs_verification:
            prov_warnings.append(f"fnc:{fnc_option.program_id}:needs_verification")

        # Apply FNCs to most expensive eligible nights (within cap + max_topup allowance).
        ranked_indices = sorted(range(nights), key=lambda i: (-nightly_points[i], i))
        fnc_nights: list[int] = []
        topup_points = 0
        for idx in ranked_indices:
            if len(fnc_nights) >= fnc_option.cert_count:
                break
            night_pts = nightly_points[idx]
            if fnc_option.max_points_per_night is None:
                fnc_nights.append(idx)
            else:
                cap_with_topup = (
                    fnc_option.max_points_per_night + fnc_option.max_topup_points_per_cert
                )
                if night_pts <= cap_with_topup:
                    fnc_nights.append(idx)
                    if night_pts > fnc_option.max_points_per_night:
                        topup_points += night_pts - fnc_option.max_points_per_night

        if len(fnc_nights) == fnc_option.cert_count:
            remaining_points_nights = [
                nightly_points[i] for i in range(nights) if i not in set(fnc_nights)
            ]
            broke_nth = award_calc.free_nights_count > 0
            if broke_nth:
                msg = (
                    f"FNC_BREAKS_NTH_NIGHT_FREE: Applying {fnc_option.cert_count} FNC(s) leaves "
                    f"{len(remaining_points_nights)} night(s) paid in points, losing "
                    f"{award_calc.free_nights_count} free night(s)."
                )
                fnc_warnings.append(msg)
                all_warnings.append(msg)

            total_fnc_pts = sum(remaining_points_nights) + topup_points
            fnc_opp_cost = _points_cost_in_minor(
                total_fnc_pts, hotel_point_value_micro_major, minor_per_major
            )
            fnc_cash = pts_resort_paid + (
                fnc_option.cert_count * fnc_option.cert_acquisition_cost_minor
            )
            options.append(
                HotelArbitrageOption(
                    option_kind="points_plus_fnc",
                    label=f"{fnc_option.cert_count} FNC(s) + Points (top-up {topup_points} pts)",
                    cash_outlay_minor=fnc_cash,
                    points_spent=total_fnc_pts,
                    points_opportunity_cost_minor=fnc_opp_cost,
                    resort_fees_paid_minor=pts_resort_paid,
                    credits_and_perks_minor=direct_elite_perks_value_minor,
                    rewards_earned_value_minor=0,
                    net_effective_cost_minor=fnc_cash
                    + fnc_opp_cost
                    - direct_elite_perks_value_minor,
                    free_nights_waived=0,
                    resort_fees_waived=waives_resort,
                    fnc_broke_nth_night_free=broke_nth,
                    warnings=tuple(fnc_warnings),
                )
            )
        else:
            all_warnings.append(
                "FNC_CAP_EXCEEDED: Nights exceed certificate points + top-up allowance."
            )

    # 4. Luxury Hotel Programs (Amex FHR, Chase The Edit, Virtuoso).
    for lpo in luxury_program_options:
        if lpo.provenance is not None and lpo.provenance.needs_verification:
            prov_warnings.append(f"luxury_program:{lpo.program_name}:needs_verification")
        lpo_outlay = lpo.gross_cash_minor + lpo.resort_fee_total_minor
        lpo_credits = (
            lpo.property_credit_minor
            + lpo.breakfast_value_total_minor
            + lpo.annual_card_statement_credit_minor
        )
        lpo_rewards = lpo.card_portal_points_value_minor + (
            lpo.direct_chain_points_value_minor if lpo.earns_chain_loyalty else 0
        )
        lpo_net = lpo_outlay - lpo_credits - lpo_rewards
        lpo_warn: tuple[str, ...] = ()
        if not lpo.earns_chain_loyalty:
            lpo_warn = ("LUXURY_PROGRAM_NO_CHAIN_LOYALTY",)
        options.append(
            HotelArbitrageOption(
                option_kind="luxury_program",
                label=lpo.program_name,
                cash_outlay_minor=lpo_outlay,
                points_spent=0,
                points_opportunity_cost_minor=0,
                resort_fees_paid_minor=lpo.resort_fee_total_minor,
                credits_and_perks_minor=lpo_credits,
                rewards_earned_value_minor=lpo_rewards,
                net_effective_cost_minor=lpo_net,
                free_nights_waived=0,
                resort_fees_waived=False,
                warnings=lpo_warn,
            )
        )

    best = min(options, key=lambda o: (o.net_effective_cost_minor, o.option_kind, o.label))
    return LuxuryHotelStayEvaluation(
        currency=norm_ccy,
        best_option_kind=best.option_kind,
        best_label=best.label,
        options=tuple(options),
        warnings=tuple(dict.fromkeys(all_warnings)),
        provenance_warnings=tuple(sorted(set(prov_warnings))),
    )


class SplitStayCandidate(BaseModel):
    """Outcome for placing ``portal_nights`` on the capped portal and the rest Direct."""

    model_config = ConfigDict(frozen=True)

    portal_nights: int = Field(ge=0)
    direct_nights: int = Field(ge=0)
    portal_points_earned: int = Field(ge=0)
    portal_cap_wasted: bool
    secondary_card_points_earned: int = Field(ge=0)
    hotel_loyalty_points_earned: int = Field(ge=0)
    hotel_loyalty_value_minor: int = Field(ge=0)
    direct_perks_value_minor: int = Field(ge=0)
    total_rewards_and_perks_minor: int = Field(ge=0)
    net_effective_cost_minor: int


class HotelSplitStayEvaluation(BaseModel):
    """Compare single-checkout portal vs direct vs optimal split-stay checkout (Scenario 7)."""

    model_config = ConfigDict(frozen=True)

    currency: str
    gross_cash_minor: int = Field(ge=0)
    single_portal_checkout: SplitStayCandidate
    all_direct_checkout: SplitStayCandidate
    best_split_checkout: SplitStayCandidate
    split_beats_single_portal_minor: int
    recommendation: Literal["SPLIT_STAY", "ALL_PORTAL", "ALL_DIRECT"]
    explanation: str


def _earn_floored(amount_minor: int, rate: EarnRate) -> int:
    if amount_minor <= 0 or rate.points <= 0 or rate.per_amount_minor <= 0:
        return 0
    return (amount_minor // rate.per_amount_minor) * rate.points


def evaluate_hotel_stay_cap_split(
    *,
    nightly_rates_minor: Sequence[int],
    currency: str,
    portal_accelerated_earn: EarnRate,
    portal_base_earn: EarnRate,
    portal_bonus_cap_points: int,
    portal_card_point_value_micro_major: int,
    direct_card_earn: EarnRate | None = None,
    direct_card_point_value_micro_major: int = 0,
    hotel_chain_points_per_eur_or_usd_block: int = 0,
    hotel_chain_block_fx_currency_minor: int = 1_000,
    fx_pegged_to_home_micro: int | None = None,
    hotel_point_value_micro_home: int = 0,
    direct_perks_value_minor: int = 0,
    minor_per_major: int | None = None,
) -> HotelSplitStayEvaluation:
    """Evaluate single-checkout capped portal vs multi-booking split stay (Scenario 7).

    Models e.g. 4 nights at INR 25,000/nt (INR 1,00,000 total) where HDFC Infinia 10X SmartBuy
    caps monthly accelerated bonus points at 15,000 RP: booking all 4 nights via SmartBuy
    hits the bonus cap on half the spend AND forfeits Accor ALL hotel points, whereas a
    2-night SmartBuy + 2-night Direct split captures near-full SmartBuy bonus plus Accor points.
    """
    if not nightly_rates_minor:
        raise ValueError("nightly_rates_minor must be non-empty")
    norm_ccy = currency.strip().upper()
    if len(norm_ccy) != 3:
        raise ValueError(f"currency must be a 3-letter ISO code, got {currency!r}")
    rates = [_require_nonneg_int(r, "nightly_rate") for r in nightly_rates_minor]
    _require_nonneg_int(portal_bonus_cap_points, "portal_bonus_cap_points")
    _require_nonneg_int(portal_card_point_value_micro_major, "portal_card_point_value_micro_major")
    _require_nonneg_int(direct_card_point_value_micro_major, "direct_card_point_value_micro_major")
    _require_nonneg_int(
        hotel_chain_points_per_eur_or_usd_block, "hotel_chain_points_per_eur_or_usd_block"
    )
    _require_positive_int(
        hotel_chain_block_fx_currency_minor, "hotel_chain_block_fx_currency_minor"
    )
    _require_nonneg_int(hotel_point_value_micro_home, "hotel_point_value_micro_home")
    _require_nonneg_int(direct_perks_value_minor, "direct_perks_value_minor")
    minor_per_major = _minor_per_major(norm_ccy, minor_per_major)

    n_nights = len(rates)
    gross_cash = sum(rates)

    candidates: list[SplitStayCandidate] = []
    for portal_nights in range(n_nights + 1):
        portal_spend = sum(rates[:portal_nights])
        direct_spend = sum(rates[portal_nights:])
        direct_nights = n_nights - portal_nights

        base_pts = _earn_floored(portal_spend, portal_base_earn)
        total_uncapped = _earn_floored(portal_spend, portal_accelerated_earn)
        raw_bonus = max(0, total_uncapped - base_pts)
        capped_bonus = min(raw_bonus, portal_bonus_cap_points)
        portal_pts = base_pts + capped_bonus
        cap_wasted = raw_bonus > portal_bonus_cap_points
        portal_val = _points_cost_in_minor(
            portal_pts, portal_card_point_value_micro_major, minor_per_major
        )

        sec_pts = _earn_floored(direct_spend, direct_card_earn) if direct_card_earn else 0
        sec_val = _points_cost_in_minor(
            sec_pts, direct_card_point_value_micro_major, minor_per_major
        )

        hotel_pts = 0
        if hotel_chain_points_per_eur_or_usd_block > 0 and direct_spend > 0:
            if fx_pegged_to_home_micro is None:
                raise ValueError("fx_pegged_to_home_micro (> 0) required for hotel earn")
            fx_micro = _require_positive_int(fx_pegged_to_home_micro, "fx_pegged_to_home_micro")
            # direct_spend (home minor) -> EUR or USD cents via FX -> points floored by block.
            foreign_minor = (direct_spend * FX_RATE_MICRO * 100) // (fx_micro * minor_per_major)
            hotel_pts = (
                foreign_minor * hotel_chain_points_per_eur_or_usd_block
            ) // hotel_chain_block_fx_currency_minor

        hotel_val = _points_cost_in_minor(hotel_pts, hotel_point_value_micro_home, minor_per_major)
        perks_val = direct_perks_value_minor if direct_nights > 0 else 0
        total_benefit = portal_val + sec_val + hotel_val + perks_val
        net_cost = gross_cash - total_benefit

        candidates.append(
            SplitStayCandidate(
                portal_nights=portal_nights,
                direct_nights=direct_nights,
                portal_points_earned=portal_pts,
                portal_cap_wasted=cap_wasted,
                secondary_card_points_earned=sec_pts,
                hotel_loyalty_points_earned=hotel_pts,
                hotel_loyalty_value_minor=hotel_val,
                direct_perks_value_minor=perks_val,
                total_rewards_and_perks_minor=total_benefit,
                net_effective_cost_minor=net_cost,
            )
        )

    all_direct = candidates[0]
    all_portal = candidates[-1]
    best = min(
        candidates,
        key=lambda c: (
            c.net_effective_cost_minor,
            0 if c.direct_nights > 0 else 1,
            -c.portal_nights,
        ),
    )

    split_delta = all_portal.net_effective_cost_minor - best.net_effective_cost_minor
    if 0 < best.portal_nights < n_nights:
        recommendation: Literal["SPLIT_STAY", "ALL_PORTAL", "ALL_DIRECT"] = "SPLIT_STAY"
        explanation = (
            f"Split {best.portal_nights} night(s) on portal ({best.portal_points_earned} pts) + "
            f"{best.direct_nights} night(s) direct ({best.hotel_loyalty_points_earned} hotel pts) "
            f"saves {split_delta} {norm_ccy} vs single portal checkout."
        )
    elif best.portal_nights == n_nights:
        recommendation = "ALL_PORTAL"
        explanation = f"Single {n_nights}-night portal checkout maximizes net rewards."
    else:
        recommendation = "ALL_DIRECT"
        explanation = f"Booking all {n_nights} nights direct beats portal rewards."

    return HotelSplitStayEvaluation(
        currency=norm_ccy,
        gross_cash_minor=gross_cash,
        single_portal_checkout=all_portal,
        all_direct_checkout=all_direct,
        best_split_checkout=best,
        split_beats_single_portal_minor=split_delta,
        recommendation=recommendation,
        explanation=explanation,
    )
