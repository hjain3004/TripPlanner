"""Choosing another retained hotel, then editing and saving, in the order the website does it."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from agents.gateway_estimator import _summary_quote
from agents.models import FinalReport
from api import post_plan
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


def _keep_a_found_hotel_and_flight(
    monkeypatch: pytest.MonkeyPatch, evidence_changes: dict[str, Any] | None = None
) -> None:
    """Give the finished job a second hotel and flight that carry a provider's internal notes."""
    read = job_manager.get_job

    def get_job(*args: Any, **kwargs: Any) -> Any:
        state = read(*args, **kwargs)
        snapshot = state.inventory_snapshot
        if OTHER in snapshot.hotel_scopes:
            return state
        for domain, quotes, scopes, name, changes, note in (
            (
                "hotel",
                snapshot.hotels,
                snapshot.hotel_scopes,
                OTHER,
                {"name": "Second Hotel"},
                "taxes_and_resort_fees_scope_unconfirmed_check_advertiser",
            ),
            (
                "flight",
                snapshot.flights,
                snapshot.flight_scopes,
                "second-flight",
                {},
                "taxes_and_baggage_ancillaries_subject_to_kiwi_checkout",
            ),
        ):
            first = quotes[0]
            evidence = first.evidence.model_copy(
                update={"notes": [note], **(evidence_changes or {})}
            )
            if domain == "flight":
                out = first.segments[0]
                days = snapshot.flight_request.return_date - snapshot.flight_request.depart_date
                home = out.model_copy(
                    update={
                        "origin": out.destination,
                        "destination": out.origin,
                        "departure_at": out.departure_at + days,
                        "arrival_at": out.arrival_at + days,
                    }
                )
                changes = {"segments": [out, home], "trip_type": "round_trip"}
            other = first.model_copy(update={"id": name, "evidence": evidence, **changes})
            scopes[name] = scopes[first.id]
            quotes.append(other)
            state.report.travel_inventory.alternatives.append(
                _summary_quote(domain, other, selected=False, scope=scopes[name])
            )
        return state

    monkeypatch.setattr(job_manager, "get_job", get_job)


@pytest.mark.parametrize("domain", ["hotel", "flight"])
def test_a_swap_reads_plainly_and_takes_the_old_choices_notes_with_it(
    domain: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _store = signed_in_client(tmp_path, email="swap-notes@example.com")
    session, _job = finished_plan(client, PlanningKit(monkeypatch, tmp_path))
    _keep_a_found_hotel_and_flight(monkeypatch)
    base = f"/planning/sessions/{session['id']}"
    made = client.post(f"{base}/workspace", headers=csrf(client), json={"source": "job"})
    assert made.status_code == 200, made.text
    original = made.json()["report"]
    options = client.get(f"{base}/{domain}-selection").json()
    first, other = options["selected"], options["alternatives"][0]

    def choose(event: str, quote_id: str) -> dict[str, Any]:
        selection = {
            "kind": f"{domain}_selection",
            "source": "inventory_quote",
            "quote_id": quote_id,
        }
        return dict(
            _apply(client, base, f"{domain}-selection/preview", event, {"selection": selection})[
                "report"
            ]
        )

    swapped = choose("there", other["quote_id"])
    record = swapped[f"{domain}_selection"]
    assert record["limitations"] == [
        note for note in other["limitations"] if note in record["limitations"]
    ]
    assert not [note for note in swapped["assumptions"] if "_" in note]
    assert set(record["limitations"]) <= set(swapped["assumptions"])
    gone = set(first["limitations"]) & set(original["assumptions"])
    assert gone and not gone & set(swapped["assumptions"])

    line = next(
        row for row in swapped["costed_trip"]["lines"] if row["id"].endswith(other["quote_id"])
    )
    expected = (
        "Second Hotel"
        if domain == "hotel"
        else f"{other['flight_segments'][0]['marketing_airline']} round-trip flight"
    )
    assert line["label"].startswith(expected)

    if domain == "flight":  # the sample flight is one way, so it cannot be chosen again
        return
    back = choose("back", first["quote_id"])
    assert sorted(back["assumptions"]) == sorted(original["assumptions"])
    assert back["budget_totals"] == original["budget_totals"]


@pytest.mark.parametrize("domain", ["hotel", "flight"])
def test_a_price_that_runs_out_cannot_be_previewed_or_applied(
    domain: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _store = signed_in_client(tmp_path, email="swap-expiry@example.com")
    session, _job = finished_plan(client, PlanningKit(monkeypatch, tmp_path))
    found = post_plan.now_utc()
    _keep_a_found_hotel_and_flight(
        monkeypatch,
        {"status": "cached", "retrieved_at": found, "expires_at": found + timedelta(minutes=15)},
    )
    base = f"/planning/sessions/{session['id']}"
    made = client.post(f"{base}/workspace", headers=csrf(client), json={"source": "job"})
    assert made.status_code == 200, made.text
    other = client.get(f"{base}/{domain}-selection").json()["alternatives"][0]
    assert other["status"] == "cached"

    def preview(event: str) -> Any:
        versions, _ = _versions(client, base)
        selection = {
            "kind": f"{domain}_selection",
            "source": "inventory_quote",
            "quote_id": other["quote_id"],
        }
        return client.post(
            f"{base}/{domain}-selection/preview",
            headers=csrf(client),
            json={"client_event_id": event, **versions, "selection": selection},
        )

    in_time = preview("in-time")
    assert in_time.status_code == 200, in_time.text
    monkeypatch.setattr(post_plan, "now_utc", lambda: found + timedelta(minutes=15))

    versions, before = _versions(client, base)
    late = client.post(
        f"{base}/actions/{in_time.json()['proposal_id']}/approve",
        headers=csrf(client),
        json={"client_event_id": "late-apply", **versions},
    )
    refused = {"hotel": "HOTEL_EVIDENCE_STALE", "flight": "STALE_FLIGHT_INVENTORY"}[domain]
    assert (late.status_code, late.json()["detail"]["code"]) == (409, refused)
    again = preview("late-preview")
    assert (again.status_code, again.json()["detail"]["code"]) == (409, refused)
    shown = client.get(f"{base}/{domain}-selection").json()["alternatives"][0]
    assert shown["status"] == "stale"

    # The refusal changed nothing, and the plan can still be changed in other ways.
    _, after = _versions(client, base)
    assert after["report"]["budget_totals"] == before["report"]["budget_totals"]
    day, item = next(
        (day_index, item)
        for day_index, day in enumerate(after["report"]["itinerary"]["days"])
        for item in day["items"]
        if item.get("poi_id")
    )
    edit = {"op": "remove_item", "poi_id": item["poi_id"], "day_index": day}
    _apply(
        client, base, "actions", "edit", {"action": {"kind": "deterministic_edit", "edit": edit}}
    )
