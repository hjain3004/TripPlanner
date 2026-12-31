"""Offline tests for Tripadvisor Terra agentic search transport and ledger."""

from __future__ import annotations

import json
import multiprocessing
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from api.runtime_config import flagged_live_providers, validate_runtime_config
from gateway.places.adapters.tripadvisor.budget import TripadvisorEntityLedger
from gateway.places.adapters.tripadvisor.recommendations_transport import (
    DEFAULT_LEDGER_FILENAME,
    MAX_RESPONSE_BYTES,
    RECOMMENDATIONS_SEARCH_URL,
    RecommendationGeo,
    RecommendationSearchArea,
    RecommendationSearchRequest,
    TripadvisorRecommendationsTransport,
    default_tripadvisor_ledger_path,
    tripadvisor_live_enabled,
)
from gateway.places.registry import PlaceGatewayError
from gateway.tripadvisor_http import HttpxTripadvisorClient


def _sample_request() -> RecommendationSearchRequest:
    return RecommendationSearchRequest(
        query="Gardens by the Bay",
        geo=RecommendationGeo(
            search_area=RecommendationSearchArea(
                centroid_latitude=1.2816,
                centroid_longitude=103.8636,
                search_radius_meters=300.0,
            )
        ),
        limit=3,
    )


def _ledger(tmp_path: Path) -> TripadvisorEntityLedger:
    return TripadvisorEntityLedger(db_path=tmp_path / "ta.sqlite", is_billable=True)


def _make_transport(
    tmp_path: Path,
    handler: Any,
    *,
    api_key: str = "test-placeholder-key-987654",
    live_enabled: bool = True,
    kill_switch: bool = False,
    ledger: TripadvisorEntityLedger | None = None,
) -> tuple[TripadvisorRecommendationsTransport, TripadvisorEntityLedger]:
    used_ledger = ledger or _ledger(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = TripadvisorRecommendationsTransport(
        ledger=used_ledger,
        http_client=HttpxTripadvisorClient(client),
        api_key=api_key,
        live_enabled=live_enabled,
        kill_switch=kill_switch,
    )
    return transport, used_ledger


# --- Switches and path defaults ---


def test_tripadvisor_live_enabled_requires_all_three_conditions() -> None:
    base = {
        "TRIPWISE_TRIPADVISOR_LIVE_ENABLED": "1",
        "TRIPWISE_TRIPADVISOR_API_KEY": "placeholder-key",
    }
    assert tripadvisor_live_enabled(base) is True
    assert tripadvisor_live_enabled({**base, "TRIPWISE_TRIPADVISOR_LIVE_ENABLED": "0"}) is False
    assert tripadvisor_live_enabled({**base, "TRIPWISE_TRIPADVISOR_API_KEY": ""}) is False
    assert tripadvisor_live_enabled({**base, "TRIPWISE_TRIPADVISOR_KILL_SWITCH": "1"}) is False


def test_default_ledger_path_uses_data_dir_or_home(tmp_path: Path) -> None:
    assert (
        default_tripadvisor_ledger_path({"TRIPWISE_DATA_DIR": str(tmp_path)})
        == tmp_path / DEFAULT_LEDGER_FILENAME
    )
    assert (
        default_tripadvisor_ledger_path({})
        == Path.home() / ".tripwise" / DEFAULT_LEDGER_FILENAME
    )


def test_production_refuses_tripadvisor_live_flag(tmp_path: Path) -> None:
    assert flagged_live_providers({"TRIPWISE_TRIPADVISOR_LIVE_ENABLED": "1"}) == ["tripadvisor"]
    issues = validate_runtime_config(
        {
            "TRIPWISE_ENV": "production",
            "TRIPWISE_DATA_DIR": str(tmp_path),
            "TRIPWISE_TRIPADVISOR_LIVE_ENABLED": "1",
        }
    )
    assert "TRIPWISE_TRIPADVISOR_LIVE_ENABLED" in {issue.variable for issue in issues}


@pytest.mark.parametrize(
    ("live_enabled", "api_key", "kill_switch", "expected_code"),
    [
        (False, "placeholder-key-1234", False, "permission_denied"),
        (True, "", False, "authentication_failed"),
        (True, "placeholder-key-1234", True, "permission_denied"),
    ],
)
def test_switch_off_sends_zero_requests_and_uses_zero_lookups(
    tmp_path: Path,
    live_enabled: bool,
    api_key: str,
    kill_switch: bool,
    expected_code: str,
) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"search_results": []})

    transport, ledger = _make_transport(
        tmp_path,
        handler,
        api_key=api_key,
        live_enabled=live_enabled,
        kill_switch=kill_switch,
    )
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert exc_info.value.code == expected_code
    assert calls == []
    assert ledger.get_status()["consumed"] == 0
    assert ledger.get_status()["reserved"] == 0


def test_requires_persistent_billable_ledger() -> None:
    mem_ledger = TripadvisorEntityLedger(db_path=None, is_billable=False)
    with pytest.raises(ValueError, match="is_billable=True"):
        TripadvisorRecommendationsTransport(
            ledger=mem_ledger,
            api_key="placeholder",
            live_enabled=True,
        )


def test_request_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        RecommendationSearchRequest.model_validate(
            {
                "query": "Gardens by the Bay",
                "geo": {"geo_id": 123},
            }
        )


# --- Header placement, secret redaction, response parsing ---


def test_key_sent_only_in_header_and_never_leaked_in_errors(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "TA_SUPER_SECRET_PLACEHOLDER_KEY_XYZ"
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        raise httpx.ReadTimeout(f"timeout while sending {secret}")

    transport, _ledger_obj = _make_transport(tmp_path, handler, api_key=secret)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert len(seen_requests) == 1
    req = seen_requests[0]
    assert str(req.url) == RECOMMENDATIONS_SEARCH_URL
    assert secret not in str(req.url)
    assert req.headers["X-API-Key"] == secret
    assert secret not in exc_info.value.message
    assert secret not in repr(exc_info.value)
    assert secret not in caplog.text


def test_valid_200_accepts_extra_fields_preserves_missing_as_none_and_uses_one(
    tmp_path: Path,
) -> None:
    payload = {
        "search_results": [
            {
                "type": "location",
                "location": {
                    "id": 999999,
                    "names": [{"language": "en", "primary": True, "value": "Gardens by the Bay"}],
                    "unknown_extra_field": {"nested": True},
                },
                "review_sources": [{"id": 123, "snippet": "Test snippet"}],
            }
        ],
        "meta_extra": "ignored",
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    transport, ledger = _make_transport(tmp_path, handler)
    resp = transport.search(_sample_request())

    assert len(resp.search_results) == 1
    loc = resp.search_results[0].location
    assert loc is not None
    assert loc.id == 999999
    assert loc.coordinates is None
    assert loc.traveler_ratings is None
    assert loc.urls is None
    assert ledger.get_status()["consumed"] == 1
    assert ledger.get_status()["reserved"] == 0


# --- Error codes and exact ledger accounting ---


@pytest.mark.parametrize(
    ("status_code", "expected_code", "expected_consumed"),
    [
        (400, "invalid_response", 0),
        (401, "authentication_failed", 0),
        (403, "permission_denied", 0),
        (404, "no_results", 0),
        (429, "rate_limited", 0),
        (500, "provider_unavailable", 0),
        (503, "provider_unavailable", 0),
        (302, "invalid_response", 1),
    ],
)
def test_http_statuses_map_codes_and_ledger_counts(
    tmp_path: Path,
    status_code: int,
    expected_code: str,
    expected_consumed: int,
) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        headers = {"Location": "https://evil.example/steal"} if status_code == 302 else {}
        return httpx.Response(status_code, headers=headers, json={"error": "test"})

    transport, ledger = _make_transport(tmp_path, handler)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert calls == 1  # zero automatic retries
    assert exc_info.value.code == expected_code
    assert ledger.get_status()["consumed"] == expected_consumed
    assert ledger.get_status()["reserved"] == 0


def test_timeout_uses_one_lookup(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    transport, ledger = _make_transport(tmp_path, handler)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert exc_info.value.code == "timeout"
    assert ledger.get_status()["consumed"] == 1
    assert ledger.get_status()["reserved"] == 0


def test_oversized_response_uses_one_lookup(tmp_path: Path) -> None:
    huge = b"{" + b"a" * (MAX_RESPONSE_BYTES + 1024) + b"}"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=huge)

    transport, ledger = _make_transport(tmp_path, handler)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert exc_info.value.code == "invalid_response"
    assert ledger.get_status()["consumed"] == 1
    assert ledger.get_status()["reserved"] == 0


def test_broken_json_uses_one_lookup(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not valid json")

    transport, ledger = _make_transport(tmp_path, handler)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert exc_info.value.code == "invalid_response"
    assert ledger.get_status()["consumed"] == 1
    assert ledger.get_status()["reserved"] == 0


def test_non_object_json_uses_one_lookup(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps([1, 2, 3]).encode("utf-8"))

    transport, ledger = _make_transport(tmp_path, handler)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert exc_info.value.code == "invalid_response"
    assert ledger.get_status()["consumed"] == 1
    assert ledger.get_status()["reserved"] == 0


# --- Ledger persistence, cross-process sharing, and 900 ceiling ---


def _reserve_and_reconcile_worker(db_path: str, call_id: str, result_queue: Any) -> None:
    ledger = TripadvisorEntityLedger(db_path=db_path, is_billable=True)
    ok = ledger.reserve(1, call_id=call_id)
    if ok:
        ledger.reconcile(call_id=call_id, actual_entities=1)
    result_queue.put(ok)


def test_ledger_survives_restart_and_blocks_call_901(tmp_path: Path) -> None:
    db_path = tmp_path / "shared.sqlite"
    ledger_a = TripadvisorEntityLedger(db_path=db_path, is_billable=True)
    assert ledger_a.reserve(900, call_id="seed_900") is True
    ledger_a.reconcile(call_id="seed_900", actual_entities=900)

    # New instance simulates process restart.
    ledger_b = TripadvisorEntityLedger(db_path=db_path, is_billable=True)
    assert ledger_b.get_status()["consumed"] == 900
    assert ledger_b.get_status()["remaining"] == 0

    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"search_results": []})

    transport, _ = _make_transport(tmp_path, handler, ledger=ledger_b)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.search(_sample_request())

    assert exc_info.value.code == "budget_exhausted"
    assert calls == 0


def test_ledger_shared_across_two_processes(tmp_path: Path) -> None:
    db_path = tmp_path / "mp.sqlite"
    seed = TripadvisorEntityLedger(db_path=db_path, is_billable=True)
    assert seed.reserve(899, call_id="seed_899") is True
    seed.reconcile(call_id="seed_899", actual_entities=899)

    ctx = multiprocessing.get_context("spawn")
    q: Any = ctx.Queue()
    p1 = ctx.Process(target=_reserve_and_reconcile_worker, args=(str(db_path), "p1", q))
    p2 = ctx.Process(target=_reserve_and_reconcile_worker, args=(str(db_path), "p2", q))
    p1.start()
    p2.start()
    p1.join(timeout=15)
    p2.join(timeout=15)

    outcomes = sorted([q.get(timeout=5), q.get(timeout=5)])
    assert outcomes == [False, True]
    assert seed.get_status()["consumed"] == 900
    assert seed.get_status()["remaining"] == 0
