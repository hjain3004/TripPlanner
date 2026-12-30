"""Offline regression tests for confirmed-trip inventory; no provider calls."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from api.confirmed_planning import build_travel_service
from evals.test_gateway_pipeline_wiring import _fixture_factories, _itinerary, _seeded_kb, _spec
from gateway.travel.contracts import FlightSearchRequest, HotelSearchRequest, TravelerMix

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_confirmed_inventory_uses_eligible_fixtures_and_retains_safe_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in (
        "TRIPWISE_GATEWAY_LIVE_ENABLED",
        "TRIPWISE_KIWI_LIVE_ENABLED",
        "TRIPWISE_TRIVAGO_LIVE_ENABLED",
    ):
        monkeypatch.setenv(name, "1")
    kb = _seeded_kb(tmp_path)
    spec, itinerary = _spec(), _itinerary()
    service = build_travel_service(
        kb,
        plan_id="confirmed-offline",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path),
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    party = TravelerMix(adults=1)
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=spec.start_date,
        check_out=spec.end_date,
        travelers=party,
        rooms=1,
        area_ids=[itinerary.hotel_area_id],
        style="balanced",
        currency="INR",
    )
    snapshot = asyncio.run(service.search(flight, hotel))
    kiwi = [q for q in snapshot.flights if q.evidence.provider_id == "kiwi"]
    assert kiwi and all(snapshot.flight_scopes[q.id].cost_eligible for q in kiwi)
    trivago = [q for q in snapshot.hotels if q.evidence.provider_id == "trivago"]
    assert trivago and all(snapshot.hotel_scopes[q.id].cost_eligible for q in trivago)


def test_gateway_kill_switch_blocks_injected_factories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_GATEWAY_KILL_SWITCH", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    service = build_travel_service(
        _seeded_kb(tmp_path),
        plan_id="killed",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path),
    )
    assert set(service.adapters) == {"sample_travel_adapter"}


def test_expired_provider_quote_is_not_made_fresh_by_snapshot(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from datetime import timedelta

    for name in ("TRIPWISE_GATEWAY_LIVE_ENABLED", "TRIPWISE_KIWI_LIVE_ENABLED"):
        monkeypatch.setenv(name, "1")
    kb = _seeded_kb(tmp_path)
    spec = _spec()
    service = build_travel_service(
        kb,
        plan_id="old-capture",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path),
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    party = TravelerMix(adults=1)
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=spec.start_date,
        check_out=spec.end_date,
        travelers=party,
        rooms=1,
        style="balanced",
        currency="INR",
    )
    snapshot = asyncio.run(service.search(flight, hotel))
    expired = NOW + timedelta(minutes=16)
    new_snapshot = snapshot.model_copy(update={"expires_at": expired + timedelta(hours=1)})
    service.now = lambda: expired
    checked = service.revalidate(new_snapshot)
    assert all(
        q.evidence.status == "stale" for q in checked.flights if q.evidence.provider_id == "kiwi"
    )


def test_confirmed_estimator_selects_live_without_losing_safe_sample(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from agents.gateway_estimator import estimate_confirmed_inventory

    for name in (
        "TRIPWISE_GATEWAY_LIVE_ENABLED",
        "TRIPWISE_KIWI_LIVE_ENABLED",
        "TRIPWISE_TRIVAGO_LIVE_ENABLED",
    ):
        monkeypatch.setenv(name, "1")
    kb = _seeded_kb(tmp_path)
    spec, itinerary = _spec(), _itinerary()
    service = build_travel_service(
        kb,
        plan_id="estimated-offline",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path),
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    party = TravelerMix(adults=1)
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=spec.start_date,
        check_out=spec.end_date,
        travelers=party,
        rooms=1,
        area_ids=[itinerary.hotel_area_id],
        style="balanced",
        currency="INR",
    )
    snapshot = asyncio.run(service.search(flight, hotel))
    result = estimate_confirmed_inventory(spec, itinerary, kb, snapshot, booking_date=NOW.date())
    assert result.summary.flight is not None and result.summary.flight.provider_id == "kiwi"
    assert any(q.evidence.provider_id == "sample_travel_adapter" for q in snapshot.flights)


def test_unverified_cheapest_flight_does_not_displace_sample_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from agents.gateway_estimator import estimate_confirmed_inventory
    from gateway.travel.product import QuotePriceScope

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    kb = _seeded_kb(tmp_path)
    spec, itinerary = _spec(), _itinerary()
    service = build_travel_service(
        kb,
        plan_id="unsafe-offline",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path),
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    party = TravelerMix(adults=1)
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=spec.start_date,
        check_out=spec.end_date,
        travelers=party,
        rooms=1,
        style="balanced",
        currency="INR",
    )
    snapshot = asyncio.run(service.search(flight, hotel))
    kiwi = next(q for q in snapshot.flights if q.evidence.provider_id == "kiwi")
    cheapest = kiwi.model_copy(update={"total_minor": 1})
    snapshot.flights = [cheapest if q.id == kiwi.id else q for q in snapshot.flights]
    for q in snapshot.flights:
        if q.evidence.provider_id == "kiwi":
            snapshot.flight_scopes[q.id] = QuotePriceScope(basis="unknown")
    result = estimate_confirmed_inventory(spec, itinerary, kb, snapshot, booking_date=NOW.date())
    assert (
        result.summary.flight is not None
        and result.summary.flight.provider_id == "sample_travel_adapter"
    )
    assert any(q.quote_id == kiwi.id and not q.selected for q in result.summary.alternatives)


def test_confirmed_job_saves_offline_inventory_and_reopens(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import api.confirmed_planning as planning_api
    import api.main as api_main
    import evals.a4_support as support
    from accounts.store import AccountStore
    from core.models import UserWallet
    from gateway.travel.adapters.openbnb.adapter import OpenBnBAdapter
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget
    from gateway.travel.adapters.openbnb.fixture_transport import (
        OPENBNB_FIXTURES_DIR,
        FixtureOpenBnBTransport,
    )

    for name in (
        "TRIPWISE_GATEWAY_LIVE_ENABLED",
        "TRIPWISE_KIWI_LIVE_ENABLED",
        "TRIPWISE_TRIVAGO_LIVE_ENABLED",
        "TRIPWISE_OPENBNB_ENABLED",
    ):
        monkeypatch.setenv(name, "1")
    kb = _seeded_kb(tmp_path)
    fixtures = _fixture_factories(tmp_path)
    builder = planning_api.build_travel_service
    import json

    rental_fixture = json.loads((OPENBNB_FIXTURES_DIR / "search_nightly_only.json").read_text())
    rental_fixture["payload"]["searchUrl"] = (
        rental_fixture["payload"]["searchUrl"]
        .replace("2026-11-10", "2026-12-27")
        .replace("2026-11-13", "2026-12-30")
        .replace("adults=2", "adults=1")
    )
    (tmp_path / "rental.json").write_text(json.dumps(rental_fixture))
    rental_transport = FixtureOpenBnBTransport(
        {"airbnb_search": "rental"}, fixture_dir=tmp_path, now=lambda: NOW
    )
    rental_adapter = OpenBnBAdapter(
        transport=rental_transport,
        budget=OpenBnBCallBudget(),
        plan_id="rental-api",
        now=lambda: NOW,
        enabled=True,
    )

    def replay_builder(
        kb: object, *, plan_id: str, now: object, country: str = "IN", user_id: str | None = None
    ) -> object:
        return builder(
            kb,
            plan_id=plan_id,
            now=lambda: NOW,
            country=country,
            gateway_factories=fixtures,
            openbnb_adapter=rental_adapter,
            gateway_budget_db_path=tmp_path / "budget.sqlite",
        )

    monkeypatch.setattr(planning_api, "build_travel_service", replay_builder)
    monkeypatch.setattr(api_main, "get_kb", lambda: kb)
    monkeypatch.setattr(
        support, "_spec", lambda wallet: _spec().model_copy(update={"wallet": wallet})
    )
    monkeypatch.setattr(support, "_itinerary", _itinerary)
    answers = [dict(row) for row in support.INTERVIEW_PAYLOADS]
    answers[0].update(start_date="2026-12-27", end_date="2026-12-30", travelers=1)
    answers[1]["adults"] = 1
    answers[3]["max_stops"] = None
    answers[4]["lodging_styles"] = ["vacation rental"]
    answers[6]["interests"] = ["nature", "food"]
    answers[2]["budget_minor"] = 50_000_000
    monkeypatch.setattr(support, "INTERVIEW_PAYLOADS", answers)
    kit = support.PlanningKit(monkeypatch, tmp_path)
    client, _ = support.signed_in_client(tmp_path)
    session, job = support.finished_plan(client, kit, wallet=UserWallet(card_ids=[]))
    assert job["report"]["travel_inventory"]["flight"]["provider_id"] == "kiwi"
    assert job["report"]["travel_inventory"]["flight"]["status"] == "stale"
    assert (
        job["report"]["travel_inventory"]["rental_discoveries"][0]["origin"] == "synthetic_fixture"
    )
    assert len(rental_transport.calls) == 1
    saved = client.post(
        "/account/trips",
        headers=support.csrf(client),
        json={"session_id": session["id"], "client_event_id": "saved-fixture-trip"},
    )
    assert saved.status_code == 201, saved.text
    trip = saved.json()["trip"]["id"]
    from api.auth import get_store

    api_main.app.dependency_overrides[get_store] = lambda: AccountStore.open(
        tmp_path / "accounts.sqlite"
    )
    reopened = client.get(f"/account/trips/{trip}/revisions/1")
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["report"]["travel_inventory"]["flight"]["provider_id"] == "kiwi"
    assert reopened.json()["report"]["travel_inventory"]["rental_discoveries"]
    api_main.app.dependency_overrides.clear()


def test_rental_discovery_is_visible_and_never_a_hotel_total(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from gateway.travel.adapters.openbnb.adapter import OpenBnBAdapter
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget
    from gateway.travel.adapters.openbnb.fixture_transport import FixtureOpenBnBTransport

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_ENABLED", "1")
    kb = _seeded_kb(tmp_path)
    transport = FixtureOpenBnBTransport({"airbnb_search": "search_nightly_only"}, now=lambda: NOW)
    adapter = OpenBnBAdapter(
        transport=transport,
        budget=OpenBnBCallBudget(),
        plan_id="rental",
        now=lambda: NOW,
        enabled=True,
    )
    service = build_travel_service(kb, plan_id="rental", now=lambda: NOW, openbnb_adapter=adapter)
    party = TravelerMix(adults=2)
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=date(2026, 11, 10),
        return_date=date(2026, 11, 13),
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=date(2026, 11, 10),
        check_out=date(2026, 11, 13),
        travelers=party,
        rooms=1,
        style="balanced",
        currency="INR",
    )
    rental = hotel.model_copy(update={"property_kinds": {"vacation_rental"}})
    without_rental = asyncio.run(service.search(flight, hotel))
    assert not transport.calls and not without_rental.rental_discoveries
    result = asyncio.run(service.search(flight, hotel, rental=rental))
    assert len(transport.calls) == 1
    assert result.rental_discoveries
    assert all(x.origin == "synthetic_fixture" and x.reason for x in result.rental_discoveries)
    assert all(q.evidence.provider_id != "openbnb" for q in result.hotels)


def test_rental_preference_projects_into_confirmed_request_without_area_claim() -> None:
    from types import SimpleNamespace

    from agents.confirmed_trip import build_rental_inventory_request

    party = TravelerMix(adults=1)
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=date(2026, 11, 10),
        check_out=date(2026, 11, 13),
        travelers=party,
        rooms=1,
        style="balanced",
        currency="INR",
        area_ids=["marina_bay"],
    )
    without = SimpleNamespace(
        snapshot=SimpleNamespace(
            brief=SimpleNamespace(stay_preferences=SimpleNamespace(lodging_styles=[]))
        )
    )
    explicit = SimpleNamespace(
        snapshot=SimpleNamespace(
            brief=SimpleNamespace(
                stay_preferences=SimpleNamespace(lodging_styles=["vacation rental"])
            )
        )
    )
    assert build_rental_inventory_request(without, hotel) is None
    rental = build_rental_inventory_request(explicit, hotel)
    assert rental is not None and rental.property_kinds == {"vacation_rental"}
    assert rental.area_ids == [] and rental.travelers == party
    assert hotel.area_ids == ["marina_bay"]


def test_mismatched_rental_scope_is_rejected_before_provider_dispatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from datetime import timedelta

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    spec = _spec()
    service = build_travel_service(
        _seeded_kb(tmp_path),
        plan_id="rental-mismatch",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path),
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    party = TravelerMix(adults=1)
    flight = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=party,
        cabin="economy",
        currency="INR",
    )
    hotel = HotelSearchRequest(
        city="Singapore",
        check_in=spec.start_date,
        check_out=spec.end_date,
        travelers=party,
        rooms=1,
        style="balanced",
        currency="INR",
    )
    rental = hotel.model_copy(
        update={
            "property_kinds": {"vacation_rental"},
            "check_out": spec.end_date + timedelta(days=1),
        }
    )
    with pytest.raises(ValueError, match="confirmed stay scope"):
        asyncio.run(service.search(flight, hotel, rental=rental))
    assert not (tmp_path / "budget.sqlite").exists()
