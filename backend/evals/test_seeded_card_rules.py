"""What the four seeded cards earn on real bookings, worked out by hand from the banks' terms."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.db import SEEDS_DIR, KnowledgeBase, load_kb, seed_database
from core.models import (
    Card,
    Channel,
    CostedTrip,
    LineAssignment,
    OptimizerResult,
    SpendCategory,
    SpendLineItem,
    UserWallet,
)
from core.optimizer import optimize

BOOKED = date(2027, 1, 5)


@pytest.fixture(scope="module")
def kb(tmp_path_factory: pytest.TempPathFactory) -> KnowledgeBase:
    db_path: Path = tmp_path_factory.mktemp("seeds") / "tripwise.sqlite"
    seed_database(SEEDS_DIR, db_path)
    return load_kb(db_path)


def spend(category: str, rupees: int, channel: str) -> SpendLineItem:
    return SpendLineItem(
        id=f"{category}-{channel}",
        label=category,
        category=SpendCategory(category),
        amount_minor=rupees * 100,
        currency="INR",
        available_channels=[Channel(channel)],
    )


def book(
    kb: KnowledgeBase, card: str, *lines: SpendLineItem, booked: date = BOOKED
) -> OptimizerResult:
    trip = CostedTrip(booking_date=booked, trip_start_date=date(2027, 4, 20), lines=list(lines))
    return optimize(trip, UserWallet(card_ids=[card]), kb)


def only(result: OptimizerResult) -> LineAssignment:
    (line,) = result.assignments
    return line


@pytest.mark.parametrize(
    ("card", "category", "rupees", "channel", "points"),
    [
        # 200 blocks of Rs 150
        pytest.param("hdfc-infinia", "hotels", 30_000, "bank_portal", 10_000, id="infinia-10x"),
        pytest.param("hdfc-infinia", "flights", 30_000, "bank_portal", 5_000, id="infinia-5x"),
        pytest.param("hdfc-infinia", "hotels", 30_000, "direct_hotel", 1_000, id="infinia-direct"),
        # 16,650 on the first Rs 49,950, then 5 per Rs 150 on Rs 50,050
        pytest.param("hdfc-infinia", "hotels", 100_000, "bank_portal", 18_315, id="infinia-cap"),
        # 5 per Rs 100 on Rs 2 lakh, then 2 per Rs 100
        pytest.param("axis-atlas", "hotels", 300_000, "direct_hotel", 12_000, id="atlas-cap"),
        pytest.param("sbi-cashback", "flights", 30_000, "direct_airline", 1_500, id="sbi-online"),
        pytest.param("sbi-cashback", "flights", 82_000, "direct_airline", 2_000, id="sbi-cap"),
        pytest.param("sbi-cashback", "dining", 27_000, "pos_abroad", 270, id="sbi-in-person"),
        # 50 blocks of Rs 200
        pytest.param("icici-emeralde", "attractions", 10_000, "pos_abroad", 300, id="emeralde"),
    ],
)
def test_points_on_one_booking(
    kb: KnowledgeBase, card: str, category: str, rupees: int, channel: str, points: int
) -> None:
    assert only(book(kb, card, spend(category, rupees, channel))).points_earned == points


def test_infinia_flights_and_hotels_share_one_monthly_cap(kb: KnowledgeBase) -> None:
    result = book(
        kb,
        "hdfc-infinia",
        spend("flights", 82_000, "bank_portal"),
        spend("hotels", 148_000, "bank_portal"),
    )
    # Hotels take the whole cap (18,315 on Rs 1 lakh, plus 1,600 on the last Rs 48,000);
    # the flight earns the normal 5 per Rs 150.
    points = {a.line.category.value: a.points_earned for a in result.assignments}
    assert points == {"hotels": 19_915, "flights": 2_730}


def test_sbi_points_are_rupees_and_foreign_spend_costs_three_and_a_half_percent(
    kb: KnowledgeBase,
) -> None:
    line = only(book(kb, "sbi-cashback", spend("dining", 27_000, "pos_abroad")))
    assert line.points_value_minor == 27_000
    # 3.5% of Rs 27,000 is Rs 945, plus 18% tax
    assert line.forex_fee_minor == 111_510


def test_atlas_foreign_spend_costs_three_and_a_half_percent(kb: KnowledgeBase) -> None:
    line = only(book(kb, "axis-atlas", spend("dining", 27_000, "pos_abroad")))
    # 3.5% of Rs 27,000 is Rs 945, plus 18% tax
    assert line.forex_fee_minor == 111_510


def test_infinia_smartbuy_rates_stop_when_hdfc_says_they_do(kb: KnowledgeBase) -> None:
    hotel = spend("hotels", 30_000, "bank_portal")
    assert only(book(kb, "hdfc-infinia", hotel, booked=date(2027, 3, 31))).points_earned == 10_000
    assert only(book(kb, "hdfc-infinia", hotel, booked=date(2027, 4, 1))).points_earned == 1_000


def test_emeralde_fee_and_unverified_labels(kb: KnowledgeBase) -> None:
    assert kb.card("icici-emeralde").annual_fee_minor == 1_249_900
    for card in kb.cards():
        for rule in kb.rules_for_cards([card.id]):
            assert rule.provenance.verified_by == "UNVERIFIED"
            assert rule.provenance.needs_verification is True


def test_lounge_visits_match_the_banks_pages(kb: KnowledgeBase) -> None:
    # Atlas: 4 at Silver, the tier a new cardholder starts on. Emeralde: no limit.
    assert kb.card("axis-atlas").lounge_intl_visits_per_year == 4
    assert kb.card("icici-emeralde").lounge_intl_visits_per_year == "unlimited"


def test_lounge_visits_take_only_a_number_or_unlimited(kb: KnowledgeBase) -> None:
    atlas = kb.card("axis-atlas").model_dump()
    with pytest.raises(ValidationError):
        Card.model_validate({**atlas, "lounge_intl_visits_per_year": "plenty"})


def test_smallest_atlas_transfer_is_five_hundred_miles(kb: KnowledgeBase) -> None:
    (value,) = kb.valuations_for_card("axis-atlas")
    assert value.min_points == 500
