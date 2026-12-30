"""Score the rule-based planner on the 30 drafted golden trips (Step 2).

Runs completely offline with zero LLM calls and never modifies the planner.
Enforces:
- Only cities offered by ``destinations_with_places()`` may be scored.
- Fails immediately if any city's catalog is missing.
- Reports budget as ``not checked`` when flight/hotel prices are missing.
- Counts stops with unknown opening hours.
- Reports area count per day for information only (distance + travel time decide geography).
- Lists every sample price, zero price, and unsourced/unverified fact used by each trip.
- Verifies that three deliberately bad plans fail the strict checks.

Usage:
    python -m evals.score_golden_trips \
        --catalog-root /path/to/catalogs \
        --output ../reports/golden_trips_baseline.md
"""

from __future__ import annotations

import argparse
import re
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import yaml

import agents.retrieval as retrieval_mod
from agents.estimator import estimate_costed_trip
from agents.models import (
    DraftItinerary,
    EstimatorResult,
    ItineraryDay,
    ItineraryItem,
    RetrievalContext,
    TripSpec,
)
from agents.no_model import MAX_DAY_SPAN_KM, check_without_model, plan_without_model
from agents.retrieval import default_catalog_root, destinations_with_places, retrieve_candidates
from core.db import SEEDS_DIR, load_kb, seed_database
from core.itinerary.compose import check_poi_hours, haversine_km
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
_IATA_RE = re.compile(r"\(([A-Z]{3})\)")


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
    lat: float = 1.28,
    lon: float = 103.85,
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
        lat=lat,
        lon=lon,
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
        wallet=UserWallet(card_ids=["axis-horizon"], points={}),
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

    # 2. Spread > 15 km (~21.1 km) + duplicate POI + outside-list ID
    p2 = [
        _bad_poi("a1", "Spot A", "area_a", ["food"], lat=1.2800, lon=103.8500),
        _bad_poi("b1", "Spot B", "area_b", ["museum"], lat=1.2800, lon=103.9500),
        _bad_poi("c1", "Spot C", "area_c", ["park"], lat=1.2800, lon=104.0400),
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
            "name": "21 km spread + duplicate POI + outside-list ID",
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


def _allowed_iatas(kb: Any) -> set[str]:
    iatas: set[str] = set()
    for label in destinations_with_places(kb):
        match = _IATA_RE.search(label)
        if match:
            iatas.add(match.group(1))
    return iatas


def _day_metrics(
    itinerary: DraftItinerary, poi_by_id: dict[str, POI]
) -> tuple[int, float, int]:
    max_areas = 0
    max_span_km = 0.0
    unknown_hours = 0
    for day in itinerary.days:
        day_pois = [poi_by_id[i.poi_id] for i in day.items if i.poi_id in poi_by_id]
        areas = {p.area for p in day_pois if p.area and p.area != "Unknown"}
        max_areas = max(max_areas, len(areas))
        coords = [(p.lat, p.lon) for p in day_pois if p.lat is not None and p.lon is not None]
        for i in range(len(coords)):
            for j in range(i + 1, len(coords)):
                span = haversine_km(coords[i][0], coords[i][1], coords[j][0], coords[j][1])
                if span > max_span_km:
                    max_span_km = span
        for p in day_pois:
            if check_poi_hours(p, day.date) == "unknown":
                unknown_hours += 1
    return max_areas, max_span_km, unknown_hours


def score_golden_trips(
    *,
    catalog_root: Path | None = None,
    booking_date: date = date(2027, 1, 15),
    trips_path: Path = GOLDEN_TRIPS_PATH,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    data = yaml.safe_load(trips_path.read_text())
    cat_root = catalog_root or default_catalog_root()
    rows: list[dict[str, Any]] = []
    cards_raw = yaml.safe_load((SEEDS_DIR / "cards.yaml").read_text())
    cards_by_id = {c["id"]: c for c in cards_raw}

    orig_default_root = retrieval_mod.default_catalog_root
    retrieval_mod.default_catalog_root = lambda: cat_root
    try:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "tripwise.sqlite"
            seed_database(SEEDS_DIR, db_path)
            kb = load_kb(db_path)
            allowed = _allowed_iatas(kb)

            for entry in data["trips"]:
                spec = TripSpec.model_validate(entry["spec"])
                if spec.destination_city not in allowed:
                    raise ValueError(
                        f"trip {entry['id']} uses {spec.destination_city!r}, which is not "
                        f"offered by destinations_with_places(): {sorted(allowed)}"
                    )
                region = get_region(spec.destination_city)
                if region is None:
                    raise ValueError(f"no region configured for {spec.destination_city!r}")
                cat_path = active_catalog_path(cat_root, catalog_id=region.catalog_id)
                if cat_path is None:
                    raise FileNotFoundError(
                        f"missing catalog for {spec.destination_city} ({region.catalog_id}) "
                        f"under {cat_root}"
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
                poi_by_id = {p.id: p for p in retrieval.pois}
                max_areas, max_span_km, unknown_hours = _day_metrics(plan.itinerary, poi_by_id)
                blocking = [i.kind for i in checks.verdict.blocking_issues]
                warnings = [i.kind for i in checks.verdict.issues if i.severity == "warning"]
                stops = sum(len(d.items) for d in plan.itinerary.days)
                gross = sum(line.amount_minor for line in estimate.costed_trip.lines)

                has_flight = estimate.flight is not None
                has_hotel = estimate.hotel is not None
                budget_checked = has_flight and has_hotel and gross > 0
                if not budget_checked:
                    budget_status = "not checked"
                elif any(
                    i.kind == "budget" and i.severity == "blocking"
                    for i in checks.verdict.issues
                ):
                    budget_status = "fail (>15% over)"
                elif any(i.kind == "budget" for i in checks.verdict.issues):
                    budget_status = "warning (0-15% over)"
                else:
                    budget_status = "pass"

                sample_prices: list[str] = []
                zero_prices: list[str] = []
                for line in estimate.costed_trip.lines:
                    if line.amount_minor == 0:
                        zero_prices.append(line.label)
                    elif line.id.startswith(("flight:", "hotel:", "per_diem:")):
                        sample_prices.append(f"{line.label} ({line.amount_minor // 100:,} INR)")
                unsourced_facts: list[str] = []
                if estimate.flight is not None and not estimate.flight.provenance.source_url:
                    unsourced_facts.append(f"flight:{estimate.flight.id}")
                if estimate.hotel is not None and not estimate.hotel.provenance.source_url:
                    unsourced_facts.append(f"hotel:{estimate.hotel.id}")
                for cid in spec.wallet.card_ids:
                    card = cards_by_id.get(cid)
                    if card is None:
                        unsourced_facts.append(f"card:{cid} (not in catalog)")
                    elif not (card.get("provenance") or {}).get("source_url"):
                        unsourced_facts.append(f"card:{cid} (no source_url)")
                scheduled_pois = [
                    poi_by_id[i.poi_id]
                    for d in plan.itinerary.days
                    for i in d.items
                    if i.poi_id in poi_by_id
                ]
                unsourced_poi_count = sum(
                    1 for p in scheduled_pois if not p.provenance.source_url
                )
                if unsourced_poi_count:
                    unsourced_facts.append(
                        f"{unsourced_poi_count} scheduled POIs without source_url"
                    )

                rows.append(
                    {
                        "id": entry["id"],
                        "split": entry["split"],
                        "city": spec.destination_city,
                        "profile": entry["profile"],
                        "nights": spec.nights,
                        "stops": stops,
                        "max_areas_info": max_areas,
                        "max_span_km": max_span_km,
                        "unknown_hours": unknown_hours,
                        "gross_inr": gross // 100,
                        "budget_inr": (spec.budget_minor or 0) // 100,
                        "budget_status": budget_status,
                        "passed": checks.verdict.passed,
                        "blocking_kinds": blocking,
                        "warning_kinds": warnings,
                        "sample_prices": sample_prices,
                        "zero_prices": zero_prices,
                        "unsourced_facts": unsourced_facts,
                    }
                )
    finally:
        retrieval_mod.default_catalog_root = orig_default_root

    return rows, check_deliberately_bad_plans()


def render_markdown(rows: list[dict[str, Any]], bad_plans: list[dict[str, Any]]) -> str:
    total = len(rows)
    passed = sum(r["passed"] for r in rows)
    dev_rows = [r for r in rows if r["split"] == "dev"]
    held_rows = [r for r in rows if r["split"] == "held_out"]
    block_counts: Counter[str] = Counter(k for r in rows for k in r["blocking_kinds"])
    warn_counts: Counter[str] = Counter(k for r in rows for k in r["warning_kinds"])
    total_stops = sum(r["stops"] for r in rows)
    total_unknown_hours = sum(r["unknown_hours"] for r in rows)
    budget_not_checked = sum(r["budget_status"] == "not checked" for r in rows)

    lines = [
        "# Rule-Based Planner Baseline — 30 Drafted Golden Trips",
        "",
        "**Status:** trips are `draft, owner to review`. Zero LLM calls; "
        "rule-based planner unchanged.",
        f"**Geography rule:** max straight-line day span `{MAX_DAY_SPAN_KM:.1f} km` "
        "+ pace-based daily travel-time budget (`DAILY_TRAVEL_BUDGET_MIN`). "
        "Area count per day is reported for information only.",
        "",
        "## Summary",
        "",
        f"- **Overall pass (strict code checks, no blocking issues):** {passed}/{total}",
        f"- **Dev split:** {sum(r['passed'] for r in dev_rows)}/{len(dev_rows)}",
        f"- **Held-out split:** {sum(r['passed'] for r in held_rows)}/{len(held_rows)}",
        f"- **Budget not checked (missing flight/hotel price):** {budget_not_checked}/{total}",
        f"- **Stops with unknown opening hours:** {total_unknown_hours}/{total_stops}",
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
        ["", "### By city", "", "| City | Pass / Total | Budget checked |", "|---|---:|---|"]
    )
    for city in sorted({r["city"] for r in rows}):
        c_rows = [r for r in rows if r["city"] == city]
        checked = sum(r["budget_status"] != "not checked" for r in c_rows)
        lines.append(
            f"| {city} | {sum(r['passed'] for r in c_rows)}/{len(c_rows)} | "
            f"{checked}/{len(c_rows)} |"
        )

    lines.extend(["", "### By profile", "", "| Profile | Pass / Total |", "|---|---:|"])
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
            "| ID | Split | City | Profile | Stops | Max span (km) | Areas (info) "
            "| Unknown hrs | Budget | Result | Blocking |",
            "|---|---|---|---|---:|---:|---:|---:|---|---|---|",
        ]
    )
    for r in rows:
        block = ", ".join(r["blocking_kinds"]) or "—"
        result = "PASS" if r["passed"] else "FAIL"
        lines.append(
            f"| `{r['id']}` | {r['split']} | {r['city']} | {r['profile']} | {r['stops']} | "
            f"{r['max_span_km']:.2f} | {r['max_areas_info']} | {r['unknown_hours']}/{r['stops']} | "
            f"{r['budget_status']} | {result} | {block} |"
        )

    lines.extend(
        [
            "",
            "## Sample prices, zero prices, and unsourced facts per trip",
            "",
            "| ID | Sample prices used | Zero-priced POIs | Unsourced / missing facts |",
            "|---|---|---|---|",
        ]
    )
    for r in rows:
        samples = "; ".join(r["sample_prices"]) or "none"
        zeros = (
            f"{len(r['zero_prices'])} ({', '.join(r['zero_prices'][:3])}"
            + (f", +{len(r['zero_prices']) - 3} more)" if len(r["zero_prices"]) > 3 else ")")
            if r["zero_prices"]
            else "none"
        )
        unsourced = "; ".join(r["unsourced_facts"]) or "none"
        lines.append(f"| `{r['id']}` | {samples} | {zeros} | {unsourced} |")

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
