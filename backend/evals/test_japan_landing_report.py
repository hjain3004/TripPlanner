"""Offline acceptance for the Japan public report and its evidence joins."""

from __future__ import annotations

import json
from pathlib import Path

from agents.japan_sample import OUTPUT, build_japan_report, sample_kb
from agents.models import FinalReport
from core.optimizer.allocate import allocate


def test_japan_public_artifact_is_reproducible_and_every_stop_is_accounted_for() -> None:
    first = build_japan_report()
    second = build_japan_report()
    expected = first.model_dump_json(indent=2) + "\n"
    assert expected == second.model_dump_json(indent=2) + "\n"
    assert OUTPUT.read_text(encoding="utf-8") == expected
    report = FinalReport.model_validate_json(expected)
    context = report.japan_sample
    assert context is not None
    assert context.currency == report.costed_trip.home_currency == "INR"
    assert context.optimization_objective == "max_savings"
    assert context.wallet_card_ids == report.trip_spec.wallet.card_ids
    assert [s.itinerary_poi_id for s in context.stops] == [
        item.poi_id for day in report.itinerary.days for item in day.items
    ]
    assignments = {a.line.id: a for a in report.optimizer_result.assignments}
    payments = [
        s.payment_line_id
        for s in context.stops
        if s.payment_line_id is not None and s.payment_state != "included"
    ]
    assert len(payments) == len(set(payments))
    assert set(payments) == set(assignments)
    assert payments.count("japan:stay") == 1
    returned = next(s for s in context.stops if s.stop_id == "japan-return")
    assert returned.payment_state == "included" and returned.payment_line_id == "japan:flight"
    assert {s.stop_id for s in context.stops if s.payment_state == "free"} == {
        "kawaguchiko-lakeshore",
        "tokyo-final-walk",
    }
    assert report.optimizer_result.rewards_value_minor == sum(
        a.points_value_minor for a in assignments.values()
    )
    assert report.optimizer_result.rewards_value_minor == 1_526_500
    assert report.budget_totals.rewards_value_minor == report.optimizer_result.rewards_value_minor


def test_payment_evidence_matches_the_winning_kernel_decision() -> None:
    report = build_japan_report()
    assert report.japan_sample is not None
    kb = sample_kb()
    allocation = allocate(
        kb, report.costed_trip, report.trip_spec.wallet, report.trip_spec.optimization
    )
    assignments = {a.line.id: a for a in report.optimizer_result.assignments}
    rows = {row.line_id: row for row in report.payment_strategy}
    for stop in report.japan_sample.stops:
        if stop.payment_line_id is None:
            assert stop.payment_state == "free"
            assert any(
                e.kind == "sample_price" and e.provenance.needs_verification for e in stop.evidence
            )
            continue
        assignment = assignments[stop.payment_line_id]
        option = allocation.chosen[stop.payment_line_id]
        row = rows[stop.payment_line_id]
        assert (row.card_id, row.channel) == (assignment.card_id, assignment.channel.value)
        assert (option.points, option.points_value_minor, option.benefit_minor) == (
            assignment.points_earned,
            assignment.points_value_minor,
            assignment.benefit_minor,
        )
        evidence = {(e.kind, e.fact_id): e for e in stop.evidence}
        assert evidence[
            ("sample_price", f"fixture:{stop.payment_line_id}")
        ].provenance.needs_verification
        card = kb.card(assignment.card_id)
        assert evidence[("card", card.id)].provenance == card.provenance
        for segment in option.segments:
            fact_id = f"{card.id}:base_earn" if segment.source == "base" else segment.source
            source = (
                card.provenance
                if segment.source == "base"
                else next(
                    rule.provenance
                    for rule in kb.rules_for_card(card.id)
                    if rule.id == segment.source
                )
            )
            assert evidence[("earning_rule", fact_id)].provenance == source
        valuation = kb.best_valuation_obj(card.id)
        if option.points:
            assert valuation is not None
            assert evidence[("valuation", valuation.id)].provenance == valuation.provenance
        assert all(e.provenance.needs_verification for e in stop.evidence)
    stay = next(s for s in report.japan_sample.stops if s.stop_id == "tokyo-stay")
    assert any(e.fact_id == "infinia-portal" and "400000" in e.description for e in stay.evidence)
    assert json.loads(Path(OUTPUT).read_text())["japan_sample"]["label"].startswith("Illustrative")
