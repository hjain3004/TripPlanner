"""Which found prices a couple or a family may use, and what a search says about them. Offline."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from agents.gateway_estimator import (
    _select_live_flight_candidate,
    _select_live_hotel_candidate,
    estimate_confirmed_inventory,
)
from api.main import app
from core.models import UserWallet
from evals.test_gateway_pipeline_wiring import (
    ADAPTERS_DIR,
    _fixture_factories,
    _itinerary,
    _seeded_kb,
    _spec,
)
from gateway.travel.adapters.trivago.normalize import normalize_trivago_hotels, offer_occupancy
from gateway.travel.contracts import (
    FlightSearchRequest,
    HotelQuote,
    HotelSearchRequest,
    TravelerMix,
)
from gateway.travel.mcp_readonly import RawMcpToolResponse
from gateway.travel.price_scope import hotel_price_scope
from gateway.travel.product import TravelInventorySnapshot

NOW = datetime(2026, 12, 1, tzinfo=UTC)
CONFIRMED = "trivago_link_confirms_rooms_and_guests"
LINK = "https://www.trivago.in/en-IN/lm/x?search=100-1%3Bdr-20261227-20261230"


@pytest.fixture(autouse=True)
def _clear_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


def _hotel_search(party: TravelerMix, rooms: int = 1, **more: Any) -> HotelSearchRequest:
    return HotelSearchRequest(
        city="Singapore",
        check_in=date(2026, 12, 27),
        check_out=date(2026, 12, 30),
        travelers=party,
        rooms=rooms,
        area_ids=["marina_bay"],
        style="balanced",
        currency="INR",
        **more,
    )


def _saved_answer() -> str:
    """Text of the real Trivago answer to a search for two adults in one room."""
    raw = json.loads(
        (ADAPTERS_DIR / "trivago/fixtures/search_hotels_singapore_live.json").read_text()
    )
    return str(raw["content"][0]["text"])


def _hotels(text: str, party: TravelerMix, rooms: int = 1) -> list[HotelQuote]:
    raw = RawMcpToolResponse(
        provider_id="trivago", tool_name="trivago-accommodation-search", text_blocks=[text]
    )
    return normalize_trivago_hotels(raw, _hotel_search(party, rooms), now=NOW)


# Who an offer is for


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("%3Brc-1-2", (1, 2, ())),
        ("%3Brc-1-1", (1, 1, ())),
        ("%3Brc-2-2", (2, 2, ())),
        ("%3Brc-1-2-7", (1, 2, (7,))),
        ("%3Brc-1-2-18", None),
        ("%3Brc-1-2-7-5", None),  # how a link shows two children has not been seen
        ("%3Brc-0-2", None),
        ("%3Brc-x", None),
        ("", None),
        ("%3Brc-1-1%3Brc-1-2", None),
    ],
)
def test_offer_link_says_who_it_is_for(code: str, expected: object) -> None:
    assert offer_occupancy(LINK + code) == expected


def test_no_link_says_nothing() -> None:
    assert offer_occupancy(None) is None
    assert offer_occupancy("https://www.trivago.in/en-IN/lm/x") is None


def test_saved_two_adult_answer_is_confirmed_on_every_offer() -> None:
    quotes = _hotels(_saved_answer(), TravelerMix(adults=2))
    assert quotes and all(CONFIRMED in quote.evidence.notes for quote in quotes)


def test_offer_for_someone_else_is_dropped_and_the_rest_kept() -> None:
    couple = TravelerMix(adults=2)
    everyone = _hotels(_saved_answer(), couple)
    fewer = _hotels(_saved_answer().replace("rc-1-2", "rc-1-1", 1), couple)
    assert [quote.id for quote in fewer] == [quote.id for quote in everyone[1:]]


# Which prices count


def test_couple_can_use_a_confirmed_hotel_price() -> None:
    quote = _hotels(_saved_answer(), TravelerMix(adults=2))[0]
    scope = hotel_price_scope(quote)
    assert (scope.cost_eligible, scope.travelers, scope.rooms) == (True, 2, 1)


def test_couple_without_a_guest_code_is_refused() -> None:
    quote = _hotels(_saved_answer().replace("rc-1-2", "rc-x"), TravelerMix(adults=2))[0]
    assert not hotel_price_scope(quote).cost_eligible


# Who is searching, their children's ages, rooms, and which found prices they may use.
GROUPS = [
    (TravelerMix(adults=2), [], 1, True, True),
    (TravelerMix(adults=2, children=1), [7], 1, True, True),
    # Two rooms: some sites' totals look like the price of one room, and the cheapest wins.
    (TravelerMix(adults=2), [], 2, False, True),
    (TravelerMix(adults=3), [], 1, False, True),  # three adults in one room
    (TravelerMix(adults=2, children=2), [7, 5], 1, False, True),  # two children in a room
    (TravelerMix(adults=2, children=1), [7], 2, False, True),  # a child and two rooms
    (TravelerMix(adults=1, children=1), [7], 1, False, True),
    (TravelerMix(adults=2, infants=1), [1], 1, False, False),  # under two
]


def _snapshot(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    party: TravelerMix,
    rooms: int,
    ages: list[int] | None = None,
) -> Any:
    from api.confirmed_planning import build_travel_service

    for name in ("GATEWAY", "KIWI", "TRIVAGO"):
        monkeypatch.setenv(f"TRIPWISE_{name}_LIVE_ENABLED", "1")
    kb = _seeded_kb(tmp_path)
    factories = _fixture_factories(tmp_path, adults=party.adults)
    # Say what each service would say back: Kiwi repeats the party, Trivago the rooms and guests.
    for path in tmp_path.glob(f"{party.adults}_adults_*"):
        raw = json.loads(path.read_text())
        text = raw["content"][0]["text"].replace(
            f"rc-1-{party.adults}", "-".join(map(str, ["rc", rooms, party.adults, *(ages or [])]))
        )
        if "kiwi" not in path.name and "hotels" not in path.name:
            answer = json.loads(text)
            answer["passengers"].update(children=party.children, infants=party.infants)
            text = json.dumps(answer)
        raw["content"][0]["text"] = text
        path.write_text(json.dumps(raw))
    service = build_travel_service(
        kb,
        plan_id="group",
        now=lambda: NOW,
        gateway_factories=factories,
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=date(2026, 12, 27),
        return_date=date(2026, 12, 30),
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    return kb, asyncio.run(
        service.search(flight, _hotel_search(party, rooms, children_ages=ages or []))
    )


@pytest.mark.parametrize(("party", "ages", "rooms", "hotel_ok", "flight_ok"), GROUPS)
def test_each_group_uses_only_proven_prices_and_is_told_why(
    party: TravelerMix,
    ages: list[int],
    rooms: int,
    hotel_ok: bool,
    flight_ok: bool,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    kb, snapshot = _snapshot(monkeypatch, tmp_path, party, rooms, ages)
    hotels = [q for q in snapshot.hotels if q.evidence.provider_id == "trivago"]
    flights = [q for q in snapshot.flights if q.evidence.provider_id == "kiwi"]
    assert hotels and {snapshot.hotel_scopes[q.id].cost_eligible for q in hotels} == {hotel_ok}
    assert flights and {snapshot.flight_scopes[q.id].cost_eligible for q in flights} == {flight_ok}
    travelers = party.adults + party.children + party.infants
    summary_of = estimate_confirmed_inventory(
        _spec(travelers=travelers), _itinerary(), kb, snapshot, booking_date=NOW.date()
    )
    summary = summary_of.summary
    codes = [d.code for d in summary.diagnostics]
    assert codes.count("room_capacity_unverified") == (0 if hotel_ok else 1)
    assert codes.count("group_price_unverified") == (0 if flight_ok else 1)
    # A price that is refused must not also claim to be for this group.
    refused = [
        q
        for q in summary.alternatives
        if q.provider_id == ("trivago" if not hotel_ok else None)
        or q.provider_id == ("kiwi" if not flight_ok else None)
    ]
    assert not [n for q in refused for n in q.limitations if "priced this for" in n]
    assert summary.flight is not None
    assert (summary.flight.provider_id == "kiwi") == flight_ok
    if hotel_ok:
        assert summary.hotel is not None and summary.hotel.provider_id == "trivago"
    elif rooms == 1:
        assert summary.hotel is not None and summary.hotel.provider_id == "sample_travel_adapter"
    else:  # a sample price is for one room, so there is no honest price to use
        assert summary.hotel is None
        assert any("has no hotel in it" in note for note in summary.limitations)
    # A found total is for everyone, so it goes in as given.
    lines = {x.category.value: x.amount_minor for x in summary_of.estimate.costed_trip.lines}
    if flight_ok:
        assert lines["flights"] == summary.flight.source_amount_minor
    if hotel_ok and summary.hotel is not None:
        assert lines["hotels"] == summary.hotel.source_amount_minor


def test_group_bags_are_described_as_everyones(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def bags(adults: int) -> list[str]:
        folder = tmp_path / str(adults)
        folder.mkdir()
        kb, snapshot = _snapshot(monkeypatch, folder, TravelerMix(adults=adults), 1)
        flight = estimate_confirmed_inventory(
            _spec(travelers=adults), _itinerary(), kb, snapshot, booking_date=NOW.date()
        ).summary.flight
        assert flight is not None and flight.provider_id == "kiwi"
        return [note for note in flight.limitations if note.startswith("Baggage")]

    assert bags(1)[0].startswith("Baggage reported by the provider: ")
    assert bags(2)[0].startswith("Baggage reported by the provider, for everyone together: ")


def test_offer_that_leaves_out_the_child_is_dropped() -> None:
    raw = RawMcpToolResponse(
        provider_id="trivago",
        tool_name="trivago-accommodation-search",
        text_blocks=[_saved_answer()],
    )
    family = TravelerMix(adults=2, children=1)
    named = _hotel_search(family, children_ages=[7])
    assert normalize_trivago_hotels(raw, named, now=NOW) == []
    # A plan saved before ages were kept cannot tell, so nothing is confirmed for it.
    unnamed = normalize_trivago_hotels(raw, _hotel_search(family), now=NOW)
    assert unnamed and not any(hotel_price_scope(q).cost_eligible for q in unnamed)


@pytest.mark.parametrize("age", [6, 8])
def test_offer_for_a_child_of_another_age_is_dropped(age: int) -> None:
    raw = RawMcpToolResponse(
        provider_id="trivago",
        tool_name="trivago-accommodation-search",
        text_blocks=[_saved_answer().replace("rc-1-2", f"rc-1-2-{age}")],
    )
    request = _hotel_search(TravelerMix(adults=2, children=1), children_ages=[7])
    assert normalize_trivago_hotels(raw, request, now=NOW) == []


def test_quick_and_signed_in_planners_agree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from agents.gateway_estimator import estimate_costed_trip_with_live_gateway

    kb, snapshot = _snapshot(monkeypatch, tmp_path, TravelerMix(adults=2), 1)
    signed_in = estimate_confirmed_inventory(
        _spec(travelers=2), _itinerary(), kb, snapshot, booking_date=NOW.date()
    ).summary
    quick = estimate_costed_trip_with_live_gateway(
        _spec(travelers=2),
        _itinerary(),
        kb,
        booking_date=NOW.date(),
        plan_id="quick",
        provider_factories=_fixture_factories(tmp_path, adults=2),
        budget_db_path=tmp_path / "quick.sqlite",
        now=lambda: NOW,
    ).inventory_summary
    assert quick.hotel is not None and signed_in.hotel is not None
    assert quick.hotel.quote_id == signed_in.hotel.quote_id
    assert quick.hotel.price_scope == signed_in.hotel.price_scope
    # The signed-in planner also leaves out flights in another cabin; compare what both show.
    scopes = {**snapshot.hotel_scopes, **snapshot.flight_scopes}
    shared = [q for q in quick.alternatives if q.quote_id in scopes]
    assert {q.domain for q in shared} == {"hotel", "flight"}
    assert all(q.price_scope == scopes[q.quote_id] for q in shared)


def test_a_price_for_fewer_people_is_never_used_for_more(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    kb, snapshot = _snapshot(monkeypatch, tmp_path, TravelerMix(adults=1), 1)
    hotels = [q for q in snapshot.hotels if q.evidence.provider_id == "trivago"]
    flights = [q for q in snapshot.flights if q.evidence.provider_id == "kiwi"]
    couple = _spec(travelers=2)
    hotel, why_hotel = _select_live_hotel_candidate(
        hotels, couple, kb, "INR", itinerary=_itinerary()
    )
    flight, why_flight = _select_live_flight_candidate(flights, couple, kb, "INR")
    assert hotel is None and flight is None
    assert [d.code for d in why_hotel] == ["room_capacity_unverified"]
    assert [d.code for d in why_flight] == ["group_price_unverified"]


def test_couples_totals_are_never_multiplied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Plan, edit a day, swap there and back, save and reopen: always exactly the offers' totals."""
    import api.confirmed_planning as planning_api
    import api.main as api_main
    import evals.a4_support as support
    from evals.test_selection_swap_seam import _apply

    for name in ("GATEWAY", "KIWI", "TRIVAGO"):
        monkeypatch.setenv(f"TRIPWISE_{name}_LIVE_ENABLED", "1")
    kb = _seeded_kb(tmp_path)
    build = planning_api.build_travel_service

    def replay(kb: Any, **kwargs: Any) -> Any:
        return build(
            kb,
            **{
                **kwargs,
                "now": lambda: datetime.now(UTC),  # sessions run on the real clock
                "gateway_factories": _fixture_factories(tmp_path, adults=2),
                "gateway_budget_db_path": tmp_path / "budget.sqlite",
            },
        )

    monkeypatch.setattr(planning_api, "build_travel_service", replay)
    monkeypatch.setattr(api_main, "get_kb", lambda: kb)
    monkeypatch.setattr(
        support, "_spec", lambda wallet: _spec(travelers=2).model_copy(update={"wallet": wallet})
    )
    monkeypatch.setattr(support, "_itinerary", _itinerary)
    answers = [dict(row) for row in support.INTERVIEW_PAYLOADS]
    answers[0].update(start_date="2026-12-27", end_date="2026-12-30")
    answers[2]["budget_minor"] = 50_000_000
    answers[3]["max_stops"] = None
    answers[6]["interests"] = ["nature", "food"]
    monkeypatch.setattr(support, "INTERVIEW_PAYLOADS", answers)
    client, _ = support.signed_in_client(tmp_path, email="couple@example.com")
    session, _job = support.finished_plan(
        client, support.PlanningKit(monkeypatch, tmp_path), wallet=UserWallet(card_ids=[])
    )
    base = f"/planning/sessions/{session['id']}"
    made = client.post(f"{base}/workspace", headers=support.csrf(client), json={"source": "job"})
    assert made.status_code == 200, made.text
    options = client.get(f"{base}/hotel-selection").json()
    first = options["selected"]
    assert first["provider_id"] == "trivago"
    other = next(q for q in options["alternatives"] if q["provider_id"] == "trivago")

    def hotel_amount(report: dict[str, Any]) -> int:
        flights = [x for x in report["costed_trip"]["lines"] if x["category"] == "flights"]
        flight = report["travel_inventory"]["flight"]
        assert flight["provider_id"] == "kiwi"
        assert [x["amount_minor"] for x in flights] == [flight["source_amount_minor"]]
        rows = [x for x in report["costed_trip"]["lines"] if x["category"] == "hotels"]
        assert len(rows) == 1
        return int(rows[0]["amount_minor"])

    assert hotel_amount(made.json()["report"]) == first["source_amount_minor"]
    edit = {"op": "remove_item", "poi_id": "sg-hawker-maxwell", "day_index": 0}
    action = {"action": {"kind": "deterministic_edit", "edit": edit}}
    edited = _apply(client, base, "actions", "edit", action)
    assert hotel_amount(edited["report"]) == first["source_amount_minor"]
    held = edited
    for event, quote in (("there", other), ("back", first)):
        selection = {
            "kind": "hotel_selection",
            "source": "inventory_quote",
            "quote_id": quote["quote_id"],
        }
        held = _apply(client, base, "hotel-selection/preview", event, {"selection": selection})
        assert hotel_amount(held["report"]) == quote["source_amount_minor"]
    saved = client.post(
        "/account/trips",
        headers=support.csrf(client),
        json={
            "session_id": session["id"],
            "client_event_id": "save",
            "source_result_id": held["current_result_id"],
            "expected_workspace_version": held["version"],
        },
    )
    assert saved.status_code == 201, saved.text
    trip = saved.json()["trip"]["id"]
    reopened = client.get(f"/account/trips/{trip}/revisions/1").json()["report"]
    assert hotel_amount(reopened) == first["source_amount_minor"]
    assert reopened["travel_inventory"]["hotel"]["quote_id"] == first["quote_id"]


# Children's ages


def _family_requests(ages: list[int]) -> tuple[FlightSearchRequest, HotelSearchRequest]:
    from agents.confirmed_trip import build_inventory_requests, compile_confirmed_input
    from evals.cp4_support import make_brief
    from planning.contracts import ConfirmedBriefSnapshot

    brief = make_brief()
    assert brief.purpose_and_party is not None
    party = brief.purpose_and_party.model_copy(update={"adults": 2, "children_ages": ages})
    essentials = brief.trip_essentials.model_copy(update={"travelers": 2 + len(ages)})
    family = brief.model_copy(update={"purpose_and_party": party, "trip_essentials": essentials})
    confirmed = ConfirmedBriefSnapshot(revision=1, brief=family, confirmed_at=NOW)
    return build_inventory_requests(compile_confirmed_input(confirmed), _itinerary())


def _trivago_args(request: HotelSearchRequest) -> dict[str, Any]:
    from gateway.travel.adapters.trivago.adapter import TrivagoAdapter
    from gateway.travel.mcp_readonly import McpCallBudget

    adapter = TrivagoAdapter(
        transport=None,  # type: ignore[arg-type]
        budget=McpCallBudget(None, provider_id="trivago"),
        plan_id="ages",
        now=lambda: NOW,
        live_enabled=False,
    )
    return adapter._build_search_args(request)


def test_hotel_search_sends_each_childs_age() -> None:
    party = TravelerMix(adults=2, children=1, infants=1)
    args = _trivago_args(_hotel_search(party, children_ages=[7, 1]))
    assert (args["adults"], args["children"], args["children_ages"]) == (2, 2, "7-1")


def test_adults_only_search_is_unchanged() -> None:
    args = _trivago_args(_hotel_search(TravelerMix(adults=2)))
    assert "children" not in args and "children_ages" not in args


def test_ages_must_match_the_number_of_children() -> None:
    with pytest.raises(ValueError, match="children_ages"):
        _hotel_search(TravelerMix(adults=2, children=2), children_ages=[7])
    # Plans saved before ages were kept have none.
    assert _hotel_search(TravelerMix(adults=2, children=2)).children_ages == []


def test_teenagers_are_searched_as_adults_on_flights() -> None:
    flight, hotel = _family_requests([13, 7, 1])
    assert flight.travelers == TravelerMix(adults=3, children=1, infants=1)
    assert hotel.travelers == TravelerMix(adults=2, children=2, infants=1)
    assert hotel.children_ages == [13, 7, 1]


def test_family_plan_saved_before_this_change_is_refused_cleanly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import evals.a4_support as support
    from api import post_plan
    from evals.test_selection_swap_seam import _versions

    trip_spec = support._spec
    monkeypatch.setattr(
        support, "_spec", lambda wallet: trip_spec(wallet).model_copy(update={"travelers": 3})
    )
    answers = [dict(row) for row in support.INTERVIEW_PAYLOADS]
    answers[0]["travelers"] = 3
    answers[1]["children_ages"] = [7]
    monkeypatch.setattr(support, "INTERVIEW_PAYLOADS", answers)
    client, _ = support.signed_in_client(tmp_path, email="family@example.com")
    session, _job = support.finished_plan(client, support.PlanningKit(monkeypatch, tmp_path))
    read = post_plan._hotel_snapshot

    def saved_before(loaded: Any) -> Any:
        """The plan's stored hotel search, as it was written before ages were kept."""
        stored = json.loads(read(loaded).model_dump_json())
        assert stored["hotel_request"].pop("children_ages") == [7]
        return TravelInventorySnapshot.model_validate(stored)

    base = f"/planning/sessions/{session['id']}"
    made = client.post(f"{base}/workspace", headers=support.csrf(client), json={"source": "job"})
    assert made.status_code == 200, made.text
    chosen = client.get(f"{base}/hotel-selection").json()["selected"]

    def preview(event: str) -> Any:
        versions, _ = _versions(client, base)
        selection = {
            "kind": "hotel_selection",
            "source": "inventory_quote",
            "quote_id": chosen["quote_id"],
        }
        return client.post(
            f"{base}/hotel-selection/preview",
            headers=support.csrf(client),
            json={"client_event_id": event, **versions, "selection": selection},
        )

    assert preview("new-plan").status_code == 200
    monkeypatch.setattr(post_plan, "_hotel_snapshot", saved_before)
    _, before = _versions(client, base)
    refused = preview("old-plan")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "STALE_HOTEL_INVENTORY")
    assert _versions(client, base)[1]["report"] == before["report"]
