"""Unit tests for AnthropicMessagesClient (design sections 5, 7, 8).

All tests use injected httpx.MockTransport. Zero paid API calls.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from agents.claude_client import (
    AnthropicMessagesClient,
    DispatchGate,
)
from agents.llm import (
    LLMBudgetExceeded,
    LLMCallError,
    LLMInvalidResponse,
    LLMProviderUnavailable,
    LLMRefusal,
    LLMSchemaRejected,
    LLMTimeoutError,
    LLMTruncated,
)
from agents.llm_budget import LEDGER_SCHEMA, LLMSpendLedger, SpendCaps
from agents.llm_factory import ThreadingDispatchGate
from core.trip_models import DraftItinerary
from storage.ledger import connect as ledger_connect


class DummySchema(BaseModel):
    city: str
    days: int


NOW = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)


def caps(**updates: int) -> SpendCaps:
    base = {
        "per_plan_micro_usd": 500_000,
        "per_day_micro_usd": 5_000_000,
        "per_month_micro_usd": 50_000_000,
        "lifetime_micro_usd": 500_000_000,
        "paid_plans_per_user_per_day": 10,
    }
    base.update(updates)
    return SpendCaps(**base)


@contextmanager
def _ledger(path: Path) -> Iterator[sqlite3.Connection]:
    """The spend ledger's own connection: the file on SQLite, its schema on PostgreSQL."""
    conn = ledger_connect(str(path), schema=LEDGER_SCHEMA)
    try:
        yield conn
    finally:
        conn.close()


def make_client(
    tmp_path: Path,
    handler: Any,
    gate: DispatchGate | None = None,
    deadline: float | None = None,
    clock_time: float = 0.0,
    api_key: str = "test-key",
    max_calls: int | None = None,
    **cap_updates: int,
) -> tuple[AnthropicMessagesClient, LLMSpendLedger]:
    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(**cap_updates), now=lambda: NOW)
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    dispatch_gate = gate or ThreadingDispatchGate(2)
    client = AnthropicMessagesClient(
        model="claude-sonnet-5-5",
        ledger=db,
        gate=dispatch_gate,
        plan_id="p1",
        run_id="r1",
        user_id="u1",
        api_key=api_key,
        http_client=http_client,
        deadline=deadline,
        clock=lambda: clock_time,
        max_calls=max_calls,
    )
    return client, db


def test_happy_path_settles_ledger_and_returns_model(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "test-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert request.extensions["timeout"]["read"] == 20.0
        body = json.loads(request.content)
        assert "temperature" not in body
        assert body["model"] == "claude-sonnet-5-5"
        return httpx.Response(
            200,
            json={
                "id": "msg_123",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 100, "output_tokens": 50},
                "content": [{"type": "text", "text": json.dumps({"city": "SIN", "days": 3})}],
            },
        )

    client, db = make_client(tmp_path, handler)
    result = client.complete_json(
        node="intake",
        system="Extract trip",
        user="Singapore for 3 days",
        schema=DummySchema,
    )
    assert isinstance(result, DummySchema)
    assert result.city == "SIN"
    assert result.days == 3
    # Settled in ledger: 100 * 2 + 50 * 10 = 200 + 500 = 700 micro-USD (rounded up)
    assert db.plan_committed_micro_usd("p1") == 700


def test_gate_acquisition_happens_first_and_failure_leaves_no_reservation(tmp_path: Path) -> None:
    class FullGate:
        def acquire(self, timeout_s: float) -> bool:
            return False

        def release(self) -> None:
            pass

    client, db = make_client(tmp_path, lambda r: httpx.Response(200), gate=FullGate())
    with pytest.raises(LLMProviderUnavailable) as error:
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    assert error.value.reason == "gate_timeout"
    assert db.lifetime_committed_micro_usd() == 0


def test_refusal_settles_usage_and_raises_llm_refusal(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "stop_reason": "refusal",
                "usage": {"input_tokens": 50, "output_tokens": 10},
                "content": [{"type": "text", "text": "I decline"}],
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMRefusal):
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    # The usage was consumed so it settles in ledger
    assert db.plan_committed_micro_usd("p1") > 0


def test_max_tokens_settles_usage_and_raises_llm_truncated(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "stop_reason": "max_tokens",
                "usage": {"input_tokens": 50, "output_tokens": 2048},
                "content": [{"type": "text", "text": "partial"}],
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMTruncated):
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    assert db.plan_committed_micro_usd("p1") > 0


def test_spend_cap_error_releases_reservation_and_opens_breaker(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "type": "error",
                    "message": "Spend limit reached",
                    "details": {"error_code": "enforced_spend_limit_reached"},
                }
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMBudgetExceeded) as exc:
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    assert exc.value.scope == "provider_spend_cap"
    assert db.plan_committed_micro_usd("p1") == 0
    assert "provider_spend_cap" in db.open_breakers()


def test_workspace_spend_limit_opens_breaker(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "type": "invalid_request_error",
                    "message": "Your request exceeds the specified workspace API usage limits.",
                }
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMBudgetExceeded) as exc:
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    assert exc.value.scope == "workspace_spend_limit"
    assert "workspace_spend_limit" in db.open_breakers()


def test_schema_too_complex_raises_schema_rejected(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "type": "invalid_request_error",
                    "message": "Schema is too complex",
                }
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMSchemaRejected):
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    assert db.plan_committed_micro_usd("p1") == 0


def test_auth_or_billing_opens_breaker(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"type": "authentication_error", "message": "invalid api key"}},
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMProviderUnavailable):
        client.complete_json(
            node="intake",
            system="sys",
            user="usr",
            schema=DummySchema,
        )
    assert "provider_auth_or_billing" in db.open_breakers()


def test_planner_turn_envelope_returns_draft_itinerary(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "msg_plan",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 100, "output_tokens": 50},
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "kind": "itinerary",
                                "itinerary": {
                                    "hotel_area_id": "marina_bay",
                                    "days": [
                                        {
                                            "date": "2026-11-15",
                                            "items": [{"poi_id": "gardens_by_the_bay"}],
                                        }
                                    ],
                                    "notes": [],
                                },
                            }
                        ),
                    }
                ],
            },
        )

    client, db = make_client(tmp_path, handler)
    result = client.complete_json(
        node="planner",
        system="sys",
        user="usr",
        schema=DraftItinerary,
        tools=[{"name": "search_places"}],
    )
    assert isinstance(result, DraftItinerary)
    assert result.hotel_area_id == "marina_bay"
    assert len(result.days) == 1


def test_missing_usage_marks_uncertain_and_raises_invalid_response(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "msg_no_usage",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": '{"city": "SIN", "days": 3}'}],
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMInvalidResponse, match="missing or malformed usage"):
        client.complete_json(node="intake", system="sys", user="usr", schema=DummySchema)

    # Assert ledger has reservation in state 'uncertain', never settled to zero
    with _ledger(db.path) as conn:
        row = conn.execute(
            "SELECT state, reserved_micro_usd, settled_micro_usd FROM reservations"
        ).fetchone()
        assert row is not None
        assert row[0] == "uncertain"
        assert row[1] > 0
        assert row[2] is None or row[2] == 0


def test_plan_budget_call_ceiling_enforced(tmp_path: Path) -> None:
    calls = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(True)
        return httpx.Response(
            200,
            json={
                "id": f"msg_{len(calls)}",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 10},
                "content": [{"type": "text", "text": '{"city": "SIN", "days": 3}'}],
            },
        )

    client, _ = make_client(tmp_path, handler, max_calls=1)
    res = client.complete_json(node="intake", system="sys", user="usr", schema=DummySchema)
    assert res.city == "SIN"
    assert len(calls) == 1

    # Second call should be refused without provider dispatch
    with pytest.raises(LLMBudgetExceeded, match="Plan call ceiling reached"):
        client.complete_json(node="intake", system="sys", user="usr", schema=DummySchema)
    assert len(calls) == 1


def test_provider_error_content_is_redacted(tmp_path: Path) -> None:
    # Build key with split prefix so secret scanning tests do not match static text
    secret_key = "sk-ant-" + "synthetic-test-credential-value-redacted"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"message": f"Bad request including {secret_key}"}},
        )

    client, db = make_client(tmp_path, handler, api_key=secret_key)
    with pytest.raises(LLMCallError) as exc_info:
        client.complete_json(node="intake", system="sys", user="usr", schema=DummySchema)

    err_str = str(exc_info.value)
    assert secret_key not in err_str
    assert "[REDACTED]" in err_str


def test_reservation_delay_prevents_expired_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [0.0]
    calls: list[bool] = []
    client, db = make_client(tmp_path, lambda _request: calls.append(True), deadline=60.0)
    client.budget.clock = lambda: now[0]
    original = db.reserve

    def reserve_late(**kwargs: Any) -> str:
        reservation = original(**kwargs)
        now[0] += 29
        return reservation

    monkeypatch.setattr(db, "reserve", reserve_late)
    now[0] = 40
    with pytest.raises(LLMTimeoutError):
        client.complete_json(node="intake", system="sys", user="usr", schema=DummySchema)
    assert not calls
    with _ledger(db.path) as conn:
        assert conn.execute("SELECT state FROM reservations").fetchone() == ("released",)
    assert client.gate.acquire(timeout_s=0)
    client.gate.release()


@pytest.mark.parametrize("error_type", [httpx.ReadTimeout, httpx.ConnectError])
def test_transport_errors_redact_secrets(tmp_path: Path, error_type: Any) -> None:
    secret = "synthetic-test-api-key"
    token = "synthetic-bearer-token"

    def handler(request: httpx.Request) -> httpx.Response:
        raise error_type(f"upstream {secret} Bearer {token}", request=request)

    client, db = make_client(tmp_path, handler, api_key=secret)
    with pytest.raises((LLMTimeoutError, LLMProviderUnavailable)) as exc:
        client.complete_json(node="intake", system="sys", user="usr", schema=DummySchema)
    assert secret not in str(exc.value)
    assert token not in str(exc.value)
    with _ledger(db.path) as conn:
        assert conn.execute("SELECT state FROM reservations").fetchone() == ("uncertain",)


def test_effort_and_max_tokens_sent_and_reserved_consistently(tmp_path: Path) -> None:
    from agents.claude_client import AnthropicNodeSettings
    from agents.llm_budget import input_token_upper_bound, price_for, reservation_micro_usd
    from agents.llm_wire import to_wire_schema

    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "msg_eff",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 100, "output_tokens": 50},
                "content": [{"type": "text", "text": json.dumps({"city": "SIN", "days": 3})}],
            },
        )

    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    client = AnthropicMessagesClient(
        model="claude-sonnet-5-5",
        ledger=db,
        gate=ThreadingDispatchGate(2),
        plan_id="p_eff",
        user_id="u1",
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        node_settings={"planner": AnthropicNodeSettings(max_tokens=4096, effort="high")},
    )
    client.complete_json(
        node="planner",
        system="sys",
        user="usr",
        schema=DummySchema,
        max_tokens=1024,  # node_settings overrides this
    )
    assert seen_bodies[0]["max_tokens"] == 4096
    assert seen_bodies[0]["output_config"]["effort"] == "high"

    wire_json = json.dumps(
        to_wire_schema(DummySchema), sort_keys=True, separators=(",", ":")
    )
    expected_reserved = reservation_micro_usd(
        price_for("claude-sonnet-5-5"),
        input_upper=input_token_upper_bound(
            system="sys", user="usr", wire_schema_json=wire_json
        ),
        max_tokens=4096,
    )
    with _ledger(db.path) as conn:
        row = conn.execute("SELECT reserved_micro_usd FROM reservations").fetchone()
        assert row == (expected_reserved,)


def test_per_step_model_reserves_and_settles_with_actual_model(tmp_path: Path) -> None:
    from agents.llm_budget import input_token_upper_bound, price_for, reservation_micro_usd
    from agents.llm_wire import to_wire_schema

    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_models.append(json.loads(request.content)["model"])
        return httpx.Response(
            200,
            json={
                "id": "msg_step",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1000, "output_tokens": 500},
                "content": [{"type": "text", "text": json.dumps({"city": "SIN", "days": 3})}],
            },
        )

    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    client = AnthropicMessagesClient(
        model="claude-sonnet-5-5",
        node_models={"intake": "claude-haiku-5-5"},
        ledger=db,
        gate=ThreadingDispatchGate(2),
        plan_id="p_step",
        user_id="u1",
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    client.complete_json(node="intake", system="s", user="u", schema=DummySchema, max_tokens=1024)
    assert seen_models == ["claude-haiku-5-5"]
    # Haiku: 1000 * 0.1 + 500 * 0.5 = 100 + 250 = 350 micro-USD
    assert db.plan_committed_micro_usd("p_step") == 350

    wire_json = json.dumps(
        to_wire_schema(DummySchema), sort_keys=True, separators=(",", ":")
    )
    expected_reserved = reservation_micro_usd(
        price_for("claude-haiku-5-5"),
        input_upper=input_token_upper_bound(system="s", user="u", wire_schema_json=wire_json),
        max_tokens=1024,
    )
    with _ledger(db.path) as conn:
        model_row = conn.execute(
            "SELECT model, reserved_micro_usd FROM reservations"
        ).fetchone()
        assert model_row == ("claude-haiku-5-5", expected_reserved)


@pytest.mark.parametrize(
    ("model", "thinking_mode", "expected"),
    [
        ("claude-sonnet-5-5", "off", {"type": "between_tools"}),
        ("claude-haiku-5-5", "off", {"type": "disabled"}),
        ("claude-sonnet-5-6", "off", None),
        ("claude-opus-5-6", "off", None),
        ("claude-opus-5-5", "off", None),
        ("claude-sonnet-5-6", "adaptive", {"type": "adaptive"}),
        ("claude-opus-5-6", "adaptive", {"type": "adaptive"}),
    ],
)
def test_thinking_setting_per_model(
    tmp_path: Path, model: str, thinking_mode: str, expected: dict[str, str] | None
) -> None:
    from agents.claude_client import AnthropicNodeSettings

    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "msg_th",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 10},
                "content": [{"type": "text", "text": json.dumps({"city": "SIN", "days": 3})}],
            },
        )

    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    client = AnthropicMessagesClient(
        model=model,
        node_settings={"intake": AnthropicNodeSettings(max_tokens=1024, thinking=thinking_mode)},  # type: ignore[arg-type]
        ledger=db,
        gate=ThreadingDispatchGate(2),
        plan_id="p_th",
        user_id="u1",
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    client.complete_json(node="intake", system="s", user="u", schema=DummySchema)
    assert seen_bodies[0].get("thinking") == expected


def test_schema_enforcement_failed_settles_and_raises_typed_error(tmp_path: Path) -> None:
    from agents.llm import LLMSchemaEnforcementFailed

    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "id": "msg_sef",
                "stop_reason": "schema_enforcement_failed",
                "usage": {"input_tokens": 100, "output_tokens": 20},
                "content": [],
            },
        )

    client, db = make_client(tmp_path, handler)
    with pytest.raises(LLMSchemaEnforcementFailed):
        client.complete_json(node="intake", system="s", user="u", schema=DummySchema)
    assert calls == 1
    # Billed on Anthropic direct API: 100*2 + 20*10 = 400 micro-USD
    assert db.plan_committed_micro_usd("p1") == 400


def test_default_plan_budget_is_6_calls_and_180_seconds(tmp_path: Path) -> None:
    from agents.claude_client import PlanBudget

    budget = PlanBudget(clock=lambda: 10.0)
    assert budget.max_calls == 6
    assert budget.deadline == 190.0

    client, _ = make_client(tmp_path, lambda r: httpx.Response(200))
    assert client.budget.max_calls == 6


def test_timeout_s_and_repair_effort_from_node_settings(tmp_path: Path) -> None:
    from agents.claude_client import AnthropicNodeSettings

    seen_timeouts: list[float] = []
    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_timeouts.append(request.extensions["timeout"]["read"])
        seen_bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "msg_56",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 100, "output_tokens": 50},
                "content": [
                    {"type": "thinking", "thinking": "internal thought"},
                    {"type": "text", "text": json.dumps({"city": "SIN", "days": 3})},
                ],
            },
        )

    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    client = AnthropicMessagesClient(
        model="claude-sonnet-5-6",
        node_models={"planner": "claude-sonnet-5-6"},
        node_settings={
            "planner": AnthropicNodeSettings(max_tokens=8000, effort="low", timeout_s=120),
            "planner_repair": AnthropicNodeSettings(max_tokens=16000, effort="high", timeout_s=120),
            "explainer": AnthropicNodeSettings(max_tokens=4096, effort="low", timeout_s=30),
        },
        ledger=db,
        gate=ThreadingDispatchGate(2),
        plan_id="p_limits",
        user_id="u1",
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = client.complete_json(node="planner", system="s", user="u", schema=DummySchema)
    assert res.city == "SIN"
    assert seen_timeouts[0] == 120.0
    assert seen_bodies[0]["max_tokens"] == 8000
    assert seen_bodies[0]["output_config"]["effort"] == "low"
    assert "thinking" not in seen_bodies[0]

    # Repair call uses planner's model override, 16000 max_tokens, high effort, and 120s timeout
    client.complete_json(node="planner_repair", system="s", user="u", schema=DummySchema)
    assert seen_timeouts[1] == 120.0
    assert seen_bodies[1]["model"] == "claude-sonnet-5-6"
    assert seen_bodies[1]["max_tokens"] == 16000
    assert seen_bodies[1]["output_config"]["effort"] == "high"

    # Explainer uses 30s timeout and 4096 max_tokens
    client.complete_json(node="explainer", system="s", user="u", schema=DummySchema)
    assert seen_timeouts[2] == 30.0
    assert seen_bodies[2]["max_tokens"] == 4096
    assert seen_bodies[2]["output_config"]["effort"] == "low"


def test_haiku_refusal_fallback_is_rejected(tmp_path: Path) -> None:
    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    with pytest.raises(ValueError, match="Haiku"):
        AnthropicMessagesClient(
            model="claude-sonnet-5-6",
            ledger=db,
            gate=ThreadingDispatchGate(2),
            plan_id="p_fb",
            user_id="u1",
            api_key="test-key",
            refusal_fallback_model="claude-haiku-5-5",
        )


@pytest.mark.parametrize(
    ("first_call_s", "allowed", "expected_timeout_s"),
    [
        (61.0, True, 89.0),   # 180 - 61 - 30 = 89 >= 45
        (100.0, True, 50.0),  # 180 - 100 - 30 = 50 >= 45
        (119.0, False, None), # 180 - 119 - 30 = 31 < 45
    ],
)
def test_planner_repair_timeout_reserves_30s_for_explainer(
    tmp_path: Path,
    first_call_s: float,
    allowed: bool,
    expected_timeout_s: float | None,
) -> None:
    from agents.claude_client import AnthropicNodeSettings

    seen_timeouts: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_timeouts.append(request.extensions["timeout"]["read"])
        return httpx.Response(
            200,
            json={
                "id": "msg_rep",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 50, "output_tokens": 20},
                "content": [{"type": "text", "text": json.dumps({"city": "SIN", "days": 3})}],
            },
        )

    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    client = AnthropicMessagesClient(
        model="claude-sonnet-5-6",
        node_settings={
            "planner_repair": AnthropicNodeSettings(max_tokens=16000, effort="high", timeout_s=120),
        },
        ledger=db,
        gate=ThreadingDispatchGate(2),
        plan_id="p_rep",
        user_id="u1",
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        deadline=180.0,
        clock=lambda: first_call_s,
    )
    if allowed:
        res = client.complete_json(node="planner_repair", system="s", user="u", schema=DummySchema)
        assert res.city == "SIN"
        assert seen_timeouts == [expected_timeout_s]
    else:
        with pytest.raises(LLMTimeoutError):
            client.complete_json(node="planner_repair", system="s", user="u", schema=DummySchema)
        assert seen_timeouts == []
        assert db.lifetime_committed_micro_usd() == 0


@pytest.mark.parametrize(
    ("elapsed_s", "expected_timeout_s"),
    [
        (100.0, 30.0),
        (150.1, 29.9),  # after a slow repair: use what is left instead of refusing
        (165.0, 15.0),
        (166.0, None),
    ],
)
def test_explainer_uses_the_time_that_is_left(
    tmp_path: Path, elapsed_s: float, expected_timeout_s: float | None
) -> None:
    from agents.claude_client import AnthropicNodeSettings

    seen: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(
            200,
            json={
                "id": "msg_exp",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 50, "output_tokens": 20},
                "content": [{"type": "text", "text": json.dumps({"city": "SIN", "days": 3})}],
            },
        )

    db = LLMSpendLedger(tmp_path / "llm_spend.sqlite3", caps(), now=lambda: NOW)
    client = AnthropicMessagesClient(
        model="claude-haiku-5-5",
        node_settings={
            "explainer": AnthropicNodeSettings(max_tokens=4096, effort="low", timeout_s=30)
        },
        ledger=db,
        gate=ThreadingDispatchGate(2),
        plan_id="p_exp",
        user_id="u1",
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        deadline=180.0,
        clock=lambda: elapsed_s,
    )
    if expected_timeout_s is None:
        with pytest.raises(LLMTimeoutError):
            client.complete_json(node="explainer", system="s", user="u", schema=DummySchema)
        assert seen == []
    else:
        client.complete_json(node="explainer", system="s", user="u", schema=DummySchema)
        assert seen == [pytest.approx(expected_timeout_s)]
