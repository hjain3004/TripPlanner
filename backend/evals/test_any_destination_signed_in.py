"""A signed-in visitor plans, saves and edits a trip to a town nobody prepared."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from api.auth import get_store
from api.main import app
from evals import a4_support
from gateway import live_places

RECORDED = Path(__file__).parent / "fixtures" / "places_timbuktu_2026-12-31.json"
ROUTE = {"origin": "DEL", "destination": "G2449067"}
DAYS = {"start_date": "2027-03-10", "end_date": "2027-03-14", "travelers": 2}


@pytest.fixture(autouse=True)
def _real_sights_without_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))["replies"]

    def answer(_request: httpx.Request) -> httpx.Response:
        reply = replies.pop(0)
        return httpx.Response(reply["status"], json=reply["reply"])

    monkeypatch.delenv(live_places.OFF)
    monkeypatch.setenv("TRIPWISE_LLM_PROVIDER", "deterministic")
    monkeypatch.setattr(live_places, "places_root", lambda: tmp_path)
    monkeypatch.setattr(
        live_places, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(answer))
    )
    monkeypatch.setattr(api_main, "get_booking_date", lambda: date(2026, 12, 31))
    monkeypatch.setattr(api_main, "get_trace_dir", lambda: tmp_path / "traces")
    monkeypatch.setattr(
        a4_support, "INTERVIEW_PAYLOADS", [{**ROUTE, **DAYS}, *a4_support.INTERVIEW_PAYLOADS[1:]]
    )
    yield
    app.dependency_overrides.pop(get_store, None)


def _planned(client: TestClient) -> tuple[str, dict[str, Any]]:
    session = a4_support.confirm(client, a4_support.run_interview(client))
    job = a4_support.wait_for_job(client, session["id"])
    assert job["status"] == "complete", job
    return session["id"], dict(job["report"])


def test_a_trip_to_timbuktu_is_planned_edited_and_saved(tmp_path: Path) -> None:
    client, _ = a4_support.signed_in_client(tmp_path)
    session_id, report = _planned(client)
    first_day = report["itinerary"]["days"][0]["items"]
    assert len(first_day) > 1 and all(item["lat"] and item["lon"] for item in first_day)

    edited = client.post(
        f"/planning/sessions/{session_id}/recompute",
        headers=a4_support.csrf(client),
        json={
            "expected_inventory_revision": report["travel_inventory"]["inventory_revision"],
            "edit": {"op": "remove_item", "poi_id": first_day[0]["poi_id"], "day_index": 0},
        },
    )
    assert edited.status_code == 200, edited.text
    left = [item["poi_id"] for item in edited.json()["itinerary"]["days"][0]["items"]]
    assert left == [item["poi_id"] for item in first_day[1:]]

    saved = client.post(
        "/account/trips",
        headers=a4_support.csrf(client),
        json={"session_id": session_id, "client_event_id": "save"},
    )
    assert saved.status_code == 201, saved.text
    trip = saved.json()["trip"]
    assert trip["title"] == "Delhi → Timbuktu · 2027-03-10"
    opened = client.get(f"/account/trips/{trip['id']}/revisions/1").json()
    assert opened["report"]["itinerary"] == edited.json()["itinerary"]
