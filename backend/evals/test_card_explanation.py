from __future__ import annotations

import pytest

from agents.explainer import _payment_rows
from agents.explainer_brief import payment_facts, payment_reason
from core.models import RunnerUp
from evals.test_m2_reporting import _artifacts


@pytest.fixture
def example(tmp_path):
    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    assignment = next(a for a in kernel.optimizer_result.assignments if a.line.amount_minor > 0)
    return kb, assignment


def test_gain_names_the_card_and_amount(example):
    kb, assignment = example
    chosen = assignment.model_copy(update={"benefit_minor": 410_000, "runner_up": None})
    assert "gives back about ₹4,100" in payment_reason(chosen, kb)


def test_fees_above_rewards_are_called_a_cost(example):
    kb, assignment = example
    chosen = assignment.model_copy(update={"benefit_minor": -4200, "runner_up": None})
    reason = payment_reason(chosen, kb)
    assert "₹42 more than its rewards" in reason
    assert "gives back" not in reason


def test_runner_up_and_tie(example):
    kb, assignment = example
    other = next(card for card in ("axis-atlas", "hdfc-infinia") if card != assignment.card_id)
    runner = RunnerUp(
        card_id=other, channel=assignment.channel, benefit_minor=0, delta_minor=96000, summary=""
    )
    chosen = assignment.model_copy(update={"runner_up": runner})
    assert "₹960 worse off" in payment_reason(chosen, kb)
    tied = chosen.model_copy(update={"runner_up": runner.model_copy(update={"delta_minor": 0})})
    assert "about the same" in payment_reason(tied, kb)


def test_less_than_one_rupee_is_even(example):
    kb, assignment = example
    chosen = assignment.model_copy(update={"benefit_minor": -40, "runner_up": None})
    assert "about cancel out" in payment_reason(chosen, kb)
    assert "₹0" not in payment_reason(chosen, kb)


def test_unpriced_missing_card_or_kb_has_no_reason(example):
    kb, assignment = example
    assert payment_reason(assignment, None) == ""
    assert payment_reason(assignment.model_copy(update={"card_id": "cash_only"}), kb) == ""
    zero = assignment.model_copy(
        update={"line": assignment.line.model_copy(update={"amount_minor": 0})}
    )
    assert payment_facts(zero, kb) is None
    assert payment_reason(zero, kb) == ""


def test_rows_carry_the_reason(example):
    kb, assignment = example
    assert _payment_rows([assignment], kb)[0].why == payment_reason(assignment, kb)
