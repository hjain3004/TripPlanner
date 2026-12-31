"""Legacy fictional loyalty/transfer seeds kept strictly for arithmetic tests.

These files (LionMiles, SkyOrchid, GrandStay, voyager-prime transfer edges) were moved
out of ``backend/core/seeds/`` so neither the running app nor the golden trips load
invented loyalty programs. Arithmetic and historical parity tests opt in explicitly.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from core.db import KnowledgeBase, _load
from core.models import (
    AwardChartEntry,
    LoyaltyProgram,
    PointValuation,
    Provenance,
    RedemptionPath,
    TransferBonus,
    TransferEdge,
)

LEGACY_SEEDS_DIR = Path(__file__).resolve().parent


def _legacy_voyager_valuation() -> PointValuation:
    return PointValuation(
        id="legacy-voyager-prime-baseline",
        card_id="voyager-prime",
        path=RedemptionPath.VOUCHER,
        value_micro_major_per_point=1_000_000,
        currency="INR",
        conditions="Test-only baseline for legacy arithmetic fixtures.",
        provenance=Provenance(
            source_url="https://example.test/legacy-arithmetic/voyager-prime",
            source_type="manual_curation",
            last_verified=date(2026, 7, 24),
            verified_by="UNVERIFIED",
            needs_verification=True,
            confidence=1.0,
            notes="Test-only fictional valuation for legacy arithmetic tests.",
        ),
    )


def with_legacy_transfer_seeds(kb: KnowledgeBase) -> KnowledgeBase:
    """Return a copy of ``kb`` overlaid with the fictional test-only transfer data."""
    cards = kb.cards()
    card_ids = [c.id for c in cards]
    valuations = [v for cid in card_ids for v in kb.valuations_for_card(cid)]
    for card_vals in getattr(kb, "_valuations_by_card", {}).values():
        for val in card_vals:
            if all(existing.id != val.id for existing in valuations):
                valuations.append(val)
    if all(v.card_id != "voyager-prime" for v in valuations):
        valuations.append(_legacy_voyager_valuation())

    awards = _load(LEGACY_SEEDS_DIR / "award_chart_entries.yaml", AwardChartEntry)
    # Trips compare an award in the flight's own cabin, and the sample flights are economy.
    awards += [
        award.model_copy(update={"id": f"{award.id}-economy", "cabin": "economy"})
        for award in awards
    ]

    return KnowledgeBase.from_models(
        cards=cards,
        reward_rules=kb.rules_for_cards(card_ids),
        offers=kb.offers(),
        point_valuations=valuations,
        fx_rates=list(getattr(kb, "_fx", {}).values()),
        pois=list(getattr(kb, "_pois", ())),
        areas=list(getattr(kb, "_areas", ())),
        sample_flights=list(getattr(kb, "_flights", ())),
        sample_hotels=list(getattr(kb, "_hotels", ())),
        loyalty_programs=_load(LEGACY_SEEDS_DIR / "loyalty_programs.yaml", LoyaltyProgram),
        transfer_edges=_load(LEGACY_SEEDS_DIR / "transfer_edges.yaml", TransferEdge),
        transfer_bonuses=_load(LEGACY_SEEDS_DIR / "transfer_bonuses.yaml", TransferBonus),
        award_chart_entries=awards,
    )
