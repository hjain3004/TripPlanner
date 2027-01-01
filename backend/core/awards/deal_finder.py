"""Deterministic global deal-finder across charts, transfers, pooling, and buy-points."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.awards.buy_points import (
    FX_RATE_MICRO,
    _convert_minor,
    evaluate_buy_points_path,
)
from core.awards.contracts import (
    BuyPointsOffer,
    CabinClass,
    PartnerAwardChart,
    ProgramOperationalRules,
)
from core.awards.default_values import default_point_value_micro
from core.awards.distance_charts import lookup_partner_award_band
from core.awards.global_charts import (
    GLOBAL_OPERATIONAL_RULES,
    GLOBAL_PARTNER_CHARTS,
    REGION_GATEWAYS,
    build_award_verification_url,
    expand_location_gateways,
    global_great_circle_distance_miles,
)
from core.awards.reality_profiles import (
    AwardRealityProfile,
    EligibilityStatus,
    check_deprecated_or_blocked_path,
    evaluate_child_discount,
    get_award_reality_profiles,
)
from core.awards.roadmap import _UK_APD_AIRPORTS, _min_source_for_miles
from core.currency import minor_units_per_major
from core.db import KnowledgeBase
from core.loyalty.program_aliases import AVIOS_BRIDGE_EDGES
from core.models import AwardChartEntry, AwardTarget, LoyaltyProgram, TransferEdge, UserWallet
from core.transfer.pooling import PoolingConfig, solve_pooled_transfer


def _points_opp_cost_minor(points: int, val_micro: int, home_ccy: str) -> int:
    return (points * val_micro * minor_units_per_major(home_ccy)) // FX_RATE_MICRO


def _yield_micro_per_point(cash_saved_minor: int, points_used: int, home_ccy: str) -> int | None:
    if points_used <= 0 or cash_saved_minor <= 0:
        return None
    return (cash_saved_minor * FX_RATE_MICRO) // (points_used * minor_units_per_major(home_ccy))


def check_party(travelers: int, children: int, ages: Sequence[int] | None) -> None:
    """Refuse a party that contradicts itself or has no adult in it."""
    if children > travelers:
        raise ValueError("child_travelers_2_to_11 cannot exceed total travelers")
    if ages is None:
        if children == travelers:
            raise ValueError("at least one adult must be traveling")
        return
    if len(ages) != travelers:
        raise ValueError("len(passenger_ages) must equal travelers when passenger_ages is supplied")
    if any(age < 0 or age > 120 for age in ages):
        raise ValueError("passenger_ages values must be between 0 and 120")
    if not any(age >= 18 for age in ages):
        raise ValueError("at least one adult must be traveling")
    if children and children != sum(2 <= age <= 11 for age in ages):
        raise ValueError("child_travelers_2_to_11 does not match passenger_ages")


class DealFinderRequest(BaseModel):
    """Input specification for unified global award & buy-points deal discovery."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    origin_or_region: str = Field(min_length=2)
    destination_or_region: str = Field(min_length=2)
    cabin: CabinClass
    travel_date: date
    booking_date: date | None = None
    wallet_balances: dict[str, int] = Field(default_factory=dict)
    baseline_valuations_micro: dict[str, int] = Field(default_factory=dict)
    home_currency: str = "USD"
    cash_benchmark_minor: int | None = Field(default=None, ge=0)
    fx_rates: dict[tuple[str, str], int] = Field(default_factory=dict)
    max_results: int = Field(default=8, ge=1, le=50)
    include_buy_points: bool = True
    max_source_points_budget: int | None = Field(default=None, ge=0)
    user_home_country: str = "US"
    travelers: int = Field(default=1, ge=1, le=9)
    child_travelers_2_to_11: int = Field(default=0, ge=0, le=8)
    program_statuses: dict[str, str] = Field(default_factory=dict)
    passenger_ages: list[int] | None = None
    operating_carrier: str | None = None

    @field_validator("baseline_valuations_micro")
    @classmethod
    def _validate_non_negative_valuations(cls, v: dict[str, int]) -> dict[str, int]:
        for prog_id, val_micro in v.items():
            if val_micro < 0:
                raise ValueError(
                    f"baseline_valuations_micro[{prog_id!r}] must be >= 0, got {val_micro}"
                )
        return v

    @field_validator("wallet_balances")
    @classmethod
    def _validate_non_negative_balances(cls, v: dict[str, int]) -> dict[str, int]:
        if any(points < 0 for points in v.values()):
            raise ValueError("wallet_balances must be nonnegative")
        return v

    @field_validator("passenger_ages")
    @classmethod
    def _validate_passenger_ages(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        if not v or len(v) > 9:
            raise ValueError("passenger_ages must contain between 1 and 9 ages when provided")
        for age in v:
            if isinstance(age, bool) or age < 0 or age > 120:
                raise ValueError(f"invalid passenger age: {age!r}")
        return v

    @model_validator(mode="after")
    def _validate_child_travelers(self) -> DealFinderRequest:
        check_party(self.travelers, self.child_travelers_2_to_11, self.passenger_ages)
        return self


class RankedPointDeal(BaseModel):
    """Ranked actionable award funding route replacing 25-tab manual searches."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rank: int = Field(ge=1)
    origin: str
    destination: str
    distance_miles: int = Field(ge=0)
    program_id: str
    program_name: str
    operating_carriers: tuple[str, ...]
    cabin: CabinClass
    miles_required: int = Field(gt=0)
    funding_mode: Literal[
        "EXISTING_BALANCE",
        "DIRECT_TRANSFER",
        "TWO_HOP_BRIDGE",
        "POOLED_TRANSFER",
        "BUY_POINTS",
    ]
    funding_path: tuple[str, ...]
    source_points_used: dict[str, int]
    total_source_points_used: int = Field(ge=0)
    active_bonus_bp: int = Field(ge=0)
    points_opportunity_cost_minor: int = Field(ge=0)
    buy_points_cash_minor: int = Field(ge=0)
    taxes_yq_minor: int = Field(ge=0)
    true_effective_cost_minor: int = Field(ge=0)
    cash_benchmark_minor: int | None = None
    net_savings_vs_cash_minor: int | None = None
    effective_yield_micro_per_pt: int | None = None
    currency: str
    verification_url: str
    steps: tuple[str, ...]
    gotchas: tuple[str, ...]
    provenance_warnings: tuple[str, ...]
    travelers: int = 1
    child_travelers_2_to_11: int = 0
    miles_per_adult: int = 0
    reality_profile: AwardRealityProfile | None = None
    eligibility_status: EligibilityStatus = "eligible"
    availability_checked: bool = False
    clarifications_needed: tuple[str, ...] = ()
    child_discount_applied: bool = False
    child_discount_note: str | None = None


class DealFinderResult(BaseModel):
    """Top ranked global point deals and diagnostics for the user's wallet & route."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    origin_input: str
    destination_input: str
    cabin: CabinClass
    travel_date: date
    home_currency: str
    candidate_pairs_evaluated: int = Field(ge=0)
    deals: tuple[RankedPointDeal, ...]
    notes: tuple[str, ...] = ()


def _collect_gotchas(
    *,
    program_id: str,
    origin: str,
    destination: str,
    user_home_country: str,
    rules: ProgramOperationalRules | None,
) -> tuple[str, ...]:
    gotchas: list[str] = []
    home_country = user_home_country.strip().upper()
    if origin in _UK_APD_AIRPORTS:
        gotchas.append(
            "UK Air Passenger Duty (APD): departures from LHR/MAN add ~$260+ government/YQ tax; "
            "consider returning from AMS/CDG/HEL."
        )
    if rules is not None:
        if rules.min_account_age_days > 0:
            gotchas.append(
                f"{program_id} enforces a {rules.min_account_age_days}-day new-account lock."
            )
        if rules.hard_expiry_months is not None:
            gotchas.append(f"Hard expiry: {rules.hard_expiry_months} months from earn/transfer.")
        if rules.yq_pass_through_level == "high":
            gotchas.append(f"High carrier YQ surcharges typical for {program_id}.")
        lag = (
            rules.typical_transfer_lag_hours_in
            if home_country == "IN"
            else rules.typical_transfer_lag_hours_us
        )
        if lag >= 24:
            gotchas.append(
                f"Transfer lag: ~{lag}h settlement for {home_country} cards; hold space first."
            )
        gotchas.extend(rules.caveats)
    return tuple(dict.fromkeys(gotchas))


def _bonus_info_for_edge(
    kb: KnowledgeBase, edge_id: str, check_date: date
) -> tuple[int, tuple[str, ...]]:
    active = kb.bonuses_active([edge_id], check_date)
    if not active:
        return (0, ())
    best = max(active, key=lambda b: (b.bonus_bp, b.id))
    warns = (
        (f"transfer_bonus:{best.id}:needs_verification",)
        if best.provenance.needs_verification
        else ()
    )
    return (best.bonus_bp, warns)


def _apply_min_transfer(points: int, *, min_transfer: int, increment: int) -> int:
    """Enforce edge minimum transfer rounded up to its transfer increment."""
    if points >= min_transfer:
        return points
    return _min_source_for_miles(
        max(1, min_transfer),
        ratio_from=1,
        ratio_to=1,
        bonus_bp=0,
        increment=increment,
    )


def _kb_fx_map(
    kb: KnowledgeBase, extra_fx: Mapping[tuple[str, str], int]
) -> dict[tuple[str, str], int]:
    merged: dict[tuple[str, str], int] = {
        k: v.rate_micro for k, v in getattr(kb, "_fx", {}).items()
    }
    merged.update(extra_fx)
    return merged


def _onward_edges(
    edges: Mapping[tuple[str, str], TransferEdge], source_id: str, from_id: str, to_id: str
) -> tuple[TransferEdge, ...]:
    """One transfer from ``from_id`` to ``to_id``, or two when Avios must pass through BA."""
    direct = edges.get((from_id, to_id))
    if direct is not None:
        return (direct,)
    avios = {(e.from_id, e.to_id): e for e in AVIOS_BRIDGE_EDGES}
    for (start, hub), first in avios.items():
        second = avios.get((hub, to_id))
        if start == from_id and second is not None and source_id not in (hub, to_id):
            return (first, second)
    return ()


def _build_steps(
    *,
    program_id: str,
    origin: str,
    destination: str,
    miles_required: int,
    cabin: CabinClass,
    verification_url: str,
    funding_mode: str,
    funding_path: tuple[str, ...],
    source_points_used: Mapping[str, int],
    buy_cash_minor: int,
    yq_minor: int,
    home_ccy: str,
) -> tuple[str, ...]:
    step1 = (
        f"VERIFY (blocking): Confirm live {cabin} award space for {origin}->{destination} "
        f"({miles_required:,} miles) on {program_id} at {verification_url} "
        "BEFORE transferring or buying."
    )
    if funding_mode == "EXISTING_BALANCE":
        step2 = (
            f"Redeem {miles_required:,} existing {program_id} miles directly and pay "
            f"{yq_minor} {home_ccy} minor taxes/YQ."
        )
        return (step1, step2)
    if funding_mode == "BUY_POINTS":
        bridge_note = (
            f" then move 1:1 along {' -> '.join(funding_path[1:])}" if len(funding_path) > 2 else ""
        )
        step2 = (
            f"Buy promo points via {funding_path[0].removeprefix('buy:')} for {buy_cash_minor} "
            f"{home_ccy} minor{bridge_note}, then book (+ {yq_minor} {home_ccy} minor YQ)."
        )
        return (step1, step2)
    if funding_mode == "TWO_HOP_BRIDGE":
        src_id, mid_id = funding_path[0], funding_path[1]
        pts = source_points_used.get(src_id, 0)
        return (
            step1,
            f"Transfer {pts:,} points from {src_id} -> {mid_id}, wait for settlement.",
            (
                f"Bridge {' -> '.join(funding_path[1:])} "
                "(1:1 instant for Avios; confirm timing otherwise), "
                f"then book (+ {yq_minor} {home_ccy} minor YQ)."
            ),
        )
    if funding_mode == "POOLED_TRANSFER":
        existing_amt = source_points_used.get(program_id, 0)
        transfer_parts = ", ".join(
            f"{amt:,} {cid}" for cid, amt in sorted(source_points_used.items()) if cid != program_id
        )
        prefix = f"Use {existing_amt:,} existing {program_id} miles and p" if existing_amt else "P"
        return (
            step1,
            f"{prefix}ool transfers into {program_id}: {transfer_parts}.",
            f"Book once all miles settle (+ {yq_minor} {home_ccy} minor YQ).",
        )
    src_id = funding_path[0]
    pts = source_points_used.get(src_id, 0)
    return (
        step1,
        (
            f"Transfer {pts:,} {src_id} points -> {program_id}, "
            f"then ticket (+ {yq_minor} {home_ccy} minor YQ)."
        ),
    )


def find_best_point_deals(
    request: DealFinderRequest,
    kb: KnowledgeBase,
    *,
    charts: Mapping[str, PartnerAwardChart] = GLOBAL_PARTNER_CHARTS,
    operational_rules: Mapping[str, ProgramOperationalRules] = GLOBAL_OPERATIONAL_RULES,
    buy_points_offers: Sequence[BuyPointsOffer] | None = None,
    region_gateways: Mapping[str, tuple[str, ...]] = REGION_GATEWAYS,
) -> DealFinderResult:
    """Scan global charts, direct/bridge transfers, OPT-2 pooling, and buy-points promos."""
    home_ccy = request.home_currency.strip().upper()
    if len(home_ccy) != 3 or not home_ccy.isalpha():
        raise ValueError(f"home_currency must be 3-letter ISO code, got {request.home_currency!r}")

    check_date = request.booking_date or date.today()
    origins = expand_location_gateways(request.origin_or_region, region_gateways)
    dests = expand_location_gateways(request.destination_or_region, region_gateways)
    fx_map = _kb_fx_map(kb, request.fx_rates)

    offers: Sequence[BuyPointsOffer] = buy_points_offers or ()

    kb_edges: Sequence[TransferEdge] = getattr(kb, "_transfer_edges", ())
    kb_programs = {p.id: p for p in kb.programs()}
    budget = request.max_source_points_budget
    point_values: dict[str, int] = {}
    unvalued: list[str] = []
    for currency_id in sorted(k for k, v in request.wallet_balances.items() if v > 0):
        value = request.baseline_valuations_micro.get(currency_id)
        if value is None:
            value = default_point_value_micro(currency_id, home_ccy, fx_map, kb)
        if value is None:
            unvalued.append(currency_id)
        else:
            point_values[currency_id] = value
    # Without a value there is no way to say what using the points costs, so they are left out.
    wallet = {k: v for k, v in request.wallet_balances.items() if k in point_values}

    # Combine KB edges + intra-Avios bridges (deduped by (from_id, to_id)).
    all_edges_by_pair: dict[tuple[str, str], TransferEdge] = {
        (e.from_id, e.to_id): e for e in AVIOS_BRIDGE_EDGES
    }
    for e in kb_edges:
        all_edges_by_pair[(e.from_id, e.to_id)] = e
    all_edges = list(all_edges_by_pair.values())

    edges_to_prog: dict[str, list[TransferEdge]] = {}
    edges_from_wallet: dict[str, list[TransferEdge]] = {}
    for e in all_edges:
        edges_to_prog.setdefault(e.to_id, []).append(e)
        if e.from_id in wallet:
            edges_from_wallet.setdefault(e.from_id, []).append(e)

    # Caches keyed per unique (program_id, miles_req, yq_minor) to keep multi-gateway scans fast.
    pooling_cache: dict[
        tuple[str, int, int], tuple[dict[str, int], int, tuple[str, ...]] | None
    ] = {}
    buy_cache: dict[tuple[str, int, int], tuple[list[str], int, int, list[str]] | None] = {}

    active_profiles = get_award_reality_profiles()
    requested_carrier = (
        request.operating_carrier.strip().upper() if request.operating_carrier else None
    )
    raw_candidates: list[tuple[tuple[int, int, int, str, str, str], RankedPointDeal]] = []
    fx_skipped_programs: set[str] = set()
    blocked_notes: list[str] = []
    pairs_checked = 0

    for orig in origins:
        for dst in dests:
            if orig == dst:
                continue
            pairs_checked += 1
            dist = global_great_circle_distance_miles(orig, dst)
            for prog_id, chart in sorted(charts.items()):
                chart_carriers = [c.strip().upper() for c in chart.operating_carriers]
                if requested_carrier is not None and requested_carrier not in chart_carriers:
                    continue
                band = lookup_partner_award_band(chart, dist, request.cabin)
                if band is None:
                    continue
                base_miles_req = band.miles_one_way
                reality = active_profiles.get(prog_id)
                effective_carrier = (
                    requested_carrier
                    if requested_carrier is not None
                    else (chart_carriers[0] if len(chart_carriers) == 1 else None)
                )
                child_eval = evaluate_child_discount(
                    program_id=prog_id,
                    miles_per_adult=base_miles_req,
                    travelers=request.travelers,
                    child_travelers_2_to_11=request.child_travelers_2_to_11,
                    passenger_ages=request.passenger_ages,
                    operating_carrier=effective_carrier,
                    booking_date=check_date,
                    profiles=active_profiles,
                )
                miles_req = child_eval.total_miles
                try:
                    unit_yq_minor = _convert_minor(
                        chart.typical_yq_minor, chart.yq_currency, home_ccy, fx_map
                    )
                except ValueError:
                    fx_skipped_programs.add(f"{prog_id} ({chart.yq_currency}->{home_ccy})")
                    continue
                yq_minor = unit_yq_minor * request.travelers

                rules = operational_rules.get(prog_id)
                verif_url = build_award_verification_url(
                    prog_id, orig, dst, request.travel_date, request.cabin
                )
                gotchas = _collect_gotchas(
                    program_id=prog_id,
                    origin=orig,
                    destination=dst,
                    user_home_country=request.user_home_country,
                    rules=rules,
                )
                prov_warns: list[str] = []
                if chart.provenance.needs_verification:
                    prov_warns.append(f"award_chart:{prog_id}:needs_verification")
                if rules is not None and rules.provenance.needs_verification:
                    prov_warns.append(f"operational_rules:{prog_id}:needs_verification")
                if reality is not None and reality.provenance.needs_verification:
                    prov_warns.append(f"reality_profile:{prog_id}:needs_verification")

                prog_options: list[
                    tuple[
                        Literal[
                            "EXISTING_BALANCE",
                            "DIRECT_TRANSFER",
                            "TWO_HOP_BRIDGE",
                            "POOLED_TRANSFER",
                            "BUY_POINTS",
                        ],
                        tuple[str, ...],
                        dict[str, int],
                        int,
                        int,
                        int,
                        tuple[str, ...],
                    ]
                ] = []

                # A. Existing balance in target program
                if wallet.get(prog_id, 0) >= miles_req and (budget is None or miles_req <= budget):
                    val_micro = point_values[prog_id]
                    opp_cost = _points_opp_cost_minor(miles_req, val_micro, home_ccy)
                    prog_options.append(
                        (
                            "EXISTING_BALANCE",
                            (prog_id,),
                            {prog_id: miles_req},
                            0,
                            opp_cost,
                            0,
                            (),
                        )
                    )

                # B. Direct 1-hop transfer from each held card/currency + active bonuses
                direct_funded_sources: set[str] = set()
                best_per_source: dict[
                    str,
                    tuple[
                        Literal["DIRECT_TRANSFER", "TWO_HOP_BRIDGE"],
                        tuple[str, ...],
                        int,
                        int,
                        int,
                        tuple[str, ...],
                    ],
                ] = {}

                for edge in sorted(edges_to_prog.get(prog_id, []), key=lambda x: x.id):
                    bal = wallet.get(edge.from_id, 0)
                    if bal <= 0:
                        continue
                    bonus_bp, b_warns = _bonus_info_for_edge(kb, edge.id, check_date)
                    src_needed = _apply_min_transfer(
                        _min_source_for_miles(
                            miles_req,
                            ratio_from=edge.ratio_from,
                            ratio_to=edge.ratio_to,
                            bonus_bp=bonus_bp,
                            increment=edge.increment,
                        ),
                        min_transfer=edge.min_transfer,
                        increment=edge.increment,
                    )
                    if src_needed <= bal and (budget is None or src_needed <= budget):
                        val_micro = point_values[edge.from_id]
                        opp_cost = _points_opp_cost_minor(src_needed, val_micro, home_ccy)
                        edge_warns: tuple[str, ...] = (
                            (f"transfer_edge:{edge.id}:needs_verification", *b_warns)
                            if edge.provenance.needs_verification
                            else b_warns
                        )
                        direct_funded_sources.add(edge.from_id)
                        best_per_source[edge.from_id] = (
                            "DIRECT_TRANSFER",
                            (edge.from_id, prog_id),
                            src_needed,
                            bonus_bp,
                            opp_cost,
                            edge_warns,
                        )

                # C. Transfers through another program (e.g. hdfc-infinia -> finnair-avios ->
                # ba-avios). Between two Avios programs the points pass through British Airways,
                # so reaching qatar-avios takes one step more.
                for src_id, first_edges in sorted(edges_from_wallet.items()):
                    bal = wallet.get(src_id, 0)
                    if bal <= 0:
                        continue
                    for first_e in sorted(first_edges, key=lambda e: e.id):
                        if first_e.to_id == prog_id:
                            continue
                        onward = _onward_edges(all_edges_by_pair, src_id, first_e.to_id, prog_id)
                        if not onward:
                            continue
                        chain = (first_e, *onward)
                        src_needed = miles_req
                        first_bonus_bp = 0
                        chain_warns: list[str] = []
                        for leg in reversed(chain):
                            first_bonus_bp, leg_warns = _bonus_info_for_edge(
                                kb, leg.id, check_date
                            )
                            chain_warns = [*leg_warns, *chain_warns]
                            src_needed = _apply_min_transfer(
                                _min_source_for_miles(
                                    src_needed,
                                    ratio_from=leg.ratio_from,
                                    ratio_to=leg.ratio_to,
                                    bonus_bp=first_bonus_bp,
                                    increment=leg.increment,
                                ),
                                min_transfer=leg.min_transfer,
                                increment=leg.increment,
                            )
                        if src_needed <= bal and (budget is None or src_needed <= budget):
                            val_micro = point_values[src_id]
                            opp_cost = _points_opp_cost_minor(src_needed, val_micro, home_ccy)
                            existing = best_per_source.get(src_id)
                            if existing is None or (opp_cost, src_needed) < (
                                existing[4],
                                existing[2],
                            ):
                                edge_bridge_warns = [
                                    f"transfer_edge:{leg.id}:needs_verification"
                                    for leg in chain
                                    if leg.provenance.needs_verification
                                ]
                                bridge_warns = tuple(
                                    dict.fromkeys([*edge_bridge_warns, *chain_warns])
                                )
                                best_per_source[src_id] = (
                                    "TWO_HOP_BRIDGE",
                                    (src_id, *(leg.to_id for leg in chain)),
                                    src_needed,
                                    first_bonus_bp,
                                    opp_cost,
                                    bridge_warns,
                                )

                for src_id, (src_mode, src_path, src_pts, b_bp, opp, src_warns) in sorted(
                    best_per_source.items()
                ):
                    prog_options.append(
                        (src_mode, src_path, {src_id: src_pts}, b_bp, opp, 0, src_warns)
                    )

                # D. Multi-currency pooling via OPT-2 when no single card covers the award
                if (
                    len(wallet) >= 2
                    and not direct_funded_sources
                    and not any(
                        m in {"EXISTING_BALANCE", "TWO_HOP_BRIDGE"} for m, *_ in prog_options
                    )
                ):
                    pool_key = (prog_id, miles_req, yq_minor)
                    if pool_key not in pooling_cache:
                        prog_obj = kb_programs.get(prog_id) or LoyaltyProgram(
                            id=prog_id,
                            kind="airline",
                            name=chart.program_name,
                            provenance=chart.provenance,
                        )
                        synth_award = AwardChartEntry(
                            id=f"deal-{orig}-{dst}-{prog_id}",
                            program_id=prog_id,
                            origin=orig,
                            destination=dst,
                            cabin=request.cabin,
                            trip_type="one_way",
                            miles_cost=miles_req,
                            fees_minor=yq_minor,
                            fees_currency=home_ccy,
                            provenance=chart.provenance,
                        )
                        usable_edges = [
                            e for e in all_edges if e.to_id == prog_id or e.from_id in wallet
                        ]
                        # Ensure every wallet key has a baseline valuation for OPT-2.
                        baselines = {cid: point_values[cid] for cid in wallet}
                        fallback_cash = (
                            request.cash_benchmark_minor
                            if request.cash_benchmark_minor is not None
                            # No fare given: accept any mix the wallet can cover.
                            else yq_minor
                            + 1
                            + sum(
                                _points_opp_cost_minor(amt, baselines[cid], home_ccy)
                                for cid, amt in wallet.items()
                            )
                        )
                        pooled = solve_pooled_transfer(
                            award=synth_award,
                            target=AwardTarget(
                                origin=orig,
                                destination=dst,
                                cabin=request.cabin,
                                trip_type="one_way",
                                travelers=1,
                                home_currency=home_ccy,
                            ),
                            program=prog_obj,
                            wallet=UserWallet(card_ids=[], points_balances=wallet),
                            edges=usable_edges,
                            bonuses=kb.bonuses_active([e.id for e in usable_edges], check_date),
                            baseline_valuations=baselines,
                            award_total_fees_minor=yq_minor,
                            cash_price_minor=fallback_cash,
                            config=PoolingConfig(),
                        )
                        if pooled is not None and (
                            pooled.consumed_by_currency or pooled.plan.existing_miles_used > 0
                        ):
                            combined_used = dict(pooled.consumed_by_currency)
                            if pooled.plan.existing_miles_used > 0:
                                combined_used[prog_id] = (
                                    combined_used.get(prog_id, 0) + pooled.plan.existing_miles_used
                                )
                            total_src = sum(combined_used.values())
                            if budget is None or total_src <= budget:
                                total_opp = sum(
                                    _points_opp_cost_minor(amt, baselines[cid], home_ccy)
                                    for cid, amt in combined_used.items()
                                )
                                pool_warns = tuple(pooled.plan.provenance_flags)
                                pooling_cache[pool_key] = (
                                    combined_used,
                                    total_opp,
                                    pool_warns,
                                )
                            else:
                                pooling_cache[pool_key] = None
                        else:
                            pooling_cache[pool_key] = None

                    cached_pool = pooling_cache[pool_key]
                    if cached_pool is not None:
                        consumed_map, opp_cost, pool_warns = cached_pool
                        joined = "+".join(sorted(consumed_map))
                        prog_options.append(
                            (
                                "POOLED_TRANSFER",
                                (joined, prog_id),
                                consumed_map,
                                0,
                                opp_cost,
                                0,
                                pool_warns,
                            )
                        )

                # E. Buy-points promos (including 1:1 Finnair -> Qatar / BA Avios bridge promos)
                if request.include_buy_points:
                    buy_key = (prog_id, miles_req, yq_minor)
                    if buy_key not in buy_cache:
                        ev = evaluate_buy_points_path(
                            target_program_id=prog_id,
                            points_needed=miles_req,
                            taxes_yq_minor=yq_minor,
                            # Only the cost of the points is read here, not the saving.
                            cash_fare_minor=request.cash_benchmark_minor or 0,
                            currency=home_ccy,
                            offers=offers,
                            fx_rates=fx_map,
                        )
                        if ev.feasible and ev.purchase_program_id is not None:
                            buy_cache[buy_key] = (
                                ev.bridge_via_program_ids,
                                ev.points_purchase_cost_minor,
                                0,
                                ev.provenance_warnings,
                            )
                        else:
                            buy_cache[buy_key] = None

                    cached_buy = buy_cache[buy_key]
                    if cached_buy is not None:
                        buy_path, buy_cash, _, buy_warns = cached_buy
                        path_tuple = (f"buy:{buy_path[0]}", *buy_path[1:])
                        prog_options.append(
                            ("BUY_POINTS", path_tuple, {}, 0, 0, buy_cash, tuple(buy_warns))
                        )

                # Emit ranked deals for each valid funding option on this (origin, dst, program).
                for mode, f_path, src_used, b_bp, opp_cost, buy_cash, opt_warns in prog_options:
                    src_for_check = (
                        f_path[0]
                        if mode in {"DIRECT_TRANSFER", "TWO_HOP_BRIDGE"} and f_path
                        else None
                    )
                    trap_check = check_deprecated_or_blocked_path(
                        source_program_id=src_for_check,
                        booking_program_id=prog_id,
                        operating_carrier=effective_carrier,
                        cabin=request.cabin,
                        booking_date=check_date,
                        issuer_region=request.user_home_country,
                        program_statuses=request.program_statuses,
                        passenger_ages=request.passenger_ages,
                        funding_path=f_path,
                        travelers=request.travelers,
                        profiles=active_profiles,
                    )
                    if trap_check.blocked:
                        if trap_check.block_reason:
                            blocked_notes.append(trap_check.block_reason)
                        continue
                    extra_gotchas: list[str] = [*gotchas, *trap_check.warnings]
                    if child_eval.note:
                        extra_gotchas.append(child_eval.note)
                    if any(age < 2 for age in request.passenger_ages or ()):
                        extra_gotchas.append(
                            "A child under 2 is counted here at the full adult price in miles and "
                            "fees. Programs often charge less for a child on an adult's lap, so "
                            "ask the program for its price before you transfer."
                        )
                    deal_gotchas = tuple(dict.fromkeys(extra_gotchas))
                    deal_clarifications = tuple(
                        dict.fromkeys(
                            [*trap_check.clarifications_needed, *child_eval.clarifications_needed]
                        )
                    )
                    deal_elig: EligibilityStatus = trap_check.eligibility_status
                    if (
                        deal_elig == "eligible"
                        and child_eval.status == "eligibility_unknown"
                    ):
                        deal_elig = "eligibility_unknown"
                    total_src = sum(src_used.values())
                    eff_cost = opp_cost + buy_cash + yq_minor
                    cash_bm = request.cash_benchmark_minor
                    savings = (cash_bm - eff_cost) if cash_bm is not None else None
                    # Cash yield per point compares actual cash outlay (buy + yq) vs benchmark.
                    net_cash_saved = (
                        (cash_bm - buy_cash - yq_minor) if cash_bm is not None else None
                    )
                    yield_micro = (
                        _yield_micro_per_point(net_cash_saved, total_src, home_ccy)
                        if net_cash_saved is not None
                        else None
                    )
                    steps = _build_steps(
                        program_id=prog_id,
                        origin=orig,
                        destination=dst,
                        miles_required=miles_req,
                        cabin=request.cabin,
                        verification_url=verif_url,
                        funding_mode=mode,
                        funding_path=f_path,
                        source_points_used=src_used,
                        buy_cash_minor=buy_cash,
                        yq_minor=yq_minor,
                        home_ccy=home_ccy,
                    )
                    deal = RankedPointDeal(
                        rank=1,  # re-assigned after sorting
                        origin=orig,
                        destination=dst,
                        distance_miles=dist,
                        program_id=prog_id,
                        program_name=chart.program_name,
                        operating_carriers=tuple(chart.operating_carriers),
                        cabin=request.cabin,
                        miles_required=miles_req,
                        funding_mode=mode,
                        funding_path=f_path,
                        source_points_used=src_used,
                        total_source_points_used=total_src,
                        active_bonus_bp=b_bp,
                        points_opportunity_cost_minor=opp_cost,
                        buy_points_cash_minor=buy_cash,
                        taxes_yq_minor=yq_minor,
                        true_effective_cost_minor=eff_cost,
                        cash_benchmark_minor=cash_bm,
                        net_savings_vs_cash_minor=savings,
                        effective_yield_micro_per_pt=yield_micro,
                        currency=home_ccy,
                        verification_url=verif_url,
                        steps=steps,
                        gotchas=deal_gotchas,
                        provenance_warnings=tuple(dict.fromkeys([*prov_warns, *opt_warns])),
                        travelers=request.travelers,
                        child_travelers_2_to_11=request.child_travelers_2_to_11,
                        miles_per_adult=base_miles_req,
                        reality_profile=reality,
                        eligibility_status=deal_elig,
                        availability_checked=trap_check.availability_checked,
                        clarifications_needed=deal_clarifications,
                        child_discount_applied=child_eval.applied,
                        child_discount_note=child_eval.note,
                    )
                    sort_key = (
                        eff_cost,
                        total_src,
                        miles_req,
                        orig,
                        dst,
                        prog_id,
                    )
                    raw_candidates.append((sort_key, deal))

    raw_candidates.sort(key=lambda item: item[0])
    # Deduplicate near-identical (program_id, funding_path) across multiple gateway airports,
    # keeping the lowest-cost gateway first so results stay diverse across programs/cards
    # instead of repeating multiple origin hubs.
    seen_prog_paths: set[tuple[str, tuple[str, ...]]] = set()
    final_deals: list[RankedPointDeal] = []
    for _key, deal in raw_candidates:
        dedup_key = (deal.program_id, deal.funding_path)
        if dedup_key in seen_prog_paths:
            continue
        seen_prog_paths.add(dedup_key)
        final_deals.append(deal.model_copy(update={"rank": len(final_deals) + 1}))
        if len(final_deals) >= request.max_results:
            break

    notes: list[str] = []
    if not final_deals:
        if wallet and not blocked_notes:
            chart_ids = set(charts)
            wallet_reaches_chart = any(
                e.to_id in chart_ids
                for src in wallet
                for e in edges_from_wallet.get(src, ())
            ) or any(
                any((e.to_id, cid) in all_edges_by_pair for cid in chart_ids)
                for src in wallet
                for e in edges_from_wallet.get(src, ())
            )
            if not wallet_reaches_chart and not any(src in chart_ids for src in wallet):
                notes.append(
                    "NO_SUPPORTED_TRANSFER_EDGE: No approved, date-valid transfer edge connects "
                    f"wallet currencies ({', '.join(sorted(wallet))}) to matching award programs "
                    "in the active knowledge base."
                )
        notes.append(
            "No eligible deals matched the route, cabin, wallet balances, and points budget "
            "(live seat availability is not checked by offline chart ranking)."
        )
    elif budget is not None:
        notes.append(f"Filtered wallet redemptions to <= {budget:,} source points.")
    if unvalued:
        names = ", ".join(
            kb_programs[cid].name if cid in kb_programs else cid for cid in unvalued
        )
        notes.append(
            f"Left out {names}: we have no sourced value for these points, so we can't say what "
            "using them costs you."
        )
    if fx_skipped_programs:
        notes.append(
            f"Skipped chart conversions missing FX rates: {', '.join(sorted(fx_skipped_programs))}."
        )
    if blocked_notes:
        notes.extend(dict.fromkeys(blocked_notes))
    if any(age < 2 for age in request.passenger_ages or ()):
        notes.append(
            "This counts your baby as a full seat. Most airlines charge less for a baby on "
            "your lap, so check with the airline."
        )

    return DealFinderResult(
        origin_input=request.origin_or_region,
        destination_input=request.destination_or_region,
        cabin=request.cabin,
        travel_date=request.travel_date,
        home_currency=home_ccy,
        candidate_pairs_evaluated=pairs_checked,
        deals=tuple(final_deals),
        notes=tuple(notes),
    )
