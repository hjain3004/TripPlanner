"""The daily search limit and the pause after a site refuses. Nothing here uses the network."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from gateway.travel.adapters.kiwi.adapter import KiwiAdapter, build_live_kiwi_transport
from gateway.travel.adapters.trivago.adapter import TrivagoAdapter
from gateway.travel.contracts import FlightSearchRequest, HotelSearchRequest, TravelerMix
from gateway.travel.errors import ErrorCode, TravelGatewayError
from gateway.travel.live_orchestrator import _default_budget_db
from gateway.travel.mcp_readonly import (
    DAILY_CALL_LIMIT,
    REFUSAL_PAUSE_S,
    McpCallBudget,
    RawMcpToolResponse,
    extract_call_tool_text_blocks,
)

DAY_S = 24 * 60 * 60
PARTY = TravelerMix(adults=1)
FLIGHT = FlightSearchRequest(
    origin="DEL",
    destination="SIN",
    depart_date=date(2027, 3, 17),
    travelers=PARTY,
    cabin="economy",
    currency="INR",
)
HOTEL = HotelSearchRequest(
    city="Singapore",
    check_in=date(2027, 3, 17),
    check_out=date(2027, 3, 21),
    travelers=PARTY,
    rooms=1,
    style="balanced",
    currency="INR",
)


class Clock:
    def __init__(self) -> None:
        self.at = 1_800_000_000.0

    def __call__(self) -> float:
        return self.at


class Site:
    """Stands in for a travel site and counts what reaches it."""

    def __init__(self, code: ErrorCode) -> None:
        self.code = code
        self.searches = 0

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> RawMcpToolResponse:
        self.searches += 1
        raise TravelGatewayError(self.code, "stand-in answer")


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def ledger(tmp_path: Path, clock: Clock) -> Callable[..., McpCallBudget]:
    def build(provider_id: str, **options: Any) -> McpCallBudget:
        return McpCallBudget(
            tmp_path / "calls.sqlite", provider_id=provider_id, now=clock, **options
        )

    return build


def _flights(site: Any, budget: McpCallBudget, plan_id: str) -> str:
    """Search as a brand-new trip would, and return the error code."""
    adapter = KiwiAdapter(
        transport=site,
        budget=budget,
        plan_id=plan_id,
        now=lambda: datetime(2026, 12, 29, tzinfo=UTC),
        live_enabled=True,
    )
    with pytest.raises(TravelGatewayError) as raised:
        asyncio.run(adapter.search_flights(FLIGHT))
    return raised.value.code


def _hotels(site: Any, budget: McpCallBudget, plan_id: str) -> str:
    adapter = TrivagoAdapter(
        transport=site,
        budget=budget,
        plan_id=plan_id,
        now=lambda: datetime(2026, 12, 29, tzinfo=UTC),
        live_enabled=True,
    )
    with pytest.raises(TravelGatewayError) as raised:
        asyncio.run(adapter.search_hotels(HOTEL))
    return raised.value.code


def test_all_sites_share_one_daily_limit(
    ledger: Callable[..., McpCallBudget], clock: Clock
) -> None:
    assert DAILY_CALL_LIMIT == 20
    for number in range(DAILY_CALL_LIMIT):
        site = "kiwi" if number % 2 else "trivago"
        assert ledger(site).reserve_call(f"trip-{number}")
    assert not ledger("kiwi").reserve_call("one-more-trip")
    assert not ledger("trivago").reserve_call("one-more-trip")

    clock.at += DAY_S - 1
    assert not ledger("kiwi").reserve_call("one-more-trip")
    clock.at += 1
    assert ledger("kiwi").reserve_call("one-more-trip")


def test_the_second_try_after_a_failure_counts_towards_the_day(
    ledger: Callable[..., McpCallBudget],
) -> None:
    site = Site("timeout")
    for number in range(DAILY_CALL_LIMIT):
        _flights(site, ledger("kiwi"), f"trip-{number}")
    assert site.searches == DAILY_CALL_LIMIT


@pytest.mark.parametrize("code", ["rate_limited", "permission_denied", "authentication_failed"])
def test_a_refusal_pauses_that_site_for_every_trip(
    ledger: Callable[..., McpCallBudget], clock: Clock, code: ErrorCode
) -> None:
    kiwi, trivago = Site(code), Site("invalid_response")
    assert _flights(kiwi, ledger("kiwi"), "first") == code
    for trip in ("first", "second", "third"):
        assert _flights(kiwi, ledger("kiwi"), trip) == "budget_exhausted"
    assert kiwi.searches == 1

    # The other site did not refuse, so it is still searched.
    _hotels(trivago, ledger("trivago"), "second")
    assert trivago.searches == 1

    assert REFUSAL_PAUSE_S == DAY_S
    clock.at += REFUSAL_PAUSE_S - 1
    _flights(kiwi, ledger("kiwi"), "fourth")
    assert kiwi.searches == 1
    clock.at += 1
    _flights(kiwi, ledger("kiwi"), "fifth")
    assert kiwi.searches == 2
    _flights(kiwi, ledger("kiwi"), "sixth")
    assert kiwi.searches == 2


@pytest.mark.parametrize("code", ["timeout", "provider_unavailable", "invalid_response"])
def test_an_ordinary_failure_is_not_a_refusal(
    ledger: Callable[..., McpCallBudget], code: ErrorCode
) -> None:
    site = Site(code)
    _flights(site, ledger("kiwi"), "first")
    before = site.searches
    _flights(site, ledger("kiwi"), "second")
    assert site.searches > before


@pytest.mark.parametrize(("status", "code"), [(429, "rate_limited"), (403, "permission_denied")])
def test_a_real_refusal_through_the_real_client_starts_the_pause(
    monkeypatch: pytest.MonkeyPatch,
    ledger: Callable[..., McpCallBudget],
    status: int,
    code: str,
) -> None:
    import httpx2

    reached: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        reached.append(str(request.url))
        return httpx2.Response(status, text="refused")

    real_client = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **options: real_client(transport=httpx2.MockTransport(answer), **options),
    )
    assert _flights(build_live_kiwi_transport(), ledger("kiwi"), "first") == code
    sent = len(reached)
    assert sent >= 1
    assert _flights(build_live_kiwi_transport(), ledger("kiwi"), "second") == "budget_exhausted"
    assert len(reached) == sent


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Rate limit exceeded, try again later", "rate_limited"),
        ("Too Many Requests", "rate_limited"),
        ("Unknown airport code", "invalid_response"),
    ],
)
def test_a_refusal_written_inside_an_answer_is_recognised(text: str, code: str) -> None:
    result = SimpleNamespace(isError=True, content=[SimpleNamespace(type="text", text=text)])
    with pytest.raises(TravelGatewayError) as raised:
        extract_call_tool_text_blocks(result, provider_id="kiwi", tool_name="search-flight")
    assert raised.value.code == code


def test_the_count_does_not_depend_on_where_the_app_was_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("TRIPWISE_DATA_DIR", raising=False)
    here = Path(_default_budget_db(None)).absolute()
    monkeypatch.chdir(tmp_path)
    assert Path(_default_budget_db(None)).absolute() == here
    assert os.fspath(tmp_path) not in os.fspath(here)


def test_the_manual_search_script_obeys_the_same_limits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from gateway.travel.scripts import smoke_free_mcps as script

    monkeypatch.setenv("TRIPWISE_DATA_DIR", str(tmp_path))
    site = Site("rate_limited")
    monkeypatch.setattr(script, "build_live_kiwi_transport", lambda: site)
    for _ in range(2):
        with pytest.raises(TravelGatewayError):
            asyncio.run(script.run_smoke(live=True, work_dir=tmp_path))
    assert site.searches == 1


def test_one_person_gets_a_share_of_the_day_across_every_site(
    ledger: Callable[..., McpCallBudget], clock: Clock
) -> None:
    from gateway.travel.mcp_readonly import PER_PERSON_CALL_LIMIT, live_search_owner

    assert PER_PERSON_CALL_LIMIT == 9
    token = live_search_owner.set("user:alice")
    try:
        for number in range(PER_PERSON_CALL_LIMIT):
            site = "kiwi" if number % 2 else "trivago"
            assert ledger(site).reserve_call(f"alice-trip-{number}")
        assert not ledger("kiwi").reserve_call("alice-one-more")
        assert not ledger("trivago").reserve_call("alice-one-more")
    finally:
        live_search_owner.reset(token)

    token = live_search_owner.set("user:bob")
    try:
        assert ledger("kiwi").reserve_call("bob-trip")  # someone else still may
    finally:
        live_search_owner.reset(token)
    assert ledger("kiwi").reserve_call("a-script")  # no owner: only the site-wide limit

    clock.at += DAY_S
    token = live_search_owner.set("user:alice")
    try:
        assert ledger("kiwi").reserve_call("alice-next-day")
    finally:
        live_search_owner.reset(token)


def test_the_per_person_share_can_be_changed_or_switched_off(
    ledger: Callable[..., McpCallBudget], monkeypatch: pytest.MonkeyPatch
) -> None:
    from gateway.travel.mcp_readonly import PER_PERSON_CALL_LIMIT_ENV, live_search_owner

    monkeypatch.setenv(PER_PERSON_CALL_LIMIT_ENV, "1")
    token = live_search_owner.set("user:carol")
    try:
        assert ledger("kiwi").reserve_call("carol-1")
        assert not ledger("kiwi").reserve_call("carol-2")
        monkeypatch.setenv(PER_PERSON_CALL_LIMIT_ENV, "0")
        assert ledger("kiwi").reserve_call("carol-3")
    finally:
        live_search_owner.reset(token)


def test_the_gateway_bridge_thread_keeps_the_owner() -> None:
    from gateway.travel.live_orchestrator import run_coro_sync
    from gateway.travel.mcp_readonly import live_search_owner

    async def who() -> str | None:
        return live_search_owner.get()

    async def from_inside_a_loop() -> str | None:
        return run_coro_sync(who())

    token = live_search_owner.set("user:dana")
    try:
        assert asyncio.run(from_inside_a_loop()) == "user:dana"
    finally:
        live_search_owner.reset(token)


def test_production_refuses_ownerless_reservation(
    ledger: Callable[..., McpCallBudget], monkeypatch: pytest.MonkeyPatch
) -> None:
    from gateway.travel.mcp_readonly import live_search_owner

    monkeypatch.setenv("TRIPWISE_ENV", "production")
    assert live_search_owner.get() is None
    assert not ledger("kiwi").reserve_call("ownerless-prod")

    token = live_search_owner.set("user:alice")
    try:
        assert ledger("kiwi").reserve_call("owned-prod")
    finally:
        live_search_owner.reset(token)
