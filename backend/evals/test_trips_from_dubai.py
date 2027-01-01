"""A trip can start in Dubai, and its money is then in dirhams."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from accounts.models import UserProfile
from accounts.store import AccountStore
from agents.estimator import estimate_costed_trip
from agents.explainer import (
    _explainer_system,
    _explainer_user,
    _is_grounded,
    _payment_rows,
    _template_explainer,
)
from agents.gateway_estimator import GatewayEstimateResult, estimate_confirmed_inventory
from agents.kernel import run_kernel
from agents.models import (
    DraftItinerary,
    EstimatorResult,
    ExplainerOutput,
    ItineraryDay,
    KernelResult,
)
from agents.request_parser import parse_trip_request
from api.auth import CSRF_COOKIE, CSRF_HEADER, get_store
from api.confirmed_planning import build_travel_service
from api.main import app
from core.db import KnowledgeBase, load_seeded_kb
from core.models import SpendCategory
from core.trip_models import TripSpec
from gateway.travel.contracts import FlightSearchRequest, HotelSearchRequest, TravelerMix

TODAY = date(2026, 12, 30)
FORM = "DXB to SIN, 2027-02-10 to 2027-02-15, 1 traveler, balanced"


@pytest.fixture(scope="module")
def kb(tmp_path_factory: pytest.TempPathFactory) -> KnowledgeBase:
    return load_seeded_kb(tmp_path_factory.mktemp("kb") / "tripwise.sqlite")


def _spec(text: str, kb: KnowledgeBase) -> TripSpec:
    parsed = parse_trip_request(text, kb, today=TODAY)
    assert parsed.spec is not None, parsed.unresolved
    return parsed.spec


def test_the_starting_city_decides_the_country_and_the_money(kb: KnowledgeBase) -> None:
    dubai = _spec(FORM, kb)
    assert (dubai.origin_city, dubai.home_country, dubai.budget_currency) == ("DXB", "AE", "AED")
    delhi = _spec(FORM.replace("DXB", "DEL"), kb)
    assert (delhi.home_country, delhi.budget_currency) == ("IN", "INR")


@pytest.mark.parametrize(
    ("said", "minor", "currency"),
    [
        ("budget 9000", 900_000, "AED"),  # a bare amount is in the money of the starting city
        ("budget AED 9,000", 900_000, "AED"),
        ("budget of 9000 dirhams", 900_000, "AED"),
        ("budget Dhs 9k", 900_000, "AED"),
        ("budget ₹2 lakh", 20_000_000, "INR"),
        ("budget 2 lakh", 20_000_000, "INR"),  # lakhs are only used for rupees
        ("budget $3000", 300_000, "USD"),
    ],
)
def test_a_budget_is_read_in_the_right_money(
    said: str, minor: int, currency: str, kb: KnowledgeBase
) -> None:
    spec = _spec(f"Dubai to Singapore, 10 Feb 2027 to 15 Feb 2027, {said}", kb)
    assert (spec.budget_minor, spec.budget_currency) == (minor, currency)


def test_dubai_is_still_a_place_to_visit(kb: KnowledgeBase) -> None:
    spec = _spec("From Delhi to Dubai, 10 Feb 2027 to 15 Feb 2027", kb)
    assert (spec.origin_city, spec.destination_city, spec.home_country) == ("DEL", "DXB", "IN")
    same = parse_trip_request("Dubai to Dubai, 10 Feb 2027 to 15 Feb 2027", kb, today=TODAY)
    assert same.spec is None


@pytest.mark.parametrize("currency", ["SGD", "EUR", "GBP", "INR", "USD"])
def test_every_currency_we_have_can_be_turned_into_dirhams(
    currency: str, kb: KnowledgeBase
) -> None:
    rate, dollar = kb.fx_rate(currency, "AED"), kb.fx_rate("USD", "AED")
    assert rate is not None and dollar is not None
    other = 1_000_000 if currency == "USD" else kb.fx_rate("USD", currency).rate_micro
    assert abs(rate.rate_micro * other - dollar.rate_micro * 1_000_000) <= other
    assert "frankfurter.dev" in (rate.provenance.source_url or "")


def test_a_dubai_trip_is_costed_in_dirhams_without_an_invented_fare(kb: KnowledgeBase) -> None:
    spec = _spec(FORM, kb)
    days = [ItineraryDay(date=date(2027, 2, day), items=[]) for day in range(10, 15)]
    itinerary = DraftItinerary(hotel_area_id="marina_bay", days=days)
    estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=TODAY)
    trip = estimate.costed_trip
    assert trip.home_currency == "AED" and {line.currency for line in trip.lines} == {"AED"}
    assert estimate.flight is None
    assert any("No live flight price" in text for text in estimate.assumptions)
    assert estimate.hotel is not None
    rate = kb.fx_rate(estimate.hotel.currency, "AED")
    assert rate is not None
    nightly = estimate.hotel.price_per_night_minor * rate.rate_micro // 1_000_000
    hotel = next(line for line in trip.lines if line.id.startswith("hotel:"))
    assert hotel.amount_minor == nightly * 5
    result = run_kernel(spec, estimate, kb, booking_date=TODAY).optimizer_result
    assert result.gross_minor == sum(line.amount_minor for line in trip.lines)


# Signed-in trips -------------------------------------------------------------


@pytest.fixture
def signed_in(tmp_path: Path) -> Iterator[tuple[TestClient, AccountStore, dict[str, str]]]:
    store = AccountStore.open(tmp_path / "accounts.sqlite")
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app, base_url="https://testserver")
    body = {"email": "dubai@example.com", "password": "correct horse battery"}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/login", json=body).status_code == 200
    yield client, store, {CSRF_HEADER: client.cookies[CSRF_COOKIE]}
    app.dependency_overrides.pop(get_store, None)


ESSENTIALS = {
    "origin": "DXB",
    "destination": "SIN",
    "start_date": "2027-02-10",
    "end_date": "2027-02-15",
    "travelers": 1,
}


def _start(client: TestClient, csrf: dict[str, str]) -> str:
    session = client.post("/planning/sessions", headers=csrf).json()
    answered = client.post(
        f"/planning/sessions/{session['id']}/answers",
        headers=csrf,
        json={
            "question_id": "trip_essentials",
            "expected_version": session["version"],
            "client_event_id": "essentials",
            "payload": ESSENTIALS,
        },
    )
    assert answered.status_code == 200, answered.text
    return str(session["id"])


def _home(store: AccountStore, session_id: str) -> tuple[str, str]:
    from api.conversation import _repo

    user = store.get_user_by_email("dubai@example.com")
    assert user is not None
    session = _repo(store).get(user_id=user.id, session_id=session_id)
    assert session is not None
    return session.home.home_country, session.home.home_currency


def test_a_signed_in_trip_from_dubai_is_in_dirhams(
    signed_in: tuple[TestClient, AccountStore, dict[str, str]],
) -> None:
    client, store, csrf = signed_in
    assert _home(store, _start(client, csrf)) == ("AE", "AED")


def test_a_saved_home_country_wins_over_the_starting_city(
    signed_in: tuple[TestClient, AccountStore, dict[str, str]],
) -> None:
    client, store, csrf = signed_in
    user = store.get_user_by_email("dubai@example.com")
    assert user is not None
    store.put_profile(
        UserProfile(
            user_id=user.id,
            display_name="Test traveler",
            home_country="IN",
            home_currency="INR",
            updated_at=datetime(2026, 12, 30, tzinfo=UTC),
        )
    )
    assert _home(store, _start(client, csrf)) == ("IN", "INR")


@pytest.mark.parametrize(
    ("budget", "band"),
    [("AED 2,000", "tight"), ("AED 5,000", "medium"), ("AED 20,000", "generous")],
)
def test_the_planner_is_told_how_large_a_dirham_budget_is(
    budget: str, band: str, kb: KnowledgeBase
) -> None:
    from agents.planner_brief import _budget_band

    assert _budget_band(_spec(f"{FORM}, budget {budget}", kb)) == band


def test_places_promise_prices_only_while_live_prices_are_on(
    signed_in: tuple[TestClient, AccountStore, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    for live in (False, True):
        monkeypatch.setattr("api.plan_options.live_prices_enabled", lambda live=live: live)
        origins = signed_in[0].get("/planning/options").json()["origins"]
        assert [(o["code"], o["country_code"], o["prices_available"]) for o in origins] == [
            ("DEL", "IN", live),
            ("BOM", "IN", live),
            ("DXB", "AE", live),
        ]


# Sentences -------------------------------------------------------------------


def _costed(kb: KnowledgeBase, text: str) -> tuple[TripSpec, EstimatorResult, KernelResult]:
    spec = _spec(text, kb)
    days = [ItineraryDay(date=date(2027, 2, day), items=[]) for day in range(10, 15)]
    itinerary = DraftItinerary(hotel_area_id="marina_bay", days=days)
    estimate = estimate_costed_trip(spec, itinerary, kb, booking_date=TODAY)
    return spec, estimate, run_kernel(spec, estimate, kb, booking_date=TODAY)


def test_the_plans_own_sentences_are_in_dirhams(kb: KnowledgeBase) -> None:
    _, estimate, kernel = _costed(kb, FORM)
    total = kernel.optimizer_result.gross_minor // 100
    summary = _template_explainer(kernel, "AED").summary
    rows = _payment_rows(kernel.optimizer_result.assignments, kb)
    assert f"AED {total:,}" in summary
    assert "₹" not in summary + "".join(row.action_sentence for row in rows)
    assert any(row.action_sentence.startswith("Pay AED ") for row in rows)


def test_a_model_written_summary_may_only_use_the_dirham_amounts(kb: KnowledgeBase) -> None:
    _, estimate, kernel = _costed(kb, FORM)
    total = f"{kernel.optimizer_result.gross_minor // 100:,}"

    def grounded(summary: str) -> bool:
        written = ExplainerOutput(summary=summary, itinerary_overview="", payment_overview="")
        return _is_grounded(written, estimate, kernel)

    assert grounded(f"The trip costs AED {total}.")
    assert grounded(f"The trip costs {total} dirhams.")
    assert not grounded("The trip costs AED 123.")
    assert not grounded(f"The trip costs ₹{total}.")
    assert not grounded(f"The trip costs {total} rupees.")
    assert not grounded(f"The trip costs USD {total}.")


def test_the_model_is_given_and_asked_for_dirhams(kb: KnowledgeBase) -> None:
    spec, estimate, kernel = _costed(kb, FORM)
    day = ItineraryDay(date=date(2027, 2, 10), items=[])
    itinerary = DraftItinerary(hotel_area_id="marina_bay", days=[day])
    asked = _explainer_system("AED") + _explainer_user(spec, itinerary, estimate, kernel, [])
    assert "₹" not in asked and "rupee" not in asked
    assert f"AED {kernel.optimizer_result.gross_minor // 100:,}" in asked


# Signed-in plans look prices up as a request, so they take another path ---------


def _signed_in(kb: KnowledgeBase, origin: str, currency: str) -> GatewayEstimateResult:
    spec = _spec(FORM.replace("DXB", origin), kb)
    party = TravelerMix(adults=1)
    now = datetime(2026, 12, 30, tzinfo=UTC)
    service = build_travel_service(kb, plan_id="dubai", now=lambda: now)
    snapshot = asyncio.run(
        service.search(
            FlightSearchRequest(
                origin=origin,
                destination="SIN",
                depart_date=spec.start_date,
                return_date=spec.end_date,
                travelers=party,
                cabin="economy",
                currency=currency,
            ),
            HotelSearchRequest(
                city="Singapore",
                check_in=spec.start_date,
                check_out=spec.end_date,
                travelers=party,
                rooms=1,
                style="balanced",
                currency=currency,
            ),
        )
    )
    days = [ItineraryDay(date=date(2027, 2, day), items=[]) for day in range(10, 15)]
    itinerary = DraftItinerary(hotel_area_id="marina_bay", days=days)
    return estimate_confirmed_inventory(spec, itinerary, kb, snapshot, booking_date=TODAY)


def _hotel_minor(result: GatewayEstimateResult) -> int:
    lines = result.estimate.costed_trip.lines
    return next(x.amount_minor for x in lines if x.category is SpendCategory.HOTELS)


def test_a_signed_in_dubai_plan_keeps_the_hotel_and_says_the_flight_is_missing(
    kb: KnowledgeBase,
) -> None:
    dubai, delhi = _signed_in(kb, "DXB", "AED"), _signed_in(kb, "DEL", "INR")
    rate = kb.fx_rate("INR", "AED")
    assert rate is not None
    nights = 5
    each_night = _hotel_minor(delhi) // nights
    assert _hotel_minor(dubai) == each_night * rate.rate_micro // 1_000_000 * nights
    assert dubai.estimate.hotel is not None
    assert (
        "No live flight price was found from Dubai to Singapore, so flights are not in the budget."
        in dubai.estimate.assumptions
    )
    assert not any("not in the budget" in note for note in delhi.estimate.assumptions)


def test_a_price_we_cannot_convert_is_left_out_and_said(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    rate = kb.fx_rate
    monkeypatch.setattr(kb, "fx_rate", lambda a, b: None if a == "INR" else rate(a, b))
    result = _signed_in(kb, "DXB", "AED")
    lines = result.estimate.costed_trip.lines
    assert SpendCategory.HOTELS not in {line.category for line in lines}
    assert (
        "No hotel price we have can be used for this trip, so a hotel is not in the budget."
        in result.estimate.assumptions
    )


def test_a_budget_in_another_money_does_not_drop_the_prices(kb: KnowledgeBase) -> None:
    assert _hotel_minor(_signed_in(kb, "DEL", "USD")) == _hotel_minor(_signed_in(kb, "DEL", "INR"))
