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
from core.optimizer.allocate import AllocationResult, OnDateFn, Option, _on_date_fn
from core.optimizer.money import savings_pct_bp
from core.optimizer.rules import expired_candidates, matching_rules


def _rupees(minor: int) -> str:
    return f"₹{minor // 100:,}"


def _explanation(line: SpendLineItem, opt: Option) -> list[str]:
    atoms: list[str] = []
    for applied in opt.applied:
        atoms.append(
            f"Applied offer {applied.offer_id} ({applied.stacking_class}): "
            f"-{_rupees(applied.discount_minor)} on running amount"
        )
    if opt.discount_minor:
        atoms.append(
            f"Points base reduced to {_rupees(opt.post_amount_minor)} after instant discount"
        )
    for seg in opt.segments:
        atoms.append(f"{seg.description}: +{seg.points} pts on {_rupees(seg.amount_minor)}")
    if opt.points_value_minor:
        atoms.append(
            f"{opt.points} pts valued at {_rupees(opt.points_value_minor)} "
            f"(assumes redemption via {opt.assumed_redemption.value})"
        )
    if opt.forex_fee_minor:
        atoms.append(
            f"Forex fee {_rupees(opt.forex_fee_minor)} on {_rupees(opt.post_amount_minor)} "
            f"(POS abroad)"
        )
    atoms.extend(opt.notes)
    return atoms


def _expired_rule_notes(
    kb: KnowledgeBase, line: SpendLineItem, wallet: UserWallet, on_date_fn: OnDateFn
) -> list[str]:
    """Name every rule on the traveler's cards that ended too early for this line (spec 02 §9.7).

    Covers the whole wallet, not just the chosen card: when an expiry moves the payment to a
    different card, the chosen card has nothing expired on it to explain the change.
    """
    notes: dict[str, str] = {}
    for card_id in wallet.card_ids:
        if not kb.has_card(card_id):
            continue
        card = kb.card(card_id)
        dated = [(channel, on_date_fn(channel)) for channel in line.available_channels]
        # In-person and online payments are dated differently, so a rule can be over for one
        # channel and still count on another. That rule is not expired for this line.
        usable = {r.id for ch, day in dated for r in matching_rules(kb, line, card, ch, day)}
        for channel, day in dated:
            for rule in expired_candidates(kb, line, card, channel, day):
                if rule.id not in usable:
                    notes[rule.id] = (
                        f"Not counted for {card.name}: {rule.description} (expired {rule.valid_to})"
                    )
    return list(notes.values())


def _runner_up(chosen: Option, runner: Option | None) -> RunnerUp | None:
    if runner is None:
        return None
    delta = chosen.benefit_minor - runner.benefit_minor
    return RunnerUp(
        card_id=runner.card_id,
        channel=runner.channel,
        benefit_minor=runner.benefit_minor,
        delta_minor=delta,
        summary=(
            f"{runner.card_id} via {runner.channel.value} "
            f"(benefit {_rupees(runner.benefit_minor)}, -{_rupees(delta)} vs chosen)"
        ),
    )


def _assignment(
    line: SpendLineItem, opt: Option, runner: Option | None, expired_notes: list[str]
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
        benefit_minor=opt.benefit_minor,
        explanation=_explanation(line, opt) + expired_notes,
        provenance_flags=opt.provenance_flags,
        runner_up=_runner_up(opt, runner),
    )


def build_result(
    kb: KnowledgeBase,
    trip: CostedTrip,
    wallet: UserWallet,
    alloc: AllocationResult,
    prefs: OptimizationPrefs,
) -> OptimizerResult:
    assignments: list[LineAssignment] = []
    on_date_fn = _on_date_fn(trip)
    for line in alloc.lines:
        opt = alloc.chosen[line.id]
        expired = _expired_rule_notes(kb, line, wallet, on_date_fn)
        assignments.append(_assignment(line, opt, alloc.runner_ups.get(line.id), expired))

    gross = sum(line.amount_minor for line in alloc.lines)
    discounts = sum(alloc.chosen[line.id].discount_minor for line in alloc.lines)
    rewards_value = sum(alloc.chosen[line.id].points_value_minor for line in alloc.lines)
    forex_fees = sum(alloc.chosen[line.id].forex_fee_minor for line in alloc.lines)
    effective = gross - discounts - rewards_value + forex_fees
    cash_now = gross - discounts + forex_fees
    deferred = rewards_value
    savings = gross - effective
    pools_final = {key: alloc.pool_balances.get(key, 0) for key in alloc.pool_keys}

    confidences = [alloc.chosen[line.id].min_confidence for line in alloc.lines]
    confidence = min(confidences) if confidences else 1.0

    assumptions = _assumptions(assignments)

    return OptimizerResult(
        assignments=assignments,
        gross_minor=gross,
        discounts_minor=discounts,
        rewards_value_minor=rewards_value,
        forex_fees_minor=forex_fees,
        effective_cost_minor=effective,
        cash_outlay_now_minor=cash_now,
        deferred_value_minor=deferred,
        savings_pct_bp=savings_pct_bp(savings, gross),
        cap_pools_final=pools_final,
        assumptions=assumptions,
        confidence=confidence,
    )


def _assumptions(assignments: list[LineAssignment]) -> list[str]:
    out = [
        "Points valued at each card's best available redemption path (MVP: max valuation).",
        "Cap pools assume one statement cycle covers the booking window.",
        "Forex fee = markup x (1 + GST) applied only to POS-abroad lines; "
        "always choose local currency at POS (DCC out of scope).",
        "Annual fees are treated as sunk for owned cards and excluded from optimization.",
    ]
    paths = sorted({a.assumed_redemption.value for a in assignments})
    if paths:
        out.append("Assumed redemption paths in use: " + ", ".join(paths) + ".")
    if assignments and all(a.card_id == "cash_only" for a in assignments):
        out.append(
            "No valid cards were available in the wallet; budget lines use cash-only "
            "payment with zero card rewards, zero offers, and no inferred card benefits."
        )
    return out
