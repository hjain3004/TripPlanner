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
