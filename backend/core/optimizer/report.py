"""Assemble the machine-readable OptimizerResult from an allocation (spec 02 §7).

Every user-facing number must be traceable to a field here; the explainer LLM
(M2) may rephrase these atoms but must never recompute them.
"""

from __future__ import annotations

from core.db import KnowledgeBase
from core.models import (
    CostedTrip,
    LineAssignment,
    OptimizationPrefs,
    OptimizerResult,
    RunnerUp,
    SpendLineItem,
    UserWallet,
)
from core.optimizer.allocate import AllocationResult, Option
from core.optimizer.money import savings_pct_bp
from core.optimizer.wording import card_name, format_amount, redemption, where


def _explanation(line: SpendLineItem, opt: Option) -> list[str]:
    def fmt(minor: int) -> str:
        return format_amount(minor, line.currency, drop_inr_paise=True)

    atoms: list[str] = []
    for applied in opt.applied:
        atoms.append(
            f"Applied offer {applied.offer_id} ({applied.stacking_class}): "
            f"-{fmt(applied.discount_minor)} on running amount"
        )
    if opt.discount_minor:
        atoms.append(
            f"Points base reduced to {fmt(opt.post_amount_minor)} after instant discount"
        )
    for seg in opt.segments:
        atoms.append(f"{seg.description}: +{seg.points} pts on {fmt(seg.amount_minor)}")
    if opt.points_value_minor:
        atoms.append(
            f"{opt.points} pts valued at {fmt(opt.points_value_minor)} "
            f"(assumes this use: {redemption(opt.assumed_redemption)})"
        )
    if opt.forex_fee_minor:
        atoms.append(
            f"Forex fee {fmt(opt.forex_fee_minor)} on {fmt(opt.post_amount_minor)} "
            f"(paid abroad)"
        )
    if opt.surcharge_minor:
        atoms.append(f"Booking fee {fmt(opt.surcharge_minor)} {where(opt.channel)}")
    atoms.extend(opt.expired_notes)
    return atoms


def _runner_up(
    kb: KnowledgeBase, chosen: Option, runner: Option | None, currency: str
) -> RunnerUp | None:
    if runner is None:
        return None

    def fmt(minor: int) -> str:
        return format_amount(minor, currency, drop_inr_paise=True)

    delta = chosen.benefit_minor - runner.benefit_minor
    runner_name = card_name(kb.card(runner.card_id)) if kb.has_card(runner.card_id) else "No card"
    return RunnerUp(
        card_id=runner.card_id,
        channel=runner.channel,
        benefit_minor=runner.benefit_minor,
        delta_minor=delta,
        summary=(
            f"{runner_name} {where(runner.channel)} "
            f"(worth {fmt(runner.benefit_minor)}, {fmt(delta)} less than the chosen option)"
        ),
    )


def _assignment(
    kb: KnowledgeBase, line: SpendLineItem, opt: Option, runner: Option | None
) -> LineAssignment:
    return LineAssignment(
        line=line,
        card_id=opt.card_id,
        channel=opt.channel,
        offers_applied=opt.applied,
        points_earned=opt.points,
        points_value_minor=opt.points_value_minor,
        assumed_redemption=opt.assumed_redemption,
        forex_fee_minor=opt.forex_fee_minor,
        surcharge_minor=opt.surcharge_minor,
        benefit_minor=opt.benefit_minor,
        explanation=_explanation(line, opt),
        provenance_flags=opt.provenance_flags,
        runner_up=_runner_up(kb, opt, runner, line.currency),
    )


def build_result(
    kb: KnowledgeBase,
    trip: CostedTrip,
    wallet: UserWallet,
    alloc: AllocationResult,
    prefs: OptimizationPrefs,
) -> OptimizerResult:
    trip.require_one_currency()
    assignments: list[LineAssignment] = []
    for line in alloc.lines:
        opt = alloc.chosen[line.id]
        assignments.append(_assignment(kb, line, opt, alloc.runner_ups.get(line.id)))

    gross = sum(line.amount_minor for line in alloc.lines)
    discounts = sum(alloc.chosen[line.id].discount_minor for line in alloc.lines)
    rewards_value = sum(alloc.chosen[line.id].points_value_minor for line in alloc.lines)
    forex_fees = sum(alloc.chosen[line.id].forex_fee_minor for line in alloc.lines)
    surcharges = sum(alloc.chosen[line.id].surcharge_minor for line in alloc.lines)
    effective = gross - discounts - rewards_value + forex_fees + surcharges
    cash_now = gross - discounts + forex_fees + surcharges
    deferred = rewards_value
    savings = gross - effective
    pools_final = {key: alloc.pool_balances.get(key, 0) for key in alloc.pool_keys}

    confidences = [alloc.chosen[line.id].min_confidence for line in alloc.lines]
    confidence = min(confidences) if confidences else 1.0

    assumptions = _assumptions(assignments) + _used_limits(wallet, alloc.pool_keys)

    return OptimizerResult(
        assignments=assignments,
        gross_minor=gross,
        discounts_minor=discounts,
        rewards_value_minor=rewards_value,
        forex_fees_minor=forex_fees,
        surcharges_minor=surcharges,
        effective_cost_minor=effective,
        cash_outlay_now_minor=cash_now,
        deferred_value_minor=deferred,
        savings_pct_bp=savings_pct_bp(savings, gross),
        cap_pools_final=pools_final,
        assumptions=assumptions,
        confidence=confidence,
    )


def _used_limits(wallet: UserWallet, pool_keys: list[str]) -> list[str]:
    counted = [
        f"{key} ({wallet.prior_pool_usage_points[key]:,} points)"
        for key in pool_keys
        if wallet.prior_pool_usage_points.get(key)
    ]
    if not counted:
        return []
    names = ", ".join(counted)
    return [f"Reward limits already partly used this period were counted: {names}."]


def _assumptions(assignments: list[LineAssignment]) -> list[str]:
    if assignments and all(a.card_id == "cash_only" for a in assignments):
        return [
            "No valid cards were available, so every amount is shown without card rewards, "
            "offers or card fees."
        ]
    out = [
        "Points are valued at the best use on record for each card.",
        "Monthly reward limits assume that you make all the bookings in one card statement period.",
        "Foreign currency fees, with the tax on them, are counted only for payments made abroad. "
        "When you pay abroad, choose to be charged in the local currency.",
        "Annual fees of the cards you already hold are not counted.",
    ]
    paths = sorted({redemption(a.assumed_redemption) for a in assignments if a.points_earned})
    if paths:
        out.append("The value of the points assumes these uses: " + ", ".join(paths) + ".")
    return out
