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


def test_two_call_explainer_uses_one_checked_story(tmp_path):
    from agents.explainer import run_explainer
    from agents.models import RetrievalContext
    from evals.test_two_call_planning import RecordingClient

    kb, spec, itinerary, estimate, kernel = _artifacts(tmp_path)
    # Discover the anonymous ids without sending a model request.
    from agents.explainer_brief import build_explainer_brief

    brief = build_explainer_brief(kernel, kb)
    assert brief is not None
    notes = []
    for short, fact in brief.payments.items():
        text = "Use {{card}}."
        if fact.outcome == "gain":
            text += " It gives back {{gain}}."
        elif fact.outcome == "extra_cost":
            text += " Fees cost {{extra_cost}} more than rewards."
        notes.append({"payment": short, "text": text})
    client = RecordingClient(
        {"explainer": [{"overview": "The total is {{cost_after_rewards}}.", "payments": notes}]}
    )
    report = run_explainer(
        spec,
        itinerary,
        estimate,
        kernel,
        RetrievalContext(pois=[], areas=[], poi_rows=[], area_rows=[]),
        critic_caveats=[],
        trace_id="test",
        llm=client,
        kb=kb,
        two_call=True,
    )
    assert dict(client.invocations) == {"explainer": 1}
    assert report.payment_overview.startswith("The total is")
    assert any(row.why.startswith("Use ") for row in report.payment_strategy)
    assert "Singapore" not in client.sent_to("explainer")


def test_two_call_bad_story_does_not_retry(tmp_path):
    from agents.explainer import run_explainer
    from agents.models import RetrievalContext
    from evals.test_two_call_planning import RecordingClient

    kb, spec, itinerary, estimate, kernel = _artifacts(tmp_path)
    client = RecordingClient({"explainer": [{"overview": "A 123 price.", "payments": []}]})
    report = run_explainer(
        spec,
        itinerary,
        estimate,
        kernel,
        RetrievalContext(pois=[], areas=[], poi_rows=[], area_rows=[]),
        critic_caveats=[],
        trace_id="test",
        llm=client,
        kb=kb,
        two_call=True,
    )
    assert dict(client.invocations) == {"explainer": 1}
    assert (
        report.caveats.count("The AI card notes were not available, so fixed rules wrote them.")
        == 1
    )


def test_card_story_server_error_never_dispatches_twice(tmp_path, monkeypatch):
    import httpx

    from agents.claude_client import AnthropicMessagesClient
    from agents.explainer import run_explainer
    from agents.llm_budget import LLMSpendLedger, SpendCaps
    from agents.llm_factory import ThreadingDispatchGate
    from agents.models import RetrievalContext

    kb, spec, itinerary, estimate, kernel = _artifacts(tmp_path)
    requests = []

    def server(request):
        requests.append(request)
        return httpx.Response(503, json={"error": {"message": "unavailable"}})

    monkeypatch.setattr("agents.claude_client.time.sleep", lambda _: None)
    client = AnthropicMessagesClient(
        model="claude-haiku-5-5",
        ledger=LLMSpendLedger(
            tmp_path / "ledger.sqlite", SpendCaps(1000000, 5000000, 20000000, 50000000, 10)
        ),
        gate=ThreadingDispatchGate(),
        plan_id="plan",
        user_id="user",
        api_key="synthetic-test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(server)),
        refusal_fallback_model="claude-sonnet-5-6",
    )
    report = run_explainer(
        spec,
        itinerary,
        estimate,
        kernel,
        RetrievalContext(pois=[], areas=[], poi_rows=[], area_rows=[]),
        critic_caveats=[],
        trace_id="test",
        llm=client,
        kb=kb,
        two_call=True,
    )
    assert len(requests) == 1
    assert b'"fallbacks"' not in requests[0].content
    assert "The AI card notes were not available, so fixed rules wrote them." in report.caveats


@pytest.mark.parametrize("mode", ["unpriced", "cash_only"])
def test_two_call_without_a_card_and_price_never_calls_model(tmp_path, mode):
    from agents.explainer import run_explainer
    from agents.models import RetrievalContext
    from evals.test_two_call_planning import RecordingClient

    kb, spec, itinerary, estimate, kernel = _artifacts(tmp_path)
    rows = []
    for assignment in kernel.optimizer_result.assignments:
        if mode == "unpriced":
            line = assignment.line.model_copy(update={"amount_minor": 0})
            rows.append(assignment.model_copy(update={"line": line}))
        else:
            rows.append(assignment.model_copy(update={"card_id": "cash_only"}))
    opt = kernel.optimizer_result.model_copy(update={"assignments": rows})
    kernel = kernel.model_copy(update={"optimizer_result": opt})
    client = RecordingClient({})
    report = run_explainer(
        spec,
        itinerary,
        estimate,
        kernel,
        RetrievalContext(pois=[], areas=[], poi_rows=[], area_rows=[]),
        critic_caveats=[],
        trace_id="test",
        llm=client,
        kb=kb,
        two_call=True,
    )
    assert not client.invocations
    assert "The AI card notes were not available, so fixed rules wrote them." not in report.caveats
    assert all(not row.why for row in report.payment_strategy)


def test_card_story_free_tier_does_not_retry_or_switch_models(monkeypatch):
    import urllib.error
    import urllib.request

    from agents.explainer_brief import CardStory
    from agents.llm import HostedFreeTier, LLMCallError

    monkeypatch.setenv("TRIPWISE_LLM_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("TRIPWISE_LLM_MODELS", "fake-primary,fake-fallback")
    monkeypatch.setenv("TRIPWISE_LLM_API_KEY", "synthetic")
    calls = []

    def unavailable(request, timeout):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, 429, "rate limited", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", unavailable)
    client = HostedFreeTier(max_retries=2)
    with pytest.raises(LLMCallError):
        client.complete_json(node="explainer", system="system", user="prompt", schema=CardStory)
    assert len(calls) == 1


def test_same_card_runner_up_is_not_mentioned(example):
    kb, assignment = example
    runner = RunnerUp(
        card_id=assignment.card_id,
        channel=assignment.channel,
        benefit_minor=0,
        delta_minor=100,
        summary="",
    )
    chosen = assignment.model_copy(update={"runner_up": runner})
    assert "would" not in payment_reason(chosen, kb)


def test_only_the_largest_twelve_are_sent(tmp_path):
    from agents.explainer_brief import build_explainer_brief

    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    assignment = next(a for a in kernel.optimizer_result.assignments if a.line.amount_minor > 0)
    copies = [
        assignment.model_copy(
            update={
                "line": assignment.line.model_copy(update={"id": f"{assignment.line.id}-{i:02}"})
            }
        )
        for i in range(14)
    ]
    opt = kernel.optimizer_result.model_copy(update={"assignments": copies})
    brief = build_explainer_brief(kernel.model_copy(update={"optimizer_result": opt}), kb)
    assert brief is not None
    assert len(brief.payments) == 12
    assert [f.line_id for f in brief.payments.values()] == [a.line.id for a in copies[:12]]


def test_prompt_blanks_are_from_payment_facts(tmp_path):
    import re
    from pathlib import Path

    from agents.explainer_brief import build_explainer_brief

    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    base = kernel.optimizer_result.assignments[0]
    cost = base.model_copy(
        update={
            "benefit_minor": -4200,
            "line": base.line.model_copy(update={"id": "poi:sg-hawker-maxwell"}),
        }
    )
    opt = kernel.optimizer_result.model_copy(
        update={"assignments": [*kernel.optimizer_result.assignments, cost]}
    )
    brief = build_explainer_brief(kernel.model_copy(update={"optimizer_result": opt}), kb)
    assert brief is not None
    prompt = (Path(__file__).parents[1] / "agents/prompts/explainer.v1.md").read_text()
    allowed = set().union(*(fact.values.keys() for fact in brief.payments.values()))
    assert set(re.findall(r"\{\{([a-z_]+)\}\}", prompt)) <= allowed


def test_one_and_two_are_ordinary_words(tmp_path):
    from agents.explainer_brief import CardStory, build_explainer_brief, render_story

    kb, _spec, _itinerary, _estimate, kernel = _artifacts(tmp_path)
    brief = build_explainer_brief(kernel, kb)
    assert brief is not None
    notes = []
    for short, fact in brief.payments.items():
        text = "Use {{card}}."
        if fact.outcome == "gain":
            text += " It gives back {{gain}}."
        elif fact.outcome == "extra_cost":
            text += " Fees cost {{extra_cost}} more than rewards."
        notes.append({"payment": short, "text": text})
    story = CardStory(
        overview="One option works for two people. Total: {{cost_after_rewards}}.", payments=notes
    )
    assert "One option works for two people" in render_story(story, brief).overview
