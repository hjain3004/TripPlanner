"""Regressions for report confidence capping and lap-infant award warnings."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from agents.estimator import estimate_costed_trip
from agents.explainer import _template_explainer, build_final_report
from agents.kernel import run_kernel
from agents.models import DraftItinerary, FinalReport, ItineraryDay, TripSpec
from agents.no_model import OVER_BUDGET_NOTE
from agents.recompute import recompute_itinerary
from agents.retrieval import retrieve_candidates
from api.main import app
from core.db import DB_PATH, load_seeded_kb
from core.models import Channel, Provenance, SampleFlight, SampleHotel, UserWallet
from core.trip_models import AddItem

BABY_WARNING = (
    "This counts your baby as a full seat. Most airlines charge less for a baby on your lap, "
    "so check with the airline."
)


def _spec() -> TripSpec:
    return TripSpec(
        home_country="IN",
        origin_city="DEL",
        destination_city="SIN",
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 15),
        travelers=1,
        style="balanced",
        wallet=UserWallet(card_ids=[], points_balances={}),
    )


def _itinerary() -> DraftItinerary:
    return DraftItinerary(
        hotel_area_id="marina_bay",
        days=[
            ItineraryDay(date=date(2027, 2, 10), items=[]),
            ItineraryDay(date=date(2027, 2, 11), items=[]),
            ItineraryDay(date=date(2027, 2, 12), items=[]),
            ItineraryDay(date=date(2027, 2, 13), items=[]),
            ItineraryDay(date=date(2027, 2, 14), items=[]),
        ],
    )


def test_sample_flight_and_hotel_cap_report_confidence_below_medium() -> None:
    kb = load_seeded_kb(DB_PATH)
    spec = _spec()
    itinerary = _itinerary()
    estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=date(2026, 12, 30))
    assert estimate.flight is not None and estimate.hotel is not None
    kernel = run_kernel(spec, estimate, kb, booking_date=date(2026, 12, 30))
    assert kernel.optimizer_result.confidence == 1.0

    report = build_final_report(
        spec,
        itinerary,
        estimate,
        kernel,
        retrieve_candidates(spec, kb),
        critic_caveats=[],
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id="test-sample-price-confidence",
        kb=kb,
    )

    assert report.confidence < 0.5
    assert report.optimizer_result.confidence == 1.0


def test_report_confidence_capped_by_non_sample_price_confidence() -> None:
    kb = load_seeded_kb(DB_PATH)
    spec = _spec()
    itinerary = _itinerary()
    estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=date(2026, 12, 30))
    flight = SampleFlight(
        id="verified-flight",
        origin="DEL",
        destination="SIN",
        airline="Singapore Airlines",
        stops=0,
        price_minor=5_600_000,
        currency="INR",
        cabin="economy",
        purchasable_channels=[Channel.DIRECT_AIRLINE],
        provenance=Provenance(
            source_url="https://www.singaporeair.com/",
            source_type="official_page",
            last_verified=date(2026, 12, 30),
            verified_by="test",
            needs_verification=False,
            confidence=0.6,
        ),
    )
    hotel = SampleHotel(
        id="verified-hotel",
        city="Singapore",
        name="Test Hotel",
        area="marina_bay",
        stars=4,
        price_per_night_minor=1_600_000,
        currency="INR",
        style="balanced",
        purchasable_channels=[Channel.DIRECT_HOTEL],
        provenance=Provenance(
            source_url="https://example.com/hotel",
            source_type="official_page",
            last_verified=date(2026, 12, 30),
            verified_by="test",
            needs_verification=False,
            confidence=0.75,
        ),
    )
    estimate = estimate.model_copy(update={"flight": flight, "hotel": hotel})
    kernel = run_kernel(spec, estimate, kb, booking_date=date(2026, 12, 30))
    assert kernel.optimizer_result.confidence == 1.0

    report = build_final_report(
        spec,
        itinerary,
        estimate,
        kernel,
        retrieve_candidates(spec, kb),
        critic_caveats=[],
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id="test-non-sample-price-confidence",
        kb=kb,
    )

    assert report.confidence == 0.6
    assert report.optimizer_result.confidence == 1.0


def test_recompute_caps_report_confidence_for_sample_prices() -> None:
    kb = load_seeded_kb(DB_PATH)
    spec = _spec()
    itinerary = _itinerary()
    rebuilt = recompute_itinerary(
        spec,
        itinerary,
        AddItem(poi_id="sg-gardens-by-the-bay", day_index=0, position=0),
        kb,
        booking_date=date(2026, 12, 30),
    )

    assert rebuilt.confidence < 0.5
    assert rebuilt.optimizer_result.confidence == 1.0


def test_advisor_deals_warns_for_infant_under_two_only() -> None:
    client = TestClient(app)
    common = {
        "origin_or_region": "DEL",
        "destination_or_region": "SIN",
        "cabin": "business",
        "travel_date": "2027-03-10",
        "booking_date": "2026-12-30",
        "home_currency": "INR",
        "travelers": 2,
    }
    baby = client.post("/advisor/deals", json={**common, "passenger_ages": [30, 0]})
    assert baby.status_code == 200, baby.text
    baby_body = baby.json()["deal_result"]
    assert BABY_WARNING in baby_body["notes"]
    assert all(deal["travelers"] == 2 for deal in baby_body["deals"])

    toddler = client.post("/advisor/deals", json={**common, "passenger_ages": [30, 2]})
    assert toddler.status_code == 200, toddler.text
    toddler_body = toddler.json()["deal_result"]
    assert BABY_WARNING not in toddler_body["notes"]


def test_advisor_reverse_engineer_warns_for_infant_under_two_only() -> None:
    client = TestClient(app)
    common = {
        "origin": "DEL",
        "destination": "SIN",
        "operating_carrier_iata": "SQ",
        "cabin": "business",
        "claimed_miles": 43000,
        "booking_date": "2026-12-30",
    }
    baby = client.post("/advisor/reverse-engineer", json={**common, "passenger_ages": [30, 1]})
    assert baby.status_code == 200, baby.text
    assert BABY_WARNING in baby.json()["explanation"]["hidden_catches"]

    toddler = client.post("/advisor/reverse-engineer", json={**common, "passenger_ages": [30, 2]})
    assert toddler.status_code == 200, toddler.text
    assert BABY_WARNING not in toddler.json()["explanation"]["hidden_catches"]


def _plan_report(spec: TripSpec, *, priced: bool = True) -> FinalReport:
    kb = load_seeded_kb(DB_PATH)
    itinerary = _itinerary()
    estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=date(2026, 12, 30))
    if not priced:
        estimate = estimate.model_copy(update={"flight": None, "hotel": None})
    kernel = run_kernel(spec, estimate, kb, booking_date=date(2026, 12, 30))
    return build_final_report(
        spec,
        itinerary,
        estimate,
        kernel,
        retrieve_candidates(spec, kb),
        critic_caveats=[OVER_BUDGET_NOTE, "Another note."],
        explainer=_template_explainer(kernel, estimate.costed_trip.home_currency),
        trace_id="test-budget-flag",
        kb=kb,
    )


def test_a_plan_without_flight_or_hotel_prices_is_low_confidence() -> None:
    assert _plan_report(_spec(), priced=False).confidence < 0.5


def test_over_budget_is_a_flag_and_the_note_is_not_repeated() -> None:
    tight = _spec().model_copy(update={"budget_minor": 1_000_000, "budget_currency": "INR"})
    report = _plan_report(tight)
    assert report.over_budget is True
    assert OVER_BUDGET_NOTE not in report.caveats
    assert "Another note." in report.caveats


def test_budget_flag_follows_the_numbers_not_an_old_note() -> None:
    """A note carried over from an earlier version of the plan must not outlive the overrun."""
    gross = _plan_report(_spec()).budget_totals.gross_minor
    for budget, over in ((gross, False), (gross - 1, True)):
        spec = _spec().model_copy(update={"budget_minor": budget, "budget_currency": "INR"})
        report = _plan_report(spec)
        assert report.over_budget is over
        assert OVER_BUDGET_NOTE not in report.caveats


def test_no_budget_or_another_currency_is_never_flagged() -> None:
    assert _plan_report(_spec()).over_budget is False
    dollars = _spec().model_copy(update={"budget_minor": 1, "budget_currency": "USD"})
    assert _plan_report(dollars).over_budget is False


def test_an_edited_plan_keeps_the_budget_flag() -> None:
    kb = load_seeded_kb(DB_PATH)
    spec = _spec().model_copy(update={"budget_minor": 1_000_000, "budget_currency": "INR"})
    poi = next(p for p in retrieve_candidates(spec, kb).pois)
    edited = recompute_itinerary(
        spec,
        _itinerary(),
        AddItem(day_index=0, poi_id=poi.id, position=0),
        kb,
        booking_date=date(2026, 12, 30),
    )
    assert edited.over_budget is True
