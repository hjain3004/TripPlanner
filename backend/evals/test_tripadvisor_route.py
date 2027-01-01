"""Tests for ``POST /places/tripadvisor`` and ``GET /planning/options`` flag."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from accounts.store import AccountStore
from api.auth import CSRF_COOKIE, CSRF_HEADER, get_store
from api.limits import limiter
from api.main import app
from api.tripadvisor_routes import _resolve_region, get_tripadvisor_transport
from api.wallet import get_kb
from core.db import KnowledgeBase, load_kb, seed_database
from gateway.places.adapters.tripadvisor.budget import TripadvisorEntityLedger
from gateway.places.adapters.tripadvisor.location_id_store import TripadvisorLocationIdStore
from gateway.places.adapters.tripadvisor.locations_transport import TripadvisorLocationsTransport
from gateway.tripadvisor_http import HttpxTripadvisorClient


def _catalog_hit(loc_id: int = 2149128, *, name: str = "Gardens by the Bay") -> dict[str, Any]:
    return {
        "data": [
            {
                "location": {
                    "id": loc_id,
                    "names": [{"language": "en", "primary": True, "value": name}],
                    "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
                    "overall_rating": {"rating": 4.9, "count": 999},  # must NOT be returned
                }
            }
        ]
    }


def _details_hit(
    *,
    rating: float = 4.1,  # test value
    count: int = 55,  # test value
    url: str = "https://www.tripadvisor.com/Attraction_Review-test-55.html",
) -> dict[str, Any]:
    return {
        "id": 2149128,
        "traveler_ratings": {"overall": {"rating": rating, "count": count}},
        "urls": {"tripadvisor": {"main": url}},
    }


def _setup_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    handler: Any,
    *,
    live_enabled: bool = True,
) -> tuple[TestClient, AccountStore, TripadvisorEntityLedger, TripadvisorLocationIdStore]:
    limiter.reset()
    monkeypatch.setenv("TRIPWISE_RATE_LIMITS", "on")
    if live_enabled:
        monkeypatch.setenv("TRIPWISE_TRIPADVISOR_LIVE_ENABLED", "1")
        monkeypatch.setenv("TRIPWISE_TRIPADVISOR_API_KEY", "test-key-placeholder-12345")
        monkeypatch.delenv("TRIPWISE_TRIPADVISOR_KILL_SWITCH", raising=False)
    else:
        monkeypatch.delenv("TRIPWISE_TRIPADVISOR_LIVE_ENABLED", raising=False)

    kb_path = tmp_path / "kb.sqlite"
    seed_database(db_path=kb_path)
    kb: KnowledgeBase = load_kb(kb_path)
    store = AccountStore.open(tmp_path / "accounts.sqlite")
    ledger = TripadvisorEntityLedger(db_path=tmp_path / "ta.sqlite", is_billable=True)
    id_store = TripadvisorLocationIdStore(db_path=tmp_path / "ids.sqlite")
    client_http = httpx.Client(transport=httpx.MockTransport(handler))
    transport = TripadvisorLocationsTransport(
        ledger=ledger,
        http_client=HttpxTripadvisorClient(client_http),
        id_store=id_store,
        api_key="test-key-placeholder-12345" if live_enabled else "",
        live_enabled=live_enabled,
    )

    app.dependency_overrides[get_kb] = lambda: kb
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_tripadvisor_transport] = lambda: (
        transport if live_enabled else None
    )

    return TestClient(app, base_url="https://testserver"), store, ledger, id_store


def _sign_in(client: TestClient) -> dict[str, str]:
    reg = client.post(
        "/auth/register",
        json={"email": "traveler@example.com", "password": "correct-horse-battery-staple"},
    )
    assert reg.status_code == 201
    csrf = client.cookies.get(CSRF_COOKIE)
    if not csrf:
        login = client.post(
            "/auth/login",
            json={"email": "traveler@example.com", "password": "correct-horse-battery-staple"},
        )
        assert login.status_code == 200
        csrf = client.cookies.get(CSRF_COOKIE)
    assert csrf
    return {CSRF_HEADER: csrf}


def test_planning_options_exposes_tripadvisor_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[httpx.Request] = []
    client, _store, _ledger, _id_store = _setup_app(
        tmp_path, monkeypatch, lambda r: calls.append(r) or httpx.Response(200), live_enabled=False
    )
    try:
        res_off = client.get("/planning/options")
        assert res_off.status_code == 200
        assert res_off.json()["tripadvisor_available"] is False

        monkeypatch.setenv("TRIPWISE_TRIPADVISOR_LIVE_ENABLED", "1")
        monkeypatch.setenv("TRIPWISE_TRIPADVISOR_API_KEY", "test-key-12345")
        res_on = client.get("/planning/options")
        assert res_on.status_code == 200
        assert res_on.json()["tripadvisor_available"] is True
        assert calls == []
    finally:
        app.dependency_overrides.clear()


def test_signed_out_and_unknown_place_send_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[httpx.Request] = []
    client, _store, ledger, _id_store = _setup_app(
        tmp_path, monkeypatch, lambda r: calls.append(r) or httpx.Response(200, json={})
    )
    try:
        out = client.post(
            "/places/tripadvisor",
            json={"destination": "SIN", "place_id": "sg-gardens-by-the-bay"},
        )
        assert out.status_code == 401

        headers = _sign_in(client)
        missing = client.post(
            "/places/tripadvisor",
            headers=headers,
            json={"destination": "SIN", "place_id": "sg-does-not-exist"},
        )
        assert missing.status_code == 404

        # Free-text query must be rejected by strict schema
        extra = client.post(
            "/places/tripadvisor",
            headers=headers,
            json={
                "destination": "SIN",
                "place_id": "sg-gardens-by-the-bay",
                "query": "vegetarian",
            },
        )
        assert extra.status_code == 422

        assert calls == []
        assert ledger.get_status()["consumed"] == 0
    finally:
        app.dependency_overrides.clear()


def test_found_returns_no_store_and_details_rating_only_and_11th_call_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/catalog/locations/search":
            return httpx.Response(200, json=_catalog_hit())
        if request.url.path == "/api/allowlist":
            body = json.loads(request.content.decode("utf-8"))
            assert body == {"operation_type": "APPEND", "allowlist": [2149128]}
            return httpx.Response(200, json={"added": 1})
        return httpx.Response(200, json=_details_hit(rating=4.1, count=55))

    client, _store, ledger, _id_store = _setup_app(tmp_path, monkeypatch, handler)
    try:
        headers = _sign_in(client)
        res = client.post(
            "/places/tripadvisor",
            headers=headers,
            json={"destination": "SIN", "place_id": "sg-gardens-by-the-bay"},
        )
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        data = res.json()
        assert data["status"] == "found"
        assert data["result"]["rating"] == 4.1
        assert data["result"]["review_count"] == 55
        assert data["result"]["tripadvisor_url"].startswith("https://www.tripadvisor.com/")
        assert ledger.get_status()["consumed"] == 2

        # Next 9 requests hit cached Location ID (1 lookup each -> total 11)
        for _ in range(9):
            ok = client.post(
                "/places/tripadvisor",
                headers=headers,
                json={"destination": "SIN", "place_id": "sg-gardens-by-the-bay"},
            )
            assert ok.status_code == 200
            assert ok.json()["status"] == "found"
        assert ledger.get_status()["consumed"] == 11

        # 11th request of the day -> 429, sends nothing
        blocked = client.post(
            "/places/tripadvisor",
            headers=headers,
            json={"destination": "SIN", "place_id": "sg-gardens-by-the-bay"},
        )
        assert blocked.status_code == 429
        assert ledger.get_status()["consumed"] == 11
    finally:
        app.dependency_overrides.clear()


def test_double_press_from_same_user_sends_one_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        time.sleep(0.08)
        if request.url.path == "/api/catalog/locations/search":
            return httpx.Response(200, json=_catalog_hit())
        if request.url.path == "/api/allowlist":
            return httpx.Response(200, json={"added": 1})
        return httpx.Response(200, json=_details_hit())

    client, _store, _ledger, _id_store = _setup_app(tmp_path, monkeypatch, handler)
    try:
        headers = _sign_in(client)
        statuses: list[tuple[str, str | None]] = []

        def press() -> None:
            r = client.post(
                "/places/tripadvisor",
                headers=headers,
                json={"destination": "SIN", "place_id": "sg-gardens-by-the-bay"},
            )
            body = r.json()
            statuses.append((body["status"], body.get("reason")))

        t1 = threading.Thread(target=press)
        t2 = threading.Thread(target=press)
        t1.start()
        time.sleep(0.02)
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        assert sorted(statuses, key=lambda x: x[0]) == [
            ("found", None),
            ("unavailable", "busy"),
        ]
        # 1 catalog + 1 allowlist + 1 details (never doubled)
        assert calls == 3
    finally:
        app.dependency_overrides.clear()


@pytest.mark.sqlite_only
def test_saved_trip_contains_no_tripadvisor_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/catalog/locations/search":
            return httpx.Response(200, json=_catalog_hit())
        if request.url.path == "/api/allowlist":
            return httpx.Response(200, json={"added": 1})
        return httpx.Response(200, json=_details_hit(rating=4.3, count=777))

    client, store, _ledger, _id_store = _setup_app(tmp_path, monkeypatch, handler)
    try:
        headers = _sign_in(client)
        ta = client.post(
            "/places/tripadvisor",
            headers=headers,
            json={"destination": "SIN", "place_id": "sg-gardens-by-the-bay"},
        )
        assert ta.status_code == 200
        assert ta.json()["result"]["review_count"] == 777

        # Verify accounts SQLite has zero Tripadvisor URLs or rating markers
        raw_db = (tmp_path / "accounts.sqlite").read_bytes()
        assert b"Attraction_Review-test-55" not in raw_db
        assert b"777" not in raw_db
    finally:
        app.dependency_overrides.clear()


def test_a_prepared_city_is_found_by_its_name() -> None:
    region, name = _resolve_region(" singapore ")
    assert region is not None and region.iata == "SIN"
    assert name == region.city_name
