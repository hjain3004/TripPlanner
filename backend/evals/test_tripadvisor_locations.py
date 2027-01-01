"""Offline tests for standard Tripadvisor Terra endpoints and Location ID cache."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from gateway.places.adapters.tripadvisor.budget import TripadvisorEntityLedger
from gateway.places.adapters.tripadvisor.location_id_store import (
    TripadvisorLocationIdStore,
    default_tripadvisor_id_cache_path,
    validate_location_id,
)
from gateway.places.adapters.tripadvisor.locations_transport import (
    TripadvisorLocationsTransport,
    extract_location_rating_fields,
    is_valid_tripadvisor_url,
    select_matching_catalog_item,
)
from gateway.places.adapters.tripadvisor.recommendations_transport import (
    RecommendationGeo,
    RecommendationSearchArea,
    RecommendationSearchRequest,
    TripadvisorRecommendationsTransport,
)
from gateway.places.registry import PlaceGatewayError
from gateway.tripadvisor_http import HttpxTripadvisorClient

CATALOG_POI = {
    "place_id": "sg-gardens-by-the-bay",
    "place_name": "Gardens by the Bay",
    "city": "Singapore",
    "country_code": "SG",
    "lat": 1.2816,
    "lon": 103.8636,
}


def _ledger(tmp_path: Path) -> TripadvisorEntityLedger:
    return TripadvisorEntityLedger(db_path=tmp_path / "ta.sqlite", is_billable=True)


def _store(tmp_path: Path) -> TripadvisorLocationIdStore:
    return TripadvisorLocationIdStore(db_path=tmp_path / "ids.sqlite")


def _catalog_hit(loc_id: int = 2149128, *, name: str = "Gardens by the Bay") -> dict[str, Any]:
    """Wrapped ``data[].location`` shape verified against Terra ``?version=1``."""
    return {
        "data": [
            {
                "location": {
                    "id": loc_id,
                    "geo": "Singapore",
                    "geo_id": 294265,
                    "names": [{"language": "en", "primary": True, "value": name}],
                    "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
                    "overall_rating": {"count": 999, "rating": 4.8, "icon_url": ""},
                    "urls": {
                        "official": "https://example.org",
                        "tripadvisor": {
                            "main": "https://www.tripadvisor.com/Attraction_Review-test-1.html"
                        },
                    },
                }
            }
        ],
        "pagination": {"page": 1, "size": 1, "total_elements": 1, "total_pages": 1},
    }


def _details_hit(
    *,
    rating: float | None = 4.2,  # clearly test value
    count: int | None = 123,  # clearly test value
    url: str | None = "https://www.tripadvisor.com/Attraction_Review-test-123.html",
) -> dict[str, Any]:
    overall: dict[str, Any] = {}
    if rating is not None:
        overall["rating"] = rating
    if count is not None:
        overall["count"] = count
    urls: dict[str, Any] = {}
    if url is not None:
        urls["tripadvisor"] = {"main": url}
    return {
        "id": 2149128,
        "traveler_ratings": {"overall": overall},
        "urls": urls,
    }


def _make_transport(
    tmp_path: Path,
    handler: Any,
    *,
    api_key: str = "test-placeholder-key-12345",
    live_enabled: bool = True,
    kill_switch: bool = False,
    ledger: TripadvisorEntityLedger | None = None,
    id_store: TripadvisorLocationIdStore | None = None,
) -> tuple[TripadvisorLocationsTransport, TripadvisorEntityLedger, TripadvisorLocationIdStore]:
    used_ledger = ledger or _ledger(tmp_path)
    used_store = id_store or _store(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = TripadvisorLocationsTransport(
        ledger=used_ledger,
        http_client=HttpxTripadvisorClient(client),
        id_store=used_store,
        api_key=api_key,
        live_enabled=live_enabled,
        kill_switch=kill_switch,
    )
    return transport, used_ledger, used_store


# --- Validation, cache rules, URL filtering ---


@pytest.mark.parametrize("bad_id", [True, False, 0, -5, "12a", "../1", "123?x=1", 1.5, None])
def test_validate_location_id_rejects_non_whole_numbers(bad_id: Any) -> None:
    with pytest.raises(ValueError):
        validate_location_id(bad_id)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.tripadvisor.com/Attraction_Review-1.html", True),
        ("https://tripadvisor.com/Attraction_Review-1.html", True),
        ("https://en.tripadvisor.com/Attraction_Review-1.html", True),
        ("http://www.tripadvisor.com/Attraction_Review-1.html", False),
        ("https://tripadvisor.com.evil.example/x", False),
        ("https://not-tripadvisor.com/x", False),
        ("https://user:pass@www.tripadvisor.com/x", False),
        ("javascript:alert(1)", False),
        ("", False),
        (None, False),
    ],
)
def test_tripadvisor_url_validation(url: Any, expected: bool) -> None:
    assert is_valid_tripadvisor_url(url) is expected


@pytest.mark.sqlite_only
def test_id_store_saves_no_tripadvisor_content_and_expires_no_match_after_30_days(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    t0 = datetime(2027, 1, 1, tzinfo=UTC)
    store.put_match("sg-gardens-by-the-bay", 2149128, now=t0)
    store.put_no_match("sg-missing", now=t0)

    # Verify table schema holds ONLY place_id, location_id, status, checked_at, allowlist_done
    conn = sqlite3.connect(store.db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(tripadvisor_location_ids)")]
    finally:
        conn.close()
    assert cols == ["place_id", "location_id", "status", "checked_at", "allowlist_done"]

    assert store.get("sg-missing", now=t0 + timedelta(days=29)) is not None
    assert store.get("sg-missing", now=t0 + timedelta(days=30)) is None
    assert store.get("sg-gardens-by-the-bay", now=t0 + timedelta(days=365)) is not None


def test_default_id_cache_path_uses_data_dir_or_home(tmp_path: Path) -> None:
    assert (
        default_tripadvisor_id_cache_path({"TRIPWISE_DATA_DIR": str(tmp_path)})
        == tmp_path / "tripadvisor-location-ids.sqlite"
    )
    assert (
        default_tripadvisor_id_cache_path({})
        == Path.home() / ".tripwise" / "tripadvisor-location-ids.sqlite"
    )


def test_matching_rules_reject_wrong_name_too_far_and_tie() -> None:
    wrong_name = [
        {
            "id": 1,
            "names": [{"value": "Completely Different Place"}],
            "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
        }
    ]
    assert (
        select_matching_catalog_item(
            wrong_name, target_name="Gardens by the Bay", target_lat=1.2816, target_lon=103.8636
        )
        is None
    )

    too_far = [
        {
            "id": 2,
            "names": [{"value": "Gardens by the Bay"}],
            "coordinates": {"latitude": 1.2900, "longitude": 103.8636},  # ~930 m away
        }
    ]
    assert (
        select_matching_catalog_item(
            too_far, target_name="Gardens by the Bay", target_lat=1.2816, target_lon=103.8636
        )
        is None
    )

    tied = [
        {
            "id": 3,
            "names": [{"value": "Gardens by the Bay"}],
            "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
        },
        {
            "id": 4,
            "names": [{"value": "gardens by the bay!"}],
            "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
        },
    ]
    assert (
        select_matching_catalog_item(
            tied, target_name="Gardens by the Bay", target_lat=1.2816, target_lon=103.8636
        )
        is None
    )


# --- 4-step flow, caching, APPEND-only, and concurrency ---


def test_first_press_runs_four_steps_and_second_press_skips_search_and_allowlist(
    tmp_path: Path,
) -> None:
    requests: list[tuple[str, str, dict[str, Any] | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        requests.append((request.method, request.url.path, body))
        if request.url.path == "/api/catalog/locations/search":
            assert request.url.params["size"] == "1"
            assert request.url.params["country_code"] == "SG"
            return httpx.Response(200, json=_catalog_hit(2149128))
        if request.url.path == "/api/allowlist":
            assert body == {"operation_type": "APPEND", "allowlist": [2149128]}
            return httpx.Response(200, json={"added": 1, "deleted": 0, "no_change": 0})
        if request.url.path == "/api/locations/2149128":
            return httpx.Response(200, json=_details_hit(rating=4.2, count=123))
        return httpx.Response(404)

    transport, ledger, store = _make_transport(tmp_path, handler)

    first = transport.lookup_place_rating(**CATALOG_POI)
    assert first.status == "found"
    assert first.rating == 4.2  # from details endpoint, NOT 4.8 from catalog!
    assert first.review_count == 123
    assert first.catalog_called is True
    assert first.allowlist_called is True
    assert first.details_called is True
    assert ledger.get_status()["consumed"] == 2
    assert store.get("sg-gardens-by-the-bay") is not None

    # Second press uses only details (1 lookup)
    second = transport.lookup_place_rating(**CATALOG_POI)
    assert second.status == "found"
    assert second.catalog_called is False
    assert second.allowlist_called is False
    assert second.details_called is True
    assert ledger.get_status()["consumed"] == 3
    assert [r[1] for r in requests] == [
        "/api/catalog/locations/search",
        "/api/allowlist",
        "/api/locations/2149128",
        "/api/locations/2149128",
    ]


def test_remembered_no_match_sends_nothing_and_empty_search_costs_zero(tmp_path: Path) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"data": []})

    transport, ledger, _store_obj = _make_transport(tmp_path, handler)
    first = transport.lookup_place_rating(**CATALOG_POI)
    second = transport.lookup_place_rating(**CATALOG_POI)

    assert first.status == "not_found"
    assert second.status == "not_found"
    assert calls == 1
    assert ledger.get_status()["consumed"] == 0


def test_allowlist_403_or_404_continues_to_details_and_only_append_is_sent(tmp_path: Path) -> None:
    seen_ops: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/catalog/locations/search":
            return httpx.Response(200, json=_catalog_hit(2149128))
        if request.url.path == "/api/allowlist":
            body = json.loads(request.content.decode("utf-8"))
            seen_ops.append(body["operation_type"])
            return httpx.Response(404, json={"title": "Not Found"})
        return httpx.Response(200, json=_details_hit())

    transport, _ledger_obj, _store_obj = _make_transport(tmp_path, handler)
    result = transport.lookup_place_rating(**CATALOG_POI)
    assert result.status == "found"
    assert seen_ops == ["APPEND"]


def test_details_404_returns_not_found_and_costs_zero(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"title": "Not Found"})

    store = _store(tmp_path)
    store.put_match("sg-gardens-by-the-bay", 2149128)
    transport, ledger, _ = _make_transport(tmp_path, handler, id_store=store)

    result = transport.lookup_place_rating(**CATALOG_POI)
    assert result.status == "not_found"
    assert result.rating is None
    assert ledger.get_status()["consumed"] == 0


def test_missing_valid_tripadvisor_url_returns_not_found(tmp_path: Path) -> None:
    assert extract_location_rating_fields(_details_hit(url="http://tripadvisor.com/x"))[2] is None

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_details_hit(url="https://evil.example/x"))

    store = _store(tmp_path)
    store.put_match("sg-gardens-by-the-bay", 2149128)
    transport, _ledger_obj, _ = _make_transport(tmp_path, handler, id_store=store)
    result = transport.lookup_place_rating(**CATALOG_POI)
    assert result.status == "not_found"


def test_two_concurrent_presses_send_one_catalog_search(tmp_path: Path) -> None:
    cat_calls = 0
    cat_lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal cat_calls
        if request.url.path == "/api/catalog/locations/search":
            with cat_lock:
                cat_calls += 1
            time.sleep(0.05)
            return httpx.Response(200, json=_catalog_hit(2149128))
        if request.url.path == "/api/allowlist":
            return httpx.Response(200, json={"added": 1})
        return httpx.Response(200, json=_details_hit())

    transport, _ledger_obj, _store_obj = _make_transport(tmp_path, handler)
    results: list[Any] = []

    def worker() -> None:
        results.append(transport.lookup_place_rating(**CATALOG_POI))

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    assert cat_calls == 1
    assert len(results) == 2
    assert all(r.status == "found" for r in results)


# --- Step 1 fixes: redacted error summary + locked ledger settlement ---


def test_4xx_error_summary_redacts_secret_and_caps_at_200_chars(tmp_path: Path) -> None:
    secret = "TA_SECRET_ECHO_TEST_123456"
    long_detail = f"Refused for {secret} " + ("x" * 250)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"title": "Forbidden", "detail": long_detail})

    transport, ledger, _ = _make_transport(tmp_path, handler, api_key=secret)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.catalog_search(
            query="Gardens by the Bay", geo_name="Singapore", country_code="SG"
        )

    assert exc_info.value.code == "permission_denied"
    title, detail = transport.last_error_summary
    assert title == "Forbidden"
    assert detail is not None
    assert secret not in detail
    assert len(detail) <= 200
    assert ledger.get_status()["consumed"] == 0


def test_locked_ledger_during_settlement_returns_typed_error_and_leaves_reserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = _ledger(tmp_path)

    def locked_reconcile(*_args: Any, **_kwargs: Any) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ledger, "reconcile", locked_reconcile)

    # Check recommendations transport
    rec_client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"search_results": []}))
    )
    rec = TripadvisorRecommendationsTransport(
        ledger=ledger,
        http_client=HttpxTripadvisorClient(rec_client),
        api_key="placeholder-key",
        live_enabled=True,
    )
    with pytest.raises(PlaceGatewayError) as exc_rec:
        rec.search(
            RecommendationSearchRequest(
                query="Gardens by the Bay",
                geo=RecommendationGeo(
                    search_area=RecommendationSearchArea(
                        centroid_latitude=1.2816,
                        centroid_longitude=103.8636,
                        search_radius_meters=300.0,
                    )
                ),
            )
        )
    assert exc_rec.value.code == "provider_unavailable"
    assert ledger.get_status()["reserved"] == 1

    # Check locations transport
    loc_client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=_details_hit()))
    )
    loc = TripadvisorLocationsTransport(
        ledger=ledger,
        http_client=HttpxTripadvisorClient(loc_client),
        api_key="placeholder-key",
        live_enabled=True,
    )
    with pytest.raises(PlaceGatewayError) as exc_loc:
        loc.get_location_details(2149128)
    assert exc_loc.value.code == "provider_unavailable"
    assert ledger.get_status()["reserved"] == 2


# --- TDD regression tests for fixes 1–5 (2026-12-31 review) ---


def test_fix1_substring_name_rejected_and_normalized_equality_handles_the_city_country() -> None:
    # Substring match ("Gardens by the Bay East" vs "Gardens by the Bay") MUST be rejected
    substring_item = [
        {
            "location": {
                "id": 10,
                "names": [{"value": "Gardens by the Bay East"}],
                "addresses": [{"country_code": "SG"}],
                "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
            }
        }
    ]
    assert (
        select_matching_catalog_item(
            substring_item,
            target_name="Gardens by the Bay",
            target_lat=1.2816,
            target_lon=103.8636,
            target_city="Singapore",
            target_country_code="SG",
        )
        is None
    )

    # Leading "the", punctuation, accents, city and country name are ignored for equality
    normalized_item = [
        {
            "location": {
                "id": 11,
                "names": [{"value": "The Gardens by the Bay, Singapore!"}],
                "addresses": [{"country_code": "SG"}],
                "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
            }
        }
    ]
    matched = select_matching_catalog_item(
        normalized_item,
        target_name="Gardens by the Bay",
        target_lat=1.2816,
        target_lon=103.8636,
        target_city="Singapore",
        target_country_code="SG",
    )
    assert matched is not None
    assert matched["id"] == 11

    # Wrong country code MUST be rejected even when name and coords match
    wrong_country = [
        {
            "location": {
                "id": 12,
                "names": [{"value": "Gardens by the Bay"}],
                "addresses": [{"country_code": "MY"}],
                "coordinates": {"latitude": 1.2816, "longitude": 103.8636},
            }
        }
    ]
    assert (
        select_matching_catalog_item(
            wrong_country,
            target_name="Gardens by the Bay",
            target_lat=1.2816,
            target_lon=103.8636,
            target_city="Singapore",
            target_country_code="SG",
        )
        is None
    )


def test_fix2_distance_allows_up_to_2km_only_when_name_unique_in_city() -> None:
    # ~1.0 km north of 1.2816, 103.8636
    item_1km = [
        {
            "location": {
                "id": 20,
                "names": [{"value": "Gardens by the Bay"}],
                "addresses": [{"country_code": "SG"}],
                "coordinates": {"latitude": 1.2906, "longitude": 103.8636},
            }
        }
    ]
    # Non-unique name -> capped at 300 m -> rejected
    assert (
        select_matching_catalog_item(
            item_1km,
            target_name="Gardens by the Bay",
            target_lat=1.2816,
            target_lon=103.8636,
            target_city="Singapore",
            target_country_code="SG",
            name_is_unique_in_city=False,
        )
        is None
    )
    # Unique exact name within 2 km -> accepted
    matched = select_matching_catalog_item(
        item_1km,
        target_name="Gardens by the Bay",
        target_lat=1.2816,
        target_lon=103.8636,
        target_city="Singapore",
        target_country_code="SG",
        name_is_unique_in_city=True,
    )
    assert matched is not None
    assert matched["id"] == 20

    # ~2.5 km north -> rejected even when unique
    item_2500m = [
        {
            "location": {
                "id": 21,
                "names": [{"value": "Gardens by the Bay"}],
                "addresses": [{"country_code": "SG"}],
                "coordinates": {"latitude": 1.3041, "longitude": 103.8636},
            }
        }
    ]
    assert (
        select_matching_catalog_item(
            item_2500m,
            target_name="Gardens by the Bay",
            target_lat=1.2816,
            target_lon=103.8636,
            target_city="Singapore",
            target_country_code="SG",
            name_is_unique_in_city=True,
        )
        is None
    )


@pytest.mark.sqlite_only
def test_fix3_allowlist_timeout_retries_append_and_migrates_old_rows(tmp_path: Path) -> None:
    # Simulate an existing DB created BEFORE allowlist_done column existed
    db_path = tmp_path / "legacy_ids.sqlite"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE tripadvisor_location_ids (
            place_id TEXT PRIMARY KEY,
            location_id INTEGER,
            status TEXT NOT NULL CHECK (status IN ('matched', 'no_match')),
            checked_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO tripadvisor_location_ids VALUES (?, ?, 'matched', ?)",
        ("sg-legacy", 55555, datetime(2027, 1, 1, tzinfo=UTC).isoformat()),
    )
    conn.commit()
    conn.close()

    store = TripadvisorLocationIdStore(db_path)
    legacy = store.get("sg-legacy")
    assert legacy is not None
    assert legacy.location_id == 55555
    assert legacy.allowlist_done is False

    # Now test timeout during APPEND on a fresh place -> next press retries APPEND before details
    append_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal append_calls
        if request.url.path == "/api/catalog/locations/search":
            return httpx.Response(200, json=_catalog_hit(2149128))
        if request.url.path == "/api/allowlist":
            append_calls += 1
            if append_calls == 1:
                raise httpx.ReadTimeout("append timed out")
            return httpx.Response(200, json={"added": 1})
        return httpx.Response(200, json=_details_hit())

    transport, _ledger_obj, fresh_store = _make_transport(tmp_path, handler)
    with pytest.raises(PlaceGatewayError) as exc_info:
        transport.lookup_place_rating(**CATALOG_POI)
    assert exc_info.value.code == "timeout"

    cached = fresh_store.get("sg-gardens-by-the-bay")
    assert cached is not None
    assert cached.allowlist_done is False

    # Second press skips catalog, retries APPEND, marks done, and fetches details
    second = transport.lookup_place_rating(**CATALOG_POI)
    assert second.status == "found"
    assert second.catalog_called is False
    assert second.allowlist_called is True
    assert second.details_called is True
    assert append_calls == 2
    after = fresh_store.get("sg-gardens-by-the-bay")
    assert after is not None
    assert after.allowlist_done is True

    # Third press skips both catalog AND APPEND
    third = transport.lookup_place_rating(**CATALOG_POI)
    assert third.status == "found"
    assert third.allowlist_called is False
    assert append_calls == 2


def test_fix4_two_separate_transports_share_per_place_lock(tmp_path: Path) -> None:
    cat_calls = 0
    cat_lock = threading.Lock()
    ledger = _ledger(tmp_path)
    store = _store(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal cat_calls
        if request.url.path == "/api/catalog/locations/search":
            with cat_lock:
                cat_calls += 1
            time.sleep(0.06)
            return httpx.Response(200, json=_catalog_hit(2149128))
        if request.url.path == "/api/allowlist":
            return httpx.Response(200, json={"added": 1})
        return httpx.Response(200, json=_details_hit())

    t_a = TripadvisorLocationsTransport(
        ledger=ledger,
        http_client=HttpxTripadvisorClient(httpx.Client(transport=httpx.MockTransport(handler))),
        id_store=store,
        api_key="placeholder-key",
        live_enabled=True,
    )
    t_b = TripadvisorLocationsTransport(
        ledger=ledger,
        http_client=HttpxTripadvisorClient(httpx.Client(transport=httpx.MockTransport(handler))),
        id_store=store,
        api_key="placeholder-key",
        live_enabled=True,
    )
    out: list[Any] = []
    th1 = threading.Thread(target=lambda: out.append(t_a.lookup_place_rating(**CATALOG_POI)))
    th2 = threading.Thread(target=lambda: out.append(t_b.lookup_place_rating(**CATALOG_POI)))
    th1.start()
    th2.start()
    th1.join(timeout=5)
    th2.join(timeout=5)

    assert cat_calls == 1
    assert len(out) == 2
    assert all(r.status == "found" for r in out)


def test_fix5_check_script_never_writes_no_match() -> None:
    script_path = Path("scripts/check_tripadvisor_rating_live.py")
    assert "put_no_match" not in script_path.read_text(encoding="utf-8")
