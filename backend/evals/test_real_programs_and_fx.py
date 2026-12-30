"""Step 2b Part A: real loyalty programs, Frankfurter FX, and honest no-value behavior."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from agents.kernel import run_kernel
from agents.models import EstimatorResult, TripSpec
from core.db import SEEDS_DIR, load_kb, load_reference_fx_rates, load_seeded_kb, seed_database
from core.models import (
    Channel,
    CostedTrip,
    RecommendationKind,
    SpendCategory,
    SpendLineItem,
    UserWallet,
)

FICTIONAL_IDS = {"lionmiles", "skyorchid", "grandstay", "voyager-prime", "lion-award", "sky-award"}


def test_core_seeds_contain_no_fictional_loyalty_programs(tmp_path: Path) -> None:
    db_path = tmp_path / "tripwise.sqlite"
    counts = seed_database(SEEDS_DIR, db_path)
    assert counts["loyalty_programs"] == 0
    assert counts["transfer_edges"] == 0
    assert counts["transfer_bonuses"] == 0
    assert counts["award_chart_entries"] == 0
    kb = load_kb(db_path)
    assert kb.programs() == []
    assert kb.transfer_edges() == []


def test_load_seeded_kb_uses_real_loyalty_and_frankfurter_fx(tmp_path: Path) -> None:
    db_path = tmp_path / "tripwise.sqlite"
    kb = load_seeded_kb(db_path)
    program_ids = {p.id for p in kb.programs()}
    assert not (program_ids & FICTIONAL_IDS)
    assert {"axis-horizon", "kotak-air", "krisflyer"}.issubset(program_ids)

    ref_rates = load_reference_fx_rates()
    assert ref_rates
    for pair in [("EUR", "INR"), ("GBP", "INR"), ("SGD", "INR"), ("USD", "INR"), ("AED", "INR")]:
        rate = kb.fx_rate(*pair)
        assert rate is not None, f"missing FX pair {pair}"
        assert rate.rate_micro > 0
        assert rate.as_of == date(2026, 12, 30)
        assert rate.provenance.source_url is not None
        assert "frankfurter.dev" in rate.provenance.source_url
        assert rate.provenance.verified_by == "UNVERIFIED"
        assert rate.provenance.needs_verification is True


def test_kernel_gives_no_transfer_advice_without_sourced_baseline(tmp_path: Path) -> None:
    kb = load_seeded_kb(tmp_path / "tripwise.sqlite")
    spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="SIN",
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 14),
        travelers=1,
        budget_minor=15_000_000,
        budget_currency="INR",
        style="balanced",
        interests=["culture"],
        wallet=UserWallet(
            card_ids=["axis-horizon"],
            points_balances={"voyager-prime": 140_000},
        ),
    )
    est = EstimatorResult(
        costed_trip=CostedTrip(
            home_currency="INR",
            booking_date=date(2027, 1, 15),
            trip_start_date=date(2027, 2, 10),
            lines=[
                SpendLineItem(
                    id="flight:test",
                    label="Test flight",
                    category=SpendCategory.FLIGHTS,
                    currency="INR",
                    amount_minor=5_000_000,
                    available_channels=[Channel.DIRECT_AIRLINE],
                )
            ],
        )
    )
    result = run_kernel(spec, est, kb, booking_date=date(2027, 1, 15))
    assert result.transfer_advice is not None
    assert result.transfer_advice.plans == []
    assert result.transfer_advice.recommendation.kind == RecommendationKind.NO_DATA
    assert "no sourced baseline value" in result.transfer_advice.recommendation.reason.casefold()
    assert "voyager-prime" in result.transfer_advice.recommendation.reason
