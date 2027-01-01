"""Regressions for fallback pricing, error ledger states, intake fallback, gate sleep, bad 200."""

from __future__ import annotations

import json
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from agents.claude_client import AnthropicMessagesClient, PlanBudget
from agents.intake import run_intake
from agents.llm import (
    LLMBudgetExceeded,
    LLMCallError,
    LLMInvalidResponse,
    LLMProviderUnavailable,
    LLMTimeoutError,
)
from agents.llm_budget import (
    LEDGER_SCHEMA,
    PRICE_TABLE,
    LLMSpendLedger,
    SpendCaps,
    UsageCounts,
    settled_micro_usd,
)
from agents.pipeline import run_pipeline
from core.db import DB_PATH, load_seeded_kb
from storage.ledger import connect as ledger_connect


class _Out(BaseModel):
    ok: bool


class _CountingGate:
    def __init__(self, slots: int = 1) -> None:
        self._sem = threading.BoundedSemaphore(slots)
        self.held = 0
        self.peak_held = 0
        self.acquires = 0
        self.releases = 0
        self.lock = threading.Lock()

    def acquire(self, timeout_s: float) -> bool:
        ok = self._sem.acquire(timeout=timeout_s)
        if ok:
            with self.lock:
                self.held += 1
                self.peak_held = max(self.peak_held, self.held)
                self.acquires += 1
        return ok

    def release(self) -> None:
        with self.lock:
            self.held -= 1
            self.releases += 1
        self._sem.release()


def _caps(per_plan: int = 10_000_000) -> SpendCaps:
    return SpendCaps(
        per_plan_micro_usd=per_plan,
        per_day_micro_usd=100_000_000,
        per_month_micro_usd=100_000_000,
        lifetime_micro_usd=100_000_000,
        paid_plans_per_user_per_day=100,
    )


def _client(
    tmp_path: Path,
    handler: Any,
    *,
    model: str = "claude-sonnet-5-5",
    per_plan: int = 10_000_000,
    gate: _CountingGate | None = None,
    fallback_model: str | None = None,
    max_calls: int = 6,
) -> tuple[AnthropicMessagesClient, LLMSpendLedger, _CountingGate]:
    ledger = LLMSpendLedger(tmp_path / "spend.sqlite", _caps(per_plan))
    g = gate or _CountingGate(1)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    c = AnthropicMessagesClient(
        model=model,
        ledger=ledger,
        gate=g,
        plan_id="p1",
        api_key="sk-test-fake",
        http_client=http,
        budget=PlanBudget(max_calls=max_calls),
        refusal_fallback_model=fallback_model,
    )
    return c, ledger, g


def _ok_body(
    *,
    model: str = "claude-sonnet-5-5",
    usage: dict[str, Any],
    stop_reason: str = "end_turn",
) -> dict[str, Any]:
    return {
        "model": model,
        "stop_reason": stop_reason,
        "content": [{"type": "text", "text": json.dumps({"ok": True})}],
        "usage": usage,
    }


def _last_reservation(ledger: LLMSpendLedger) -> tuple[str, int, int | None]:
    conn = ledger_connect(str(ledger.path), schema=LEDGER_SCHEMA)
    try:
        row = conn.execute(
            "SELECT state, reserved_micro_usd, settled_micro_usd "
            "FROM reservations ORDER BY created_at DESC, attempt DESC LIMIT 1"
        ).fetchone()
        return str(row[0]), int(row[1]), (None if row[2] is None else int(row[2]))
    finally:
        conn.close()


# --- Fallback pricing ------------------------------------------------------- #


def test_single_attempt_settled_at_own_model_price(tmp_path: Path) -> None:
    usage = {"input_tokens": 1000, "output_tokens": 500}
    c, ledger, _ = _client(
        tmp_path, lambda _r: httpx.Response(200, json=_ok_body(usage=usage))
    )
    out = c.complete_json(node="intake", system="s", user="u", schema=_Out)
    assert out == _Out(ok=True)
    # Sonnet 5.5: $2/MTok in, $10/MTok out -> 1000*2 + 500*10 = 7000 micro-USD
    expected = settled_micro_usd(PRICE_TABLE["claude-sonnet-5-5"], UsageCounts(1000, 500))
    assert expected == 7_000
    assert ledger.plan_committed_micro_usd("p1") == expected


def test_declined_sonnet_plus_answering_opus_sums_both_iterations(tmp_path: Path) -> None:
    usage = {
        "input_tokens": 2000,
        "output_tokens": 1000,
        "iterations": [
            {"model": "claude-sonnet-5-5", "input_tokens": 1000, "output_tokens": 100},
            {"model": "claude-opus-5-5", "input_tokens": 2000, "output_tokens": 1000},
        ],
    }
    c, ledger, _ = _client(
        tmp_path,
        lambda _r: httpx.Response(200, json=_ok_body(model="claude-opus-5-5", usage=usage)),
        fallback_model="claude-opus-5-5",
    )
    c.complete_json(node="intake", system="s", user="u", schema=_Out)
    # Sonnet: 1000*2 + 100*10 = 3_000; Opus: 2000*4 + 1000*20 = 28_000 -> total 31_000
    assert ledger.plan_committed_micro_usd("p1") == 31_000


def test_no_iterations_prices_at_returned_model(tmp_path: Path) -> None:
    usage = {"input_tokens": 2000, "output_tokens": 1000}
    c, ledger, _ = _client(
        tmp_path,
        lambda _r: httpx.Response(200, json=_ok_body(model="claude-opus-5-5", usage=usage)),
        fallback_model="claude-opus-5-5",
    )
    c.complete_json(node="intake", system="s", user="u", schema=_Out)
    # Opus: 2000*4 + 1000*20 = 28_000 (not Sonnet's 14_000)
    assert ledger.plan_committed_micro_usd("p1") == 28_000


def test_unknown_model_in_iterations_marks_uncertain(tmp_path: Path) -> None:
    usage = {
        "input_tokens": 1000,
        "output_tokens": 500,
        "iterations": [
            {"model": "claude-mystery-99", "input_tokens": 1000, "output_tokens": 500},
        ],
    }
    c, ledger, _ = _client(
        tmp_path, lambda _r: httpx.Response(200, json=_ok_body(usage=usage))
    )
    with pytest.raises(LLMInvalidResponse):
        c.complete_json(node="intake", system="s", user="u", schema=_Out)
    state, reserved, settled = _last_reservation(ledger)
    assert state == "uncertain" and settled is None
    assert ledger.plan_committed_micro_usd("p1") == reserved


# --- Ambiguous server errors stay uncertain --------------------------------- #


@pytest.mark.parametrize("code", [500, 502, 503, 504, 418])
def test_ambiguous_http_status_marks_uncertain_not_released(
    tmp_path: Path, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    calls = 0

    def handler(_r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(code, json={"error": {"message": "boom"}})

    c, ledger, _ = _client(tmp_path, handler, max_calls=2)
    expected_exc = LLMProviderUnavailable if code in (500, 502, 503, 504) else LLMCallError
    with pytest.raises(expected_exc):
        c.complete_json(node="intake", system="s", user="u", schema=_Out)
    state, reserved, _ = _last_reservation(ledger)
    assert state == "uncertain"
    assert ledger.plan_committed_micro_usd("p1") == reserved * calls


# Two ledgers in one test: on PostgreSQL every ledger path shares one schema.
@pytest.mark.sqlite_only
def test_504_retries_once_and_refuses_when_cap_blocks_second_reservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    # Set cap to hold at most one reservation (not two).
    tmp_c, tmp_l, _ = _client(tmp_path / "probe", lambda _r: httpx.Response(504), max_calls=1)
    with pytest.raises(LLMBudgetExceeded):
        tmp_c.complete_json(node="intake", system="s", user="u", schema=_Out)
    one_res = tmp_l.plan_committed_micro_usd("p1")

    calls = 0

    def handler(_r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(504, text="gateway timeout")

    c, _ledger, _ = _client(tmp_path / "tight", handler, per_plan=one_res)
    with pytest.raises(LLMBudgetExceeded):
        c.complete_json(node="intake", system="s", user="u", schema=_Out)
    assert calls == 1


@pytest.mark.parametrize("code", [400, 401, 402, 403, 404, 413, 429, 529])
def test_confirmed_unbilled_http_status_releases_reservation(
    tmp_path: Path, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    c, ledger, _ = _client(
        tmp_path,
        lambda _r: httpx.Response(code, json={"error": {"message": "nope"}}),
        max_calls=1,
    )
    with pytest.raises(LLMCallError):
        c.complete_json(node="intake", system="s", user="u", schema=_Out)
    assert ledger.plan_committed_micro_usd("p1") == 0


# --- Intake falls back to rules only when rules read everything ------------- #


class _FailingIntakeLLM:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def complete_json(self, **_kwargs: Any) -> Any:
        raise self._exc


def test_intake_falls_back_to_rules_with_plain_note_on_ai_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kb = load_seeded_kb(DB_PATH)
    res = run_intake(
        "DEL to SIN, 2027-02-10 to 2027-02-14, 2 travelers",
        kb,
        _FailingIntakeLLM(LLMTimeoutError("timed out")),
        today=date(2027, 1, 15),
    )
    assert res.runtime_error is None
    assert res.needs_clarification is False
    assert res.trip_spec is not None
    assert res.trip_spec.origin_city == "DEL"
    assert res.trip_spec.destination_city == "SIN"
    (note,) = [a for a in res.assumptions if "simple rules read it" in a]
    assert "may be missing" in note  # the rules drop needs such as food and access

    # Also verify vague / unreadable requests stay ERROR with same code.
    from agents.llm import llm_error_code

    for vague in ("Singapore sometime", "x"):
        err = run_intake(
            vague,
            kb,
            _FailingIntakeLLM(LLMTimeoutError("timed out")),
            today=date(2027, 1, 15),
        )
        assert err.runtime_error is not None
        assert err.runtime_error_code == llm_error_code(LLMTimeoutError("timed out"))
        assert err.needs_clarification is False

    # And verify the note reaches the finished report in old and two-call paths.
    for flag in ("0", "1"):
        monkeypatch.setenv("TRIPWISE_TWO_CALL_PLANNER", flag)
        resp = run_pipeline(
            "DEL to SIN, 2027-02-10 to 2027-02-14, 2 travelers",
            kb,
            _FailingIntakeLLM(LLMProviderUnavailable("down")),
            booking_date=date(2027, 1, 15),
        )
        # Planner also hits the failing LLM; intake fallback should still not return intake ERROR
        if resp.report is not None:
            assert any("simple rules read it" in a for a in resp.report.assumptions)
        else:
            assert resp.error is not None and "intake failed" not in resp.error


# --- Gate released during retry sleep --------------------------------------- #


def test_gate_is_released_during_retry_sleep_so_second_caller_proceeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = _CountingGate(1)
    entered_sleep = threading.Event()
    second_dispatched = threading.Event()

    def fake_sleep(_s: float) -> None:
        entered_sleep.set()
        assert second_dispatched.wait(timeout=2.0), "gate stayed held during retry sleep!"

    monkeypatch.setattr(time, "sleep", fake_sleep)

    c1_calls = 0

    def h1(_r: httpx.Request) -> httpx.Response:
        nonlocal c1_calls
        c1_calls += 1
        if c1_calls == 1:
            return httpx.Response(503, text="retry")
        return httpx.Response(200, json=_ok_body(usage={"input_tokens": 10, "output_tokens": 5}))

    def h2(_r: httpx.Request) -> httpx.Response:
        second_dispatched.set()
        return httpx.Response(200, json=_ok_body(usage={"input_tokens": 10, "output_tokens": 5}))

    c1, _l1, _ = _client(tmp_path / "c1", h1, gate=gate)
    c2, _l2, _ = _client(tmp_path / "c2", h2, gate=gate)

    errs: list[BaseException] = []

    def run1() -> None:
        try:
            c1.complete_json(node="intake", system="s", user="u", schema=_Out)
        except BaseException as exc:  # pragma: no cover
            errs.append(exc)

    t1 = threading.Thread(target=run1)
    t1.start()
    assert entered_sleep.wait(timeout=2.0)
    assert c2.complete_json(node="intake", system="s", user="u", schema=_Out) == _Out(ok=True)
    t1.join(timeout=2.0)
    assert not errs
    assert gate.held == 0
    assert gate.acquires == gate.releases


# --- Broken status 200 JSON marks uncertain and hides body ------------------ #


@pytest.mark.parametrize("bad_body", ["<html>secret-token-xyz</html>", '{"model": "claude'])
def test_broken_200_response_marks_uncertain_without_leaking_body(
    tmp_path: Path, bad_body: str
) -> None:
    c, ledger, _ = _client(
        tmp_path,
        lambda _r: httpx.Response(200, text=bad_body, headers={"content-type": "text/html"}),
    )
    with pytest.raises(LLMInvalidResponse) as exc_info:
        c.complete_json(node="intake", system="s", user="u", schema=_Out)
    assert "secret-token-xyz" not in str(exc_info.value)
    assert '{"model"' not in str(exc_info.value)
    state, reserved, _ = _last_reservation(ledger)
    assert state == "uncertain"
    assert ledger.plan_committed_micro_usd("p1") == reserved
