"""Any place on earth can be planned: found by name, given real sights and the right airports."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient

from agents.explainer import area_display_name
from agents.gateway_estimator import (
    _hotel_area_matches,
    estimate_costed_trip_with_live_gateway,
    public_inventory_note,
)
from agents.places import flight_airports, home_country_of, search_places, what_place
from agents.request_parser import parse_trip_request
from agents.retrieval import retrieve_candidates
from api.main import app
from core.db import KnowledgeBase, load_kb
from core.trip_models import DraftItinerary, ItineraryDay, ItineraryItem, TripSpec
from gateway import live_places
from gateway.catalog.regions import get_region
from gateway.travel.contracts import HotelQuote
from gateway.weather.contracts import WeatherLocation, plain_label

RECORDED = Path(__file__).parent / "fixtures" / "places_timbuktu_2026-12-31.json"
TODAY = date(2026, 12, 31)
WHEN = ", 10 Mar 2027 to 15 Mar 2027, 2 travelers"
TIMBUKTU, TOKYO, KYOTO, BALI = "G2449067", "G1850147", "G1857910", "Q4648"


@pytest.fixture(scope="module")
def kb() -> KnowledgeBase:
    return load_kb()


# Names ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "label", "country"),
    [
        ("Timbuktu", "Timbuktu", "ML"),
        ("tokyo", "Tokyo", "JP"),
        ("Bali", "Bali", "ID"),
        ("Cordoba, Spain", "Córdoba", "ES"),
        ("Goa", "Goa", "IN"),
        ("São Tomé", "São Tomé", "ST"),
        ("Hallstatt", "Hallstatt", "AT"),
        ("Machu Picchu", "Machu Picchu", "PE"),
        ("KIX", "", "JP"),
    ],
)
def test_a_name_means_the_place_most_people_mean(text: str, label: str, country: str) -> None:
    code = what_place(text).code
    region = get_region(code or "")
    assert region is not None and region.country_code == country
    assert label in region.city_name


def test_a_country_is_answered_with_towns_to_choose_from() -> None:
    answer = what_place("Japan")
    assert answer.code is None
    assert answer.problem is not None and "Tokyo" in answer.problem


def test_an_unknown_name_is_never_guessed() -> None:
    assert what_place("Xyzzyqq") == what_place("")
    assert search_places("Xyzzyqq") == []


@pytest.mark.parametrize(
    ("text", "route"),
    [
        ("Delhi to Timbuktu", ("DEL", TIMBUKTU)),
        ("from delhi to kyoto", ("DEL", KYOTO)),
        ("Trip to Bali from Bangalore", ("BLR", BALI)),
    ],
)
def test_a_written_trip_to_anywhere_is_read(
    kb: KnowledgeBase, text: str, route: tuple[str, str]
) -> None:
    parsed = parse_trip_request(text + WHEN, kb, today=TODAY)
    assert parsed.spec is not None, parsed.unresolved
    origin = get_region(parsed.spec.origin_city)
    wanted = get_region(route[0])
    assert origin is not None and wanted is not None and origin.city_name == wanted.city_name
    assert parsed.spec.destination_city == route[1]


def test_a_trip_starts_only_where_we_know_the_cards(kb: KnowledgeBase) -> None:
    assert home_country_of(KYOTO) is None
    parsed = parse_trip_request("Kyoto to Reykjavik" + WHEN, kb, today=TODAY)
    assert parsed.spec is None and "Kyoto" in " ".join(parsed.unresolved)


# Airports ---------------------------------------------------------------------


def test_every_airport_of_a_city_counts() -> None:
    near, _ = flight_airports(TOKYO)
    assert {"HND", "NRT"} <= set(near)


def test_a_town_without_flights_offers_large_airports_farther_away() -> None:
    near, farther = flight_airports(TIMBUKTU)
    assert "TOM" in near and "BKO" in farther


# Sights -----------------------------------------------------------------------


def _replay() -> httpx.Client:
    """The map's and Wikidata's own answers about Timbuktu, recorded on 2026-12-31."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))["replies"]

    def answer(request: httpx.Request) -> httpx.Response:
        reply = replies.pop(0)
        assert request.url.host == reply["host"]
        return httpx.Response(reply["status"], json=reply["reply"])

    return httpx.Client(transport=httpx.MockTransport(answer))


def _spec(destination: str) -> TripSpec:
    return TripSpec.model_validate(
        {
            "home_country": "IN",
            "origin_city": "DEL",
            "destination_city": destination,
            "start_date": "2027-03-10",
            "end_date": "2027-03-15",
            "travelers": 2,
            "budget_currency": "INR",
            "style": "balanced",
            "pace": "moderate",
            "wallet": {"card_ids": [], "points_balances": {}},
        }
    )


def test_real_sights_are_fetched_once_and_then_kept(
    kb: KnowledgeBase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(live_places.OFF)
    monkeypatch.setenv(live_places.ANONYMOUS_DAILY_FETCH_LIMIT_ENV, "5")
    monkeypatch.setattr(live_places, "places_root", lambda: tmp_path)
    monkeypatch.setattr(live_places, "http_client", _replay)
    found = retrieve_candidates(_spec(TIMBUKTU), kb)
    names = " ".join(poi.name for poi in found.pois)
    assert "Djinguereber" in names and "Sankore" in names
    assert "Restaurant" in names

    def nobody() -> httpx.Client:
        raise AssertionError("asked again")

    monkeypatch.setattr(live_places, "http_client", nobody)
    again = retrieve_candidates(_spec(TIMBUKTU), kb)
    assert [poi.id for poi in again.pois] == [poi.id for poi in found.pois]


def test_nothing_is_made_up_when_the_map_does_not_answer(
    kb: KnowledgeBase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(live_places.OFF)
    monkeypatch.setenv(live_places.ANONYMOUS_DAILY_FETCH_LIMIT_ENV, "5")
    monkeypatch.setattr(live_places, "places_root", lambda: tmp_path)
    down = httpx.MockTransport(lambda _request: httpx.Response(504))
    monkeypatch.setattr(live_places, "http_client", lambda: httpx.Client(transport=down))
    assert retrieve_candidates(_spec(TIMBUKTU), kb).pois == []


def test_a_map_that_did_not_answer_is_not_asked_again_by_every_plan(
    kb: KnowledgeBase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(live_places.OFF)
    monkeypatch.setenv(live_places.ANONYMOUS_DAILY_FETCH_LIMIT_ENV, "5")
    monkeypatch.setattr(live_places, "places_root", lambda: tmp_path)
    asked: list[int] = []

    def down(_request: httpx.Request) -> httpx.Response:
        asked.append(1)
        return httpx.Response(504)

    transport = httpx.MockTransport(down)
    monkeypatch.setattr(live_places, "http_client", lambda: httpx.Client(transport=transport))
    assert retrieve_candidates(_spec(TIMBUKTU), kb).pois == []
    first = len(asked)
    assert first > 0
    assert retrieve_candidates(_spec(TIMBUKTU), kb).pois == []
    assert len(asked) == first  # the second plan waited on nobody
    live_places.forget_failed_fetches()
    monkeypatch.setattr(live_places, "http_client", _replay)
    assert retrieve_candidates(_spec(TIMBUKTU), kb).pois != []


# Prices -----------------------------------------------------------------------


def test_a_search_that_was_never_sent_is_not_called_an_empty_result(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for switch in ("GATEWAY", "KIWI", "TRIVAGO"):
        monkeypatch.setenv(f"TRIPWISE_{switch}_LIVE_ENABLED", "1")
    monkeypatch.setattr("gateway.travel.mcp_readonly.DAILY_CALL_LIMIT", 0)
    plan = DraftItinerary(hotel_area_id="unknown", days=[ItineraryDay(date=date(2027, 3, 10))])
    answer = estimate_costed_trip_with_live_gateway(
        _spec(TIMBUKTU),
        plan,
        kb,
        booking_date=TODAY,
        plan_id="limit",
        budget_db_path=tmp_path / "calls.sqlite",
    )
    told = " ".join(answer.estimate.assumptions)
    assert "did not look for a flight price" in told and "did not look for a hotel price" in told
    assert "price was found" not in told
    shown = answer.inventory_summary.limitations
    assert sum("Kiwi" in line or "kiwi" in line for line in shown) == 1


@pytest.mark.parametrize(
    ("note", "words"),
    [
        ("gateway:flight:kiwi:fallback:budget_exhausted", "Kiwi was not asked"),
        ("gateway:hotel:openbnb:disabled", "Airbnb was not asked"),
        ("gateway:hotel:trivago:fallback:no_results", "Trivago had no hotel prices"),
    ],
)
def test_sources_are_described_in_plain_words(note: str, words: str) -> None:
    assert words in public_inventory_note(note)
    assert "ample" not in public_inventory_note(note)


# Hotels, weather and names on the page -------------------------------------------


def _stay(lat: float, lon: float) -> HotelQuote:
    return cast(HotelQuote, SimpleNamespace(area_id=None, lat=lat, lon=lon))


def test_a_hotel_near_the_planned_stops_fits_an_area_known_only_by_name(kb: KnowledgeBase) -> None:
    stops = [  # Kiyomizu-dera, Maruyama Park, Kyoto National Museum and Kinkaku-ji
        (34.9949, 135.7850),
        (35.0036, 135.7808),
        (34.9900, 135.7731),
        (35.0394, 135.7292),
    ]
    items = [ItineraryItem(poi_id=str(n), lat=at[0], lon=at[1]) for n, at in enumerate(stops)]
    plan = DraftItinerary(
        hotel_area_id="geo-cell:g1857910:shimogyo_ward",
        days=[ItineraryDay(date=date(2027, 3, 10), items=items)],
    )
    station, osaka = _stay(34.9858, 135.7588), _stay(34.7025, 135.4959)
    assert _hotel_area_matches(station, plan, kb, "Kyoto")
    assert not _hotel_area_matches(osaka, plan, kb, "Kyoto")


def test_names_with_accents_never_stop_a_plan() -> None:
    for name in ("Reykjavík", "São Tomé", "Xi'an", "Nukuʻalofa"):
        assert WeatherLocation(latitude=1.0, longitude=1.0, label=plain_label(name)).label == name
    assert plain_label("<script>") is None


def test_an_area_is_shown_by_its_name_not_its_code() -> None:
    assert area_display_name("geo-cell:g1857910:shimogyo_ward") == "Shimogyo Ward"


# The search box -----------------------------------------------------------------


def _places(**asked: Any) -> list[dict[str, Any]]:
    reply = TestClient(app).get("/planning/places", params=asked)
    assert reply.status_code == 200
    return list(reply.json()["places"])


def test_the_search_box_finds_any_place_and_says_which_one() -> None:
    first = _places(q="timbuk")[0]
    assert (first["code"], first["name"], first["country_name"]) == (TIMBUKTU, "Timbuktu", "Mali")
    assert first["can_start"] is False


def test_the_start_box_offers_only_places_a_trip_can_start_from() -> None:
    found = _places(q="hyderabad", start=True)
    assert found and all(place["can_start"] for place in found)
    assert _places(q="timbuktu", start=True) == []


def test_ideas_are_offered_even_without_the_prepared_cities(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRIPWISE_EXCLUDE_PREPARED_CITIES", "1")
    ideas = TestClient(app).get("/planning/options").json()["destinations"]
    assert [place["name"] for place in ideas] == ["Tokyo", "Hong Kong", "San Francisco"]


def test_saved_codes_get_their_names_back() -> None:
    assert [place["name"] for place in _places(code=[TOKYO, "G999999999", KYOTO])] == [
        "Tokyo",
        "Kyoto",
    ]
