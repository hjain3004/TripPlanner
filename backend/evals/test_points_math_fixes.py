"""Regressions for shared bonus caps, non-two-decimal point valuation, and currency prose."""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from core.db import KnowledgeBase
from core.models import (
    Card,
    Channel,
    CostedTrip,
    EarnRate,
    Offer,
    OfferKind,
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
from core.optimizer.milestones import SpendMilestone
from core.optimizer.milp_solver import PointFloor, optimize_trip
from core.optimizer.money import points_value_minor
from core.optimizer.rules import earn_schedule, pool_key

PROV = Provenance(
    source_url="https://example.invalid/pure-math-test",
    source_type="manual_curation",
    last_verified=date(2026, 12, 30),
    verified_by="test",
    needs_verification=False,
    confidence=1.0,
)


def _rule(
    rule_id: str,
    points: int,
    per_amount_minor: int,
    *,
    group: str | None = "g1",
    max_points: int = 50,
    card_id: str = "c1",
) -> RewardRule:
    cap = (
        RewardCap(max_points=max_points, period="calendar_month", shared_cap_group=group)
        if group
        else None
    )
    return RewardRule(
        id=rule_id,
        card_id=card_id,
        description=rule_id,
        earn=EarnRate(points=points, per_amount_minor=per_amount_minor, currency="INR"),
        categories=[SpendCategory.DINING],
        cap=cap,
        provenance=PROV,
    )


def test_shared_bonus_limit_not_double_counted_on_single_line() -> None:
    """Hand-worked: Rs 20 dining (2000 paise), base 1/Rs1, r1 5/Rs1, r2 3/Rs1, shared max=50.

    r1 draws 50 pts (covers Rs 10 = 1000 paise), exhausting pool g1 (0 left).
    r2 sees 0 left -> draws 0 pts, consumes 0 paise.
    Base earns 10 pts on the remaining Rs 10 = 1000 paise.
    Total: 50 + 0 + 10 = 60 pts, pool_draws['c1:g1'] == 50.
    """
    base = EarnRate(points=1, per_amount_minor=100, currency="INR")
    r1 = _rule("r1", 5, 100, group="g1", max_points=50)
    r2 = _rule("r2", 3, 100, group="g1", max_points=50)
    res = earn_schedule(2000, [r1, r2], base, {})
    assert res.total_points == 60
    assert res.pool_draws == {"c1:g1": 50}


@settings(max_examples=100, deadline=None)
@given(
    amount=st.integers(min_value=0, max_value=50_000),
    max_pts=st.integers(min_value=0, max_value=200),
    n_rules=st.integers(min_value=1, max_value=5),
    pts_list=st.lists(st.integers(min_value=1, max_value=20), min_size=5, max_size=5),
    per_list=st.lists(st.integers(min_value=50, max_value=500), min_size=5, max_size=5),
    prior_left=st.one_of(st.none(), st.integers(min_value=0, max_value=200)),
)
def test_shared_bonus_limit_never_exceeds_pool_capacity(
    amount: int,
    max_pts: int,
    n_rules: int,
    pts_list: list[int],
    per_list: list[int],
    prior_left: int | None,
) -> None:
    rules = [
        _rule(f"r{i}", pts_list[i], per_list[i], group="g1", max_points=max_pts)
        for i in range(n_rules)
    ]
    rules.sort(key=lambda r: (-(r.earn.points / r.earn.per_amount_minor), r.id))
    balances = {} if prior_left is None else {"c1:g1": prior_left}
    allowed = max_pts if prior_left is None else prior_left
    base = EarnRate(points=1, per_amount_minor=100, currency="INR")
    res = earn_schedule(amount, rules, base, balances)
    key = pool_key(rules[0])
    assert key is not None
    assert res.pool_draws.get(key, 0) <= allowed


@pytest.mark.parametrize(
    ("points", "value_micro", "currency", "expected"),
    [
        (2, 500_000, "JPY", 1),        # 2 * 0.5 JPY = 1 JPY
        (2, 250_000, "KWD", 500),      # 2 * 0.250 KWD = 500 fils
        (2, 500_000, "INR", 100),      # 2 * 0.50 INR = 100 paise (unchanged)
        (2, 500_000, "USD", 100),      # 2 * 0.50 USD = 100 cents (unchanged)
    ],
)
def test_points_value_minor_respects_currency_decimals(
    points: int, value_micro: int, currency: str, expected: int
) -> None:
    assert points_value_minor(points, value_micro, currency) == expected


def _single_line_kb(currency: str, value_micro: int, *, per_amount: int = 1) -> KnowledgeBase:
    card = Card(
        id="c1",
        issuer="Bank",
        name="Card",
        network="visa",
        country="IN",
        fee_currency=currency,
        annual_fee_minor=0,
        forex_markup_bp=0,
        forex_markup_tax_bp=0,
        base_earn=EarnRate(points=2, per_amount_minor=per_amount, currency=currency),
        provenance=PROV,
    )
    val = PointValuation(
        id="v1",
        card_id="c1",
        path=RedemptionPath.CASHBACK,
        value_micro_major_per_point=value_micro,
        currency=currency,
        provenance=PROV,
    )
    return KnowledgeBase.from_models(
        cards=[card], reward_rules=[], offers=[], point_valuations=[val]
    )


def test_milp_solver_respects_jpy_and_kwd_decimals() -> None:
    # JPY: spend 1 JPY -> 2 pts @ 0.5 JPY/pt = 1 JPY (not 100 JPY)
    kb_jpy = _single_line_kb("JPY", 500_000, per_amount=1)
    trip_jpy = CostedTrip(
        home_currency="JPY",
        booking_date=date(2026, 12, 30),
        trip_start_date=date(2027, 2, 1),
        lines=[
            SpendLineItem(
                id="l1",
                label="Coffee",
                category=SpendCategory.DINING,
                currency="JPY",
                amount_minor=1,
                available_channels=[Channel.POS_DOMESTIC],
            )
        ],
    )
    ms_jpy = SpendMilestone(
        card_id="c1",
        threshold_minor=1,
        bonus_points=2,
        eligible_categories=(SpendCategory.DINING,),
        period_type="monthly",
        provenance=PROV,
    )
    pf_jpy = {"c1": PointFloor("JPY", 500_000, 500_000, PROV)}
    sol_jpy = optimize_trip(
        trip_jpy, UserWallet(card_ids=["c1"]), kb_jpy, (ms_jpy,), gamma=1, point_values=pf_jpy
    )
    assert sol_jpy.chosen[0].nominal_minor == 1  # type: ignore[union-attr]
    # 1 JPY earned + 1 JPY bonus = 2 JPY * SCALE (100_000)
    assert sol_jpy.objective_scaled == 2 * 100_000  # type: ignore[union-attr]

    # KWD: spend 1000 fils -> 2 pts @ 0.250 KWD/pt = 500 fils (not 50 fils)
    kb_kwd = _single_line_kb("KWD", 250_000, per_amount=1000)
    trip_kwd = CostedTrip(
        home_currency="KWD",
        booking_date=date(2026, 12, 30),
        trip_start_date=date(2027, 2, 1),
        lines=[
            SpendLineItem(
                id="l1",
                label="Meal",
                category=SpendCategory.DINING,
                currency="KWD",
                amount_minor=1000,
                available_channels=[Channel.POS_DOMESTIC],
            )
        ],
    )
    ms_kwd = SpendMilestone(
        card_id="c1",
        threshold_minor=1000,
        bonus_points=2,
        eligible_categories=(SpendCategory.DINING,),
        period_type="monthly",
        provenance=PROV,
    )
    pf_kwd = {"c1": PointFloor("KWD", 250_000, 250_000, PROV)}
    sol_kwd = optimize_trip(
        trip_kwd, UserWallet(card_ids=["c1"]), kb_kwd, (ms_kwd,), gamma=1, point_values=pf_kwd
    )
    assert sol_kwd.chosen[0].nominal_minor == 500  # type: ignore[union-attr]
    assert sol_kwd.objective_scaled == 1000 * 100_000  # type: ignore[union-attr]


def test_explanations_format_non_inr_currency_without_rupee_symbol() -> None:
    card = Card(
        id="c1",
        issuer="Bank",
        name="Card",
        network="visa",
        country="IN",
        fee_currency="JPY",
        annual_fee_minor=0,
        forex_markup_bp=200,
        forex_markup_tax_bp=0,
        base_earn=EarnRate(points=1, per_amount_minor=100, currency="JPY"),
        provenance=PROV,
    )
    offer = Offer(
        id="o1",
        title="Flat 500 JPY",
        kind=OfferKind.INSTANT_DISCOUNT,
        merchant="Hotel",
        card_ids=["c1"],
        channels=[Channel.DIRECT_HOTEL],
        categories=[SpendCategory.HOTELS],
        discount_flat_minor=500,
        currency="JPY",
        valid_to=date(2027, 12, 31),
        stacking_class="bank_offer",
        provenance=PROV,
    )
    val = PointValuation(
        id="v1",
        card_id="c1",
        path=RedemptionPath.CASHBACK,
        value_micro_major_per_point=1_000_000,
        currency="JPY",
        provenance=PROV,
    )
    kb = KnowledgeBase.from_models(
        cards=[card], reward_rules=[], offers=[offer], point_valuations=[val]
    )
    trip = CostedTrip(
        home_currency="JPY",
        booking_date=date(2026, 12, 30),
        trip_start_date=date(2027, 2, 1),
        lines=[
            SpendLineItem(
                id="h1",
                label="Hotel",
                merchant="Hotel",
                category=SpendCategory.HOTELS,
                currency="JPY",
                amount_minor=5000,
                available_channels=[Channel.DIRECT_HOTEL],
                channel_surcharge_minor={Channel.DIRECT_HOTEL: 100},
            )
        ],
    )
    res = optimize(trip, UserWallet(card_ids=["c1"]), kb)
    text = "\n".join(res.assignments[0].explanation)
    assert "₹" not in text
    assert "JPY" in text
