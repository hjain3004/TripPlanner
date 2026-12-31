"""Deterministic facts and wording for a payment's card choice."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from core.currency import minor_units_per_major
from core.db import KnowledgeBase
from core.models import LineAssignment
from core.optimizer.wording import card_name, where, whole_amount

Outcome = Literal["gain", "extra_cost", "even"]


@dataclass(frozen=True)
class PaymentFacts:
    line_id: str
    category: str
    card_id: str
    runner_up_card_id: str | None
    outcome: Outcome
    runner_up_outcome: Outcome | None
    tie: bool
    has_offer: bool
    values: dict[str, str]


def _outcome(minor: int, currency: str) -> Outcome:
    if abs(minor) // minor_units_per_major(currency) == 0:
        return "even"
    return "gain" if minor > 0 else "extra_cost"


def payment_facts(assignment: LineAssignment, kb: KnowledgeBase | None) -> PaymentFacts | None:
    line = assignment.line
    if (
        not line.amount_minor
        or assignment.card_id == "cash_only"
        or kb is None
        or not kb.has_card(assignment.card_id)
    ):
        return None
    outcome = _outcome(assignment.benefit_minor, line.currency)
    values = {
        "item": line.label,
        "amount": whole_amount(line.amount_minor, line.currency),
        "card": card_name(kb.card(assignment.card_id)),
        "where": where(assignment.channel),
    }
    if outcome != "even":
        values[outcome] = whole_amount(abs(assignment.benefit_minor), line.currency)
    runner = assignment.runner_up
    runner_id = None
    runner_outcome = None
    tie = False
    if runner is not None and runner.card_id != assignment.card_id and kb.has_card(runner.card_id):
        runner_id = runner.card_id
        runner_outcome = _outcome(runner.benefit_minor, line.currency)
        tie = abs(runner.delta_minor) // minor_units_per_major(line.currency) == 0
        values["runner_up_card"] = card_name(kb.card(runner.card_id))
        if runner_outcome != "even":
            values[f"runner_up_{runner_outcome}"] = whole_amount(
                abs(runner.benefit_minor), line.currency
            )
        if not tie:
            values["difference"] = whole_amount(abs(runner.delta_minor), line.currency)
    return PaymentFacts(
        line.id,
        line.category.value,
        assignment.card_id,
        runner_id,
        outcome,
        runner_outcome,
        tie,
        bool(assignment.offers_applied),
        values,
    )


def payment_reason(assignment: LineAssignment, kb: KnowledgeBase | None) -> str:
    facts = payment_facts(assignment, kb)
    if facts is None:
        return ""
    values = facts.values
    text = f"Use {values['card']} {values['where']}. "
    if facts.outcome == "gain":
        text += f"It gives back about {values['gain']}."
    elif facts.outcome == "extra_cost":
        text += f"Its fees come to about {values['extra_cost']} more than its rewards."
    else:
        text += "Its rewards and fees about cancel out."
    if facts.runner_up_card_id is not None:
        if facts.tie:
            text += f" {values['runner_up_card']} would come out about the same."
        else:
            text += f" {values['runner_up_card']} would leave you about {values['difference']} worse off."
    return text
