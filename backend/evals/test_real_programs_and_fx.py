"""Step 2b Part A: real loyalty programs, Frankfurter FX, and honest no-value behavior."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from agents.kernel import _baseline_valuations, run_kernel
from agents.models import EstimatorResult, TripSpec
from core.db import (
    SEEDS_DIR,
    _load,
    load_kb,
    load_reference_fx_rates,
    load_seeded_kb,
    seed_database,
)
from core.loyalty.catalog_loader import load_loyalty_reference_catalog
from core.models import (
    AwardChartEntry,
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
    # Award prices are allowed since 2026-12-30, but only for real programs with a named source.
    awards = _load(SEEDS_DIR / "award_chart_entries.yaml", AwardChartEntry)
    assert counts["award_chart_entries"] == len(awards)
    assert {award.program_id for award in awards} <= {
        program.id for program in load_loyalty_reference_catalog().programs
    }
    assert all((award.provenance.source_url or "").startswith("https://") for award in awards)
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
    # An id the app does not know is never shown to a traveler as if it were a name.
    assert "voyager-prime" not in result.transfer_advice.recommendation.reason


def _spec_and_estimate(home: str, balances: dict[str, int]) -> tuple[TripSpec, EstimatorResult]:
    spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="SIN",
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 14),
        travelers=1,
        budget_minor=15_000_000,
        budget_currency=home,
        style="balanced",
        interests=["culture"],
        wallet=UserWallet(card_ids=[], points_balances=balances),
    )
    line = SpendLineItem(
        id="flight:test",
        label="Test flight",
        category=SpendCategory.FLIGHTS,
        currency=home,
        amount_minor=5_000_000,
        available_channels=[Channel.DIRECT_AIRLINE],
    )
    trip = CostedTrip(
        home_currency=home,
        booking_date=date(2027, 1, 15),
        trip_start_date=date(2027, 2, 10),
        lines=[line],
    )
    return spec, EstimatorResult(costed_trip=trip)


def test_a_rupee_point_value_is_never_read_as_dollars(tmp_path: Path) -> None:
    """One Axis point is worth INR 1; for a USD trip that must not become USD 1."""
    kb = load_seeded_kb(tmp_path / "tripwise.sqlite")
    assert kb.fx_rate("INR", "USD") is None
    spec, _ = _spec_and_estimate("USD", {"axis-horizon": 200_000})
    values, missing = _baseline_valuations(spec, kb, "USD")
    assert values == {}
    assert missing == ["axis-horizon"]

    same, none_missing = _baseline_valuations(spec, kb, "INR")
    assert same == {"axis-horizon": 1_000_000}
    assert none_missing == []


def test_a_point_value_is_converted_with_a_known_rate(tmp_path: Path) -> None:
    kb = load_seeded_kb(tmp_path / "tripwise.sqlite")
    usd_inr = kb.fx_rate("USD", "INR")
    assert usd_inr is not None
    inr_usd = usd_inr.model_copy(update={"base": "INR", "quote": "USD", "rate_micro": 11_561})
    spec, _ = _spec_and_estimate("USD", {"axis-horizon": 200_000})
    values, missing = _baseline_valuations(spec, kb.with_fx_rates([inr_usd]), "USD")
    # INR 1.000000 a point x 0.011561 = USD 0.011561, worked out by hand.
    assert values == {"axis-horizon": 11_561}
    assert missing == []


def test_missing_point_values_are_named_in_plain_words(tmp_path: Path) -> None:
    kb = load_seeded_kb(tmp_path / "tripwise.sqlite")
    names = {program.id: program.name for program in kb.programs()}

    spec, estimate = _spec_and_estimate("INR", {"chase-ur": 100_000})
    alone = run_kernel(spec, estimate, kb, booking_date=date(2027, 1, 15)).transfer_advice
    assert alone is not None
    assert names["chase-ur"] in alone.recommendation.reason
    assert "chase-ur" not in alone.recommendation.reason

    spec, estimate = _spec_and_estimate("INR", {"axis-horizon": 200_000, "chase-ur": 100_000})
    notes = run_kernel(
        spec, estimate, kb, booking_date=date(2027, 1, 15)
    ).optimizer_result.assumptions
    assert any(names["chase-ur"] in note for note in notes)
    assert not any("chase-ur" in note for note in notes)
