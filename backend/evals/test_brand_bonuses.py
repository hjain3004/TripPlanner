"""A co-branded card's extra points count only with the airline or hotel group it is tied to."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from core.brands import AIRLINES, line_brand, names_brand
from core.db import KnowledgeBase
from core.explain.audit import build_always_on_explanation
from core.models import (
    Channel,
    CostedTrip,
    EarnRate,
    LineAssignment,
    RewardRule,
    SpendCategory,
    SpendLineItem,
    UserWallet,
)
from core.optimizer import optimize
from core.optimizer.demo_data import _PROV, _cards, _valuations

FLIGHTS, HOTELS = SpendCategory.FLIGHTS, SpendCategory.HOTELS


def _rule(brands: list[str] | None, category: SpendCategory = FLIGHTS) -> RewardRule:
    return RewardRule(
        id="brand-bonus",
        card_id="voyager-prime",
        description="50 points per Rs 100",
        earn=EarnRate(points=50, per_amount_minor=10_000, currency="INR"),
        categories=[category],
        brands=brands,
        provenance=_PROV,
    )


def _trip(merchant: str | None, category: SpendCategory = FLIGHTS) -> CostedTrip:
    channel = Channel.DIRECT_AIRLINE if category is FLIGHTS else Channel.DIRECT_HOTEL
    return CostedTrip(
        booking_date=date(2027, 1, 5),
        trip_start_date=date(2027, 2, 1),
        lines=[
            SpendLineItem(
                id="line",
                label="Line",
                category=category,
                amount_minor=1_000_000,
                currency="INR",
                available_channels=[channel],
                merchant_hint=merchant,
            )
        ],
    )


def _kb(rule: RewardRule) -> KnowledgeBase:
    return KnowledgeBase.from_models(
        cards=_cards(), reward_rules=[rule], offers=[], point_valuations=_valuations()
    )


def _pay(rule: RewardRule, trip: CostedTrip) -> LineAssignment:
    (line,) = optimize(trip, UserWallet(card_ids=["voyager-prime"]), _kb(rule)).assignments
    return line


@pytest.mark.parametrize(
    ("merchant", "earns_bonus"),
    [
        ("IndiGo", True),
        ("6E", True),
        ("Air India", False),
        ("IndiGo Express", False),
        (None, False),
    ],
)
def test_an_airline_bonus_counts_only_on_that_airline(
    merchant: str | None, earns_bonus: bool
) -> None:
    line = _pay(_rule(["indigo"]), _trip(merchant))
    assert (line.points_earned == 5_000) is earns_bonus


@pytest.mark.parametrize(
    ("hotel", "earns_bonus"),
    [
        ("Courtyard by Marriott Singapore Novena", True),
        ("The Westin Singapore", True),
        ("Hilton Singapore Orchard", False),
        ("Marina Bay Harbourview", False),
    ],
)
def test_a_hotel_bonus_counts_only_in_that_hotel_group(hotel: str, earns_bonus: bool) -> None:
    line = _pay(_rule(["marriott_bonvoy"], HOTELS), _trip(hotel, HOTELS))
    assert (line.points_earned == 5_000) is earns_bonus


def test_a_bonus_may_cover_an_airline_group() -> None:
    rule = _rule(["singapore_airlines", "scoot"])
    assert _pay(rule, _trip("Scoot")).points_earned == 5_000
    assert _pay(rule, _trip("SQ")).points_earned == 5_000


def test_a_bonus_without_a_brand_counts_everywhere_as_before() -> None:
    assert _pay(_rule(None), _trip(None)).points_earned == 5_000


def test_a_hotel_name_never_counts_as_an_airline() -> None:
    assert line_brand("Emirates", FLIGHTS) == "emirates"
    assert line_brand("Emirates Grand Hotel", HOTELS) is None
    assert line_brand("Hilton Singapore Orchard", FLIGHTS) is None


@pytest.mark.parametrize("brands", [[], ["indgo"], ["Marriott"]])
def test_a_brand_the_app_does_not_know_is_refused(brands: list[str]) -> None:
    with pytest.raises(ValidationError):
        _rule(brands)


def test_a_quote_must_name_the_brand() -> None:
    assert names_brand("Earn 7 IndiGo BluChips on every ₹100 on all IndiGo channels", "indigo")
    assert names_brand("hotels participating in Marriott Bonvoy®", "marriott_bonvoy")
    assert not names_brand("Earn 7 points on every ₹100 on flights", "indigo")


def test_no_airline_code_or_name_belongs_to_two_airlines() -> None:
    names = [name for known in AIRLINES.values() for name in known]
    assert len(names) == len(set(names))


def test_the_explanation_says_the_bonus_is_for_another_airline() -> None:
    rule, trip = _rule(["indigo"]), _trip("Air India")
    wallet, kb = UserWallet(card_ids=["voyager-prime"]), _kb(rule)
    audit = build_always_on_explanation(trip, wallet, kb, optimize(trip, wallet, kb))
    (entry,) = [e for e in audit.excluded_rules if e.rule_id == "brand-bonus"]
    assert entry.reason == "brand_mismatch"
    assert "IndiGo" in entry.detail
