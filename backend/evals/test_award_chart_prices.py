"""Award prices read from airline charts: right numbers, right cabin, taxes never assumed."""

from datetime import date

import pytest

from agents.kernel import run_kernel
from agents.models import EstimatorResult, TripSpec
from core.awards.default_values import default_point_value_micro
from core.db import SEEDS_DIR, KnowledgeBase, _load, load_seeded_kb
from core.models import (
    AwardChartEntry,
    AwardTarget,
    Channel,
    CostedTrip,
    LoyaltyProgram,
    Provenance,
    RecommendationKind,
    SampleFlight,
    SpendCategory,
    SpendLineItem,
    TransferAdvice,
    TransferEdge,
    UserWallet,
)
from core.transfer import find_transfer_plans

ON = date(2026, 12, 30)
PROV = Provenance(
    source_url="https://www.singaporeair.com/",
    source_type="manual_curation",
    last_verified=ON,
    verified_by="UNVERIFIED",
    needs_verification=True,
    confidence=0.8,
)


def _award(cabin: str = "economy", miles: int = 38_000, **extra: object) -> AwardChartEntry:
    return AwardChartEntry.model_validate(
        {
            "id": f"krisflyer-del-sin-{cabin}",
            "program_id": "krisflyer",
            "origin": "DEL",
            "destination": "SIN",
            "cabin": cabin,
            "trip_type": "round_trip",
            "miles_cost": miles,
            "fees_minor": 0,
            "fees_currency": "INR",
            "fees_known": False,
            "provenance": PROV,
            **extra,
        }
    )


def _kb(*awards: AwardChartEntry) -> KnowledgeBase:
    return KnowledgeBase.from_models(
        cards=[],
        reward_rules=[],
        offers=[],
        point_valuations=[],
        fx_rates=[],
        pois=[],
        areas=[],
        sample_flights=[],
        sample_hotels=[],
        loyalty_programs=[
            LoyaltyProgram(id="krisflyer", name="KrisFlyer", kind="airline", provenance=PROV)
        ],
        transfer_edges=[
            TransferEdge(
                id="hdfc-to-krisflyer",
                from_id="hdfc-infinia",
                to_id="krisflyer",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1,
                increment=1,
                transfer_time_hours_typical=24,
                transfer_time_hours_max=48,
                provenance=PROV,
            )
        ],
        award_chart_entries=list(awards),
    )


def _advice(cash: int, kb: KnowledgeBase, balances: dict[str, int] | None = None) -> TransferAdvice:
    return find_transfer_plans(
        AwardTarget(
            origin="DEL", destination="SIN", cabin="economy", trip_type="round_trip", travelers=1
        ),
        UserWallet(card_ids=[], points_balances=balances or {"hdfc-infinia": 100_000}),
        kb,
        {"hdfc-infinia": 1_000_000, "krisflyer": 1_000_000},
        cash,
        ON,
    )


def test_unknown_taxes_give_a_limit_instead_of_a_go_ahead() -> None:
    advice = _advice(5_600_000, _kb(_award()))
    pick = advice.recommendation
    assert pick.kind is RecommendationKind.CHECK_TAXES
    # Rs 56,000 less 38,000 points at Rs 1.00 plus the 15% margin leaves Rs 12,300.
    assert pick.max_taxes_minor == 1_230_000
    assert "12,300" in pick.reason
    steps = advice.plans[0].checklist_steps
    assert steps[0].startswith("VERIFY (blocking)")
    assert "12,300" in steps[1]
    assert not any("₹0" in step for step in steps)


def test_points_that_lose_before_taxes_are_not_offered() -> None:
    advice = _advice(4_100_000, _kb(_award()))
    assert advice.recommendation.kind is RecommendationKind.PAY_CASH
    assert advice.recommendation.max_taxes_minor is None
    assert "micro" not in advice.recommendation.reason


def test_miles_already_held_still_have_a_value() -> None:
    advice = _advice(4_100_000, _kb(_award()), {"krisflyer": 50_000})
    assert advice.recommendation.kind is RecommendationKind.PAY_CASH


def test_a_price_with_known_taxes_wins_over_one_without() -> None:
    known = _award(miles=39_000, fees_minor=100_000, fees_known=True, id="with-taxes")
    advice = _advice(9_000_000, _kb(_award(), known))
    assert advice.recommendation.kind is RecommendationKind.REDEEM
    assert advice.plans[0].award.id == "with-taxes"
    assert not any(plan.dominated for plan in advice.plans)


def test_an_unknown_tax_cannot_carry_an_amount() -> None:
    with pytest.raises(ValueError, match="fees_known"):
        _award(fees_minor=100)


@pytest.mark.parametrize("cabin", ["economy", "business"])
def test_the_award_is_compared_in_the_cabin_of_the_flight(cabin: str) -> None:
    flight = SampleFlight.model_validate(
        {
            "id": "f",
            "origin": "DEL",
            "destination": "SIN",
            "airline": "Singapore Airlines",
            "stops": 0,
            "price_minor": 9_000_000,
            "currency": "INR",
            "cabin": cabin,
            "purchasable_channels": ["direct_airline"],
            "provenance": PROV,
        }
    )
    spec = TripSpec(
        origin_city="DEL",
        destination_city="SIN",
        home_country="IN",
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 14),
        travelers=1,
        budget_minor=15_000_000,
        budget_currency="INR",
        style="balanced",
        interests=["culture"],
        wallet=UserWallet(card_ids=[], points_balances={"krisflyer": 200_000}),
    )
    line = SpendLineItem(
        id="flight:f",
        label="Flight",
        category=SpendCategory.FLIGHTS,
        currency="INR",
        amount_minor=9_000_000,
        available_channels=[Channel.DIRECT_AIRLINE],
    )
    trip = CostedTrip(
        home_currency="INR", booking_date=ON, trip_start_date=spec.start_date, lines=[line]
    )
    base = load_seeded_kb()
    kb = KnowledgeBase.from_models(
        cards=[],
        reward_rules=[],
        offers=[],
        point_valuations=base.valuations_for_card("krisflyer"),
        fx_rates=[],
        pois=[],
        areas=[],
        sample_flights=[],
        sample_hotels=[],
        loyalty_programs=[base.program("krisflyer")],
        award_chart_entries=[_award("economy"), _award("business", 90_000)],
    )
    result = run_kernel(spec, EstimatorResult(costed_trip=trip, flight=flight), kb, booking_date=ON)
    assert result.transfer_advice is not None
    assert {plan.award.cabin for plan in result.transfer_advice.plans} == {cabin}


# One-way miles exactly as printed by the airline (KrisFlyer, Aeroplan) or its calculator
# (Maharaja Club). Every stored price is for a return trip, which costs twice as much.
CHART = {
    ("krisflyer", "DEL", "SIN"): {"economy": 19_000, "premium": 36_000, "business": 45_000},
    ("krisflyer", "DXB", "SIN"): {"economy": 32_000, "premium": 51_500, "business": 68_000},
    ("krisflyer", "BOM", "NYC"): {"economy": 65_500, "premium": 111_000, "business": 147_500},
    ("maharaja-club", "BOM", "SIN"): {"economy": 12_000, "premium": 45_000, "business": 50_000},
    ("maharaja-club", "DEL", "LON"): {"economy": 35_000, "premium": 85_000, "business": 100_000},
    ("maharaja-club", "DEL", "NYC"): {"economy": 40_000, "premium": 100_000, "business": 130_000},
    ("aeroplan", "DEL", "SIN"): {"economy": 40_000, "business": 75_000},
    ("aeroplan", "BOM", "SIN"): {"economy": 25_000, "business": 47_500},
    ("aeroplan", "DEL", "DXB"): {"economy": 15_000, "business": 22_500},
    ("aeroplan", "BOM", "LON"): {"economy": 42_500, "business": 70_000},
    ("aeroplan", "DEL", "NYC"): {"economy": 60_000, "business": 90_000},
}


def test_stored_prices_match_the_charts() -> None:
    rows = _load(SEEDS_DIR / "award_chart_entries.yaml", AwardChartEntry)
    stored = {(r.program_id, r.origin, r.destination, r.cabin): r for r in rows}
    assert len(stored) == len(rows)
    for (program, origin, destination), cabins in CHART.items():
        for cabin, one_way in cabins.items():
            assert stored[(program, origin, destination, cabin)].miles_cost == 2 * one_way
    for row in rows:
        assert row.trip_type == "round_trip"
        assert not row.fees_known, "no chart lists its taxes"
        assert row.provenance.needs_verification
        assert row.provenance.verified_by == "UNVERIFIED"
        assert row.provenance.source_url


def test_airline_miles_have_a_sourced_value_in_trips() -> None:
    kb = load_seeded_kb()
    for program in ("krisflyer", "maharaja-club", "aeroplan"):
        value = kb.best_valuation_obj(program)
        assert value is not None and value.provenance.source_url
        assert value.provenance.needs_verification


def test_held_miles_do_not_show_a_saving_the_advice_denies() -> None:
    advice = _advice(4_100_000, _kb(_award()), {"krisflyer": 50_000})
    # Rs 41,000 of cash against 38,000 miles worth Rs 38,000.
    assert advice.plans[0].savings_vs_cash_minor == 300_000


def test_a_shortfall_names_the_points_in_words() -> None:
    advice = _advice(4_100_000, _kb(_award()), {"hdfc-infinia": 10})
    assert advice.infeasible[0].note == (
        "Need 38,000 Hdfc Infinia points to reach KrisFlyer; you have 10."
    )


def test_an_award_for_a_program_we_do_not_hold_is_skipped() -> None:
    unknown = _award().model_copy(update={"id": "x", "program_id": "not-loaded"})
    assert _advice(4_100_000, _kb(unknown), {"krisflyer": 50_000}).recommendation.kind is (
        RecommendationKind.NO_DATA
    )


@pytest.mark.parametrize("card", ["axis-atlas", "hdfc-infinia"])
def test_atlas_and_infinia_points_have_the_banks_own_value(card: str) -> None:
    kb = load_seeded_kb()
    value = kb.best_valuation_obj(card)
    assert value is not None and value.value_micro_major_per_point == 1_000_000
    assert (value.provenance.source_url or "").startswith("https://www.")
    assert value.provenance.needs_verification and value.provenance.verified_by == "UNVERIFIED"
    assert default_point_value_micro(card, "INR", kb=kb) == value.value_micro_major_per_point
