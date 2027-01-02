"""Cardinerary Loyalty & Award Advisor FastAPI Router (/advisor).

Wires deterministic engines (`core.loyalty`, `core.awards`, `core.transfer`) and
the 3-step natural-language Concierge (`agents.concierge`) with opt-in read-only
`structured_cards_bank.sqlite3` overlay (`TRIPWISE_CARD_BANK_PATH`). Zero LLM math.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from accounts.models import User
from agents.concierge import (
    AdvisorKBContext,
    ConciergeIntentKind,
    default_award_stay_rule,
    default_partner_valuations_for_currency,
    eur_rate_for_valuations,
    kb_fx_rates_map,
    load_advisor_kb_context,
    resolve_active_transfer_bonus,
    run_concierge,
)
from agents.llm import LLMClient
from agents.llm_factory import build_llm_client
from api.access import OPEN_ROUTE_RESPONSES, open_route, signed_out_llm, unprocessable
from core.awards import (
    DEFAULT_OPERATIONAL_RULES,
    GLOBAL_PARTNER_CHARTS,
    AwardBookingRoadmap,
    AwardClaimExplanation,
    DealFinderRequest,
    DealFinderResult,
    build_award_booking_roadmap,
    expand_location_gateways,
    find_best_point_deals,
    reverse_engineer_award_claim,
)
from core.awards.buy_points import FX_RATE_MICRO
from core.awards.contracts import CabinClass
from core.awards.deal_finder import check_party
from core.loyalty import (
    AVIOS_BRIDGE_EDGES,
    FreeNightCertOption,
    HeldCardPointsConfig,
    HotelSplitStayEvaluation,
    LuxuryHotelStayEvaluation,
    LuxuryProgramBookingOption,
    PartnerValuationSpec,
    WalletTransferAudit,
    audit_wallet_transfers,
    evaluate_hotel_stay_cap_split,
    evaluate_luxury_hotel_stay,
    kb_with_current_transfer_rates,
    resolve_program_id,
)
from core.loyalty.contracts import HotelAwardStayRule
from core.models import EarnRate, TransferEdge
from core.strict import WholeNumbers
from gateway.travel.contracts import (
    AwardSearchRequest,
    FlightSearchRequest,
    HotelSearchRequest,
    TravelerMix,
)
from gateway.travel.live_orchestrator import (
    GatewayProviderFactories,
    fetch_gateway_inventory_sync,
)
from gateway.travel.mcp_readonly import live_search_owner
from gateway.travel.registry import (
    TravelProviderRegistry,
    gateway_live_enabled_from_env,
    get_default_travel_registry,
)

router = APIRouter(prefix="/advisor", tags=["advisor"])

# Ten billion rupees: far above any trip, and exact in a browser.
MAX_AMOUNT_MINOR = 10**12
Amount = Annotated[int, Field(ge=0, le=MAX_AMOUNT_MINOR)]
Points = Annotated[int, Field(ge=0, le=10**12)]


def get_advisor_kb_ctx() -> AdvisorKBContext:
    """Dependency loading seeded KB + optional ``TRIPWISE_CARD_BANK_PATH`` overlay."""
    return load_advisor_kb_context()


def get_advisor_date() -> date:
    """Current evaluation date (overridable in tests)."""
    return date.today()


def get_advisor_llm() -> LLMClient:
    """Configured LLMClient dependency (overridable in tests with ScriptedLLMClient)."""
    return build_llm_client("pipeline")


def get_deal_benchmark_factories() -> GatewayProviderFactories | None:
    """Optional gateway adapter factories (overridable in tests)."""
    return None


def _parse_fx_pair_map(raw: dict[str, int]) -> dict[tuple[str, str], int]:
    parsed: dict[tuple[str, str], int] = {}
    for key, rate in raw.items():
        if rate <= 0:
            raise ValueError(f"FX rate for {key!r} must be positive integer micro units")
        for sep in (":", "->", "_"):
            if sep in key:
                parts = key.split(sep, 1)
                if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                    parsed[(parts[0].strip().upper(), parts[1].strip().upper())] = rate
                    break
        else:
            raise ValueError(
                f"Invalid FX pair key {key!r}; expected 'BASE:QUOTE' such as 'USD:INR'"
            )
    return parsed


# --------------------------------------------------------------------------- #
# 1. POST /advisor/wallet-audit (Scenario 3)                                  #
# --------------------------------------------------------------------------- #


class WalletAuditRequest(WholeNumbers):
    """Request payload for Scenario-3 wallet transfer & Avios bridge audit."""

    model_config = ConfigDict(extra="forbid")

    held_cards: list[HeldCardPointsConfig] = Field(min_length=1)
    partner_valuations: list[PartnerValuationSpec] = Field(default_factory=list)
    extra_transfer_edges: list[TransferEdge] = Field(default_factory=list)
    fx_to_home_micro: dict[str, int] = Field(default_factory=dict)
    home_currency: str = "INR"
    has_confirmed_redemption: bool = False
    announced_devaluation_active: bool = False
    audit_date: date | None = None


class WalletAuditResponse(BaseModel):
    """Structured wallet audit output with card-bank activation metadata."""

    model_config = ConfigDict(extra="forbid")

    card_bank_active: bool
    audit: WalletTransferAudit


@router.post(
    "/wallet-audit",
    response_model=WalletAuditResponse,
    responses=OPEN_ROUTE_RESPONSES,
    dependencies=[Depends(open_route("compute", max_items=60))],
)
def post_wallet_audit(
    payload: WalletAuditRequest,
    ctx: Annotated[AdvisorKBContext, Depends(get_advisor_kb_ctx)],
    default_date: Annotated[date, Depends(get_advisor_date)],
) -> WalletAuditResponse:
    """Audit held card transfer partners, 2-hop Avios bridges, EUR pegs, and expiry."""
    resolved_cards = [
        HeldCardPointsConfig(
            card_id=resolve_program_id(c.card_id) or c.card_id,
            points_balance=c.points_balance,
            card_hurdle_micro=c.card_hurdle_micro,
            label=c.label,
        )
        for c in payload.held_cards
    ]
    home_currency = payload.home_currency.strip().upper()
    fx_map = {
        **eur_rate_for_valuations(ctx.kb, home_currency),
        **{k.upper(): v for k, v in payload.fx_to_home_micro.items()},
    }
    valuations = (
        payload.partner_valuations
        if payload.partner_valuations
        else default_partner_valuations_for_currency(
            home_currency,
            {
                **kb_fx_rates_map(ctx.kb),
                **{(base, home_currency): rate for base, rate in fx_map.items()},
            },
        )
    )
    audit_date = payload.audit_date or default_date
    kb = kb_with_current_transfer_rates(ctx.kb, audit_date)
    edges = [*kb.transfer_edges(), *payload.extra_transfer_edges]
    try:
        audit = audit_wallet_transfers(
            held_cards=resolved_cards,
            transfer_edges=edges,
            partner_valuations=valuations,
            fx_to_home_micro=fx_map,
            has_confirmed_redemption=payload.has_confirmed_redemption,
            announced_devaluation_active=payload.announced_devaluation_active,
            audit_date=audit_date,
        )
    except ValueError as exc:
        raise unprocessable(exc) from exc
    return WalletAuditResponse(card_bank_active=ctx.card_bank_active, audit=audit)


# --------------------------------------------------------------------------- #
# 2. POST /advisor/hotel-arbitrage (Scenarios 6 & 7)                          #
# --------------------------------------------------------------------------- #


class LuxuryHotelStayRequest(WholeNumbers):
    """Scenario 6: Compare cash, 100% points, FNC mix, and luxury programs (FHR/Edit)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["luxury_stay"] = "luxury_stay"
    program_id: str = Field(min_length=1)
    nightly_cash_rates_minor: list[Amount] = Field(min_length=1)
    nightly_points: list[int] = Field(min_length=1)
    resort_fee_per_night_minor: int = Field(default=0, ge=0, le=MAX_AMOUNT_MINOR)
    currency: str = "USD"
    hotel_point_value_micro_major: int = Field(ge=0)
    award_stay_rule: HotelAwardStayRule | None = None
    user_has_award_eligibility: bool = True
    cash_taxes_bp: int = Field(default=0, ge=0, le=10_000)
    cash_loyalty_earned_value_minor: int = Field(default=0, ge=0, le=MAX_AMOUNT_MINOR)
    cash_card_points_value_minor: int = Field(default=0, ge=0, le=MAX_AMOUNT_MINOR)
    direct_elite_perks_value_minor: int = Field(default=0, ge=0, le=MAX_AMOUNT_MINOR)
    fnc_option: FreeNightCertOption | None = None
    luxury_program_options: list[LuxuryProgramBookingOption] = Field(default_factory=list)
    minor_per_major: int | None = Field(default=None, gt=0)


class CapSplitHotelStayRequest(WholeNumbers):
    """Scenario 7: Compare single-checkout capped portal vs multi-booking split stay."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["cap_split"] = "cap_split"
    nightly_rates_minor: list[Amount] = Field(min_length=1)
    currency: str = "INR"
    portal_accelerated_earn: EarnRate
    portal_base_earn: EarnRate
    portal_bonus_cap_points: int = Field(ge=0)
    portal_card_point_value_micro_major: int = Field(ge=0)
    direct_card_earn: EarnRate | None = None
    direct_card_point_value_micro_major: int = Field(default=0, ge=0)
    hotel_chain_points_per_eur_or_usd_block: int = Field(default=0, ge=0)
    hotel_chain_block_fx_currency_minor: int = Field(default=1_000, gt=0)
    fx_pegged_to_home_micro: int | None = Field(default=None, gt=0)
    hotel_point_value_micro_home: int = Field(default=0, ge=0)
    direct_perks_value_minor: int = Field(default=0, ge=0, le=MAX_AMOUNT_MINOR)
    minor_per_major: int | None = Field(default=None, gt=0)


HotelArbitrageRequest = Annotated[
    LuxuryHotelStayRequest | CapSplitHotelStayRequest,
    Field(discriminator="kind"),
]


class HotelArbitrageResponse(BaseModel):
    """Unified typed response envelope for luxury-stay and cap-split hotel arbitrage."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["luxury_stay", "cap_split"]
    card_bank_active: bool
    luxury_stay: LuxuryHotelStayEvaluation | None = None
    cap_split: HotelSplitStayEvaluation | None = None


@router.post(
    "/hotel-arbitrage",
    response_model=HotelArbitrageResponse,
    responses=OPEN_ROUTE_RESPONSES,
    dependencies=[Depends(open_route("compute", max_items=60))],
)
def post_hotel_arbitrage(
    payload: HotelArbitrageRequest,
    ctx: Annotated[AdvisorKBContext, Depends(get_advisor_kb_ctx)],
) -> HotelArbitrageResponse:
    """Evaluate hotel points/FNC/FHR arbitrage (Scenario 6) or portal cap-split (Scenario 7)."""
    try:
        if isinstance(payload, LuxuryHotelStayRequest):
            rule = payload.award_stay_rule or default_award_stay_rule(payload.program_id)
            lux = evaluate_luxury_hotel_stay(
                program_id=payload.program_id,
                nightly_cash_rates_minor=payload.nightly_cash_rates_minor,
                nightly_points=payload.nightly_points,
                resort_fee_per_night_minor=payload.resort_fee_per_night_minor,
                currency=payload.currency,
                hotel_point_value_micro_major=payload.hotel_point_value_micro_major,
                award_stay_rule=rule,
                # The published default is true; only an answer the caller really sent counts.
                user_has_award_eligibility=(
                    payload.user_has_award_eligibility
                    if "user_has_award_eligibility" in payload.model_fields_set
                    else None
                ),
                cash_taxes_bp=payload.cash_taxes_bp,
                cash_loyalty_earned_value_minor=payload.cash_loyalty_earned_value_minor,
                cash_card_points_value_minor=payload.cash_card_points_value_minor,
                direct_elite_perks_value_minor=payload.direct_elite_perks_value_minor,
                fnc_option=payload.fnc_option,
                luxury_program_options=payload.luxury_program_options,
                minor_per_major=payload.minor_per_major,
            )
            return HotelArbitrageResponse(
                kind="luxury_stay",
                card_bank_active=ctx.card_bank_active,
                luxury_stay=lux,
            )

        split = evaluate_hotel_stay_cap_split(
            nightly_rates_minor=payload.nightly_rates_minor,
            currency=payload.currency,
            portal_accelerated_earn=payload.portal_accelerated_earn,
            portal_base_earn=payload.portal_base_earn,
            portal_bonus_cap_points=payload.portal_bonus_cap_points,
            portal_card_point_value_micro_major=payload.portal_card_point_value_micro_major,
            direct_card_earn=payload.direct_card_earn,
            direct_card_point_value_micro_major=payload.direct_card_point_value_micro_major,
            hotel_chain_points_per_eur_or_usd_block=(
                payload.hotel_chain_points_per_eur_or_usd_block
            ),
            hotel_chain_block_fx_currency_minor=payload.hotel_chain_block_fx_currency_minor,
            fx_pegged_to_home_micro=payload.fx_pegged_to_home_micro,
            hotel_point_value_micro_home=payload.hotel_point_value_micro_home,
            direct_perks_value_minor=payload.direct_perks_value_minor,
            minor_per_major=payload.minor_per_major,
        )
        return HotelArbitrageResponse(
            kind="cap_split",
            card_bank_active=ctx.card_bank_active,
            cap_split=split,
        )
    except ValueError as exc:
        raise unprocessable(exc) from exc


# --------------------------------------------------------------------------- #
# 3. POST /advisor/award-roadmap (Scenarios 1 & 2)                            #
# --------------------------------------------------------------------------- #


class AwardRoadmapRequest(WholeNumbers):
    """Request payload for sweet-spot or pasted-target award booking roadmaps."""

    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=2)
    destination: str = Field(min_length=2)
    cabin: CabinClass = "economy"
    travel_date: date
    booking_date: date | None = None
    cash_fare_minor: int = Field(ge=0, le=MAX_AMOUNT_MINOR)
    currency: str = "USD"
    operating_carrier: str | None = None
    booking_program_id: str | None = None
    miles_required: int | None = Field(default=None, gt=0)
    taxes_yq_minor: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_MINOR)
    candidate_origins: list[str] = Field(default_factory=list)
    wallet_source_balances: dict[str, Points] = Field(default_factory=dict)
    source_program_id: str | None = None
    transfer_bonus_bp: int | None = Field(default=None, ge=0, le=10_000)
    transfer_increment: int | None = Field(default=None, gt=0)
    transfer_ratio_from: int | None = Field(default=None, gt=0)
    transfer_ratio_to: int | None = Field(default=None, gt=0)
    source_baseline_value_micro: int = Field(default=10_000, ge=0)
    fx_rates: dict[str, int] = Field(default_factory=dict)
    program_account_age_days: int | None = Field(default=None, ge=0)
    user_home_country: str = "US"
    program_statuses: dict[str, str] = Field(default_factory=dict)
    passenger_ages: list[int] | None = None
    issuer_region: str | None = None

    @field_validator("passenger_ages")
    @classmethod
    def _validate_passenger_ages(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("passenger_ages must be non-empty when provided")
        if any(age < 0 or age > 120 for age in value):
            raise ValueError("passenger_ages values must be between 0 and 120")
        return value


class AwardRoadmapResponse(BaseModel):
    """Deterministic award roadmap preserving blocking Step-1 verification."""

    model_config = ConfigDict(extra="forbid")

    card_bank_active: bool
    active_bonus_source: str | None = None
    roadmap: AwardBookingRoadmap


@router.post(
    "/award-roadmap",
    response_model=AwardRoadmapResponse,
    responses=OPEN_ROUTE_RESPONSES,
    dependencies=[Depends(open_route("compute", max_items=60))],
)
def post_award_roadmap(
    payload: AwardRoadmapRequest,
    ctx: Annotated[AdvisorKBContext, Depends(get_advisor_kb_ctx)],
    default_date: Annotated[date, Depends(get_advisor_date)],
) -> AwardRoadmapResponse:
    """Build deterministic award booking roadmap (Scenarios 1 & 2)."""
    book_dt = payload.booking_date or default_date
    kb = kb_with_current_transfer_rates(ctx.kb, book_dt)
    try:
        fx_merged = kb_fx_rates_map(kb)
        fx_merged.update(_parse_fx_pair_map(payload.fx_rates))
        target_prog = payload.booking_program_id or "virgin-atlantic"
        kb_bonus = resolve_active_transfer_bonus(
            kb,
            source_program_id=payload.source_program_id,
            target_program_id=target_prog,
            on_date=book_dt,
            candidate_sources=list(payload.wallet_source_balances),
        )
        eff_bonus_bp = (
            payload.transfer_bonus_bp
            if payload.transfer_bonus_bp is not None
            else kb_bonus.bonus_bp
        )
        known_edges = [
            (e.from_id, e.to_id) for e in (*kb.transfer_edges(), *AVIOS_BRIDGE_EDGES)
        ]
        roadmap = build_award_booking_roadmap(
            origin=payload.origin,
            destination=payload.destination,
            cabin=payload.cabin,
            travel_date=payload.travel_date,
            booking_date=book_dt,
            cash_fare_minor=payload.cash_fare_minor,
            currency=payload.currency,
            operating_carrier=payload.operating_carrier,
            booking_program_id=payload.booking_program_id,
            miles_required=payload.miles_required,
            taxes_yq_minor=payload.taxes_yq_minor,
            candidate_origins=payload.candidate_origins,
            wallet_source_balances=payload.wallet_source_balances,
            source_program_id=payload.source_program_id,
            transfer_bonus_bp=eff_bonus_bp,
            transfer_increment=payload.transfer_increment or kb_bonus.increment,
            min_transfer=kb_bonus.min_transfer,
            transfer_ratio_from=payload.transfer_ratio_from or kb_bonus.ratio_from,
            transfer_ratio_to=payload.transfer_ratio_to or kb_bonus.ratio_to,
            source_baseline_value_micro=payload.source_baseline_value_micro,
            fx_rates=fx_merged,
            program_account_age_days=payload.program_account_age_days,
            user_home_country=payload.user_home_country,
            program_statuses=payload.program_statuses,
            passenger_ages=payload.passenger_ages,
            issuer_region=payload.issuer_region,
            known_edges=known_edges,
            operational_rules=DEFAULT_OPERATIONAL_RULES,
            charts=GLOBAL_PARTNER_CHARTS,
        )
    except ValueError as exc:
        raise unprocessable(exc) from exc

    uses_kb_ratio = payload.transfer_ratio_from is None and payload.transfer_ratio_to is None
    if kb_bonus.ratio_note and uses_kb_ratio:
        roadmap = roadmap.model_copy(
            update={"risks_and_gotchas": [*roadmap.risks_and_gotchas, kb_bonus.ratio_note]}
        )

    return AwardRoadmapResponse(
        card_bank_active=ctx.card_bank_active,
        active_bonus_source=(
            kb_bonus.source_description
            if payload.transfer_bonus_bp is None and kb_bonus.bonus_bp > 0
            else None
        ),
        roadmap=roadmap,
    )


# --------------------------------------------------------------------------- #
# 4. POST /advisor/reverse-engineer (Scenarios 4 & 5)                         #
# --------------------------------------------------------------------------- #


class ReverseEngineerRequest(WholeNumbers):
    """Request payload for reverse-engineering claimed award deals."""

    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    operating_carrier_iata: str = Field(min_length=2, max_length=3)
    cabin: CabinClass = "business"
    claimed_miles: int | None = Field(default=None, gt=0)
    claimed_cash_total_minor: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_MINOR)
    currency: str = "USD"
    fx_rates: dict[str, int] = Field(default_factory=dict)
    booking_date: date | None = None
    booking_program_id: str | None = Field(default=None, min_length=1, max_length=128)
    program_statuses: dict[str, str] = Field(default_factory=dict)
    passenger_ages: list[int] | None = None

    @model_validator(mode="after")
    def _validate_claim_present(self) -> ReverseEngineerRequest:
        if self.claimed_miles is None and self.claimed_cash_total_minor is None:
            raise ValueError(
                "At least one of claimed_miles or claimed_cash_total_minor must be provided"
            )
        return self


class ReverseEngineerResponse(BaseModel):
    """Reverse-engineering explanation with YQ arbitrage & operational catches."""

    model_config = ConfigDict(extra="forbid")

    card_bank_active: bool
    explanation: AwardClaimExplanation


@router.post(
    "/reverse-engineer",
    response_model=ReverseEngineerResponse,
    responses=OPEN_ROUTE_RESPONSES,
    dependencies=[Depends(open_route("compute", max_items=60))],
)
def post_reverse_engineer(
    payload: ReverseEngineerRequest,
    ctx: Annotated[AdvisorKBContext, Depends(get_advisor_kb_ctx)],
) -> ReverseEngineerResponse:
    """Reverse-engineer claimed mileage or cash-equivalent award deals (Scenarios 4 & 5)."""
    try:
        fx_merged = kb_fx_rates_map(ctx.kb)
        fx_merged.update(_parse_fx_pair_map(payload.fx_rates))
        explanation = reverse_engineer_award_claim(
            payload.origin,
            payload.destination,
            payload.operating_carrier_iata,
            payload.cabin,
            claimed_miles=payload.claimed_miles,
            claimed_cash_total_minor=payload.claimed_cash_total_minor,
            currency=payload.currency,
            booking_date=payload.booking_date,
            booking_program_id=payload.booking_program_id,
            program_statuses=payload.program_statuses,
            passenger_ages=payload.passenger_ages,
            operational_rules=DEFAULT_OPERATIONAL_RULES,
            fx_rates=fx_merged,
        )
    except ValueError as exc:
        raise unprocessable(exc) from exc
    return ReverseEngineerResponse(
        card_bank_active=ctx.card_bank_active,
        explanation=explanation,
    )


# --------------------------------------------------------------------------- #
# 5. POST /advisor/ask (3-Step Grounded Concierge)                            #
# --------------------------------------------------------------------------- #


class AdvisorAskRequest(WholeNumbers):
    """Natural-language Concierge request payload."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    wallet_cards: list[str] = Field(default_factory=list)
    points_balances: dict[str, Points] = Field(default_factory=dict)
    home_currency: str = "USD"
    use_llm: bool = False
    booking_date: date | None = None
    program_statuses: dict[str, str] = Field(default_factory=dict)
    passenger_ages: list[int] | None = None

    @field_validator("passenger_ages")
    @classmethod
    def _validate_passenger_ages(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("passenger_ages must be non-empty when provided")
        if any(age < 0 or age > 120 for age in value):
            raise ValueError("passenger_ages values must be between 0 and 120")
        return value


class AdvisorAskResponse(BaseModel):
    """Grounded natural-language Concierge response payload."""

    model_config = ConfigDict(extra="forbid")

    intent_kind: ConciergeIntentKind
    card_bank_active: bool
    computed_result: dict[str, Any]
    summary_markdown: str
    groundedness_ok: bool
    provenance_warnings: list[str]


@router.post(
    "/ask",
    response_model=AdvisorAskResponse,
    responses=OPEN_ROUTE_RESPONSES,
)
def post_advisor_ask(
    payload: AdvisorAskRequest,
    ctx: Annotated[AdvisorKBContext, Depends(get_advisor_kb_ctx)],
    llm: Annotated[LLMClient, Depends(get_advisor_llm)],
    default_date: Annotated[date, Depends(get_advisor_date)],
    user: Annotated[User | None, Depends(open_route("model", max_items=60))],
) -> AdvisorAskResponse:
    """Parse question -> execute deterministic engine -> synthesize grounded answer."""
    try:
        result = run_concierge(
            payload.question,
            wallet_cards=payload.wallet_cards,
            points_balances=payload.points_balances,
            home_currency=payload.home_currency,
            use_llm=payload.use_llm,
            llm=(llm if user is not None else signed_out_llm(llm)) if payload.use_llm else None,
            kb_ctx=ctx,
            today=payload.booking_date or default_date,
            program_statuses=payload.program_statuses,
            passenger_ages=payload.passenger_ages,
        )
    except ValueError as exc:
        raise unprocessable(exc) from exc
    return AdvisorAskResponse(
        intent_kind=result.intent_kind,
        card_bank_active=result.card_bank_active,
        computed_result=result.computed_result,
        summary_markdown=result.summary_markdown,
        groundedness_ok=result.groundedness_ok,
        provenance_warnings=result.provenance_warnings,
    )


# --------------------------------------------------------------------------- #
# 6. POST /advisor/deals (Global Deal-Finder Engine)                          #
# --------------------------------------------------------------------------- #


class AdvisorDealsRequest(WholeNumbers):
    """Request payload for unified global award & buy-points deal discovery."""

    model_config = ConfigDict(extra="forbid")

    origin_or_region: str = Field(min_length=2, max_length=64)
    destination_or_region: str = Field(min_length=2, max_length=64)
    cabin: CabinClass = "business"
    travel_date: date
    wallet_balances: dict[str, Points] = Field(default_factory=dict)
    baseline_valuations_micro: dict[str, int] | None = None
    home_currency: str = "USD"
    cash_benchmark_minor: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_MINOR)
    max_source_points_budget: int | None = Field(default=None, ge=0)
    include_buy_points: bool = True
    max_results: int = Field(default=8, ge=1, le=50)
    use_live_benchmarks: bool = False
    booking_date: date | None = None
    user_home_country: str | None = None
    travelers: int = Field(default=1, ge=1, le=9)
    child_travelers_2_to_11: int = Field(default=0, ge=0, le=8)
    program_statuses: dict[str, str] = Field(default_factory=dict)
    passenger_ages: list[int] | None = None
    operating_carrier: str | None = None

    @model_validator(mode="after")
    def _validate_child_count(self) -> AdvisorDealsRequest:
        if any(points < 0 for points in self.wallet_balances.values()):
            raise ValueError("wallet_balances must be nonnegative")
        check_party(self.travelers, self.child_travelers_2_to_11, self.passenger_ages)
        return self


class AdvisorDealsResponse(BaseModel):
    """Ranked global point deals with verification deep links and benchmark provenance."""

    model_config = ConfigDict(extra="forbid")

    card_bank_active: bool
    deal_result: DealFinderResult
    live_benchmarks_used: bool
    provenance_warnings: list[str]


def _fetch_live_deal_benchmarks(
    *,
    origins: tuple[str, ...],
    destinations: tuple[str, ...],
    cabin: CabinClass,
    travel_date: date,
    booking_date: date,
    home_currency: str,
    country: str,
    fx_map: dict[tuple[str, str], int],
    cash_benchmark_minor: int | None,
    factories: GatewayProviderFactories | None,
) -> tuple[int | None, bool, list[str]]:
    """Optionally fetch Kiwi cash benchmark + <=60d Seats.aero cached awards, fail-soft."""
    if not gateway_live_enabled_from_env():
        return (
            cash_benchmark_minor,
            False,
            ["live_benchmarks:gateway_live_disabled_using_offline_benchmarks"],
        )

    rep_origin = origins[0]
    rep_dest = next((d for d in destinations if d != rep_origin), destinations[0])
    flight_cabin: Literal["economy", "premium", "business"] = (
        "business" if cabin == "first" else cabin
    )
    flight_req = FlightSearchRequest(
        origin=rep_origin,
        destination=rep_dest,
        depart_date=travel_date,
        travelers=TravelerMix(adults=1),
        cabin=flight_cabin,
        currency=home_currency,
    )
    hotel_req = HotelSearchRequest(
        city=rep_dest,
        check_in=travel_date,
        check_out=travel_date + timedelta(days=1),
        travelers=TravelerMix(adults=1),
        rooms=1,
        style="balanced",
        currency=home_currency,
    )
    award_req = AwardSearchRequest(
        origin=rep_origin,
        destination=rep_dest,
        depart_date=travel_date,
        travelers=TravelerMix(adults=1),
        cabin=cabin,
    )

    try:
        full_registry = get_default_travel_registry()
        deals_registry = TravelProviderRegistry(
            entries=[
                e for e in full_registry.entries if e.provider_id in {"kiwi", "seats_aero"}
            ]
        )
        owner = live_search_owner.get()
        owner_tag = hashlib.sha256(owner.encode()).hexdigest()[:12] if owner else "anon"
        bundle = fetch_gateway_inventory_sync(
            flight_request=flight_req,
            hotel_request=hotel_req,
            award_request=award_req,
            country=country,
            booking_date=booking_date,
            plan_id=f"deals-{owner_tag}-{rep_origin}-{rep_dest}-{travel_date.isoformat()}",
            now=lambda: datetime.now(UTC),
            registry=deals_registry,
            factories=factories,
        )
    except Exception:
        return (
            cash_benchmark_minor,
            False,
            ["live_benchmarks:provider_error_fallback_offline"],
        )

    warns = [entry.as_assumption_string() for entry in bundle.statuses]
    warns.extend(f"live_benchmark_diag:{diag.code}" for diag in bundle.diagnostics)

    resolved_cash = cash_benchmark_minor
    convertible_fares: list[int] = []
    for fq in bundle.flights:
        q_ccy = fq.currency.strip().upper()
        if q_ccy == home_currency:
            convertible_fares.append(fq.total_minor)
        elif (q_ccy, home_currency) in fx_map:
            convertible_fares.append(
                (fq.total_minor * fx_map[(q_ccy, home_currency)]) // FX_RATE_MICRO
            )
    if resolved_cash is None and convertible_fares:
        resolved_cash = min(convertible_fares)

    if bundle.awards:
        lowest_award = min(bundle.awards, key=lambda a: a.miles_total)
        warns.append(
            f"live_award_observation:{lowest_award.program_id}:{lowest_award.miles_total}_miles"
        )

    live_used = bool(bundle.flights or bundle.awards)
    return resolved_cash, live_used, warns


@router.post(
    "/deals",
    response_model=AdvisorDealsResponse,
    responses=OPEN_ROUTE_RESPONSES,
)
def post_advisor_deals(
    payload: AdvisorDealsRequest,
    ctx: Annotated[AdvisorKBContext, Depends(get_advisor_kb_ctx)],
    default_date: Annotated[date, Depends(get_advisor_date)],
    benchmark_factories: Annotated[
        GatewayProviderFactories | None, Depends(get_deal_benchmark_factories)
    ],
    user: Annotated[User | None, Depends(open_route("advisor_deals", max_items=60))],
) -> AdvisorDealsResponse:
    """Rank best award transfer, pooling, and buy-points deals for a route and wallet."""
    book_dt = payload.booking_date or default_date
    home_ccy = payload.home_currency.strip().upper()
    country = (
        payload.user_home_country.strip().upper()
        if payload.user_home_country
        else ("IN" if home_ccy == "INR" else "US")
    )

    resolved_wallet = {
        (resolve_program_id(k) or k.strip().lower()): v
        for k, v in payload.wallet_balances.items()
    }
    baselines = {
        (resolve_program_id(k) or k.strip().lower()): v
        for k, v in (payload.baseline_valuations_micro or {}).items()
    }
    fx_map = kb_fx_rates_map(ctx.kb)

    warnings: set[str] = set()
    if not ctx.card_bank_active:
        warnings.add("card_bank:inactive_using_reference_catalog")

    try:
        origins = expand_location_gateways(payload.origin_or_region)
        destinations = expand_location_gateways(payload.destination_or_region)

        resolved_cash = payload.cash_benchmark_minor
        live_used = False
        if payload.use_live_benchmarks:
            if user is None:
                # Live providers have shared daily quotas, so they are for signed-in people.
                warnings.add("live_benchmarks:sign_in_required")
            else:
                owner_token = live_search_owner.set(f"user:{user.id}")
                try:
                    resolved_cash, live_used, bench_warns = _fetch_live_deal_benchmarks(
                        origins=origins,
                        destinations=destinations,
                        cabin=payload.cabin,
                        travel_date=payload.travel_date,
                        booking_date=book_dt,
                        home_currency=home_ccy,
                        country=country,
                        fx_map=fx_map,
                        cash_benchmark_minor=resolved_cash,
                        factories=benchmark_factories,
                    )
                finally:
                    live_search_owner.reset(owner_token)
                warnings.update(bench_warns)

        deal_result = find_best_point_deals(
            DealFinderRequest(
                origin_or_region=payload.origin_or_region,
                destination_or_region=payload.destination_or_region,
                cabin=payload.cabin,
                travel_date=payload.travel_date,
                booking_date=book_dt,
                wallet_balances=resolved_wallet,
                baseline_valuations_micro=baselines,
                home_currency=home_ccy,
                cash_benchmark_minor=resolved_cash,
                fx_rates=fx_map,
                max_results=payload.max_results,
                include_buy_points=payload.include_buy_points,
                max_source_points_budget=payload.max_source_points_budget,
                user_home_country=country,
                travelers=payload.travelers,
                child_travelers_2_to_11=payload.child_travelers_2_to_11,
                program_statuses=payload.program_statuses,
                passenger_ages=payload.passenger_ages,
                operating_carrier=payload.operating_carrier,
            ),
            kb_with_current_transfer_rates(ctx.kb, book_dt),
        )
    except ValueError as exc:
        raise unprocessable(exc) from exc

    for deal in deal_result.deals:
        warnings.update(deal.provenance_warnings)

    return AdvisorDealsResponse(
        card_bank_active=ctx.card_bank_active,
        deal_result=deal_result,
        live_benchmarks_used=live_used,
        provenance_warnings=sorted(warnings),
    )
