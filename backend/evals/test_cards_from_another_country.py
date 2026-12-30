"""A card that earns in dollars or dirhams, used on a trip priced in rupees."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.opt_v2 import get_kb
from core.db import KnowledgeBase
from core.home_currency import in_home_currency
from core.models import (
    Card,
    Channel,
    CostedTrip,
    EarnRate,
    FxRate,
    PointValuation,
    Provenance,
    RedemptionPath,
    RewardCap,
    RewardRule,
    SpendCategory,
    SpendLineItem,
    UserWallet,
)
from core.optimizer import optimize

SURE = Provenance(
    source_type="official_page",
    source_url="https://www.example-bank.test",
    last_verified=date(2026, 12, 1),
    verified_by="alice",
    needs_verification=False,
    confidence=0.9,
)
SAMPLE = SURE.model_copy(update={"needs_verification": True, "confidence": 0.5})


def card(card_id: str, currency: str, *, fee_bp: int = 0, **over: Any) -> Card:
    facts: dict[str, Any] = {
        "id": card_id,
        "issuer": "Example Bank",
        "network": "visa",
        "country": {"INR": "IN", "USD": "US", "AED": "AE"}[currency],
        "name": card_id.title(),
        "annual_fee_minor": 9_500,
        "fee_currency": currency,
        "forex_markup_bp": fee_bp,
        "forex_markup_tax_bp": 0,
        "base_earn": EarnRate(points=1, per_amount_minor=100, currency=currency),
        "provenance": SURE,
    }
    return Card.model_validate(facts | over)


def worth(card_id: str, currency: str, micro: int) -> PointValuation:
    return PointValuation(
        id=f"{card_id}-val",
        card_id=card_id,
        path=RedemptionPath.CASHBACK,
        value_micro_major_per_point=micro,
        currency=currency,
        provenance=SURE,
    )


RATE = FxRate(
    base="USD", quote="INR", rate_micro=86_500_000, as_of=date(2026, 7, 7), provenance=SAMPLE
)
HOTELS = RewardRule(
    id="dollar-hotels",
    card_id="dollar",
    description="3 points per USD 1 on hotels",
    earn=EarnRate(points=3, per_amount_minor=100, currency="USD"),
    categories=[SpendCategory.HOTELS],
    cap=RewardCap(max_points=900, period="calendar_month"),
    provenance=SURE,
)


def facts(*cards: Card, rates: tuple[FxRate, ...] = (RATE,)) -> KnowledgeBase:
    values = {"INR": 1_000_000, "USD": 10_000, "AED": 10_000}
    return KnowledgeBase.from_models(
        cards=list(cards),
        reward_rules=[HOTELS] if any(c.id == "dollar" for c in cards) else [],
        offers=[],
        point_valuations=[worth(c.id, c.fee_currency, values[c.fee_currency]) for c in cards],
        fx_rates=list(rates),
    )


def trip(amount_minor: int, category: SpendCategory, currency: str = "INR") -> CostedTrip:
    return CostedTrip(
        id="trip",
        origin="DEL",
        destination="SIN",
        home_currency=currency,
        booking_date=date(2026, 8, 1),
        trip_start_date=date(2026, 9, 1),
        lines=[
            SpendLineItem(
                id="line",
                label="Line",
                category=category,
                amount_minor=amount_minor,
                currency=currency,
                available_channels=[Channel.DIRECT_HOTEL],
            )
        ],
    )


def test_a_dollar_card_earns_on_the_dollars_the_rupees_are_worth() -> None:
    kb, notes = in_home_currency(facts(card("dollar", "USD")), "INR", ["dollar"])
    # INR 86,500 is USD 1,000: 1,000 points of one cent, which is USD 10 or INR 865.
    result = optimize(trip(8_650_000, SpendCategory.DINING), UserWallet(card_ids=["dollar"]), kb)
    (line,) = result.assignments
    assert (line.points_earned, line.points_value_minor) == (1_000, 86_500)
    assert notes == [
        "Example Bank Dollar earns in USD. Its points use an exchange rate from 2026-07-07."
    ]


def test_a_limit_in_points_stays_in_points() -> None:
    kb, _ = in_home_currency(facts(card("dollar", "USD")), "INR", ["dollar"])
    result = optimize(trip(8_650_000, SpendCategory.HOTELS), UserWallet(card_ids=["dollar"]), kb)
    # USD 300 at 3 points reaches the limit of 900; the other USD 700 earns 1 point each.
    assert result.assignments[0].points_earned == 900 + 700


def test_rounding_never_adds_a_point_or_a_paisa() -> None:
    odd = RATE.model_copy(update={"rate_micro": 86_333_333})
    kb, _ = in_home_currency(facts(card("dollar", "USD"), rates=(odd,)), "INR", ["dollar"])
    assert kb.card("dollar").base_earn.per_amount_minor == 8_634
    best = kb.best_valuation("dollar")
    assert best is not None and best[0] == 863_333


def test_a_converted_fact_is_no_surer_than_the_exchange_rate() -> None:
    kb, _ = in_home_currency(facts(card("dollar", "USD")), "INR", ["dollar"])
    for label in (
        kb.card("dollar").provenance,
        kb.rules_for_card("dollar")[0].provenance,
        kb.valuations_for_card("dollar")[0].provenance,
    ):
        assert label.needs_verification and label.confidence == 0.5


@pytest.mark.parametrize(
    ("held", "why"),
    [
        (card("fee", "USD", fee_bp=300), "charges a fee on payments in INR"),
        (card("dirham", "AED"), "no exchange rate from AED to INR"),
    ],
)
def test_a_card_that_cannot_be_counted_correctly_is_left_out_and_named(
    held: Card, why: str
) -> None:
    kb, notes = in_home_currency(facts(held), "INR", [held.id])
    assert not kb.has_card(held.id)
    assert len(notes) == 1 and why in notes[0]
    result = optimize(trip(8_650_000, SpendCategory.DINING), UserWallet(card_ids=[held.id]), kb)
    assert result.assignments[0].card_id == "cash_only"


def test_an_indian_card_is_left_out_of_a_dollar_trip_instead_of_counting_dollars_as_rupees() -> (
    None
):
    kb, notes = in_home_currency(facts(card("rupee", "INR", fee_bp=350)), "USD", ["rupee"])
    assert not kb.has_card("rupee") and "payments in USD" in notes[0]


def test_nothing_changes_for_cards_already_in_the_trips_currency() -> None:
    kb = facts(card("rupee", "INR", fee_bp=350), card("dollar", "USD"))
    assert in_home_currency(kb, "INR", ["rupee"]) == (kb, [])


def test_the_advanced_optimizer_converts_the_same_way() -> None:
    held = facts(card("dollar", "USD"))
    app.dependency_overrides[get_kb] = lambda: held
    try:
        answer = (
            TestClient(app)
            .post(
                "/opt/optimize-v2",
                json={
                    "trip": trip(8_650_000, SpendCategory.DINING).model_dump(mode="json"),
                    "wallet": {"card_ids": ["dollar"]},
                },
            )
            .json()
        )
    finally:
        app.dependency_overrides.clear()
    assert answer["assignments"][0]["nominal_benefit_minor"] == 86_500
    assert any("earns in USD" in note for note in answer["optimizer_result"]["assumptions"])


def test_a_card_with_no_known_fee_abroad_is_used_at_home_but_not_to_pay_abroad() -> None:
    unknown = card("rupee", "INR", forex_markup_bp=None)
    known = card(
        "other",
        "INR",
        fee_bp=350,
        base_earn=EarnRate(points=1, per_amount_minor=100_000, currency="INR"),
    )
    kb = facts(unknown, known)
    abroad = trip(1_000_000, SpendCategory.DINING)
    line = abroad.lines[0].model_copy(update={"available_channels": [Channel.POS_ABROAD]})
    abroad = abroad.model_copy(update={"lines": [line]})
    wallet = UserWallet(card_ids=["rupee", "other"], points_balances={})
    result = optimize(abroad, wallet, kb)
    assert [a.card_id for a in result.assignments] == ["other"]
    home = trip(1_000_000, SpendCategory.DINING)
    assert [a.card_id for a in optimize(home, wallet, kb).assignments] == ["rupee"]


def test_the_plan_says_when_a_card_has_no_known_fee_abroad() -> None:
    kb = facts(
        card("rupee", "INR", forex_markup_bp=None), card("dollar", "USD", forex_markup_bp=None)
    )
    _, notes = in_home_currency(kb, "INR", ["rupee", "dollar"])
    assert any("Rupee" in note and "abroad" in note for note in notes)
    assert any("Dollar is not used" in note for note in notes)


def test_a_rate_of_nothing_abroad_beats_the_cards_ordinary_rate() -> None:
    nothing = RewardRule(
        id="rupee-abroad",
        card_id="rupee",
        description="No points on all spending paid abroad",
        earn=EarnRate(points=0, per_amount_minor=100, currency="INR"),
        categories=list(SpendCategory),
        channels=[Channel.POS_ABROAD],
        provenance=SURE,
    )
    kb = KnowledgeBase.from_models(
        cards=[card("rupee", "INR")],
        reward_rules=[nothing],
        offers=[],
        point_valuations=[worth("rupee", "INR", 1_000_000)],
        fx_rates=[],
    )
    planned = trip(1_000_000, SpendCategory.DINING)
    line = planned.lines[0].model_copy(update={"available_channels": [Channel.POS_ABROAD]})
    planned = planned.model_copy(update={"lines": [line]})
    (paid,) = optimize(planned, UserWallet(card_ids=["rupee"]), kb).assignments
    assert (paid.card_id, paid.points_earned) == ("rupee", 0)
