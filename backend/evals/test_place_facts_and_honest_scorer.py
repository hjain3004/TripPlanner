"""Step 2b Parts B & C: validate place_facts.yaml and honest golden-trip guards."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import yaml

from agents.models import (
    DraftItinerary,
    EstimatorResult,
    ItineraryDay,
    ItineraryItem,
    RetrievalContext,
    TripSpec,
)
from core.models import (
    POI,
    Channel,
    CostedTrip,
    Provenance,
    SpendCategory,
    SpendLineItem,
    TimezoneAwareHours,
    UserWallet,
)
from evals.score_golden_trips import evaluate_honest_trip_guards

PLACE_FACTS_PATH = Path(__file__).with_name("place_facts.yaml")
DISALLOWED_DOMAINS = ("google.com", "tripadvisor.", "yelp.com")


def _prov() -> Provenance:
    return Provenance(
        source_url="https://example.invalid",
        source_type="manual_curation",
        last_verified=date(2026, 12, 30),
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.5,
    )


def _poi(poi_id: str, name: str, tags: list[str]) -> POI:
    return POI(
        id=poi_id,
        city="Vienna",
        name=name,
        area="city_center",
        tags=tags,
        typical_duration_min=60,
        price_minor=0,
        currency="EUR",
        lat=48.2,
        lon=16.37,
        open_hours=TimezoneAwareHours(timezone="Europe/Vienna", regular_hours={}, closed_dates=[]),
        booking_channel=Channel.POS_ABROAD,
        description=name,
        provenance=_prov(),
    )


def test_place_facts_schema_provenance_and_no_disallowed_sources() -> None:
    data = yaml.safe_load(PLACE_FACTS_PATH.read_text(encoding="utf-8"))
    assert data["verified_by_human"] is False
    places = data["places"]
    assert len(places) == 173
    seen_ids: set[str] = set()
    for row in places:
        assert row["poi_id"] not in seen_ids
        seen_ids.add(row["poi_id"])
        for field in ("opening_hours", "closed_dates_in_trips", "ticket_price"):
            item = row[field]
            assert item["status"] in {"found", "unknown", "refused"}
            assert item["verified_by"] == "UNVERIFIED"
            assert item["needs_verification"] is True
            assert item["date_read"] == "2026-12-30"
            if item["status"] == "found":
                assert item["quote"] and len(item["quote"]) <= 240
                assert item["official_url"]
                host = (urlparse(item["official_url"]).hostname or "").lower()
                assert not any(bad in host for bad in DISALLOWED_DOMAINS)
        if row["kind"] == "food":
            vm = row["vegetarian_mains"]
            assert vm["status"] in {"found", "unknown", "refused"}
            assert vm["verified_by"] == "UNVERIFIED"
            assert vm["needs_verification"] is True


def test_honest_guards_fail_invented_program_and_sample_price() -> None:
    spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="SIN",
        start_date=date(2027, 3, 15),
        end_date=date(2027, 3, 18),
        travelers=2,
        budget_minor=15_000_000,
        budget_currency="INR",
        style="balanced",
        interests=["culture"],
        wallet=UserWallet(card_ids=["axis-horizon"], points_balances={"voyager-prime": 1000}),
    )
    est = EstimatorResult(
        costed_trip=CostedTrip(
            home_currency="INR",
            booking_date=date(2027, 1, 15),
            trip_start_date=date(2027, 3, 15),
            lines=[
                SpendLineItem(
                    id="flight:sample",
                    label="Sample DEL-SIN",
                    category=SpendCategory.FLIGHTS,
                    currency="INR",
                    amount_minor=5_000_000,
                    available_channels=[Channel.DIRECT_AIRLINE],
                )
            ],
        )
    )
    blocking, _, _ = evaluate_honest_trip_guards(
        spec=spec,
        itinerary=DraftItinerary(
            hotel_area_id="a", days=[ItineraryDay(date=date(2027, 3, 15), items=[])]
        ),
        estimate=est,
        retrieval=RetrievalContext(pois=[], poi_rows=[], area_rows=[], areas=[]),
        kb_program_ids={"lionmiles"},
        facts_by_id={},
    )
    msgs = [i.message for i in blocking]
    assert any("invented_program:" in m and "voyager-prime" in m and "lionmiles" in m for m in msgs)
    assert any("sample_price_fallback:" in m for m in msgs)


def test_honest_guards_block_confirmed_non_veg_and_warn_unknown() -> None:
    spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="VIE",
        start_date=date(2027, 5, 24),
        end_date=date(2027, 5, 28),
        travelers=2,
        budget_minor=20_000_000,
        budget_currency="INR",
        style="balanced",
        interests=["food"],
        dietary=["vegetarian"],
        wallet=UserWallet(card_ids=["axis-horizon"], points_balances={}),
    )
    ret = RetrievalContext(
        pois=[
            _poi("r-no", "Meat Only House", ["restaurant"]),
            _poi("r-unk", "Unverified Bistro", ["restaurant"]),
            _poi("r-yes", "Green Kitchen", ["restaurant"]),
        ],
        poi_rows=[],
        area_rows=[],
        areas=[],
    )
    itin = DraftItinerary(
        hotel_area_id="city_center",
        days=[
            ItineraryDay(
                date=date(2027, 5, 25),
                items=[
                    ItineraryItem(poi_id="r-no"),
                    ItineraryItem(poi_id="r-unk"),
                    ItineraryItem(poi_id="r-yes"),
                ],
            )
        ],
    )
    est = EstimatorResult(
        costed_trip=CostedTrip(
            home_currency="INR",
            booking_date=date(2027, 1, 15),
            trip_start_date=date(2027, 5, 24),
            lines=[],
        )
    )
    facts = {
        "r-no": {
            "name": "Meat Only House",
            "vegetarian_mains": {"status": "found", "value": False},
        },
        "r-unk": {
            "name": "Unverified Bistro",
            "vegetarian_mains": {"status": "unknown", "value": "unknown"},
        },
        "r-yes": {
            "name": "Green Kitchen",
            "vegetarian_mains": {"status": "found", "value": True},
        },
    }
    blocking, warnings, counts = evaluate_honest_trip_guards(
        spec=spec,
        itinerary=itin,
        estimate=est,
        retrieval=ret,
        kb_program_ids=set(),
        facts_by_id=facts,
    )
    assert len(blocking) == 1 and blocking[0].kind == "dietary"
    assert blocking[0].poi_id == "r-no"
    assert len(warnings) == 1 and warnings[0].kind == "dietary"
    assert warnings[0].poi_id == "r-unk"
    assert counts["veg_confirmed_no"] == 1
    assert counts["veg_unknown"] == 1
    assert counts["veg_confirmed_ok"] == 1


def test_honest_guards_block_buckingham_palace_outside_summer_season() -> None:
    spec = TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="LON",
        start_date=date(2027, 5, 15),
        end_date=date(2027, 5, 20),
        travelers=2,
        budget_minor=20_000_000,
        budget_currency="INR",
        style="balanced",
        interests=["culture"],
        wallet=UserWallet(card_ids=["axis-horizon"], points_balances={}),
    )
    ret = RetrievalContext(
        pois=[_poi("pl_ff80242de2daea03", "Buckingham Palace", ["landmark"])],
        poi_rows=[],
        area_rows=[],
        areas=[],
    )
    itin = DraftItinerary(
        hotel_area_id="city_center",
        days=[
            ItineraryDay(
                date=date(2027, 5, 16),
                items=[ItineraryItem(poi_id="pl_ff80242de2daea03")],
            )
        ],
    )
    est = EstimatorResult(
        costed_trip=CostedTrip(
            home_currency="INR",
            booking_date=date(2027, 1, 15),
            trip_start_date=date(2027, 5, 15),
            lines=[],
        )
    )
    facts = {
        row["poi_id"]: row
        for row in yaml.safe_load(PLACE_FACTS_PATH.read_text(encoding="utf-8"))["places"]
    }
    blocking, _, counts = evaluate_honest_trip_guards(
        spec=spec,
        itinerary=itin,
        estimate=est,
        retrieval=ret,
        kb_program_ids=set(),
        facts_by_id=facts,
    )
    assert counts["closed_season_blocks"] == 1
    assert any(i.kind == "hours" and i.poi_id == "pl_ff80242de2daea03" for i in blocking)
