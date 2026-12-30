"""Score the rule-based planner on the 30 drafted golden trips (Step 2).

Runs completely offline with zero LLM calls and never modifies the planner.
Also verifies that three deliberately bad plans fail the strict checks.

Usage:
    python -m evals.score_golden_trips \
        --catalog-root /path/to/catalogs \
        --output ../reports/golden_trips_baseline.md
"""

from __future__ import annotations

import argparse
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from agents.estimator import estimate_costed_trip
from agents.models import (
    DraftItinerary,
    EstimatorResult,
    ItineraryDay,
    ItineraryItem,
    RetrievalContext,
    TripSpec,
)
from agents.no_model import check_without_model, plan_without_model
from agents.retrieval import default_catalog_root, retrieve_candidates
from core.db import SEEDS_DIR, load_kb, seed_database
from core.models import (
    POI,
    Area,
    Channel,
    CostedTrip,
    Provenance,
    SpendCategory,
    SpendLineItem,
    TimezoneAwareHours,
    UserWallet,
)
from gateway.catalog.activate import active_catalog_path
from gateway.catalog.regions import get_region

GOLDEN_TRIPS_PATH = Path(__file__).with_name("golden_trips.yaml")


def _prov() -> Provenance:
    return Provenance(
        source_url="https://example.invalid",
        source_type="manual_curation",
        last_verified=date(2026, 12, 1),
        verified_by="score_golden_trips",
        needs_verification=False,
        confidence=1.0,
    )


def _bad_poi(
    poi_id: str,
    name: str,
    area: str,
    tags: list[str],
    *,
    closed_weekday: int | None = None,
) -> POI:
    regular = {d: ([] if d == closed_weekday else ["09:00-21:00"]) for d in range(7)}
    return POI(
        id=poi_id,
        city="Singapore",
        name=name,
        area=area,
        tags=tags,
        typical_duration_min=60,
        price_minor=1000,
        currency="SGD",
        lat=1.28,
        lon=103.85,
        open_hours=TimezoneAwareHours(
            timezone="Asia/Singapore",
            regular_hours=regular,
            closed_dates=[],
        ),
        booking_channel=Channel.POS_ABROAD,
        description=name,
        provenance=_prov(),
    )


def check_deliberately_bad_plans() -> list[dict[str, Any]]:
    """Run three deliberately bad plans through check_without_model(..., strict=True)."""
    base_spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="SIN",
        start_date=date(2027, 3, 15),  # Monday
        end_date=date(2027, 3, 18),
        travelers=2,
        budget_minor=100_000,
        budget_currency="INR",
        style="balanced",
        interests=["food", "culture"],
        pace="relaxed",
        dietary=[],
        wallet=UserWallet(card_ids=["hdfc-infinia"], points={}),
    )

    def make_est(amount: int) -> EstimatorResult:
        return EstimatorResult(
            costed_trip=CostedTrip(
                home_currency="INR",
                booking_date=date(2027, 2, 1),
                trip_start_date=date(2027, 3, 15),
                lines=[
                    SpendLineItem(
                        id="hotel:test",
                        label="Test hotel",
                        category=SpendCategory.HOTELS,
                        currency="INR",
                        amount_minor=amount,
                        available_channels=[Channel.DIRECT_HOTEL],
                    )
                ],
            )
        )

    def make_ret(pois: list[POI]) -> RetrievalContext:
        return RetrievalContext(
            pois=pois,
            poi_rows=[],
            area_rows=[],
            areas=[
                Area(
                    id=a,
                    city="Singapore",
                    name=a,
                    good_for_tags=["sightseeing"],
                    centrality_score=0.5,
                    provenance=_prov(),
                )
                for a in sorted({p.area for p in pois})
            ],
        )

    results: list[dict[str, Any]] = []

    # 1. Closed day + over-pace
    p1 = [
        _bad_poi("b1", "Monday Closed Gallery", "area_a", ["museum"], closed_weekday=0),
        _bad_poi("b2", "Park 2", "area_a", ["park"]),
        _bad_poi("b3", "Park 3", "area_a", ["park"]),
        _bad_poi("b4", "Park 4", "area_a", ["park"]),
    ]
    d1 = DraftItinerary(
        hotel_area_id="area_a",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[ItineraryItem(poi_id=f"b{i}") for i in range(1, 5)],
            )
        ],
    )
    r1 = check_without_model(
        base_spec.model_copy(update={"pace": "relaxed", "interests": ["culture"]}),
        d1,
        make_est(90_000),
        make_ret(p1),
        strict=True,
    )
    results.append(
        {
            "name": "Closed day + over-pace",
            "passed": r1.verdict.passed,
            "blocking": [f"{i.kind}: {i.message}" for i in r1.verdict.blocking_issues],
        }
    )

    # 2. Scattered areas (>2/day) + duplicate POI + outside-list ID
    p2 = [
        _bad_poi("a1", "Spot A", "area_a", ["food"]),
        _bad_poi("b1", "Spot B", "area_b", ["museum"]),
        _bad_poi("c1", "Spot C", "area_c", ["park"]),
    ]
    d2 = DraftItinerary(
        hotel_area_id="area_a",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[
                    ItineraryItem(poi_id="a1"),
                    ItineraryItem(poi_id="b1"),
                    ItineraryItem(poi_id="c1"),
                ],
            ),
            ItineraryDay(
                date=date(2027, 3, 16),
                items=[
                    ItineraryItem(poi_id="a1"),
                    ItineraryItem(poi_id="not-in-list"),
                ],
            ),
        ],
    )
    r2 = check_without_model(base_spec, d2, make_est(90_000), make_ret(p2), strict=True)
    results.append(
        {
            "name": "3 areas in one day + duplicate POI + outside-list ID",
            "passed": r2.verdict.passed,
            "blocking": [f"{i.kind}: {i.message}" for i in r2.verdict.blocking_issues],
        }
    )

    # 3. Vegetarian conflict + >15% over budget + missed available interest
    p3 = [
        _bad_poi("d1", "Big Steakhouse BBQ", "area_a", ["restaurant", "food"]),
        _bad_poi("m1", "City Museum", "area_a", ["museum", "culture"]),
    ]
    d3 = DraftItinerary(
        hotel_area_id="area_a",
        days=[ItineraryDay(date=date(2027, 3, 15), items=[ItineraryItem(poi_id="d1")])],
    )
    r3 = check_without_model(
        base_spec.model_copy(update={"dietary": ["vegetarian"]}),
        d3,
        make_est(125_000),
        make_ret(p3),
        strict=True,
    )
    results.append(
        {
            "name": "Vegetarian conflict + 25% over budget + missed available interest",
            "passed": r3.verdict.passed,
            "blocking": [f"{i.kind}: {i.message}" for i in r3.verdict.blocking_issues],
        }
    )
    return results


def score_golden_trips(
    *,
    catalog_root: Path | None = None,
    booking_date: date = date(2027, 1, 15),
    trips_path: Path = GOLDEN_TRIPS_PATH,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    data = yaml.safe_load(trips_path.read_text())
    cat_root = catalog_root or default_catalog_root()
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tripwise.sqlite"
        seed_database(SEEDS_DIR, db_path)
        kb = load_kb(db_path)

        for entry in data["trips"]:
            spec = TripSpec.model_validate(entry["spec"])
            region = get_region(spec.destination_city)
            cat_path = (
                active_catalog_path(cat_root, catalog_id=region.catalog_id)
                if region is not None
                else None
            )
            retrieval = retrieve_candidates(spec, kb, catalog=cat_path)
            plan = plan_without_model(spec, retrieval)
            estimate = estimate_costed_trip(
                spec=spec,
                itinerary=plan.itinerary,
                kb=kb,
                booking_date=booking_date,
            )
            checks = check_without_model(
                spec, plan.itinerary, estimate, retrieval, strict=True
            )
            blocking = [i.kind for i in checks.verdict.blocking_issues]
            warnings = [i.kind for i in checks.verdict.issues if i.severity == "warning"]
            stops = sum(len(d.items) for d in plan.itinerary.days)
            gross = sum(line.amount_minor for line in estimate.costed_trip.lines)
            rows.append(
                {
                    "id": entry["id"],
                    "split": entry["split"],
                    "city": entry["spec"]["destination_city"],
                    "profile": entry["profile"],
                    "nights": spec.nights,
                    "edge_cases": entry.get("edge_cases", []),
                    "catalog_used": cat_path is not None,
                    "candidate_count": len(retrieval.pois),
                    "stops": stops,
                    "gross_inr": gross // 100,
                    "budget_inr": (spec.budget_minor or 0) // 100,
                    "passed": checks.verdict.passed,
                    "blocking_kinds": blocking,
                    "warning_kinds": warnings,
                    "blocking_messages": [i.message for i in checks.verdict.blocking_issues],
                }
            )
    return rows, check_deliberately_bad_plans()


def render_markdown(rows: list[dict[str, Any]], bad_plans: list[dict[str, Any]]) -> str:
    total = len(rows)
    passed = sum(r["passed"] for r in rows)
    dev_rows = [r for r in rows if r["split"] == "dev"]
    held_rows = [r for r in rows if r["split"] == "held_out"]
    block_counts: Counter[str] = Counter(k for r in rows for k in r["blocking_kinds"])
    warn_counts: Counter[str] = Counter(k for r in rows for k in r["warning_kinds"])

    lines = [
        "# Rule-Based Planner Baseline — 30 Drafted Golden Trips",
        "",
        "**Status:** trips are `draft, owner to review`. Zero LLM calls; "
        "rule-based planner unchanged.",
        "",
        "## Summary",
        "",
        f"- **Overall pass (strict code checks, no blocking issues):** {passed}/{total}",
        f"- **Dev split:** {sum(r['passed'] for r in dev_rows)}/{len(dev_rows)}",
        f"- **Held-out split:** {sum(r['passed'] for r in held_rows)}/{len(held_rows)}",
        "- **Deliberately bad plans rejected:** "
        f"{sum(not b['passed'] for b in bad_plans)}/{len(bad_plans)}",
        "",
        "### Failure kinds across the 30 trips",
        "",
        "| Kind | Blocking count | Warning count |",
        "|---|---:|---:|",
    ]
    for kind in sorted(set(block_counts) | set(warn_counts)):
        lines.append(f"| `{kind}` | {block_counts[kind]} | {warn_counts[kind]} |")

    lines.extend(
        ["", "### By city", "", "| City | Pass / Total | Catalog used |", "|---|---:|---|"]
    )
    for city in sorted({r["city"] for r in rows}):
        c_rows = [r for r in rows if r["city"] == city]
        cat_ok = "yes" if all(r["catalog_used"] for r in c_rows) else "no (seeds only)"
        lines.append(f"| {city} | {sum(r['passed'] for r in c_rows)}/{len(c_rows)} | {cat_ok} |")

    lines.extend(
        [
            "",
            "### By profile",
            "",
            "| Profile | Pass / Total |",
            "|---|---:|",
        ]
    )
    for prof in sorted({r["profile"] for r in rows}):
        p_rows = [r for r in rows if r["profile"] == prof]
        lines.append(f"| {prof} | {sum(r['passed'] for r in p_rows)}/{len(p_rows)} |")

    lines.extend(
        [
            "",
            "## Deliberately bad plans (all must fail)",
            "",
            "| Plan | Passed? | Blocking issues |",
            "|---|---|---|",
        ]
    )
    for b in bad_plans:
        lines.append(
            f"| {b['name']} | {'PASS (UNEXPECTED)' if b['passed'] else 'FAIL (expected)'} | "
            + "; ".join(b["blocking"])
            + " |"
        )

    lines.extend(
        [
            "",
            "## Per-trip results",
            "",
            "| ID | Split | City | Profile | Nights | Stops "
            "| Cost / Budget (INR) | Result | Blocking | Warnings |",
            "|---|---|---|---|---:|---:|---:|---|---|---|",
        ]
    )
    for r in rows:
        block = ", ".join(r["blocking_kinds"]) or "—"
        warn = ", ".join(sorted(set(r["warning_kinds"]))) or "—"
        result = "PASS" if r["passed"] else "FAIL"
        cost_col = f"{r['gross_inr']:,} / {r['budget_inr']:,}"
        lines.append(
            f"| `{r['id']}` | {r['split']} | {r['city']} | {r['profile']} | {r['nights']} | "
            f"{r['stops']} | {cost_col} | {result} | {block} | {warn} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="score_golden_trips")
    parser.add_argument("--catalog-root", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    rows, bad_plans = score_golden_trips(catalog_root=args.catalog_root)
    md = render_markdown(rows, bad_plans)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(md)
        print(f"Wrote {args.output}")
    else:
        print(md)
    assert all(not b["passed"] for b in bad_plans), "A deliberately bad plan unexpectedly passed!"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
