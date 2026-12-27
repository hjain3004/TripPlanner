"""Choosing another retained hotel, then editing and saving, in the order the website does it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents.gateway_estimator import _summary_quote
from agents.models import FinalReport
from api.job_manager import job_manager
from api.main import app
from evals.a4_support import PlanningKit, csrf, finished_plan, signed_in_client

OTHER = "synthetic-second-hotel"


@pytest.fixture(autouse=True)
def _clear_overrides() -> Any:
    yield
    app.dependency_overrides.clear()


def _keep_a_second_hotel(monkeypatch: pytest.MonkeyPatch) -> None:
    """The offline sample plan retains one hotel; give its finished job another to compare."""
    read = job_manager.get_job

    def get_job(*args: Any, **kwargs: Any) -> Any:
        state = read(*args, **kwargs)
        snapshot = state.inventory_snapshot
        if OTHER not in snapshot.hotel_scopes:
            first = snapshot.hotels[0]
            other = first.model_copy(
                update={"id": OTHER, "name": "Second Hotel", "total_minor": first.total_minor * 2}
            )
            scope = snapshot.hotel_scopes[first.id]
            snapshot.hotels.append(other)
            snapshot.hotel_scopes[OTHER] = scope
            state.report.travel_inventory.alternatives.append(
                _summary_quote("hotel", other, selected=False, scope=scope)
            )
        return state

    monkeypatch.setattr(job_manager, "get_job", get_job)


def _versions(client: Any, base: str) -> tuple[dict[str, int], dict[str, Any]]:
    workspace = client.get(f"{base}/workspace").json()
    return {
        "expected_session_version": client.get(base).json()["version"],
        "expected_workspace_version": workspace["version"],
    }, workspace


def _apply(client: Any, base: str, path: str, event: str, payload: dict[str, Any]) -> Any:
    versions, _ = _versions(client, base)
    proposal = client.post(
        f"{base}/{path}",
        headers=csrf(client),
        json={"client_event_id": f"{event}-propose", **versions, **payload},
    )
    assert proposal.status_code == 200, proposal.text
    versions, _ = _versions(client, base)
    decided = client.post(
        f"{base}/actions/{proposal.json()['proposal_id']}/approve",
        headers=csrf(client),
        json={"client_event_id": f"{event}-apply", **versions},
    )
    assert decided.status_code == 200, decided.text
    return client.get(f"{base}/workspace").json()


def test_chosen_hotel_is_named_selected_and_survives_an_edit_and_a_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _store = signed_in_client(tmp_path, email="swap-owner@example.com")
    session, _job = finished_plan(client, PlanningKit(monkeypatch, tmp_path))
    _keep_a_second_hotel(monkeypatch)
    base = f"/planning/sessions/{session['id']}"
    made = client.post(f"{base}/workspace", headers=csrf(client), json={"source": "job"})
    assert made.status_code == 200, made.text
    options = client.get(f"{base}/hotel-selection").json()
    other = options["alternatives"][0]["quote_id"]
    assert other == OTHER

    swapped = _apply(
        client,
        base,
        "hotel-selection/preview",
        "swap",
        {"selection": {"kind": "hotel_selection", "source": "inventory_quote", "quote_id": other}},
    )
    report = FinalReport.model_validate(swapped["report"])
    line = next(line for line in report.costed_trip.lines if line.id == f"hotel:{other}")
    assert report.travel_inventory is not None and report.travel_inventory.hotel is not None
    shown = report.travel_inventory.hotel
    assert (shown.quote_id, shown.selected, shown.alternative) == (other, True, False)
    assert shown.converted_amount_minor == line.amount_minor
    after = client.get(f"{base}/hotel-selection").json()
    assert after["selected"]["quote_id"] == other
    assert options["selected"]["quote_id"] in {q["quote_id"] for q in after["alternatives"]}
    assert options["selected"]["quote_id"] in {
        q.quote_id for q in report.travel_inventory.alternatives if q.alternative
    }

    day, item = next(
        (day_index, item)
        for day_index, day in enumerate(swapped["report"]["itinerary"]["days"])
        for item in day["items"]
        if item.get("poi_id")
    )
    edit = {"op": "remove_item", "poi_id": item["poi_id"], "day_index": day}
    edited = _apply(
        client, base, "actions", "edit", {"action": {"kind": "deterministic_edit", "edit": edit}}
    )
    assert edited["report"]["hotel_selection"]["quote_id"] == other
    assert edited["report"]["travel_inventory"]["hotel"]["quote_id"] == other
    assert line.model_dump(mode="json") in edited["report"]["costed_trip"]["lines"]

    saved = client.post(
        "/account/trips",
        headers=csrf(client),
        json={
            "session_id": session["id"],
            "client_event_id": "save",
            "source_result_id": edited["current_result_id"],
            "expected_workspace_version": edited["version"],
        },
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["revision"]["report"] == edited["report"]
