"""Tests for Step 2: extended code checks and the 30 drafted golden trips.

Verifies:
- Default check_without_model(..., strict=False) output is unchanged for travelers.
- Strict mode (strict=True) catches areas/day, interest coverage, dietary conflicts,
  closed days, over-pace, duplicates, unknown POIs, and >15% budget overruns as blocking.
- All 30 golden trips validate as TripSpec (20 dev, 10 held_out, 6 cities x 5 profiles,
  every required edge case covered, marked 'draft, owner to review').
- Three deliberately bad plans fail the strict checks.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from agents.models import (
    DraftItinerary,
    EstimatorResult,
    ItineraryDay,
    ItineraryItem,
    RetrievalContext,
    TripSpec,
)
from agents.no_model import check_without_model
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

EVALS_DIR = Path(__file__).resolve().parent
GOLDEN_TRIPS_PATH = EVALS_DIR / "golden_trips.yaml"


def _prov() -> Provenance:
    return Provenance(
        source_url="https://example.invalid",
        source_type="manual_curation",
        last_verified=date(2026, 12, 1),
        verified_by="test",
        needs_verification=False,
        confidence=1.0,
    )


_WEEKDAY_NUM = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _poi(
    poi_id: str,
    name: str,
    area: str,
    tags: list[str],
    *,
    closed_days: list[str] | None = None,
    price_minor: int = 1000,
    lat: float = 1.28,
    lon: float = 103.85,
) -> POI:
    closed = {_WEEKDAY_NUM[d] for d in (closed_days or [])}
    regular = {d: ([] if d in closed else ["09:00-21:00"]) for d in range(7)}
    return POI(
        id=poi_id,
        city="Singapore",
        name=name,
        area=area,
        tags=tags,
        typical_duration_min=60,
        price_minor=price_minor,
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


def _spec(**overrides: object) -> TripSpec:
    base: dict[str, object] = {
        "home_country": "IN",
        "origin_city": "DEL",
        "destination_city": "SIN",
        "start_date": date(2027, 3, 15),  # Monday
        "end_date": date(2027, 3, 18),  # Thursday (3 nights)
        "travelers": 2,
        "budget_minor": 100_000,
        "budget_currency": "INR",
        "style": "balanced",
        "interests": ["food", "culture"],
        "pace": "moderate",
        "dietary": [],
        "wallet": UserWallet(card_ids=["hdfc-infinia"], points={}),
    }
    base.update(overrides)
    return TripSpec.model_validate(base)


def _estimate(total_inr_minor: int = 90_000) -> EstimatorResult:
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
                    amount_minor=total_inr_minor,
                    available_channels=[Channel.DIRECT_HOTEL],
                )
            ],
        )
    )


def _retrieval(pois: list[POI]) -> RetrievalContext:
    areas = sorted({p.area for p in pois})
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
            for a in areas
        ],
    )


def test_default_check_without_model_stays_warning_only_for_travelers() -> None:
    p1 = _poi("p1", "Closed Museum", "area_a", ["museum"], closed_days=["mon"])
    p2 = _poi("p2", "Park B", "area_b", ["park"])
    p3 = _poi("p3", "Mall C", "area_c", ["shopping"])
    itinerary = DraftItinerary(
        hotel_area_id="area_a",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[
                    ItineraryItem(poi_id="p1"),
                    ItineraryItem(poi_id="p2"),
                    ItineraryItem(poi_id="p3"),
                ],
            )
        ],
    )
    res = check_without_model(
        _spec(interests=["food"]), itinerary, _estimate(), _retrieval([p1, p2, p3])
    )
    # Default mode must keep traveler behavior unchanged: warnings only, never blocking
    assert all(i.severity == "warning" for i in res.verdict.issues)
    assert res.verdict.blocking_issues == []


def test_strict_checks_flag_three_deliberately_bad_plans() -> None:
    # Bad plan 1: closed day + over-pace (> STOPS_PER_DAY["relaxed"] == 3)
    pois_1 = [
        _poi("c1", "Monday Closed Gallery", "area_a", ["museum"], closed_days=["mon"]),
        _poi("c2", "Park 2", "area_a", ["park"]),
        _poi("c3", "Park 3", "area_a", ["park"]),
        _poi("c4", "Park 4", "area_a", ["park"]),
    ]
    bad_1 = DraftItinerary(
        hotel_area_id="area_a",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[ItineraryItem(poi_id=f"c{i}") for i in range(1, 5)],
            )
        ],
    )
    r1 = check_without_model(
        _spec(pace="relaxed", interests=["culture"]),
        bad_1,
        _estimate(),
        _retrieval(pois_1),
        strict=True,
    )
    assert not r1.verdict.passed
    kinds_1 = {i.kind for i in r1.verdict.blocking_issues}
    assert "hours" in kinds_1
    assert "pace" in kinds_1

    # Bad plan 2: spread > 15 km (~21.1 km) + duplicate POI + outside-list ID
    pois_2 = [
        _poi("a1", "Spot A", "area_a", ["food"], lat=1.2800, lon=103.8500),
        _poi("b1", "Spot B", "area_b", ["museum"], lat=1.2800, lon=103.9500),
        _poi("c1", "Spot C", "area_c", ["park"], lat=1.2800, lon=104.0400),
    ]
    bad_2 = DraftItinerary(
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
                    ItineraryItem(poi_id="made-up-id"),
                ],
            ),
        ],
    )
    r2 = check_without_model(_spec(), bad_2, _estimate(), _retrieval(pois_2), strict=True)
    assert not r2.verdict.passed
    kinds_2 = {i.kind for i in r2.verdict.blocking_issues}
    assert "geography" in kinds_2
    assert "pace" in kinds_2
    assert "unsupported_claim" in kinds_2

    # Bad plan 3: vegetarian dietary conflict + budget >15% over + missed available interest
    pois_3 = [
        _poi("d1", "Big Steakhouse BBQ", "area_a", ["restaurant", "food"]),
        _poi("m1", "City Museum", "area_a", ["museum", "culture"]),
    ]
    bad_3 = DraftItinerary(
        hotel_area_id="area_a",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[ItineraryItem(poi_id="d1")],
            )
        ],
    )
    r3 = check_without_model(
        _spec(dietary=["vegetarian"], budget_minor=100_000, interests=["food", "culture"]),
        bad_3,
        _estimate(total_inr_minor=125_000),  # 25% over budget (>15%)
        _retrieval(pois_3),
        strict=True,
    )
    assert not r3.verdict.passed
    kinds_3 = {i.kind for i in r3.verdict.blocking_issues}
    assert "dietary" in kinds_3
    assert "budget" in kinds_3
    assert "unsupported_claim" in kinds_3  # missed available "culture" interest


def test_strict_interest_unmatched_in_catalog_is_warning_not_blocking() -> None:
    p1 = _poi("f1", "Hawker Stall", "area_a", ["restaurant", "food"])
    itinerary = DraftItinerary(
        hotel_area_id="area_a",
        days=[ItineraryDay(date=date(2027, 3, 15), items=[ItineraryItem(poi_id="f1")])],
    )
    res = check_without_model(
        _spec(interests=["food", "skiing"]),
        itinerary,
        _estimate(),
        _retrieval([p1]),
        strict=True,
    )
    assert res.verdict.passed
    assert any(i.severity == "warning" and "skiing" in i.message for i in res.verdict.issues)


def test_golden_trips_yaml_shape_and_coverage() -> None:
    assert GOLDEN_TRIPS_PATH.exists()
    data = yaml.safe_load(GOLDEN_TRIPS_PATH.read_text())
    assert data["status"] == "draft, owner to review"
    trips = data["trips"]
    assert len(trips) == 30

    splits = [t["split"] for t in trips]
    assert splits.count("dev") == 20
    assert splits.count("held_out") == 10

    cities = {t["spec"]["destination_city"] for t in trips}
    assert cities == {"SIN", "BOM", "LON", "PAR", "VIE", "MIL"}

    profiles = {t["profile"] for t in trips}
    assert profiles == {"family", "solo_culture", "veg_food", "tight_budget", "luxury_points"}

    # Each city has all 5 profiles
    pairs = {(t["spec"]["destination_city"], t["profile"]) for t in trips}
    assert len(pairs) == 30

    # Required edge cases spread across the 30 trips
    all_edges = {e for t in trips for e in t.get("edge_cases", [])}
    for required in (
        "closed_day",
        "budget_20pct_below",
        "unmatched_interest",
        "unknown_card",
        "min_nights_3",
        "max_nights_7",
    ):
        assert required in all_edges, f"missing edge case: {required}"

    # Card & loyalty-program provenance checks (no unsourced cards, only real programs)
    seeds_dir = EVALS_DIR.parent / "core" / "seeds"
    cards = yaml.safe_load((seeds_dir / "cards.yaml").read_text())
    cards_by_id = {c["id"]: c for c in cards}
    rules = yaml.safe_load((seeds_dir / "reward_rules.yaml").read_text())
    cards_with_rules = {r["card_id"] for r in rules}
    loyalty_dir = EVALS_DIR.parent / "core" / "loyalty"
    btr = yaml.safe_load((loyalty_dir / "bank_transfer_rates.yaml").read_text())
    ref = yaml.safe_load((loyalty_dir / "reference_catalog.yaml").read_text())
    real_programs = {p["id"] for p in btr.get("programs", [])} | {
        p["id"] for p in ref.get("programs", [])
    }
    banned_cards = {"hdfc-infinia", "axis-atlas", "sbi-cashback", "icici-emeralde"}

    # Every trip validates cleanly as TripSpec and carries draft marker
    ids = set()
    for t in trips:
        assert t["id"] not in ids
        ids.add(t["id"])
        assert t["status"] == "draft, owner to review"
        spec = TripSpec.model_validate(t["spec"])
        assert 3 <= spec.nights <= 7
        assert t["must"] and t["must_not"] and t["should"]
        for cid in spec.wallet.card_ids:
            assert cid not in banned_cards, f"banned unsourced card {cid} in {t['id']}"
            if "unknown_card" not in t.get("edge_cases", []):
                assert cid in cards_by_id, f"unknown card {cid} in {t['id']}"
                src = (cards_by_id[cid].get("provenance") or {}).get("source_url")
                assert src, f"card {cid} lacks source_url in {t['id']}"
                assert cid in cards_with_rules, f"card {cid} lacks reward rules in {t['id']}"
        for prog_id in spec.wallet.points_balances:
            assert prog_id in real_programs, f"program {prog_id} not in core/loyalty/ in {t['id']}"


def test_strict_tight_day_with_three_area_names_passes_and_21km_fails() -> None:
    # Tight cluster: ~1.35 km apart across 3 distinct area names -> PASS
    tight_pois = [
        _poi("t1", "Cafe A", "marina_bay", ["food"], lat=1.2800, lon=103.8500),
        _poi("t2", "Museum B", "city_hall", ["museum", "culture"], lat=1.2860, lon=103.8540),
        _poi("t3", "Park C", "raffles_place", ["park"], lat=1.2900, lon=103.8570),
    ]
    tight_plan = DraftItinerary(
        hotel_area_id="marina_bay",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[ItineraryItem(poi_id=p.id) for p in tight_pois],
            )
        ],
    )
    tight_res = check_without_model(
        _spec(pace="moderate", interests=["food", "culture"]),
        tight_plan,
        _estimate(),
        _retrieval(tight_pois),
        strict=True,
    )
    assert tight_res.verdict.passed, tight_res.verdict.blocking_issues

    # Wide day: ~21.1 km span even with only 2 area names -> FAIL (blocking geography)
    wide_pois = [
        _poi("w1", "West Spot", "west_side", ["food"], lat=1.2800, lon=103.7500),
        _poi("w2", "East Spot", "east_side", ["museum", "culture"], lat=1.2800, lon=103.9400),
    ]
    wide_plan = DraftItinerary(
        hotel_area_id="west_side",
        days=[
            ItineraryDay(
                date=date(2027, 3, 15),
                items=[ItineraryItem(poi_id="w1"), ItineraryItem(poi_id="w2")],
            )
        ],
    )
    wide_res = check_without_model(
        _spec(pace="packed", interests=["food", "culture"]),
        wide_plan,
        _estimate(),
        _retrieval(wide_pois),
        strict=True,
    )
    assert not wide_res.verdict.passed
    assert any(
        i.kind == "geography" and "km" in i.message for i in wide_res.verdict.blocking_issues
    )
