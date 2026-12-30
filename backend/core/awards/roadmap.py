"""Actionable award booking roadmaps and claim reverse-engineering (Scenarios 1, 2, 4, 5)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Literal

from core.awards.buy_points import BASIS_POINTS, _convert_minor, evaluate_buy_points_path
from core.awards.contracts import (
    AwardBookingRoadmap,
    AwardClaimExplanation,
    AwardRoadmapStep,
    BuyPointsOffer,
    CabinClass,
    MatchedAwardMechanism,
    PartnerAwardChart,
    ProgramOperationalRules,
)
from core.awards.distance_charts import (
    DEFAULT_BUY_POINTS_OFFERS,
    DEFAULT_OPERATIONAL_RULES,
    REFERENCE_PARTNER_CHARTS,
    lookup_partner_award_band,
)
from core.awards.global_charts import (
    GLOBAL_AIRPORTS,
    GLOBAL_PARTNER_CHARTS,
    global_great_circle_distance_miles,
)
from core.awards.hold_policies import (
    award_hold_policy,
    hold_advice,
    saver_code_advice,
    stopover_advice,
)
from core.awards.reality_profiles import (
    check_deprecated_or_blocked_path,
    get_award_reality_profiles,
)
from core.currency import micro_per_minor

_EAST_COAST_GATEWAYS: tuple[str, ...] = ("JFK", "BOS", "IAD")
_UK_APD_AIRPORTS: frozenset[str] = frozenset({"LHR", "MAN"})


def _min_source_for_miles(
    required_miles: int,
    *,
    ratio_from: int,
    ratio_to: int,
    bonus_bp: int,
    increment: int,
    min_transfer: int = 0,
) -> int:
    if required_miles <= 0:
        return 0
    num = required_miles * ratio_from * BASIS_POINTS
    den = ratio_to * (BASIS_POINTS + bonus_bp)
    raw = max((num + den - 1) // den, min_transfer)
    rem = raw % increment
    src = raw if rem == 0 else raw + (increment - rem)
    while src * ratio_to * (BASIS_POINTS + bonus_bp) // ratio_from // BASIS_POINTS < required_miles:
        src += increment
    return src


class NoMatchingChartError(ValueError):
    """None of the charts searched has a price for this route and cabin."""


class AwardPriceMissingError(ValueError):
    """No chart prices the program or airline the traveler named on this route and cabin."""


def _charts_for_request(
    charts: Mapping[str, PartnerAwardChart], program_id: str | None, carrier: str | None
) -> Mapping[str, PartnerAwardChart]:
    """Keep only the charts for the program and airline that were named, if any were."""
    if program_id is None and carrier is None:
        return charts
    known = GLOBAL_PARTNER_CHARTS if charts is REFERENCE_PARTNER_CHARTS else charts
    return {
        pid: chart
        for pid, chart in known.items()
        if (program_id is None or pid == program_id)
        and (carrier is None or carrier in {c.strip().upper() for c in chart.operating_carriers})
    }


def _select_gateway_sweet_spot(
    *,
    origin: str,
    destination: str,
    cabin: CabinClass,
    candidate_origins: Sequence[str],
    charts: Mapping[str, PartnerAwardChart],
) -> tuple[str, str, str, str, int, int, list[str]]:
    """Expand regional/east-coast gateways to find lowest-miles Saver sweet spot."""
    orig_upper = origin.strip().upper()
    dest_upper = destination.strip().upper()
    origins = (
        [c.strip().upper() for c in candidate_origins]
        if candidate_origins
        else (
            list(_EAST_COAST_GATEWAYS)
            if orig_upper in ("USA", "US_EAST", "US")
            else [orig_upper]
        )
    )
    dests = ["LHR", "CDG", "AMS"] if dest_upper in ("EUROPE", "EU", "EUR") else [dest_upper]

    best: tuple[int, int, int, int, str, str, str, str, int, list[str]] | None = None
    for orig_idx, o in enumerate(origins):
        for dest_idx, d in enumerate(dests):
            dist = global_great_circle_distance_miles(o, d)
            for pid, chart in sorted(charts.items()):
                band = lookup_partner_award_band(chart, dist, cabin)
                if band is None:
                    continue
                carrier = chart.operating_carriers[0]
                warns = (
                    [f"chart:{pid}:needs_verification"]
                    if chart.provenance.needs_verification
                    else []
                )
                score = (band.miles_one_way, chart.typical_yq_minor, dest_idx, orig_idx, pid)
                if best is None or score < (
                    best[0],
                    best[8],
                    best[2],
                    best[1],
                    best[6],
                ):
                    best = (
                        band.miles_one_way,
                        orig_idx,
                        dest_idx,
                        dist,
                        o,
                        d,
                        pid,
                        carrier,
                        chart.typical_yq_minor,
                        warns,
                    )
    if best is None:
        raise NoMatchingChartError(
            f"No reference sweet-spot chart matches {origin}->{destination} ({cabin})"
        )
    miles, _, _, _, best_o, best_d, pid, carrier, yq, warns = best
    return best_o, best_d, carrier, pid, miles, yq, warns


def build_award_booking_roadmap(
    *,
    origin: str,
    destination: str,
    cabin: CabinClass,
    travel_date: date,
    booking_date: date,
    cash_fare_minor: int,
    currency: str = "USD",
    operating_carrier: str | None = None,
    booking_program_id: str | None = None,
    miles_required: int | None = None,
    taxes_yq_minor: int | None = None,
    candidate_origins: Sequence[str] = (),
    wallet_source_balances: Mapping[str, int] | None = None,
    source_program_id: str | None = None,
    transfer_bonus_bp: int = 0,
    transfer_increment: int = 1_000,
    min_transfer: int = 0,
    transfer_ratio_from: int = 1,
    transfer_ratio_to: int = 1,
    source_baseline_value_micro: int = 10_000,
    buy_points_offers: Sequence[BuyPointsOffer] = DEFAULT_BUY_POINTS_OFFERS,
    fx_rates: Mapping[tuple[str, str], int] | None = None,
    program_account_age_days: int | None = None,
    user_home_country: str = "US",
    program_statuses: Mapping[str, str] | None = None,
    passenger_ages: Sequence[int] | None = None,
    issuer_region: str | None = None,
    known_edges: Sequence[tuple[str, str]] | None = None,
    operational_rules: Mapping[str, ProgramOperationalRules] = DEFAULT_OPERATIONAL_RULES,
    charts: Mapping[str, PartnerAwardChart] = REFERENCE_PARTNER_CHARTS,
) -> AwardBookingRoadmap:
    """Build an end-to-end deterministic award roadmap for pasted or sweet-spot targets."""
    if cash_fare_minor < 0 or transfer_bonus_bp < 0:
        raise ValueError("cash_fare_minor and transfer_bonus_bp must be nonnegative")

    norm_ccy = currency.strip().upper()
    fx = fx_rates or {}
    warnings: set[str] = set()
    risks: list[str] = []

    requested_carrier = operating_carrier.strip().upper() if operating_carrier else None
    if booking_program_id is None or miles_required is None:
        named = " on ".join(n for n in (booking_program_id, requested_carrier) if n)
        lookup_charts = _charts_for_request(charts, booking_program_id, requested_carrier)
        missing_price = AwardPriceMissingError(
            f"No award price is listed for {named} on {origin}->{destination} ({cabin}). "
            "Give booking_program_id and miles_required to plan this booking."
        )
        if named and not lookup_charts:
            raise missing_price
        try:
            sweet_spot = _select_gateway_sweet_spot(
                origin=origin,
                destination=destination,
                cabin=cabin,
                candidate_origins=candidate_origins,
                charts=lookup_charts,
            )
        except NoMatchingChartError:
            if named:
                raise missing_price from None
            raise
        (
            resolved_origin,
            resolved_dest,
            resolved_carrier,
            resolved_program,
            resolved_miles,
            resolved_yq_raw,
            chart_warns,
        ) = sweet_spot
        warnings.update(chart_warns)
        chart_obj = lookup_charts.get(resolved_program)
        if requested_carrier is not None:
            resolved_carrier = requested_carrier
        elif booking_program_id is not None and chart_obj and len(chart_obj.operating_carriers) > 1:
            resolved_carrier = "partner airline"
        yq_ccy = chart_obj.yq_currency if chart_obj is not None else "USD"
        resolved_yq = (
            taxes_yq_minor
            if taxes_yq_minor is not None
            else _convert_minor(resolved_yq_raw, yq_ccy, norm_ccy, fx)
        )
        if not named:
            risks.append(
                f"This is a chart price only. TripWise has not checked that {resolved_carrier} "
                f"flies {resolved_origin} to {resolved_dest}; confirm the route first."
            )
        if origin.strip().upper() in ("USA", "US_EAST", "US"):
            risks.append(
                f"Gateway positioning required: cheapest Saver starts at East Coast hub "
                f"{resolved_origin}->{resolved_dest}."
            )
    else:
        resolved_origin = origin.strip().upper()
        resolved_dest = destination.strip().upper()
        resolved_carrier = (operating_carrier or booking_program_id).strip().upper()
        resolved_program = booking_program_id
        resolved_miles = miles_required
        resolved_yq = taxes_yq_minor or 0

    rules = operational_rules.get(resolved_program)
    if rules is not None and rules.provenance.needs_verification:
        warnings.add(f"rules:{resolved_program}:needs_verification")

    # 1. Funding evaluation: Transfer existing points vs Buy points vs Hybrid vs Cash
    balances = dict(wallet_source_balances or {})
    src_prog = source_program_id or (next(iter(sorted(balances)), "transfer-partner"))
    held_target = balances.get(resolved_program, 0)
    held_src = balances.get(src_prog, 0) if src_prog != resolved_program else 0
    # Miles already in the program count first; only the rest has to be transferred.
    miles_to_add = max(0, resolved_miles - held_target)
    src_needed = _min_source_for_miles(
        miles_to_add,
        ratio_from=transfer_ratio_from,
        ratio_to=transfer_ratio_to,
        bonus_bp=transfer_bonus_bp,
        increment=transfer_increment,
        min_transfer=min_transfer,
    )

    # Opportunity cost of using existing points, in the minor units of the home currency.
    micro_minor = micro_per_minor(norm_ccy)
    opp_cost_minor = (src_needed * source_baseline_value_micro) // micro_minor
    target_points_used = min(held_target, resolved_miles)
    target_opp_cost_minor = (target_points_used * source_baseline_value_micro) // micro_minor
    if target_points_used:
        risks.append(
            "Existing target miles are valued at the supplied source-points baseline; "
            "their actual value may differ."
        )
    transfer_effective_outlay = resolved_yq + opp_cost_minor + target_opp_cost_minor
    home_ccy_country = user_home_country.strip().upper()
    active_profiles = get_award_reality_profiles()

    edge_supported = True
    if (
        known_edges is not None
        and src_prog
        and src_prog != "transfer-partner"
        and src_prog != resolved_program
    ):
        edge_set = {(a.strip().lower(), b.strip().lower()) for a, b in known_edges}
        edge_supported = (src_prog.strip().lower(), resolved_program.strip().lower()) in edge_set

    check_src_candidate: str | None = (
        src_prog
        if (
            src_prog
            and src_prog != "transfer-partner"
            and src_prog != resolved_program
            and (source_program_id is not None or held_target < resolved_miles)
        )
        else None
    )
    check_carrier: str | None = (
        operating_carrier.strip().upper()
        if operating_carrier
        else (resolved_carrier if booking_program_id is None else None)
    )
    trap_check = check_deprecated_or_blocked_path(
        source_program_id=check_src_candidate,
        booking_program_id=resolved_program,
        operating_carrier=check_carrier,
        cabin=cabin,
        booking_date=booking_date,
        issuer_region=issuer_region or home_ccy_country,
        program_statuses=program_statuses,
        passenger_ages=passenger_ages,
        known_edges=known_edges,
        program_account_age_days=program_account_age_days,
        profiles=active_profiles,
    )
    transfer_leg_blocked = bool(
        trap_check.blocked
        and trap_check.block_reason
        and trap_check.block_reason.startswith(("DEAD_ROUTE", "NO_SUPPORTED_TRANSFER_EDGE"))
    )
    booking_program_blocked = bool(trap_check.blocked and not transfer_leg_blocked)
    if transfer_leg_blocked:
        edge_supported = False

    transfer_possible = (not booking_program_blocked) and (
        (held_target >= resolved_miles) or (edge_supported and held_src >= src_needed)
    )

    buy_eval = evaluate_buy_points_path(
        target_program_id=resolved_program,
        points_needed=max(0, resolved_miles - held_target),
        taxes_yq_minor=resolved_yq,
        cash_fare_minor=cash_fare_minor,
        currency=norm_ccy,
        offers=buy_points_offers,
        fx_rates=fx,
    )
    warnings.update(buy_eval.provenance_warnings)

    # Check hybrid top-up when held_src > 0 covers part of miles, buy_points covers deficit
    transferable_src = held_src // transfer_increment * transfer_increment
    if transferable_src < min_transfer:
        transferable_src = 0
    held_dest_from_src = (
        transferable_src * transfer_ratio_to * (BASIS_POINTS + transfer_bonus_bp)
        // transfer_ratio_from
        // BASIS_POINTS
        if edge_supported and not booking_program_blocked
        else 0
    )
    hybrid_eval = None
    if (
        not booking_program_blocked
        and edge_supported
        and transferable_src > 0
        and 0 < held_target + held_dest_from_src < resolved_miles
    ):
        deficit = resolved_miles - (held_target + held_dest_from_src)
        he = evaluate_buy_points_path(
            target_program_id=resolved_program,
            points_needed=deficit,
            taxes_yq_minor=resolved_yq,
            cash_fare_minor=cash_fare_minor,
            currency=norm_ccy,
            offers=buy_points_offers,
            fx_rates=fx,
        )
        if he.feasible:
            hybrid_eval = he
            warnings.update(he.provenance_warnings)

    # Compare every feasible path using the value of all points consumed.
    candidates: list[tuple[int, int, Literal[
        "TRANSFER_EXISTING", "BUY_POINTS", "CASH", "HYBRID_TOP_UP"
    ], int]] = [(cash_fare_minor, 0, "CASH", 0)]
    if transfer_possible:
        candidates.append((transfer_effective_outlay, 1, "TRANSFER_EXISTING", src_needed))
    if not booking_program_blocked and buy_eval.feasible:
        candidates.append((
            buy_eval.total_cash_outlay_minor + target_opp_cost_minor, 3, "BUY_POINTS", 0
        ))
    if hybrid_eval is not None:
        hybrid_outlay = (
            hybrid_eval.total_cash_outlay_minor + target_opp_cost_minor
            + (transferable_src * source_baseline_value_micro) // micro_minor
        )
        candidates.append((hybrid_outlay, 2, "HYBRID_TOP_UP", transferable_src))
    effective_outlay, _, funding_mode, reported_src = min(candidates)
    points_out_of_reach = booking_program_blocked or (
        funding_mode == "CASH" and not transfer_possible and not buy_eval.feasible
        and hybrid_eval is None
    )

    net_savings = cash_fare_minor - effective_outlay

    # 2. Directional UK APD, account-age lock, horizon lag, and Saver-vs-Flexi risks
    days_until_travel = (travel_date - booking_date).days
    if days_until_travel < 0:
        risks.append("Travel date is earlier than booking date.")

    if rules is not None:
        if rules.min_account_age_days > 0:
            if program_account_age_days is None:
                risks.append(
                    f"Account lock risk: {resolved_program} enforces a "
                    f"{rules.min_account_age_days}-day minimum account age before redemption "
                    "(verify account open date)."
                )
            elif program_account_age_days < rules.min_account_age_days:
                risks.append(
                    f"BLOCKED by {rules.min_account_age_days}-day account lock: current account "
                    f"age is {program_account_age_days} days; redemption unavailable until day "
                    f"{rules.min_account_age_days}."
                )

        lag_hours = (
            rules.typical_transfer_lag_hours_in
            if home_ccy_country == "IN"
            else rules.typical_transfer_lag_hours_us
        )
        if lag_hours > 0:
            risks.append(
                f"Transfer settlement lag: {lag_hours}h typical for {home_ccy_country} issuers "
                "(vs instant US partners); award space could vanish mid-transfer."
            )
            if days_until_travel * 24 < lag_hours:
                risks.append(
                    f"Timing critical: departure in {days_until_travel}d is tighter than "
                    f"{lag_hours}h typical transfer lag."
                )

        risks.append(
            f"Cancellation/redeposit fee: {rules.cancel_fee_minor} "
            f"{rules.cancel_fee_currency} minor units."
        )
        if rules.hard_expiry_months is not None:
            risks.append(f"Hard points expiry: {rules.hard_expiry_months} months.")

    if resolved_origin in _UK_APD_AIRPORTS:
        risks.append(
            "Directional UK Air Passenger Duty (APD): ex-UK departures incur high government "
            "departure tax + carrier YQ (~$260+ Economy / much higher Premium/Business)."
        )
    elif resolved_dest in _UK_APD_AIRPORTS:
        risks.append(
            "UK APD asymmetry: outbound to UK avoids UK APD (~$120 YQ/tax), whereas returning "
            "ex-LHR/MAN triggers heavy UK APD (~$260+); consider open-jaw return from AMS/CDG/DUB."
        )

    chart_ref = charts.get(resolved_program)
    if chart_ref is not None and chart_ref.pricing_model == "dynamic_saver_floor":
        risks.append(
            f"Dynamic Saver floor ({resolved_program}): confirm exact Saver bucket "
            f"({resolved_miles:,} miles) vs higher Flexi pricing on live booking screen."
        )

    if trap_check.blocked and trap_check.block_reason:
        risks.append(f"BLOCKED PATH: {trap_check.block_reason}")
    risks.extend(w for w in trap_check.warnings if w not in risks)
    for clar in trap_check.clarifications_needed:
        note = f"CLARIFICATION_NEEDED: {clar}"
        if note not in risks:
            risks.append(note)
    reality = active_profiles.get(resolved_program)
    if reality is not None:
        risks.append(
            f"Reality [{reality.difficulty_rating}] T-{reality.calendar_open_days}d "
            f"({reality.exact_drop_time}): {reality.blunt_reality_check}"
        )
        if reality.provenance.needs_verification:
            warnings.add(f"reality_profile:{resolved_program}:needs_verification")

    # 3. Build mandatory ordered booking checklist (Step 1 is ALWAYS blocking verify)
    if funding_mode == "BUY_POINTS" and buy_eval.purchase_program_id is not None:
        funding_detail = " ".join(buy_eval.explanation)
    elif funding_mode == "HYBRID_TOP_UP" and hybrid_eval is not None:
        funding_detail = (
            f"Transfer {reported_src:,} {src_prog} points (+{transfer_bonus_bp} bp bonus) "
            f"and buy top-up: {' '.join(hybrid_eval.explanation)}"
        )
    elif funding_mode == "CASH" and points_out_of_reach:
        pay_cash = f"Pay cash fare ({cash_fare_minor} {norm_ccy} minor) directly"
        if booking_program_blocked or not edge_supported:
            funding_detail = f"{pay_cash}; these points cannot be used here (see the cautions)."
        else:
            src_name = "transferable" if src_prog == "transfer-partner" else src_prog
            own_miles = f" and {held_target:,} {resolved_program} miles" if held_target else ""
            funding_detail = (
                f"Not enough points: {resolved_miles:,} {resolved_program} miles need "
                f"{src_needed:,} {src_name} points, and the wallet has {held_src:,}{own_miles}. "
                f"{pay_cash}, or earn the rest first."
            )
    elif funding_mode == "CASH":
        funding_detail = (
            f"Pay cash fare ({cash_fare_minor} {norm_ccy} minor) directly; points transfer/buy "
            "does not beat cash."
        )
    elif held_target >= resolved_miles:
        funding_detail = (
            f"Redeem {resolved_miles:,} existing {resolved_program} miles + "
            f"{resolved_yq} {norm_ccy} minor taxes/YQ."
        )
    else:
        bonus_note = (
            f" with active +{transfer_bonus_bp // 100}% transfer bonus"
            if transfer_bonus_bp > 0
            else ""
        )
        funding_detail = (
            f"Transfer {reported_src:,} {src_prog} points to {resolved_program}{bonus_note} "
            f"to {f'add to your {held_target:,} and reach' if held_target else 'obtain'} "
            f"{resolved_miles:,} miles; prepare {resolved_yq} {norm_ccy} minor YQ/taxes."
        )

    if award_hold_policy(resolved_program) is not None:
        warnings.add(f"hold_policy:{resolved_program}:needs_verification")
    stopover = stopover_advice(resolved_program)
    if stopover is not None:
        risks.append(f"Stopovers: {stopover}")
    code_note = saver_code_advice(resolved_carrier, cabin)

    age_note = (
        f" Confirm account meets {rules.min_account_age_days}-day minimum age."
        if rules is not None and rules.min_account_age_days > 0
        else ""
    )
    cancel_note = (
        f" Cancellation/redeposit fee is {rules.cancel_fee_minor} "
        f"{rules.cancel_fee_currency} minor units."
        if rules is not None
        else ""
    )

    steps = [
        AwardRoadmapStep(
            step_number=1,
            blocking=True,
            title="Verify live Saver space and exact YQ before moving points",
            detail=(
                f"VERIFY (blocking): Log in to {resolved_program} and confirm live {cabin} "
                f"Saver availability on {resolved_carrier} ({resolved_origin}->{resolved_dest} "
                f"on {travel_date.isoformat()}) for {resolved_miles:,} miles plus exact YQ/taxes. "
                "Do NOT transfer or buy points until seats appear; transfers are irreversible."
                f"{f' {code_note}' if code_note else ''}"
            ),
        ),
        AwardRoadmapStep(
            step_number=2,
            blocking=False,
            title="Check loyalty account readiness and passenger name match",
            detail=(
                f"Ensure passenger passport name matches {resolved_program} profile exactly."
                f"{age_note} Holding seats: {hold_advice(resolved_program)}"
            ),
        ),
        AwardRoadmapStep(
            step_number=3,
            blocking=False,
            title=f"Execute {funding_mode.lower().replace('_', ' ')} funding",
            detail=funding_detail,
        ),
        AwardRoadmapStep(
            step_number=4,
            blocking=False,
            title="Issue ticket and record cancellation terms",
            detail=(
                f"Complete booking on {resolved_program} immediately once points post.{cancel_note}"
            ),
        ),
        AwardRoadmapStep(
            step_number=5,
            blocking=False,
            title="Retrieve operating-carrier PNR for seats and check-in",
            detail=(
                f"Copy the operating carrier ({resolved_carrier}) confirmation PNR from your "
                f"{resolved_program} receipt and manage seats/meals directly on "
                f"{resolved_carrier}."
            ),
        ),
    ]

    return AwardBookingRoadmap(
        origin=resolved_origin,
        destination=resolved_dest,
        operating_carrier=resolved_carrier,
        booking_program_id=resolved_program,
        travel_date=travel_date,
        cabin=cabin,
        miles_required=resolved_miles,
        taxes_yq_minor=resolved_yq,
        cash_fare_minor=cash_fare_minor,
        currency=norm_ccy,
        recommended_funding_mode=funding_mode,
        source_points_needed=reported_src,
        active_bonus_bp=transfer_bonus_bp,
        effective_cash_outlay_minor=effective_outlay,
        net_savings_minor=net_savings,
        steps=steps,
        risks_and_gotchas=risks,
        provenance_warnings=sorted(warnings),
    )


def reverse_engineer_award_claim(
    origin: str,
    destination: str,
    operating_carrier_iata: str,
    cabin: CabinClass,
    *,
    claimed_miles: int | None = None,
    claimed_cash_total_minor: int | None = None,
    currency: str = "USD",
    booking_date: date | None = None,
    booking_program_id: str | None = None,
    program_statuses: Mapping[str, str] | None = None,
    passenger_ages: Sequence[int] | None = None,
    charts: Sequence[PartnerAwardChart] | None = None,
    buy_offers: Sequence[BuyPointsOffer] = DEFAULT_BUY_POINTS_OFFERS,
    operational_rules: Mapping[str, ProgramOperationalRules] = DEFAULT_OPERATIONAL_RULES,
    fx_rates: Mapping[tuple[str, str], int] | None = None,
) -> AwardClaimExplanation:
    """Explain claimed mileage or cash-equivalent award deals across partner charts & bridges."""
    orig = origin.strip().upper()
    dest = destination.strip().upper()
    carrier = operating_carrier_iata.strip().upper()
    if orig not in GLOBAL_AIRPORTS or dest not in GLOBAL_AIRPORTS:
        raise ValueError(f"Unknown route airports: {origin!r}->{destination!r}")
    norm_ccy = currency.strip().upper()
    fx = fx_rates or {}

    route_dist = global_great_circle_distance_miles(orig, dest)
    candidate_charts = (
        list(charts) if charts is not None else list(GLOBAL_PARTNER_CHARTS.values())
    )
    if booking_program_id is not None:
        wanted = booking_program_id.strip().lower()
        candidate_charts = [chart for chart in candidate_charts if chart.program_id == wanted]

    matches: list[MatchedAwardMechanism] = []
    hidden_catches: list[str] = []
    if any(age < 2 for age in passenger_ages or ()):
        hidden_catches.append(
            "This counts your baby as a full seat. Most airlines charge less for a baby on "
            "your lap, so check with the airline."
        )
    all_warnings: set[str] = set()
    yq_note: str | None = None
    other_prices: list[str] = []

    for chart in sorted(candidate_charts, key=lambda c: c.program_id):
        if carrier not in [c.strip().upper() for c in chart.operating_carriers]:
            continue
        band = lookup_partner_award_band(chart, route_dist, cabin)
        if band is None:
            continue
        trap = check_deprecated_or_blocked_path(
            booking_program_id=chart.program_id, operating_carrier=carrier, cabin=cabin,
            booking_date=booking_date, program_statuses=program_statuses,
            passenger_ages=passenger_ages,
        )
        if trap.blocked:
            if trap.block_reason:
                hidden_catches.append(trap.block_reason)
            continue
        hidden_catches.extend(w for w in trap.warnings if w not in hidden_catches)
        hidden_catches.extend(
            f"CLARIFICATION_NEEDED: {item}" for item in trap.clarifications_needed
            if f"CLARIFICATION_NEEDED: {item}" not in hidden_catches
        )

        chart_yq = _convert_minor(chart.typical_yq_minor, chart.yq_currency, norm_ccy, fx)
        warns: list[str] = []
        if chart.provenance.needs_verification:
            warns.append(f"chart:{chart.program_id}:needs_verification")

        rules = operational_rules.get(chart.program_id)
        caveats: list[str] = list(rules.caveats) if rules is not None else []
        if rules is not None and rules.provenance.needs_verification:
            warns.append(f"rules:{chart.program_id}:needs_verification")

        # 1. Check mileage-claim match (exact or within 10% tolerance or transfer-bonus range)
        if claimed_miles is not None:
            diff = abs(band.miles_one_way - claimed_miles)
            tolerance = max(1_000, band.miles_one_way // 8)
            if diff <= tolerance:
                score = 10_000 - diff
                matches.append(
                    MatchedAwardMechanism(
                        program_id=chart.program_id,
                        program_name=chart.program_name,
                        pricing_model=chart.pricing_model,
                        required_miles=band.miles_one_way,
                        estimated_taxes_yq_minor=chart_yq,
                        estimated_cash_total_minor=chart_yq,
                        currency=norm_ccy,
                        funding_path=f"Partner award on {chart.program_name} ({band.min_miles}-"
                        f"{band.max_miles} mi distance band)",
                        match_score=score,
                        summary=(
                            f"Route {orig}->{dest} ({route_dist:,} mi) falls in "
                            f"{chart.program_name} {band.min_miles:,}-{band.max_miles:,} mi band "
                            f"at {band.miles_one_way:,} {cabin} miles + ~{chart_yq} {norm_ccy} "
                            "minor YQ."
                        ),
                        caveats=caveats,
                        provenance_warnings=sorted(warns),
                    )
                )
                all_warnings.update(warns)
                if rules is not None and rules.min_account_age_days > 0:
                    hidden_catches.append(
                        f"{chart.program_id} enforces a {rules.min_account_age_days}-day "
                        "minimum account age lock across award redemptions."
                    )

            else:
                other_prices.append(f"{chart.program_name} lists {band.miles_one_way:,}")

        # 2. Check cash-total claim match via buy-points / 1:1 bridge promos
        if claimed_cash_total_minor is not None:
            buy_ev = evaluate_buy_points_path(
                target_program_id=chart.program_id,
                points_needed=band.miles_one_way,
                taxes_yq_minor=chart_yq,
                cash_fare_minor=claimed_cash_total_minor + 1_000_000,
                currency=norm_ccy,
                offers=buy_offers,
                fx_rates=fx,
            )
            if buy_ev.feasible:
                diff = abs(buy_ev.total_cash_outlay_minor - claimed_cash_total_minor)
                cash_tol = max(5_000, claimed_cash_total_minor // 10)
                if diff <= cash_tol:
                    warns.extend(buy_ev.provenance_warnings)
                    bridge_txt = " -> ".join(buy_ev.bridge_via_program_ids)
                    matches.append(
                        MatchedAwardMechanism(
                            program_id=chart.program_id,
                            program_name=chart.program_name,
                            pricing_model=chart.pricing_model,
                            required_miles=band.miles_one_way,
                            estimated_taxes_yq_minor=chart_yq,
                            estimated_cash_total_minor=buy_ev.total_cash_outlay_minor,
                            currency=norm_ccy,
                            funding_path=f"Buy {buy_ev.base_points_purchased:,} via {bridge_txt}",
                            match_score=10_000 - diff,
                            summary=(
                                f"Buy {buy_ev.base_points_purchased:,} "
                                f"{buy_ev.purchase_program_id} points on promo + 1:1 bridge "
                                f"({bridge_txt}) for {band.miles_one_way:,} {cabin} award + "
                                f"{chart_yq} YQ = {buy_ev.total_cash_outlay_minor} {norm_ccy}."
                            ),
                            caveats=caveats,
                            provenance_warnings=sorted(set(warns)),
                        )
                    )
                    all_warnings.update(warns)

    # Sort matches deterministically: low YQ / closest fit first when miles match equally
    matches.sort(
        key=lambda m: (-m.match_score, m.estimated_cash_total_minor, m.program_id)
    )

    # Check YQ arbitrage & cross-check insights across matched charts for this carrier
    if matches:
        hidden_catches.append(
            "The operating airline does not identify the booking program. "
            "These matches name programs with different award prices; verify the program "
            "and live availability before transferring points."
        )
        top = matches[0]
        carrier_charts = [
            c
            for c in candidate_charts
            if carrier in [x.strip().upper() for x in c.operating_carriers]
            and lookup_partner_award_band(c, route_dist, cabin) is not None
        ]
        if len(carrier_charts) >= 2:
            yqs = [
                (
                    c.program_id,
                    _convert_minor(c.typical_yq_minor, c.yq_currency, norm_ccy, fx),
                    lookup_partner_award_band(c, route_dist, cabin),
                )
                for c in carrier_charts
            ]
            highest_yq_pid, highest_yq_val, _ = max(yqs, key=lambda x: x[1])
            lowest_yq_pid, lowest_yq_val, _ = min(yqs, key=lambda x: x[1])
            if highest_yq_val > lowest_yq_val * 2:
                yq_note = (
                    f"YQ arbitrage: {lowest_yq_pid} charges ~{lowest_yq_val} {norm_ccy} minor YQ "
                    f"vs {highest_yq_pid} ~{highest_yq_val} {norm_ccy} minor on {carrier}."
                )
        top_rules = operational_rules.get(top.program_id)
        if top_rules is not None and top_rules.cross_check_programs:
            cross_list = ", ".join(top_rules.cross_check_programs)
            hidden_catches.append(
                f"Cross-check partner inventory via [{cross_list}] before moving points."
            )
            if "etihad-guest" in top_rules.cross_check_programs and carrier == "AF":
                eg_chart = REFERENCE_PARTNER_CHARTS.get("etihad-guest")
                eg_band = (
                    lookup_partner_award_band(eg_chart, route_dist, cabin) if eg_chart else None
                )
                if eg_band is not None:
                    hidden_catches.append(
                        f"Non-alliance partner etihad-guest prices {orig}->{dest} on AF at "
                        f"{eg_band.miles_one_way:,} miles (cross-check only; do not transfer)."
                    )

        best_expl = top.summary
        if claimed_miles is not None and other_prices:
            best_expl += (
                f" Other programs price this route differently in {cabin}: "
                f"{'; '.join(other_prices)} miles."
            )
        top_trap = check_deprecated_or_blocked_path(
            booking_program_id=top.program_id,
            operating_carrier=carrier,
            cabin=cabin,
            booking_date=booking_date,
            program_statuses=program_statuses,
            passenger_ages=passenger_ages,
        )
        if top_trap.blocked and top_trap.block_reason:
            hidden_catches.append(top_trap.block_reason)
        hidden_catches.extend(w for w in top_trap.warnings if w not in hidden_catches)
        for clar in top_trap.clarifications_needed:
            note = f"CLARIFICATION_NEEDED: {clar}"
            if note not in hidden_catches:
                hidden_catches.append(note)
    else:
        best_expl = (
            f"No reference chart or buy-points bridge explained the claimed deal on "
            f"{orig}->{dest} ({route_dist:,} mi, {carrier} {cabin})."
        )

    return AwardClaimExplanation(
        claim_plausible=bool(matches),
        route_distance_miles=route_dist,
        matched_mechanisms=matches,
        best_explanation=best_expl,
        yq_arbitrage_note=yq_note,
        hidden_catches=hidden_catches,
        provenance_warnings=sorted(all_warnings),
    )
