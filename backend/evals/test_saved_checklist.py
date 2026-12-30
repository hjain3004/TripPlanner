"""Ticks on a saved trip's booking checklist are kept with the trip, for its owner only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from evals.a4_support import PlanningKit, csrf, finished_plan, second_client, signed_in_client

NOW = datetime(2026, 12, 28, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _clear_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[TestClient, object, str, str]:
    client, store = signed_in_client(tmp_path)
    session, _job = finished_plan(client, PlanningKit(monkeypatch, tmp_path))
    created = client.post(
        "/account/trips",
        headers=csrf(client),
        json={"session_id": session["id"], "client_event_id": "save-1"},
    )
    assert created.status_code == 201, created.text
    trip_id = str(created.json()["trip"]["id"])
    return client, store, trip_id, f"/account/trips/{trip_id}/revisions/1"


def test_ticks_come_back_and_the_saved_plan_does_not_change(saved) -> None:  # type: ignore[no-untyped-def]
    client, _store, _trip_id, url = saved
    before = client.get(url).json()
    assert len(before["report"]["booking_checklist"]) >= 2
    assert client.get(f"{url}/checklist").json() == {"revision": 1, "done": []}

    put = client.put(f"{url}/checklist", headers=csrf(client), json={"done": [1, 0, 1]})
    assert put.status_code == 200, put.text
    assert put.json() == client.get(f"{url}/checklist").json() == {"revision": 1, "done": [0, 1]}
    assert client.get(url).json() == before

    client.put(f"{url}/checklist", headers=csrf(client), json={"done": []})
    assert client.get(f"{url}/checklist").json()["done"] == []


def test_only_real_steps_of_a_real_version_can_be_ticked(saved) -> None:  # type: ignore[no-untyped-def]
    client, _store, trip_id, url = saved
    for bad in ([999], [-1], [True], ["0"], [0.5]):
        answer = client.put(f"{url}/checklist", headers=csrf(client), json={"done": bad})
        assert answer.status_code == 422, bad
    missing = f"/account/trips/{trip_id}/revisions/9/checklist"
    assert client.put(missing, headers=csrf(client), json={"done": [0]}).status_code == 404
    assert client.get(missing).status_code == 404


def test_only_the_owner_can_read_or_change_the_ticks(saved) -> None:  # type: ignore[no-untyped-def]
    client, _store, _trip_id, url = saved
    assert client.put(f"{url}/checklist", json={"done": [0]}).status_code == 403
    with TestClient(app) as anonymous:
        assert anonymous.get(f"{url}/checklist").status_code == 401
    other = second_client("other@example.com")
    assert other.get(f"{url}/checklist").status_code == 404
    answer = other.put(f"{url}/checklist", headers=csrf(other), json={"done": [0]})
    assert answer.status_code == 404


def test_ticks_are_exported_and_leave_with_the_trip(saved) -> None:  # type: ignore[no-untyped-def]
    client, store, trip_id, url = saved
    client.put(f"{url}/checklist", headers=csrf(client), json={"done": [0]})
    user_id = client.get("/auth/me").json()["id"]
    exported = json.loads(store.export_user(user_id, now=NOW).model_dump_json())
    assert [(t["trip_id"], t["done"]) for t in exported["checklist_ticks"]] == [(trip_id, [0])]

    assert client.delete(f"/account/trips/{trip_id}", headers=csrf(client)).status_code == 204
    assert store.export_user(user_id, now=NOW).checklist_ticks == []
