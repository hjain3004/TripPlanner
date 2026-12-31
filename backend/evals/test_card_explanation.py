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


def test_anonymous_brief_and_reply_checks(tmp_path):
    from agents.explainer_brief import (
        CardStory,
        StoryRejected,
        build_explainer_brief,
        render_story,
    )

    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    brief = build_explainer_brief(kernel, kb)
    assert brief is not None
    for card in kb.cards():
        assert card.id not in brief.user_prompt
        assert card.name not in brief.user_prompt
    assert "Singapore" not in brief.user_prompt
    notes = []
    for short, fact in brief.payments.items():
        text = "Use {{card}}."
        if fact.outcome == "gain":
            text += " It gives {{gain}} back."
        elif fact.outcome == "extra_cost":
            text += " Fees cost {{extra_cost}} more than rewards."
        notes.append({"payment": short, "text": text})
    story = CardStory(overview="The trip costs {{cost_after_rewards}}.", payments=notes)
    rendered = render_story(story, brief)
    assert "{{" not in rendered.overview
    assert set(rendered.reasons) == {f.line_id for f in brief.payments.values()}
    for bad, code in [
        ("Use {{unknown}}.", "blank"),
        ("Use {{card}} and save 3.", "number"),
        ("Use {{card}} and save thirty.", "number_word"),
        ("Use {{card}}; guaranteed.", "promise"),
        ("No card.", "card"),
    ]:
        altered = story.model_copy(deep=True)
        altered.payments[0].text = bad
        with pytest.raises(StoryRejected) as exc:
            render_story(altered, brief)
        assert exc.value.reason == code


def test_reply_is_rejected_for_each_guard(tmp_path):
    from dataclasses import replace

    from agents.explainer_brief import CardStory, StoryRejected, build_explainer_brief, render_story

    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    brief = build_explainer_brief(kernel, kb)
    assert brief is not None
    first, facts = next(iter(brief.payments.items()))
    brief = replace(
        brief,
        payments={
            first: replace(
                facts, outcome="extra_cost", values={**facts.values, "extra_cost": "₹42"}
            )
        },
        overall="higher",
        forbidden_names=("SomeBank",),
    )
    valid = {
        "overview": "The cost is {{cost_after_rewards}}.",
        "payments": [{"payment": first, "text": "Use {{card}}. Fees cost {{extra_cost}} more."}],
    }
    bads = [
        ({**valid, "payments": []}, "payments"),
        ({**valid, "payments": [{"payment": first, "text": "Use {{card}} {broken}"}]}, "blank"),
        ({**valid, "overview": "A ٣ percent fee."}, "number"),
        ({**valid, "overview": "A hundred fees."}, "number_word"),
        ({**valid, "overview": "Use SomeBank."}, "name"),
        ({**valid, "overview": "Guaranteed."}, "promise"),
        ({**valid, "payments": [{"payment": first, "text": "Fees are {{extra_cost}}."}]}, "card"),
        ({**valid, "payments": [{"payment": first, "text": "Use {{card}}."}]}, "outcome"),
        ({**valid, "overview": "You save {{cost_after_rewards}}."}, "false_saving"),
    ]
    for bad, reason in bads:
        with pytest.raises(StoryRejected) as caught:
            render_story(CardStory.model_validate(bad), brief)
        assert caught.value.reason == reason
    assert render_story(CardStory.model_validate(valid), brief).reasons


def test_no_priced_payment_means_no_brief(tmp_path):
    from agents.explainer_brief import build_explainer_brief

    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    opt = kernel.optimizer_result.model_copy(update={"assignments": []})
    assert build_explainer_brief(kernel.model_copy(update={"optimizer_result": opt}), kb) is None
