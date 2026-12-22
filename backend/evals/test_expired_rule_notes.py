"""An expired reward rule is ignored *and explained* (spec 02 §9.7).

The case that matters to a traveler: a rule's expiry moves a payment to a different card. The
chosen card has nothing expired on it, so the explanation has to mention the other card's rule.
"""

from __future__ import annotations

from datetime import date

from core.db import KnowledgeBase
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

PORTAL = "10 pts per Rs100 on flights via bank portal"


def _rule(
    rule_id: str,
    card_id: str,
    points: int,
    *,
    description: str = "test rule",
    channel: Channel = Channel.BANK_PORTAL,
    valid_from: date | None = None,
    valid_to: date | None = None,
) -> RewardRule:
    return RewardRule(
        id=rule_id,
        card_id=card_id,
        description=description,
        earn=EarnRate(points=points, per_amount_minor=10000, currency="INR"),
        categories=[SpendCategory.FLIGHTS],
        channels=[channel],
        valid_from=valid_from,
        valid_to=valid_to,
        provenance=_PROV,
    )


def _pay_for_flight(
    rules: list[RewardRule],
    *,
    booking: date,
    wallet: tuple[str, ...],
    channels: tuple[Channel, ...] = (Channel.BANK_PORTAL, Channel.DIRECT_AIRLINE),
) -> LineAssignment:
    kb = KnowledgeBase.from_models(
        cards=_cards(), reward_rules=rules, offers=[], point_valuations=_valuations()
    )
    trip = CostedTrip(
        id="expiry",
        origin="DEL",
        destination="SIN",
        home_currency="INR",
        booking_date=booking,
        trip_start_date=date(2027, 2, 1),
        lines=[
            SpendLineItem(
                id="flights",
                label="Flights",
                category=SpendCategory.FLIGHTS,
                amount_minor=5_000_000,
                currency="INR",
                available_channels=list(channels),
            )
        ],
    )
    [assignment] = optimize(trip, UserWallet(card_ids=list(wallet)), kb).assignments
    return assignment


def _portal(**dates: date) -> RewardRule:
    return _rule("portal-rule", "voyager-prime", 10, description=PORTAL, **dates)


_DIRECT = _rule("direct-rule", "globesaver", 5, channel=Channel.DIRECT_AIRLINE)
_BOTH = ("voyager-prime", "globesaver")


def test_expiry_that_moves_payment_to_another_card_is_explained() -> None:
    rules = [_portal(valid_to=date(2026, 12, 31)), _DIRECT]

    before = _pay_for_flight(rules, booking=date(2026, 12, 31), wallet=_BOTH)
    after = _pay_for_flight(rules, booking=date(2027, 1, 1), wallet=_BOTH)

    assert before.card_id == "voyager-prime"
    assert not any("expired" in atom for atom in before.explanation)
    assert after.card_id == "globesaver"
    assert after.explanation[-1] == (
        f"Not counted for Voyager Prime: {PORTAL} (expired 2026-12-31)"
    )


def test_a_rule_the_traveler_cannot_use_is_not_mentioned() -> None:
    rules = [_portal(valid_to=date(2026, 12, 31)), _DIRECT]

    only_other_card = _pay_for_flight(rules, booking=date(2027, 1, 1), wallet=("globesaver",))

    assert not any("expired" in atom for atom in only_other_card.explanation)


def test_the_chosen_cards_own_expired_rule_is_noted_once() -> None:
    chosen = _pay_for_flight(
        [_portal(valid_to=date(2026, 12, 31))], booking=date(2027, 1, 1), wallet=("voyager-prime",)
    )

    notes = [a for a in chosen.explanation if "expired" in a]
    assert len(notes) == 1
    assert "2026-12-31" in notes[0]


def test_a_rule_that_has_not_started_is_not_called_expired() -> None:
    future = _portal(valid_from=date(2027, 3, 1), valid_to=date(2027, 12, 31))

    chosen = _pay_for_flight([future], booking=date(2027, 1, 1), wallet=("voyager-prime",))

    assert not any("expired" in a for a in chosen.explanation)


def test_a_rule_still_usable_through_another_channel_is_not_called_expired() -> None:
    # In-person payments are dated by the trip start, online ones by the booking date.
    rule = _portal(valid_to=date(2026, 12, 31)).model_copy(update={"channels": None})

    chosen = _pay_for_flight(
        [rule],
        booking=date(2026, 12, 21),
        wallet=("voyager-prime",),
        channels=(Channel.BANK_PORTAL, Channel.POS_ABROAD),
    )

    assert chosen.channel is Channel.BANK_PORTAL
    assert chosen.points_earned == 5_000
    assert not any("expired" in a for a in chosen.explanation)
