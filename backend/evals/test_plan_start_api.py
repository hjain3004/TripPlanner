"""Starting and picking up a plan: public options, and the caller's own started trips."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from accounts.store import AccountStore
from api.auth import CSRF_COOKIE, CSRF_HEADER, get_store
from api.main import app

TRIP = {
    "origin": "DEL",
    "destination": "SIN",
    "start_date": "2027-02-10",
    "end_date": "2027-02-14",
    "travelers": 2,
}


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    store = AccountStore.open(tmp_path / "accounts.sqlite")
    app.dependency_overrides[get_store] = lambda: store
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.pop(get_store, None)


def _sign_in(client: TestClient, email: str) -> dict[str, str]:
    body = {"email": email, "password": "correct horse battery"}
    client.cookies.clear()
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/login", json=body).status_code == 200
    return {CSRF_HEADER: client.cookies[CSRF_COOKIE]}


def test_options_are_public_and_match_what_planning_accepts(client: TestClient) -> None:
    body = client.get("/planning/options").json()
    assert [place["code"] for place in body["origins"]] == ["DEL", "BOM", "DXB"]
    singapore = next(place for place in body["destinations"] if place["code"] == "SIN")
    assert singapore["name"] == "Singapore" and singapore["available"] is True
    assert "LHR" in next(p for p in body["destinations"] if p["code"] == "LON")["airports"]
    assert {card["card_id"] for card in body["cards"]} >= {"hdfc-infinia", "axis-atlas"}
    assert (body["min_nights"], body["max_nights"]) == (1, 365)


def test_started_trips_are_listed_for_their_owner_only(client: TestClient) -> None:
    assert client.get("/planning/sessions").status_code == 401
    csrf = _sign_in(client, "one@example.com")
    session = client.post("/planning/sessions", headers=csrf).json()
    assert client.get("/planning/sessions").json() == []  # nothing answered yet
    answered = client.post(
        f"/planning/sessions/{session['id']}/answers",
        headers=csrf,
        json={
            "question_id": "trip_essentials",
            "expected_version": session["version"],
            "client_event_id": "answer-1",
            "payload": TRIP,
        },
    )
    assert answered.status_code == 200, answered.text
    [listed] = client.get("/planning/sessions").json()
    assert (listed["id"], listed["destination"], listed["answered"]) == (session["id"], "SIN", 1)
    _sign_in(client, "two@example.com")
    assert client.get("/planning/sessions").json() == []
