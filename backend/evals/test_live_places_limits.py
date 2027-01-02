"""Tests for on-demand live places daily quotas and active catalog caps."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from accounts.store import AccountStore
from api.auth import CSRF_COOKIE, CSRF_HEADER, get_store
from api.main import app
from core.db import load_kb, seed_database
from gateway import live_places
from gateway.catalog.activate import (
    MAX_ACTIVE_CATALOGS_BYTES_ENV,
    MAX_ACTIVE_CATALOGS_ENV,
    ActivationRefused,
    CatalogArtifact,
    PinnedSource,
    activate,
    active_catalog_path,
    canonical_json,
    catalog_capacity_available,
)
from gateway.catalog.quality import QualityReport
from gateway.catalog.regions import Region
from gateway.places.contracts import CompactClaim, Place
from gateway.travel.mcp_readonly import live_search_owner

DAY_S = 24 * 60 * 60
RECORDED = Path(__file__).parent / "fixtures" / "places_timbuktu_2026-12-31.json"


def _region(catalog_id: str, name: str = "Timbuktu") -> Region:
    return Region(
        catalog_id=catalog_id,
        city_name=name,
        country_code="ML",
        timezone="Africa/Bamako",
        currency="XOF",
        iata="TOM",
        centroid_lat=16.7735,
        centroid_lon=-3.0074,
        radius_m=8_000,
        budget_supported=False,
        on_request=True,
    )


def _artifact(catalog_id: str, *, note_size: int = 10) -> CatalogArtifact:
    place_id = f"{catalog_id}_p1"
    place = Place(place_id=place_id, external_ids=[])
    claim = CompactClaim(
        place_id=place_id,
        field="name",
        value="x" * note_size,
        source_id="osm",
    )
    return CatalogArtifact(
        catalog_id=catalog_id,
        catalog_release="2026-12-31",
        sources=[
            PinnedSource(
                id="osm",
                url="https://overpass-api.de/api/interpreter",
                licence_id="ODbL-1.0",
                release="2026-12-31",
                checksum="0" * 64,
                format="json",
                attribution_text="OpenStreetMap contributors",
            )
        ],
        places=[place],
        claims=[claim],
        contradictions=[],
        quality=QualityReport(
            passed=True,
            failures=[],
            by_category={},
            places_without_coordinates=0,
            places_with_unknown_hours=0,
            dropped_uncategorized=0,
            dropped_out_of_bbox=0,
        ),
    )


def _replay() -> httpx.Client:
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))["replies"]
    queue = list(replies)

    def answer(_request: httpx.Request) -> httpx.Response:
        reply = queue.pop(0)
        return httpx.Response(reply["status"], json=reply["reply"])

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_per_user_daily_fetch_quota(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(live_places.PER_PERSON_FETCH_LIMIT_ENV, "2")
    monkeypatch.setenv(live_places.DAILY_FETCH_LIMIT_ENV, "10")
    now = 1_700_000_000.0

    token = live_search_owner.set("user:alice")
    try:
        assert live_places.reserve_place_fetch("r1", tmp_path, now=now)
        assert live_places.reserve_place_fetch("r2", tmp_path, now=now + 1)
        assert not live_places.reserve_place_fetch("r3", tmp_path, now=now + 2)
    finally:
        live_search_owner.reset(token)

    token = live_search_owner.set("user:bob")
    try:
        assert live_places.reserve_place_fetch("r3", tmp_path, now=now + 3)
    finally:
        live_search_owner.reset(token)

    token = live_search_owner.set("user:alice")
    try:
        assert live_places.reserve_place_fetch("r4", tmp_path, now=now + DAY_S + 10)
    finally:
        live_search_owner.reset(token)


def test_site_wide_daily_fetch_quota_and_disable_per_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(live_places.DAILY_FETCH_LIMIT_ENV, "2")
    monkeypatch.setenv(live_places.PER_PERSON_FETCH_LIMIT_ENV, "0")
    now = 1_700_000_000.0

    token = live_search_owner.set("user:carol")
    try:
        assert live_places.reserve_place_fetch("r1", tmp_path, now=now)
        assert live_places.reserve_place_fetch("r2", tmp_path, now=now + 1)
        assert not live_places.reserve_place_fetch("r3", tmp_path, now=now + 2)
    finally:
        live_search_owner.reset(token)

    # Another user is also blocked once site-wide cap is hit.
    token = live_search_owner.set("user:dave")
    try:
        assert not live_places.reserve_place_fetch("r4", tmp_path, now=now + 3)
        assert live_places.reserve_place_fetch("r4", tmp_path, now=now + DAY_S + 5)
    finally:
        live_search_owner.reset(token)


def test_anonymous_callers_refused_by_default_and_bucket_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(live_places.DAILY_FETCH_LIMIT_ENV, "40")
    monkeypatch.setenv(live_places.PER_PERSON_FETCH_LIMIT_ENV, "5")
    monkeypatch.delenv(live_places.ANONYMOUS_DAILY_FETCH_LIMIT_ENV, raising=False)
    now = 1_700_000_000.0

    # Default refuses signed-out (live_search_owner is None) live fetches.
    assert live_places.ANONYMOUS_DAILY_FETCH_LIMIT == 0
    assert not live_places.reserve_place_fetch("anon-default", tmp_path, now=now)

    # Cached catalogs still work when signed out.
    monkeypatch.delenv(live_places.OFF, raising=False)
    cached = activate(_artifact("cached-1"), tmp_path)
    assert live_places.ensure_places(_region("cached-1"), root=tmp_path) == cached

    with pytest.raises(live_places.PlacesUnavailable, match="daily live places fetch limit"):
        live_places.ensure_places(
            _region("uncached-1"),
            root=tmp_path,
            client_factory=lambda: (_ for _ in ()).throw(AssertionError("should not fetch")),
        )

    # A signed-in user still has their own allowance within the 40/day site-wide cap.
    token = live_search_owner.set("user:alice")
    try:
        assert live_places.reserve_place_fetch("alice-1", tmp_path, now=now + 1)
    finally:
        live_search_owner.reset(token)

    # Explicitly setting a positive anonymous limit enables a shared anonymous bucket.
    monkeypatch.setenv(live_places.ANONYMOUS_DAILY_FETCH_LIMIT_ENV, "2")
    assert live_places.reserve_place_fetch("anon-1", tmp_path, now=now + 2)
    assert live_places.reserve_place_fetch("anon-2", tmp_path, now=now + 3)
    assert not live_places.reserve_place_fetch("anon-3", tmp_path, now=now + 4)


def test_ensure_places_enforces_user_and_site_quotas_without_poisoning_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(live_places.OFF, raising=False)
    monkeypatch.setenv(live_places.PER_PERSON_FETCH_LIMIT_ENV, "1")
    monkeypatch.setenv(live_places.DAILY_FETCH_LIMIT_ENV, "2")

    calls = 0

    def counting_client() -> httpx.Client:
        nonlocal calls
        calls += 1
        return _replay()

    token = live_search_owner.set("user:alice")
    try:
        first = live_places.ensure_places(
            _region("tom-1"), root=tmp_path, client_factory=counting_client
        )
        assert first is not None and first.exists()
        assert calls == 1

        with pytest.raises(live_places.PlacesUnavailable, match="daily live places fetch limit"):
            live_places.ensure_places(
                _region("tom-2"), root=tmp_path, client_factory=counting_client
            )
        assert calls == 1
    finally:
        live_search_owner.reset(token)

    # Bob is not blocked by Alice's personal quota on tom-2.
    token = live_search_owner.set("user:bob")
    try:
        second = live_places.ensure_places(
            _region("tom-2"), root=tmp_path, client_factory=counting_client
        )
        assert second is not None and second.exists()
        assert calls == 2
    finally:
        live_search_owner.reset(token)

    # Site-wide limit (2) now blocks Charlie before any network call.
    token = live_search_owner.set("user:charlie")
    try:
        with pytest.raises(live_places.PlacesUnavailable, match="daily live places fetch limit"):
            live_places.ensure_places(
                _region("tom-3"), root=tmp_path, client_factory=counting_client
            )
        assert calls == 2
    finally:
        live_search_owner.reset(token)


def test_activate_evicts_lru_on_count_cap_and_removes_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MAX_ACTIVE_CATALOGS_ENV, "2")
    monkeypatch.setenv(MAX_ACTIVE_CATALOGS_BYTES_ENV, str(10 * 1024 * 1024))

    p1 = activate(_artifact("cat-1"), tmp_path)
    p2 = activate(_artifact("cat-2"), tmp_path)
    os.utime(p1, (1_000_000, 1_000_000))
    os.utime(p2, (2_000_000, 2_000_000))
    mtime_before = p1.stat().st_mtime_ns
    # Reading cat-1 marks it most recently used without changing mtime (keeps snapshot cache warm).
    assert active_catalog_path(tmp_path, "cat-1") == p1
    assert p1.stat().st_mtime_ns == mtime_before
    # Replacing cat-1 in place does not evict cat-2.
    activate(_artifact("cat-1", note_size=20), tmp_path)
    assert p2.exists()

    p3 = activate(_artifact("cat-3"), tmp_path)
    assert p1.exists() and p3.exists()
    assert not p2.exists()
    assert not (tmp_path / "active_cat-2.summary.json").exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_activate_evicts_lru_on_total_size_cap_and_refuses_oversized_single_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c1 = _artifact("cat-1", note_size=20)
    c2 = _artifact("cat-2", note_size=20)
    c3 = _artifact("cat-3", note_size=20)
    single_bytes = len(canonical_json(c1).encode("utf-8"))
    huge = _artifact("cat-huge", note_size=1200)
    huge_bytes = len(canonical_json(huge).encode("utf-8"))

    monkeypatch.setenv(MAX_ACTIVE_CATALOGS_ENV, "10")
    monkeypatch.setenv(MAX_ACTIVE_CATALOGS_BYTES_ENV, str(single_bytes * 2 + 10))
    assert huge_bytes > single_bytes * 2 + 10

    p1 = activate(c1, tmp_path)
    p2 = activate(c2, tmp_path)
    os.utime(p1, (1_000_000, 1_000_000))
    os.utime(p2, (2_000_000, 2_000_000))

    # A single artifact larger than the entire cap is refused without evicting existing entries.
    with pytest.raises(ActivationRefused, match="size limit"):
        activate(huge, tmp_path)
    assert p1.exists() and p2.exists()
    assert not list(tmp_path.glob("*.tmp"))

    # A normal artifact that pushes total bytes over the cap evicts the oldest catalog + summary.
    p3 = activate(c3, tmp_path)
    assert not p1.exists()
    assert not (tmp_path / "active_cat-1.summary.json").exists()
    assert p2.exists() and p3.exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_ensure_places_evicts_lru_instead_of_failing_permanently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(live_places.OFF, raising=False)
    monkeypatch.setenv(MAX_ACTIVE_CATALOGS_ENV, "1")
    monkeypatch.setenv(MAX_ACTIVE_CATALOGS_BYTES_ENV, str(10 * 1024 * 1024))

    calls = 0

    def counting_client() -> httpx.Client:
        nonlocal calls
        calls += 1
        return _replay()

    token = live_search_owner.set("user:alice")
    try:
        first = live_places.ensure_places(
            _region("tom-1"), root=tmp_path, client_factory=counting_client
        )
        assert first is not None and first.exists()
        assert calls == 1

        second = live_places.ensure_places(
            _region("tom-2"), root=tmp_path, client_factory=counting_client
        )
        assert second is not None and second.exists()
        assert not first.exists()
        assert not (tmp_path / "active_tom-1.summary.json").exists()
        assert calls == 2

        # Size cap smaller than fetched payload refuses activation cleanly without .tmp leftovers.
        size_root = tmp_path / "size_root"
        monkeypatch.setenv(MAX_ACTIVE_CATALOGS_ENV, "10")
        monkeypatch.setenv(MAX_ACTIVE_CATALOGS_BYTES_ENV, "50")
        with pytest.raises(live_places.PlacesUnavailable, match="size limit"):
            live_places.ensure_places(
                _region("tom-3"), root=size_root, client_factory=counting_client
            )
        assert active_catalog_path(size_root, "tom-3") is None
        assert not list(size_root.glob("*.tmp"))
        allowed, reason = catalog_capacity_available("tom-3", size_root, payload_bytes=100)
        assert not allowed and reason is not None and "size limit" in reason
    finally:
        live_search_owner.reset(token)


def test_places_search_sets_and_resets_live_search_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_db = tmp_path / "seed.sqlite"
    seed_database(db_path=seed_db)
    kb = load_kb(seed_db)
    observed: list[str | None] = []

    def fake_search(
        request: object, kb_arg: object, *, provider_adapter: object = None
    ) -> dict[str, object]:
        del request, kb_arg, provider_adapter
        observed.append(live_search_owner.get())
        return {"results": [], "diagnostics": []}

    app.dependency_overrides[api_main.get_kb] = lambda: kb
    monkeypatch.setattr(api_main, "search_catalog_places", fake_search)
    try:
        store = AccountStore.open(tmp_path / "accounts.sqlite")
        app.dependency_overrides[get_store] = lambda: store
        client = TestClient(app, base_url="https://testserver")
        creds = {"email": "searcher@example.com", "password": "long-password-123"}
        assert client.post("/auth/register", json=creds).status_code == 201
        assert client.post("/auth/login", json=creds).status_code == 200
        csrf_token = client.cookies.get(CSRF_COOKIE)
        assert csrf_token is not None
        user = store.get_user_by_email("searcher@example.com")
        assert user is not None
        resp = client.post(
            "/places/search",
            headers={CSRF_HEADER: csrf_token},
            json={"destination": "Timbuktu", "query": "museum"},
        )
        assert resp.status_code == 200, resp.text
        assert observed == [f"user:{user.id}"]
        assert live_search_owner.get() is None
    finally:
        app.dependency_overrides.clear()
