"""Reward limits already partly used this period, and fees a booking channel adds.

Expected amounts are worked out by hand from the inputs, not with the helpers under test.
"""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from core.db import KnowledgeBase
from core.explain.audit import build_audit_certificate
from core.models import (
    Card,
    Channel,
    CostedTrip,
    EarnRate,
    OptimizationPrefs,
    OptimizerResult,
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
from core.optimizer.milp_solver import MilestoneSolution, PointFloor, optimize_trip

PROV = Provenance(
    source_type="manual_curation",
    source_url="https://bank.example/terms",
    last_verified=date(2026, 12, 1),
    verified_by="test",
    needs_verification=False,
    confidence=1.0,
)
PORTAL, DIRECT = Channel.BANK_PORTAL, Channel.DIRECT_AIRLINE


def _card(card_id: str) -> Card:
    return Card(
        id=card_id,
        issuer="Bank",
        name=card_id,
        network="visa",
        country="IN",
        base_earn=EarnRate(points=1, per_amount_minor=10_000, currency="INR"),
        annual_fee_minor=0,
        fee_currency="INR",
        forex_markup_bp=200,
        forex_markup_tax_bp=1_800,
        provenance=PROV,
    )


def _rule(card_id: str, points: int, limit: int | None, group: str | None = None) -> RewardRule:
    return RewardRule(
        id=f"{card_id}-portal",
        card_id=card_id,
        description="Portal bonus",
        categories=[SpendCategory.FLIGHTS, SpendCategory.HOTELS],
        channels=[PORTAL],
        earn=EarnRate(points=points, per_amount_minor=10_000, currency="INR"),
        cap=None
        if limit is None
        else RewardCap(max_points=limit, period="calendar_month", shared_cap_group=group),
        provenance=PROV,
    )


def _kb(*rules: RewardRule, cards: tuple[str, ...]) -> KnowledgeBase:
    return KnowledgeBase.from_models(
        cards=[_card(card) for card in cards],
        reward_rules=list(rules),
        offers=[],
        point_valuations=[
            PointValuation(
                id=f"{card}-value",
                card_id=card,
                path=RedemptionPath.CASHBACK,
                value_micro_major_per_point=1_000_000,  # one rupee for each point
                currency="INR",
                provenance=PROV,
            )
            for card in cards
        ],
    )


def _trip(*lines: SpendLineItem) -> CostedTrip:
    return CostedTrip(
        booking_date=date(2026, 12, 28), trip_start_date=date(2027, 2, 1), lines=list(lines)
    )


def _line(
    line_id: str = "flight",
    channels: tuple[Channel, ...] = (PORTAL,),
    surcharge: dict[Channel, int] | None = None,
) -> SpendLineItem:
    return SpendLineItem(
        id=line_id,
        label=line_id,
        category=SpendCategory.FLIGHTS,
        amount_minor=1_000_000,  # Rs 10,000, or 100 blocks of Rs 100
        currency="INR",
        available_channels=list(channels),
        channel_surcharge_minor=surcharge or {},
    )


def _solve(trip: CostedTrip, wallet: UserWallet, kb: KnowledgeBase) -> OptimizerResult:
    result = optimize(trip, wallet, kb)
    assert result.effective_cost_minor == (
        result.gross_minor - sum(a.benefit_minor for a in result.assignments)
    )
    return result


def test_points_already_earned_this_period_shrink_the_limit() -> None:
    kb = _kb(_rule("a", 10, 1_000), cards=("a",))

    fresh = _solve(_trip(_line()), UserWallet(card_ids=["a"]), kb)
    used = _solve(
        _trip(_line()),
        UserWallet(card_ids=["a"], prior_pool_usage_points={"a:a-portal": 800}),
        kb,
    )

    assert fresh.assignments[0].points_earned == 1_000
    # 200 points are left, which is 20 blocks. The other 80 blocks earn the ordinary 1 point.
    assert used.assignments[0].points_earned == 200 + 80
    assert used.cap_pools_final == {"a:a-portal": 0}
    assert any("800" in text and "already partly used" in text for text in used.assumptions)
    assert not any("already partly used" in text for text in fresh.assumptions)


def test_a_used_up_limit_moves_the_payment_to_another_card() -> None:
    kb = _kb(_rule("a", 10, 1_000, "travel"), _rule("b", 5, None), cards=("a", "b"))
    wallet = UserWallet(card_ids=["a", "b"], prior_pool_usage_points={"a:travel": 5_000})

    assert _solve(_trip(_line()), UserWallet(card_ids=["a", "b"]), kb).assignments[0].card_id == "a"
    moved = _solve(_trip(_line()), wallet, kb)
    assert moved.assignments[0].card_id == "b"
    assert moved.cap_pools_final == {"a:travel": 0}


def test_the_two_card_and_exact_solvers_also_see_the_used_limit() -> None:
    kb = _kb(_rule("a", 10, 1_000), cards=("a",))
    wallet = UserWallet(card_ids=["a"], prior_pool_usage_points={"a:a-portal": 800})

    simple = optimize(_trip(_line()), wallet, kb, OptimizationPrefs(objective="simplicity"))
    assert simple.assignments[0].points_earned == 280

    exact = optimize_trip(
        _trip(_line()),
        wallet,
        kb,
        gamma=1,
        point_values={"a": PointFloor("a", 1_000_000, 1_000_000, PROV)},
    )
    assert isinstance(exact, MilestoneSolution)
    assert exact.chosen[0].nominal_minor == 28_000


def test_used_points_cannot_be_negative_or_a_fraction() -> None:
    for bad in (-1, 1.5):
        with pytest.raises(ValidationError):
            UserWallet(card_ids=["a"], prior_pool_usage_points={"a:a-portal": bad})  # type: ignore[dict-item]


def test_a_booking_fee_on_the_portal_can_make_the_airline_cheaper() -> None:
    kb = _kb(_rule("a", 10, None), cards=("a",))
    both = (PORTAL, DIRECT)

    free = _solve(_trip(_line(channels=both)), UserWallet(card_ids=["a"]), kb)
    fee = _solve(
        _trip(_line(channels=both, surcharge={PORTAL: 95_000})), UserWallet(card_ids=["a"]), kb
    )

    assert free.assignments[0].channel is PORTAL
    # Portal: 1,000 points (Rs 1,000) less a Rs 950 fee is Rs 50. Airline: 100 points, Rs 100.
    assert fee.assignments[0].channel is DIRECT
    assert fee.surcharges_minor == 0


def test_a_booking_fee_is_paid_and_shown() -> None:
    kb = _kb(_rule("a", 10, None), cards=("a",))
    result = _solve(_trip(_line(surcharge={PORTAL: 30_000})), UserWallet(card_ids=["a"]), kb)

    [row] = result.assignments
    assert row.surcharge_minor == 30_000
    assert row.benefit_minor == 100_000 - 30_000
    assert result.surcharges_minor == 30_000
    assert result.cash_outlay_now_minor == 1_000_000 + 30_000
    assert result.effective_cost_minor == 1_000_000 - 100_000 + 30_000
    assert any("Booking fee ₹300" in atom for atom in row.explanation)


def test_without_a_card_the_channel_with_the_smallest_fee_is_used() -> None:
    line = _line(channels=(PORTAL, DIRECT), surcharge={PORTAL: 30_000, DIRECT: 10_000})
    result = _solve(_trip(line), UserWallet(card_ids=[]), _kb(cards=("a",)))

    assert result.assignments[0].channel is DIRECT
    assert result.effective_cost_minor == 1_010_000


def test_the_exact_solver_counts_the_booking_fee() -> None:
    kb = _kb(_rule("a", 10, None), cards=("a",))
    exact = optimize_trip(
        _trip(_line(surcharge={PORTAL: 30_000})),
        UserWallet(card_ids=["a"]),
        kb,
        gamma=1,
        point_values={"a": PointFloor("a", 1_000_000, 1_000_000, PROV)},
    )
    assert isinstance(exact, MilestoneSolution)
    assert exact.chosen[0].nominal_minor == 70_000


def test_a_booking_fee_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        _line(surcharge={PORTAL: -1})


def test_the_audit_adds_up_with_a_booking_fee_and_a_used_limit() -> None:
    kb = _kb(_rule("a", 10, 1_000), _rule("b", 2, None), cards=("a", "b"))
    trip = _trip(_line(surcharge={PORTAL: 5_000}))
    wallet = UserWallet(card_ids=["a", "b"], prior_pool_usage_points={"a:a-portal": 300})
    result = _solve(trip, wallet, kb)

    certificate = build_audit_certificate(trip, wallet, kb, result)
    assert certificate is not None
