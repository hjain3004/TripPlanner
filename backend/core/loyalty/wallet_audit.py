"""Deterministic wallet transfer value audit, 2-hop Avios bridge arbitrage & expiry guardrails."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.currency import minor_units_per_major
from core.loyalty.contracts import ReferenceTransferEdge
from core.loyalty.program_aliases import AVIOS_BRIDGE_EDGES
from core.models import Provenance, TransferEdge
from core.transfer.arithmetic import BASIS_POINTS

TransferClassification = Literal["VALUE_GAIN", "NEAR_PARITY", "VALUE_DESTROYING"]

DEFAULT_PARITY_LOW_BP = 9_000  # -10% below card hurdle -> NEAR_PARITY boundary
DEFAULT_GAIN_HIGH_BP = 10_500  # >= +5% above card hurdle -> VALUE_GAIN


class HeldCardPointsConfig(BaseModel):
    """Held card balance and baseline hurdle value in home-currency micro-major per point."""

    model_config = ConfigDict(frozen=True)

    card_id: str = Field(min_length=1)
    points_balance: int = Field(ge=0)
    card_hurdle_micro: int = Field(gt=0)
    label: str | None = None


class PartnerExpiryPolicy(BaseModel):
    """Partner expiration semantics (strict hard expiry vs activity-resetting)."""

    model_config = ConfigDict(frozen=True)

    program_id: str = Field(min_length=1)
    hard_expiry_months: int | None = Field(default=None, gt=0)
    activity_resets_expiry: bool = True
    notes: str | None = None


class PartnerValuationSpec(BaseModel):
    """Deterministic partner point baseline valuation (fixed or FX-pegged in home micro-major)."""

    model_config = ConfigDict(frozen=True)

    program_id: str = Field(min_length=1)
    point_value_micro_home: int | None = Field(default=None, ge=0)
    # Fixed foreign-currency redemption peg (e.g., Accor ALL: 2,000 pts = EUR 40 = 4,000 EUR cents).
    pegged_fx_currency: str | None = None
    pegged_fx_minor_amount: int | None = Field(default=None, ge=0)
    pegged_points_block: int | None = Field(default=None, gt=0)
    provenance: Provenance | None = None


class PartnerTransferEvaluation(BaseModel):
    """Exact evaluation of one `(card, target_partner)` transfer path (direct or 2-hop)."""

    model_config = ConfigDict(frozen=True)

    card_id: str
    target_program_id: str
    path_program_ids: tuple[str, ...]
    edge_ids: tuple[str, ...]
    is_two_hop_bridge: bool
    effective_value_micro_per_source_pt: int = Field(ge=0)
    card_hurdle_micro: int = Field(gt=0)
    hurdle_ratio_bp: int = Field(ge=0)
    classification: TransferClassification
    hard_expiry_warning: str | None = None


class BridgeArbitrageFinding(BaseModel):
    """Detected 2-hop bridge path that strictly beats the direct card -> partner ratio."""

    model_config = ConfigDict(frozen=True)

    card_id: str
    intermediate_program_id: str
    target_program_id: str
    direct_value_micro: int = Field(ge=0)
    bridge_value_micro: int = Field(ge=0)
    gain_multiplier_bp: int = Field(ge=0)
    explanation: str


class WalletTransferAudit(BaseModel):
    """Complete Scenario-3 wallet transfer audit output."""

    model_config = ConfigDict(frozen=True)

    evaluations: tuple[PartnerTransferEvaluation, ...]
    bridge_arbitrages: tuple[BridgeArbitrageFinding, ...]
    hold_flexible_points_recommended: bool
    speculative_transfer_warning: str | None = None
    expiry_warnings: tuple[str, ...] = ()
    provenance_warnings: tuple[str, ...] = ()


DEFAULT_PARTNER_EXPIRY_POLICIES: dict[str, PartnerExpiryPolicy] = {
    "krisflyer": PartnerExpiryPolicy(
        program_id="krisflyer",
        hard_expiry_months=36,
        activity_resets_expiry=False,
        notes="KrisFlyer miles expire 36 months after credit with limited paid extension.",
    ),
    "turkish-miles-and-smiles": PartnerExpiryPolicy(
        program_id="turkish-miles-and-smiles",
        hard_expiry_months=36,
        activity_resets_expiry=False,
        notes="Miles&Smiles miles expire 3 years after earn/transfer without extension fee.",
    ),
    "jal-mileage-bank": PartnerExpiryPolicy(
        program_id="jal-mileage-bank",
        hard_expiry_months=36,
        activity_resets_expiry=False,
        notes="JMB miles expire after 36 months.",
    ),
    "ana-mileage-club": PartnerExpiryPolicy(
        program_id="ana-mileage-club",
        hard_expiry_months=36,
        activity_resets_expiry=False,
        notes="ANA miles expire after 36 months.",
    ),
    "emirates-skywards": PartnerExpiryPolicy(
        program_id="emirates-skywards",
        hard_expiry_months=36,
        activity_resets_expiry=False,
        notes="Skywards miles expire 3 years after earn.",
    ),
}


def compute_accor_eur_pegged_value_micro(
    *,
    fx_eur_to_home_micro: int,
    pegged_eur_minor_amount: int = 4_000,
    pegged_points_block: int = 2_000,
) -> int:
    """Compute fixed Accor ALL EUR-pegged point valuation in home micro-major per Accor point.

    Default Accor redemption rate: ``2,000 ALL pts = EUR 40.00 (4,000 EUR cents)``.
    With ``1 EUR = fx_eur_to_home_micro / 1_000_000`` home major:
    ``value_micro = (4_000 * fx_eur_to_home_micro) // (2_000 * 100)``.
    """
    if isinstance(fx_eur_to_home_micro, bool) or fx_eur_to_home_micro <= 0:
        raise ValueError("fx_eur_to_home_micro must be a positive integer")
    if isinstance(pegged_eur_minor_amount, bool) or pegged_eur_minor_amount < 0:
        raise ValueError("pegged_eur_minor_amount must be non-negative int")
    if isinstance(pegged_points_block, bool) or pegged_points_block <= 0:
        raise ValueError("pegged_points_block must be positive int")
    return (pegged_eur_minor_amount * fx_eur_to_home_micro) // (pegged_points_block * 100)


def _resolve_partner_value_micro(
    spec: PartnerValuationSpec,
    fx_to_home_micro: Mapping[str, int],
) -> int:
    if spec.pegged_fx_currency is not None and spec.pegged_fx_minor_amount is not None:
        ccy = spec.pegged_fx_currency.strip().upper()
        fx_micro = fx_to_home_micro.get(ccy)
        if isinstance(fx_micro, bool) or not isinstance(fx_micro, int) or fx_micro <= 0:
            raise ValueError(
                f"Missing positive integer FX rate {ccy}->home for "
                f"pegged valuation {spec.program_id}"
            )
        block = spec.pegged_points_block or 1
        minor_per_major = minor_units_per_major(ccy)
        return (spec.pegged_fx_minor_amount * fx_micro) // (block * minor_per_major)
    if spec.point_value_micro_home is not None:
        return spec.point_value_micro_home
    raise ValueError(f"PartnerValuationSpec for {spec.program_id} lacks valuation parameters")


def _classify_vs_hurdle(
    effective_value_micro: int, card_hurdle_micro: int
) -> tuple[int, TransferClassification]:
    hurdle_ratio_bp = (effective_value_micro * BASIS_POINTS) // card_hurdle_micro
    if hurdle_ratio_bp >= DEFAULT_GAIN_HIGH_BP:
        return hurdle_ratio_bp, "VALUE_GAIN"
    if hurdle_ratio_bp >= DEFAULT_PARITY_LOW_BP:
        return hurdle_ratio_bp, "NEAR_PARITY"
    return hurdle_ratio_bp, "VALUE_DESTROYING"


def audit_wallet_transfers(
    *,
    held_cards: Sequence[HeldCardPointsConfig],
    transfer_edges: Sequence[TransferEdge],
    partner_valuations: Sequence[PartnerValuationSpec],
    fx_to_home_micro: Mapping[str, int] | None = None,
    bridge_edges: Sequence[TransferEdge] = AVIOS_BRIDGE_EDGES,
    expiry_policies: Mapping[str, PartnerExpiryPolicy] | None = None,
    has_confirmed_redemption: bool = False,
    announced_devaluation_active: bool = False,
    audit_date: date | None = None,
) -> WalletTransferAudit:
    """Audit all held card -> partner transfer paths, bridge arbitrages, and guardrails."""
    fx_map = {k.upper(): v for k, v in (fx_to_home_micro or {}).items()}
    policies = {**DEFAULT_PARTNER_EXPIRY_POLICIES, **(expiry_policies or {})}

    partner_val_micro: dict[str, int] = {}
    provenance_warnings: set[str] = set()
    for spec in partner_valuations:
        partner_val_micro[spec.program_id] = _resolve_partner_value_micro(spec, fx_map)
        if spec.provenance is not None and spec.provenance.needs_verification:
            provenance_warnings.add(f"partner_valuation:{spec.program_id}:needs_verification")

    all_edges = [
        edge
        for edge in (*transfer_edges, *bridge_edges)
        if not (
            audit_date is not None
            and isinstance(edge, ReferenceTransferEdge)
            and edge.last_day is not None
            and edge.last_day < audit_date
        )
    ]
    by_from: dict[str, list[TransferEdge]] = {}
    for edge in all_edges:
        if edge.provenance.needs_verification:
            provenance_warnings.add(f"transfer_edge:{edge.id}:needs_verification")
        by_from.setdefault(edge.from_id, []).append(edge)

    bridge_by_from: dict[str, list[TransferEdge]] = {}
    for edge in bridge_edges:
        bridge_by_from.setdefault(edge.from_id, []).append(edge)

    evaluations: list[PartnerTransferEvaluation] = []
    arbitrages: list[BridgeArbitrageFinding] = []
    expiry_warnings_set: set[str] = set()

    for card in held_cards:
        direct_edges = [e for e in by_from.get(card.card_id, []) if e.to_id in partner_val_micro]
        direct_best_by_target: dict[str, tuple[int, TransferEdge]] = {}
        bridge_best_by_target: dict[str, tuple[int, tuple[TransferEdge, ...]]] = {}

        # 1-hop direct transfers from card.
        for edge in sorted(direct_edges, key=lambda e: e.id):
            val_micro = partner_val_micro[edge.to_id]
            eff_micro = (val_micro * edge.ratio_to) // edge.ratio_from
            existing = direct_best_by_target.get(edge.to_id)
            if existing is None or eff_micro > existing[0]:
                direct_best_by_target[edge.to_id] = (eff_micro, edge)

        # Transfers through bridge edges (e.g. card -> finnair-avios -> ba-avios), shortest first.
        # Avios pass through British Airways, so card -> ... -> qatar-avios takes one step more.
        chains: list[tuple[TransferEdge, ...]] = [
            (first_edge, second_edge)
            for first_edge in sorted(by_from.get(card.card_id, []), key=lambda e: e.id)
            for second_edge in sorted(bridge_by_from.get(first_edge.to_id, []), key=lambda e: e.id)
        ]
        chains += [
            (*chain, last_edge)
            for chain in chains
            for last_edge in sorted(bridge_by_from.get(chain[-1].to_id, []), key=lambda e: e.id)
            if last_edge.to_id != chain[0].to_id
        ]
        for chain in chains:
            target = chain[-1].to_id
            if card.card_id in {e.to_id for e in chain} or target not in partner_val_micro:
                continue
            ratio_to = math.prod(e.ratio_to for e in chain)
            ratio_from = math.prod(e.ratio_from for e in chain)
            eff_micro = (partner_val_micro[target] * ratio_to) // ratio_from
            prev = bridge_best_by_target.get(target)
            if prev is None or eff_micro > prev[0]:
                bridge_best_by_target[target] = (eff_micro, chain)

        targets = sorted(set(direct_best_by_target) | set(bridge_best_by_target))
        for target in targets:
            pol = policies.get(target)
            exp_warn: str | None = None
            if pol is not None and pol.hard_expiry_months is not None:
                exp_warn = (
                    f"HARD_EXPIRY ({pol.hard_expiry_months}m): {target} points expire strictly "
                    "from credit date even with account activity."
                )
                expiry_warnings_set.add(exp_warn)

            direct_entry = direct_best_by_target.get(target)
            if direct_entry is not None:
                eff_micro, edge = direct_entry
                bp, classification = _classify_vs_hurdle(eff_micro, card.card_hurdle_micro)
                evaluations.append(
                    PartnerTransferEvaluation(
                        card_id=card.card_id,
                        target_program_id=target,
                        path_program_ids=(card.card_id, target),
                        edge_ids=(edge.id,),
                        is_two_hop_bridge=False,
                        effective_value_micro_per_source_pt=eff_micro,
                        card_hurdle_micro=card.card_hurdle_micro,
                        hurdle_ratio_bp=bp,
                        classification=classification,
                        hard_expiry_warning=exp_warn,
                    )
                )

            bridge_entry = bridge_best_by_target.get(target)
            if bridge_entry is not None:
                b_micro, best_chain = bridge_entry
                bridge_path = (card.card_id, *(e.to_id for e in best_chain))
                direct_micro = direct_entry[0] if direct_entry is not None else 0
                if b_micro > direct_micro:
                    b_bp, b_class = _classify_vs_hurdle(b_micro, card.card_hurdle_micro)
                    evaluations.append(
                        PartnerTransferEvaluation(
                            card_id=card.card_id,
                            target_program_id=target,
                            path_program_ids=bridge_path,
                            edge_ids=tuple(e.id for e in best_chain),
                            is_two_hop_bridge=True,
                            effective_value_micro_per_source_pt=b_micro,
                            card_hurdle_micro=card.card_hurdle_micro,
                            hurdle_ratio_bp=b_bp,
                            classification=b_class,
                            hard_expiry_warning=exp_warn,
                        )
                    )
                    if direct_entry is not None:
                        gain_bp = (
                            (b_micro * BASIS_POINTS) // direct_micro
                            if direct_micro > 0
                            else BASIS_POINTS
                        )
                        arbitrages.append(
                            BridgeArbitrageFinding(
                                card_id=card.card_id,
                                intermediate_program_id=best_chain[0].to_id,
                                target_program_id=target,
                                direct_value_micro=direct_micro,
                                bridge_value_micro=b_micro,
                                gain_multiplier_bp=gain_bp,
                                explanation=(
                                    f"{len(best_chain)}-hop bridge {' -> '.join(bridge_path)} "
                                    f"yields {b_micro} vs direct {direct_micro} micro-major/pt."
                                ),
                            )
                        )

    hold_recommended = not has_confirmed_redemption and not announced_devaluation_active
    speculative_warning = (
        "DO NOT SPECULATIVELY TRANSFER: Hold flexible bank points until award space is "
        "confirmed; transfers are irreversible."
        if hold_recommended
        else None
    )
    return WalletTransferAudit(
        evaluations=tuple(evaluations),
        bridge_arbitrages=tuple(arbitrages),
        hold_flexible_points_recommended=hold_recommended,
        speculative_transfer_warning=speculative_warning,
        expiry_warnings=tuple(sorted(expiry_warnings_set)),
        provenance_warnings=tuple(sorted(provenance_warnings)),
    )
