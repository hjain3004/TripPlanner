"""Scripted authenticated API test of the synthetic hosted-response shape."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from evals.test_gateway_pipeline_wiring import _itinerary, _seeded_kb, _spec

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_confirmed_rental_is_costed_saved_and_reopened_offline(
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
        OpenBnBToolResult,
    )
    from gateway.travel.adapters.openbnb.hosted_transport import map_hosted_search_payload

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_ENABLED", "1")
    kb = _seeded_kb(tmp_path)
    fixture = json.loads((OPENBNB_FIXTURES_DIR / "hosted_search_singapore.json").read_text())
    content = (
        json.dumps(fixture)
        .replace("2027-03-17", "2026-12-27")
        .replace("2027-03-21", "2026-12-30")
        .replace("4 nights", "3 nights")
    )
    (tmp_path / "hosted.json").write_text(content)
    inner = FixtureOpenBnBTransport(
        {"airbnb_search": "hosted"}, fixture_dir=tmp_path, now=lambda: NOW
    )

    class Replay:
        async def call_tool(self, tool: str, arguments: Any) -> OpenBnBToolResult:
            result = await inner.call_tool(tool, arguments)
            return OpenBnBToolResult(
                payload=map_hosted_search_payload(result.payload), origin="synthetic_fixture"
            )

    adapter = OpenBnBAdapter(
        transport=Replay(),
        budget=OpenBnBCallBudget(),
        plan_id="replay",
        now=lambda: NOW,
        enabled=True,
    )
    builder = planning_api.build_travel_service

    def replay_builder(
        kb: object, *, plan_id: str, now: Any, country: str = "IN", user_id: str | None = None
    ) -> Any:
        return builder(
            kb,
            plan_id=plan_id,
            now=lambda: NOW,
            country=country,
            user_id=user_id,
            openbnb_adapter=adapter,
        )

    monkeypatch.setattr(planning_api, "build_travel_service", replay_builder)
    monkeypatch.setattr(api_main, "get_kb", lambda: kb)
    monkeypatch.setattr(
        support, "_spec", lambda wallet: _spec(travelers=2).model_copy(update={"wallet": wallet})
    )
    monkeypatch.setattr(support, "_itinerary", _itinerary)
    answers = [dict(row) for row in support.INTERVIEW_PAYLOADS]
    answers[0].update(start_date="2026-12-27", end_date="2026-12-30", travelers=2)
    answers[1]["adults"] = 2
    answers[3]["max_stops"] = None
    answers[4]["lodging_styles"] = ["vacation rental"]
    answers[6]["interests"] = ["nature", "food"]
    answers[2]["budget_minor"] = 50_000_000
    monkeypatch.setattr(support, "INTERVIEW_PAYLOADS", answers)
    kit = support.PlanningKit(monkeypatch, tmp_path)
    client, _ = support.signed_in_client(tmp_path)
    session, job = support.finished_plan(client, kit, wallet=UserWallet(card_ids=[]))
    selected = job["report"]["travel_inventory"]["hotel"]
    assert selected["provider_id"] == "openbnb"
    assert selected["price_scope"]["scope_verified"] is True
    assert selected["source_amount_minor"] == 50000
    assert selected["source_currency"] == "USD"
    assert len(inner.calls) == 1
    saved = client.post(
        "/account/trips",
        headers=support.csrf(client),
        json={"session_id": session["id"], "client_event_id": "save-rental"},
    )
    assert saved.status_code == 201, saved.text
    from api.auth import get_store

    api_main.app.dependency_overrides[get_store] = lambda: AccountStore.open(
        tmp_path / "accounts.sqlite"
    )
    reopened = client.get(f"/account/trips/{saved.json()['trip']['id']}/revisions/1")
    assert reopened.status_code == 200
    assert reopened.json()["report"]["travel_inventory"]["hotel"]["provider_id"] == "openbnb"
    api_main.app.dependency_overrides.clear()


class _DynamicHostedFixtureTransport:
    """Offline synthetic transport matching any requested check-in/check-out dates."""

    def __init__(self, template: dict[str, Any]) -> None:
        self._template = template
        self.calls: list[dict[str, Any]] = []

    async def call_tool(self, tool: str, arguments: Any) -> Any:
        from datetime import date

        from gateway.travel.adapters.openbnb.fixture_transport import OpenBnBToolResult
        from gateway.travel.adapters.openbnb.hosted_transport import map_hosted_search_payload

        args = dict(arguments)
        self.calls.append(args)
        checkin = str(args["checkin"])
        checkout = str(args["checkout"])
        nights = (date.fromisoformat(checkout) - date.fromisoformat(checkin)).days
        rendered = (
            json.dumps(self._template)
            .replace("2027-03-17", checkin)
            .replace("2027-03-21", checkout)
            .replace("4 nights", f"{nights} nights")
        )
        raw = json.loads(rendered)["payload"]
        return OpenBnBToolResult(
            payload=map_hosted_search_payload(raw), origin="synthetic_fixture"
        )


def _setup_rental_workspace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[
    Any,
    dict[str, Any],
    _DynamicHostedFixtureTransport,
    list[str],
    Path,
]:
    import api.confirmed_planning as planning_api
    import api.main as api_main
    import evals.a4_support as support
    from core.models import UserWallet
    from gateway.travel.adapters.openbnb.adapter import OpenBnBAdapter
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget
    from gateway.travel.adapters.openbnb.fixture_transport import OPENBNB_FIXTURES_DIR

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_ENABLED", "1")
    kb = _seeded_kb(tmp_path)
    fixture = json.loads((OPENBNB_FIXTURES_DIR / "hosted_search_singapore.json").read_text())
    transport = _DynamicHostedFixtureTransport(fixture)
    budget_db = tmp_path / "openbnb-calls.sqlite"
    seen_plan_ids: list[str] = []
    builder = planning_api.build_travel_service

    def replay_builder(
        kb_arg: object,
        *,
        plan_id: str,
        now: Any,
        country: str = "IN",
        user_id: str | None = None,
    ) -> Any:
        seen_plan_ids.append(plan_id)
        budget = OpenBnBCallBudget(budget_db, calls_per_plan=1, total_ceiling=100)
        adapter = OpenBnBAdapter(
            transport=transport,
            budget=budget,
            plan_id=plan_id,
            now=lambda: NOW,
            enabled=True,
        )
        return builder(
            kb_arg,
            plan_id=plan_id,
            now=lambda: NOW,
            country=country,
            user_id=user_id,
            openbnb_adapter=adapter,
        )

    monkeypatch.setattr(planning_api, "build_travel_service", replay_builder)
    monkeypatch.setattr(api_main, "get_kb", lambda: kb)
    monkeypatch.setattr(
        support, "_spec", lambda wallet: _spec(travelers=2).model_copy(update={"wallet": wallet})
    )
    monkeypatch.setattr(support, "_itinerary", _itinerary)
    answers = [dict(row) for row in support.INTERVIEW_PAYLOADS]
    answers[0].update(start_date="2026-12-27", end_date="2026-12-30", travelers=2)
    answers[1]["adults"] = 2
    answers[3]["max_stops"] = None
    answers[4]["lodging_styles"] = ["vacation rental"]
    answers[6]["interests"] = ["nature", "food"]
    answers[2]["budget_minor"] = 50_000_000
    monkeypatch.setattr(support, "INTERVIEW_PAYLOADS", answers)
    kit = support.PlanningKit(monkeypatch, tmp_path)
    client, _ = support.signed_in_client(tmp_path)
    session, job = support.finished_plan(client, kit, wallet=UserWallet(card_ids=[]))
    assert job["report"]["travel_inventory"]["hotel"]["provider_id"] == "openbnb"
    init = client.post(
        f"/planning/sessions/{session['id']}/workspace",
        headers=support.csrf(client),
        json={"source": "job"},
    )
    assert init.status_code == 200, init.text
    return client, session, transport, seen_plan_ids, budget_db


def _propose_update(
    client: Any, session_id: str, action: dict[str, Any], *, event: str
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    import evals.a4_support as support

    ws = client.get(f"/planning/sessions/{session_id}/workspace").json()
    sess = client.get(f"/planning/sessions/{session_id}").json()
    proposed = client.post(
        f"/planning/sessions/{session_id}/actions",
        headers=support.csrf(client),
        json={
            "client_event_id": f"{event}-propose",
            "expected_session_version": sess["version"],
            "expected_workspace_version": ws["version"],
            "action": action,
        },
    )
    assert proposed.status_code == 200, proposed.text
    return (
        str(proposed.json()["proposal_id"]),
        client.get(f"/planning/sessions/{session_id}/workspace").json(),
        client.get(f"/planning/sessions/{session_id}").json(),
    )


def test_refresh_provider_inventory_preserves_rental_search(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import api.confirmed_planning as planning_api
    from agents.models import FinalReport
    from agents.post_plan_execution import refresh_provider_inventory
    from gateway.travel.adapters.openbnb.adapter import OpenBnBAdapter
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget
    from gateway.travel.adapters.openbnb.fixture_transport import OPENBNB_FIXTURES_DIR
    from gateway.travel.product import TravelInventorySnapshot
    from planning.contracts import TripBrief
    from planning.post_plan import ProviderInvalidatingChange

    real_builder = planning_api.build_travel_service
    client, session, _, _, _ = _setup_rental_workspace(monkeypatch, tmp_path)
    ws = client.get(f"/planning/sessions/{session['id']}/workspace").json()
    report = FinalReport.model_validate(ws["report"])
    brief = TripBrief.model_validate(ws["workspace"]["brief"])
    kb = _seeded_kb(tmp_path / "refresh-kb")
    fixture = json.loads((OPENBNB_FIXTURES_DIR / "hosted_search_singapore.json").read_text())
    transport = _DynamicHostedFixtureTransport(fixture)
    service = real_builder(
        kb,
        plan_id="direct-refresh",
        now=lambda: NOW,
        openbnb_adapter=OpenBnBAdapter(
            transport=transport,
            budget=OpenBnBCallBudget(calls_per_plan=1, total_ceiling=100),
            plan_id="direct-refresh",
            now=lambda: NOW,
            enabled=True,
        ),
    )
    action = ProviderInvalidatingChange.model_validate(
        {
            "kind": "provider_invalidating_change",
            "patch": {
                "entries": [
                    {
                        "question_id": "trip_essentials",
                        "payload": brief.trip_essentials.model_dump(mode="json"),
                    }
                ]
            },
        }
    )
    refreshed = refresh_provider_inventory(
        report,
        action,
        brief=brief,
        retained_snapshot=None,
        kb=kb,
        now=NOW,
        inventory_service=service,
        requested_domains={"flight", "hotel"},
    )
    assert refreshed.report.travel_inventory is not None
    assert refreshed.report.travel_inventory.hotel is not None
    assert refreshed.report.travel_inventory.hotel.provider_id == "openbnb"
    assert len(transport.calls) == 1

    # Flight-only refresh must not re-search OpenBnB and must keep the retained Airbnb stay.
    retained = TravelInventorySnapshot.model_validate(refreshed.inventory_snapshot)
    flight_only = refresh_provider_inventory(
        refreshed.report,
        action,
        brief=brief,
        retained_snapshot=retained,
        kb=kb,
        now=NOW,
        inventory_service=service,
        requested_domains={"flight"},
    )
    assert len(transport.calls) == 1
    assert flight_only.report.travel_inventory is not None
    assert flight_only.report.travel_inventory.hotel is not None
    assert flight_only.report.travel_inventory.hotel.provider_id == "openbnb"


def test_updating_an_airbnb_plan_twice_keeps_airbnb_with_real_budget(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import evals.a4_support as support
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget

    client, session, transport, seen_plan_ids, budget_db = _setup_rental_workspace(
        monkeypatch, tmp_path
    )
    session_id = str(session["id"])
    assert len(transport.calls) == 1

    for idx, (start, end) in enumerate(
        [("2026-12-28", "2026-12-31"), ("2026-12-29", "2027-01-01")], start=1
    ):
        proposal_id, ws_after, sess_after = _propose_update(
            client,
            session_id,
            {
                "kind": "provider_invalidating_change",
                "patch": {
                    "entries": [
                        {
                            "question_id": "trip_essentials",
                            "payload": {
                                "origin": "DEL",
                                "destination": "SIN",
                                "start_date": start,
                                "end_date": end,
                                "travelers": 2,
                                "date_flexibility_days": 0,
                            },
                        }
                    ]
                },
            },
            event=f"update-{idx}",
        )
        approved = client.post(
            f"/planning/sessions/{session_id}/actions/{proposal_id}/approve",
            headers=support.csrf(client),
            json={
                "client_event_id": f"update-{idx}-approve",
                "expected_session_version": sess_after["version"],
                "expected_workspace_version": ws_after["version"],
            },
        )
        assert approved.status_code == 200, approved.text
        updated_ws = client.get(f"/planning/sessions/{session_id}/workspace").json()
        hotel = updated_ws["report"]["travel_inventory"]["hotel"]
        assert hotel["provider_id"] == "openbnb", (
            f"update {idx} fell back to {hotel['provider_id']}"
        )

    assert len(transport.calls) == 3
    assert len(seen_plan_ids) == 3
    assert len(set(seen_plan_ids)) == 3
    budget = OpenBnBCallBudget(budget_db, calls_per_plan=1, total_ceiling=100)
    assert budget.total_calls() == 3


def test_retrying_the_same_approved_update_reuses_plan_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import api.post_plan as post_plan_api
    import evals.a4_support as support
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget

    client, session, transport, seen_plan_ids, budget_db = _setup_rental_workspace(
        monkeypatch, tmp_path
    )
    session_id = str(session["id"])
    proposal_id, ws_after, sess_after = _propose_update(
        client,
        session_id,
        {
            "kind": "provider_invalidating_change",
            "patch": {
                "entries": [
                    {
                        "question_id": "trip_essentials",
                        "payload": {
                            "origin": "DEL",
                            "destination": "SIN",
                            "start_date": "2026-12-28",
                            "end_date": "2026-12-31",
                            "travelers": 2,
                            "date_flexibility_days": 0,
                        },
                    }
                ]
            },
        },
        event="retry-case",
    )

    real_refresh = post_plan_api.refresh_provider_inventory
    attempts = 0

    def fail_after_search(*args: Any, **kwargs: Any) -> Any:
        nonlocal attempts
        attempts += 1
        result = real_refresh(*args, **kwargs)
        if attempts == 1:
            raise RuntimeError("simulated post-search failure before commit")
        return result

    monkeypatch.setattr(post_plan_api, "refresh_provider_inventory", fail_after_search)
    first = client.post(
        f"/planning/sessions/{session_id}/actions/{proposal_id}/approve",
        headers=support.csrf(client),
        json={
            "client_event_id": "retry-approve-1",
            "expected_session_version": sess_after["version"],
            "expected_workspace_version": ws_after["version"],
        },
    )
    assert first.status_code == 503
    assert len(transport.calls) == 2

    retry = client.post(
        f"/planning/sessions/{session_id}/actions/{proposal_id}/approve",
        headers=support.csrf(client),
        json={
            "client_event_id": "retry-approve-1",
            "expected_session_version": sess_after["version"],
            "expected_workspace_version": ws_after["version"],
        },
    )
    assert retry.status_code == 200, retry.text
    # Both attempts of the same proposal reuse the same plan_id, so the retry does not pay twice.
    assert seen_plan_ids[-2] == seen_plan_ids[-1]
    assert proposal_id in seen_plan_ids[-1]
    assert len(transport.calls) == 2
    budget = OpenBnBCallBudget(budget_db, calls_per_plan=1, total_ceiling=100)
    assert budget.calls_used(seen_plan_ids[-1]) == 1
    assert budget.total_calls() == 2
