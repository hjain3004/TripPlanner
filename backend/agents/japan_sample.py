"""Generate the Japan landing sample from local fixtures and the deterministic kernel.

Run from backend/: .venv/bin/python -m agents.japan_sample
No network, live provider, model, database write, or financial fact activation.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from agents.explainer import _template_explainer, build_final_report
from agents.japan_sample_contract import JapanFactEvidence, JapanSampleContext, JapanSampleStop
from agents.kernel import run_kernel
from agents.models import EstimatorResult, FinalReport
from core.db import SEEDS_DIR, KnowledgeBase
from core.models import (
    Card,
    Channel,
    CostedTrip,
    Offer,
    OptimizationPrefs,
    PointValuation,
    Provenance,
    RewardRule,
    SpendLineItem,
    UserWallet,
)
from core.optimizer.allocate import _on_date_fn, allocate
from core.optimizer.report import build_result
from core.trip_models import DraftItinerary, ItineraryDay, ItineraryItem, RetrievalContext, TripSpec

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "backend/evals/fixtures/japan_landing/input.json"
OUTPUT = ROOT / "frontend/src/lib/japan-sample/report.json"


def _seed_rows(name: str) -> list[dict[str, Any]]:
    data = yaml.safe_load((SEEDS_DIR / name).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"expected seed list: {name}")
    return data


def sample_kb() -> KnowledgeBase:
    return KnowledgeBase.from_models(
        cards=[Card.model_validate(row) for row in _seed_rows("cards.yaml")],
        reward_rules=[RewardRule.model_validate(row) for row in _seed_rows("reward_rules.yaml")],
        offers=[Offer.model_validate(row) for row in _seed_rows("offers.yaml")],
        point_valuations=[
            PointValuation.model_validate(row) for row in _seed_rows("point_valuations.yaml")
        ],
    )


def build_japan_report() -> FinalReport:
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    wallet = UserWallet(card_ids=data["wallet_card_ids"])
    spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="HND",
        start_date=date.fromisoformat(data["start_date"]),
        end_date=date.fromisoformat(data["end_date"]),
        travelers=2,
        style="balanced",
        interests=["culture", "nature", "food"],
        wallet=wallet,
        optimization=OptimizationPrefs(objective=data["objective"]),
    )
    day_items: dict[date, list[ItineraryItem]] = {}
    lines: list[SpendLineItem] = []
    for stop in data["stops"]:
        day = date.fromisoformat(stop["date"])
        day_items.setdefault(day, []).append(ItineraryItem(poi_id=stop["id"], name=stop["title"]))
        pay = stop["payment"]
        if pay is not None:
            lines.append(
                SpendLineItem(
                    id=pay["id"],
                    label=pay["label"],
                    category=pay["category"],
                    amount_minor=pay["amount_minor"],
                    currency=data["currency"],
                    available_channels=pay["channels"],
                )
            )
    itinerary = DraftItinerary(
        hotel_area_id="illustrative-tokyo",
        days=[ItineraryDay(date=day, items=items) for day, items in sorted(day_items.items())],
        notes=["Illustrative itinerary and prices; locations are not bookable recommendations."],
    )
    trip = CostedTrip(
        id="japan-landing-demo",
        origin="DEL",
        destination="HND",
        home_currency=data["currency"],
        booking_date=date.fromisoformat(data["booking_date"]),
        trip_start_date=spec.start_date,
        lines=lines,
    )
    estimate = EstimatorResult(
        costed_trip=trip,
        assumptions=[
            "Japan prices are illustrative fixed INR amounts, not live quotes; "
            "flight total covers two travelers.",
            "The stay is one four-night payment; free walking stops are illustrative assumptions.",
            "Card rules and point values are unverified seed placeholders, "
            "not confirmed issuer terms.",
        ],
    )
    kb = sample_kb()
    kernel = run_kernel(spec, estimate, kb, booking_date=trip.booking_date)
    allocation = allocate(kb, trip, wallet, spec.optimization)
    if build_result(kb, trip, wallet, allocation, spec.optimization) != kernel.optimizer_result:
        raise ValueError("evidence allocation differs from the kernel report")
    assignment_map = {a.line.id: a for a in kernel.optimizer_result.assignments}
    if len(assignment_map) != len(lines):
        raise ValueError("duplicate or missing assignment")
    sample_provenance = Provenance(
        source_url=None,
        source_type="manual_curation",
        last_verified=trip.booking_date,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.0,
        notes="Illustrative fixture; date records preparation, not verification.",
    )
    stops = []
    used: set[str] = set()
    on_date = _on_date_fn(trip)
    for item in data["stops"]:
        pay = item["payment"]
        evidence: list[JapanFactEvidence] = []
        included = item.get("included_in")
        line_id = included if included is not None else (None if pay is None else pay["id"])
        state = "included" if included is not None else ("free" if pay is None else "payable")
        if line_id is None:
            evidence.append(
                JapanFactEvidence(
                    kind="sample_price",
                    fact_id=f"fixture:{item['id']}:free",
                    description=(
                        "No charge included for this illustrative walk; not independently verified."
                    ),
                    provenance=sample_provenance,
                )
            )
        if line_id is not None:
            if line_id not in assignment_map or (included is None and line_id in used):
                raise ValueError(f"payment must map exactly once: {line_id}")
            if included is not None and line_id not in used:
                raise ValueError(f"included payment must refer to an earlier stop: {line_id}")
            if included is None:
                used.add(line_id)
            assignment = assignment_map[line_id]
            option = allocation.chosen[line_id]
            evidence.append(
                JapanFactEvidence(
                    kind="sample_price",
                    fact_id=f"fixture:{line_id}",
                    description=(
                        "Included in the earlier illustrative payment; not an additional charge."
                        if included is not None
                        else "Illustrative fixed expense assumption; not a provider quote."
                    ),
                    provenance=sample_provenance,
                )
            )
            if assignment.card_id == "cash_only":
                state = "cash_only"
            else:
                card = kb.card(assignment.card_id)
                evidence.append(
                    JapanFactEvidence(
                        kind="card",
                        fact_id=card.id,
                        description=f"{card.name}: seeded card and base earn terms.",
                        provenance=card.provenance,
                    )
                )
                rules = {rule.id: rule for rule in kb.rules_for_card(card.id)}
                for segment in option.segments:
                    if segment.source == "base":
                        description = (
                            f"Base earn: {card.base_earn.points} points per "
                            f"{card.base_earn.per_amount_minor} minor units."
                        )
                        evidence.append(
                            JapanFactEvidence(
                                kind="earning_rule",
                                fact_id=f"{card.id}:base_earn",
                                description=description,
                                provenance=card.provenance,
                            )
                        )
                    else:
                        rule = rules[segment.source]
                        cap = rule.cap
                        cap_text = (
                            f" Cap: {cap.max_points} points per {cap.period}; "
                            f"shared pool: {cap.shared_cap_group or 'none'}."
                            if cap is not None
                            else ""
                        )
                        evidence.append(
                            JapanFactEvidence(
                                kind="earning_rule",
                                fact_id=rule.id,
                                description=rule.description + cap_text,
                                provenance=rule.provenance,
                            )
                        )
                valuation = kb.best_valuation_obj(card.id)
                if option.points and valuation is not None:
                    evidence.append(
                        JapanFactEvidence(
                            kind="valuation",
                            fact_id=valuation.id,
                            description=(
                                f"{valuation.path.value}: "
                                f"{valuation.value_micro_major_per_point} micro-major "
                                f"{valuation.currency} per point; "
                                f"{valuation.conditions or 'seeded valuation assumption'}"
                            ),
                            provenance=valuation.provenance,
                        )
                    )
                if assignment.channel == Channel.POS_ABROAD:
                    evidence.append(
                        JapanFactEvidence(
                            kind="forex",
                            fact_id=f"{card.id}:forex",
                            description=(
                                f"Seeded forex markup {card.forex_markup_bp} bp; "
                                f"tax {card.forex_markup_tax_bp} bp."
                            ),
                            provenance=card.provenance,
                        )
                    )
                offers = {
                    o.id: o
                    for o in kb.offers_matching(
                        assignment.line.merchant_hint,
                        assignment.channel,
                        assignment.line.category,
                        on_date(assignment.channel),
                    )
                }
                for applied in option.applied:
                    offer = offers[applied.offer_id]
                    evidence.append(
                        JapanFactEvidence(
                            kind="offer",
                            fact_id=offer.id,
                            description=offer.title,
                            provenance=offer.provenance,
                        )
                    )
        stops.append(
            JapanSampleStop(
                stop_id=item["id"],
                date=date.fromisoformat(item["date"]),
                title=item["title"],
                place=item["place"],
                itinerary_poi_id=item["id"],
                payment_line_id=line_id,
                payment_state=state,
                evidence=evidence,
            )
        )
    if used != set(assignment_map):
        raise ValueError("every assignment must belong to exactly one stop")
    report = build_final_report(
        spec,
        itinerary,
        estimate,
        kernel,
        RetrievalContext(pois=[], areas=[], poi_rows=[], area_rows=[]),
        critic_caveats=[],
        explainer=_template_explainer(kernel),
        trace_id="japan-landing-sample-v1",
    )
    report.confidence = min(report.confidence, sample_provenance.confidence)
    report.japan_sample = JapanSampleContext(
        label=data["label"],
        wallet_card_ids=wallet.card_ids,
        optimization_objective=spec.optimization.objective,
        currency=trip.home_currency,
        stops=stops,
    )
    return report


def main() -> None:
    report = build_japan_report()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
