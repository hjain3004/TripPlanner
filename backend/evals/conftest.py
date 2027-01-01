from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from gateway.evidence.nodes import (
    Claim,
    ClaimKind,
    FreshnessState,
    Source,
)
from gateway.places.contracts import Place, PlaceClaim

POSTGRES_TEST_ENV = "TRIPWISE_TEST_POSTGRES_URL"
_PG_TEMPLATE = "tripwise_test_template"
_pg_template_ready = False


def _pg_admin_url() -> str | None:
    import os

    raw = os.environ.get(POSTGRES_TEST_ENV, "").strip()
    return raw or None


@pytest.fixture(autouse=True)
def _postgres_database_per_test(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """With ``TRIPWISE_TEST_POSTGRES_URL`` set, each test gets a fresh PostgreSQL database.

    The URL names a server and an admin database. Every store that supports
    PostgreSQL then runs against a new database cloned from a migrated template,
    so the same tests prove both the SQLite files and the shared database.
    """
    admin = _pg_admin_url()
    if admin is None:
        yield
        return
    import uuid

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from accounts.store import _cached_accounts_engine
    from storage import ledger
    from storage.database import normalize_url

    global _pg_template_ready
    base = make_url(normalize_url(admin))
    admin_engine = create_engine(base, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            if not _pg_template_ready:
                conn.execute(text(f"DROP DATABASE IF EXISTS {_PG_TEMPLATE} WITH (FORCE)"))
                conn.execute(text(f"CREATE DATABASE {_PG_TEMPLATE}"))
                from accounts.db import create_accounts_engine

                template_url = base.set(database=_PG_TEMPLATE).render_as_string(
                    hide_password=False
                )
                create_accounts_engine(url=template_url).dispose()
                _pg_template_ready = True
            name = f"tripwise_t_{uuid.uuid4().hex[:12]}"
            conn.execute(text(f"CREATE DATABASE {name} TEMPLATE {_PG_TEMPLATE}"))
        url = base.set(database=name).render_as_string(hide_password=False)
        monkeypatch.setenv("TRIPWISE_DATABASE_URL", url)
        _cached_accounts_engine.cache_clear()
        ledger.reset_engines()
        try:
            yield
        finally:
            _cached_accounts_engine.cache_clear()
            ledger.reset_engines()
            with admin_engine.connect() as conn:
                conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
    finally:
        admin_engine.dispose()


@pytest.fixture(autouse=True)
def _fresh_request_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Limits are process-wide; one test's calls and stubbed workers must not refuse another's.
    test_api_security.py covers the limits themselves with the real values."""
    from api.job_manager import job_manager
    from api.limits import limiter

    limiter.reset()
    job_manager._slots.clear()
    job_manager._cancelled.clear()
    monkeypatch.setenv("TRIPWISE_MAX_PLANNING_JOBS", "100")
    monkeypatch.setenv("TRIPWISE_MAX_PLANNING_JOBS_PER_USER", "100")


@pytest.fixture(autouse=True)
def _no_places_from_the_internet(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Tests never ask the map service, and never read places a running app saved."""
    monkeypatch.setenv("TRIPWISE_LIVE_PLACES_KILL_SWITCH", "1")
    monkeypatch.setattr(
        "gateway.live_places.places_root",
        lambda: Path(tmp_path_factory.getbasetemp()) / "no-places-saved",
    )
    from gateway.live_places import forget_failed_fetches

    forget_failed_fetches()  # one test's failed fetch must not answer another's


@pytest.fixture(autouse=True)
def _answers_come_before_the_test_trips(monkeypatch: pytest.MonkeyPatch) -> None:
    from api import conversation
    from evals.answer_day import typed_answer

    monkeypatch.setattr(conversation, "_typed_answer", typed_answer)


@pytest.fixture(scope="session", autouse=True)
def _fixed_prices_for_money_tests() -> Iterator[Any]:
    """The money tests need amounts that never move, so they keep the old fixed prices.

    The running app never sees those: tests marked ``real_prices_only`` load what it loads.
    """
    from core.db import KnowledgeBase

    real = KnowledgeBase.without_made_up_prices
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(KnowledgeBase, "without_made_up_prices", lambda kb: kb)
        yield real


@pytest.fixture(autouse=True)
def _what_the_app_loads(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    _fixed_prices_for_money_tests: Any,
) -> None:
    if request.node.get_closest_marker("real_prices_only") is not None:
        from core.db import KnowledgeBase

        monkeypatch.setattr(KnowledgeBase, "without_made_up_prices", _fixed_prices_for_money_tests)


@pytest.fixture
def source_a() -> Source:
    return Source(
        source_id="s-a",
        run_id="r1",
        provider="adapter-a",
        adapter_id="adapter-a",
        retrieved_at="2026-10-12T10:00:00Z",
        source_url="https://example.test/a",
        terms_ref=None,
    )


@pytest.fixture
def claim_a(source_a: Source) -> Claim:
    return Claim(
        claim_id="c-a",
        run_id="r1",
        adapter_id="adapter-a",
        kind=ClaimKind.CASH_QUOTE,
        identity={
            "kind": "flight_quote",
            "segments": [
                {
                    "origin": "DEL",
                    "destination": "SIN",
                    "departure_at": "2026-10-12T10:00:00Z",
                    "arrival_at": "2026-10-12T16:00:00Z",
                    "operating_carrier": "AI",
                    "flight_number": "AI2384",
                }
            ],
            "cabin": "economy",
            "fare_conditions": "SAVER",
        },
        payload={
            "carrier": "AI",
            "flight_number": "AI2384",
            "depart_date": "2026-10-12",
            "cabin": "economy",
            "fare_conditions": "SAVER",
            "total_minor": 2450000,
            "currency": "INR",
        },
        source_id="s-a",
        is_inference=False,
        status=FreshnessState.LIVE,
        confidence=0.95,
        needs_verification=True,
        expires_at="2026-10-12T10:20:00Z",
    )


def _c(place_id: str, field: str, value: Any, source_id: str = "src") -> PlaceClaim:
    return PlaceClaim(
        place_id=place_id,
        field=field,  # type: ignore
        value=value,
        source_id=source_id,
        source_url="http://x",
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        source_release="1",
        last_verified=datetime(2026, 1, 1, tzinfo=UTC),
        verified_by="test",
        confidence=0.9,
        needs_verification=False,
        licence_id="L",
        attribution_requirements="A",
    )


@pytest.fixture
def claims_sharing_wikidata() -> list[PlaceClaim]:
    return [
        _c("overture:1|wikidata:Q1", "name", "Place 1", "overture"),
        _c("osm:1|wikidata:Q1", "name", "Place 1", "osm"),
        _c("wikidata:Q1", "name", "Place 1", "wikidata"),
    ]


@pytest.fixture
def claims_same_name_far_apart() -> list[PlaceClaim]:
    return [
        _c("overture:a", "name", "Starbucks", "overture"),
        _c("overture:a", "category", "cafe", "overture"),
        _c("overture:a", "coordinates", {"lat": 1.280, "lon": 103.840}, "overture"),
        _c("osm:b", "name", "Starbucks", "osm"),
        _c("osm:b", "category", "cafe", "osm"),
        _c("osm:b", "coordinates", {"lat": 1.320, "lon": 103.840}, "osm"),  # 4km away
    ]


@pytest.fixture
def claims_near_duplicate() -> list[PlaceClaim]:
    return [
        _c("overture:a", "name", "Starbucks", "overture"),
        _c("overture:a", "category", "cafe", "overture"),
        _c("overture:a", "coordinates", {"lat": 1.280, "lon": 103.840}, "overture"),
        _c("osm:b", "name", "Starbucks ", "osm"),
        _c("osm:b", "category", "cafe", "osm"),
        _c("osm:b", "coordinates", {"lat": 1.280, "lon": 103.8401}, "osm"),  # ~11m away
    ]


@pytest.fixture
def claims_ambiguous() -> list[PlaceClaim]:
    return [
        _c("overture:a", "name", "Park", "overture"),
        _c("overture:a", "category", "park", "overture"),
        _c("overture:a", "coordinates", {"lat": 1.280, "lon": 103.840}, "overture"),
        _c("osm:b", "name", "Park", "osm"),
        _c("osm:b", "category", "park", "osm"),
        _c(
            "osm:b", "coordinates", {"lat": 1.285, "lon": 103.840}, "osm"
        ),  # ~550m away (threshold 400, ambiguous < 800)
    ]


def _cq(place_id: str, field: str, value: Any, lic: str = "L") -> PlaceClaim:
    return PlaceClaim(
        place_id=place_id,
        field=field,  # type: ignore
        value=value,
        source_id="src",
        source_url="http://x",
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        source_release="1",
        last_verified=datetime(2026, 1, 1, tzinfo=UTC),
        verified_by="test",
        confidence=0.9,
        needs_verification=False,
        licence_id=lic,
        attribution_requirements="A",
    )


@pytest.fixture
def places() -> list[Place]:
    return [Place(place_id=f"pl_{i}", external_ids=[]) for i in range(1, 11)]


@pytest.fixture
def claims() -> list[PlaceClaim]:
    claims = []
    # 2 parks (1, 2)
    claims.extend(
        [
            _cq("pl_1", "category", "park"),
            _cq("pl_1", "coordinates", "1,1"),
            _cq("pl_1", "opening_hours", "x"),
            _cq("pl_2", "category", "park"),
            _cq("pl_2", "coordinates", "1,1"),
            _cq("pl_2", "opening_hours", "x"),
        ]
    )
    # 2 food_court (3, 4)
    claims.extend(
        [
            _cq("pl_3", "category", "food_court"),
            _cq("pl_3", "coordinates", "1,1"),
            _cq("pl_3", "opening_hours", "x"),
            _cq("pl_4", "category", "food_court"),
            _cq("pl_4", "coordinates", "1,1"),
            _cq("pl_4", "opening_hours", "x"),
        ]
    )
    # 2 restaurant (5, 6)
    claims.extend(
        [
            _cq("pl_5", "category", "restaurant"),
            _cq("pl_5", "coordinates", "1,1"),
            _cq("pl_5", "opening_hours", "x"),
            _cq("pl_6", "category", "restaurant"),
            _cq("pl_6", "coordinates", "1,1"),
            _cq("pl_6", "opening_hours", "x"),
        ]
    )
    # 1 cafe (7)
    claims.extend(
        [
            _cq("pl_7", "category", "cafe"),
            _cq("pl_7", "coordinates", "1,1"),
            _cq("pl_7", "opening_hours", "x"),
        ]
    )
    # 2 attraction (8, 9)
    claims.extend(
        [
            _cq("pl_8", "category", "attraction"),
            _cq("pl_8", "coordinates", "1,1"),
            _cq("pl_8", "opening_hours", "x"),
            _cq("pl_9", "category", "attraction"),
            _cq("pl_9", "coordinates", "1,1"),
            _cq("pl_9", "opening_hours", "x"),
        ]
    )
    # 1 museum (10)
    claims.extend(
        [
            _cq("pl_10", "category", "museum"),
            _cq("pl_10", "coordinates", "1,1"),
            _cq("pl_10", "opening_hours", "x"),
        ]
    )
    return claims


@pytest.fixture
def places_missing_food(places: list[Place]) -> list[Place]:
    return [p for p in places if p.place_id not in ("pl_3", "pl_4")]


@pytest.fixture
def claims_without_coords(claims: list[PlaceClaim]) -> list[PlaceClaim]:
    return [c for c in claims if c.field != "coordinates"]


@pytest.fixture
def claims_without_hours(claims: list[PlaceClaim]) -> list[PlaceClaim]:
    return [c for c in claims if c.field != "opening_hours"]


@pytest.fixture
def claims_one_missing_licence(claims: list[PlaceClaim]) -> list[PlaceClaim]:
    c2 = claims.copy()
    c2[0] = _cq("pl_1", "category", "park", lic="")
    return c2


@pytest.fixture
def active_catalog(tmp_path: Path) -> Path:

    from gateway.catalog.activate import activate
    from gateway.catalog.build import build_catalog

    manifest_yaml = """
catalog_id: sg-core
catalog_release: "2026-08-01"
sources:
  - source_id: overture_sg
    source_url: "http://x"
    licence_id: "L"
    source_release: "1"
    checksum: "3b18c8bfa27eeb355f2f3bf7568833352c719338fa8faa213f1428cfa0fa2975"
    max_bytes: 5000
    geographic_scope: "SG"
    allowed_purpose: "non-commercial"
    attribution_text: "Overture"
"""
    m = tmp_path / "manifest.yaml"
    m.write_text(manifest_yaml)

    import json
    import zipfile

    zip_path = tmp_path / "dummy.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        from gateway.catalog.quality import _MIN_PER_CATEGORY

        places = []
        idx = 1
        for cat, min_count in _MIN_PER_CATEGORY.items():
            for _ in range(min_count):
                places.append(
                    {
                        "id": f"ext_{idx}",
                        "names": {"primary": f"Place {idx}"},
                        "categories": {"primary": "zoo" if cat == "attraction" else cat},
                        "geometry": {"lat": 1.3, "lon": 103.8},
                    }
                )
                idx += 1
        z.writestr("data.json", json.dumps(places))

    payload = zip_path.read_bytes()

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "overture_sg_1.zip").write_bytes(payload)

    import hashlib

    true_checksum = hashlib.sha256(payload).hexdigest()
    old_chk = "3b18c8bfa27eeb355f2f3bf7568833352c719338fa8faa213f1428cfa0fa2975"
    m.write_text(manifest_yaml.replace(old_chk, true_checksum))

    artifact = build_catalog(m, raw, tmp_path / "work")
    return activate(artifact, tmp_path / "catalogs")


@pytest.fixture(autouse=True)
def mock_active_catalog_path(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Prevent tests from loading the real 161MB catalog by default."""
    if "allow_real_catalog" in request.keywords:
        return

    def _mock(*args, **kwargs):
        raise FileNotFoundError("Mocked: catalog not found")

    monkeypatch.setattr("gateway.catalog.activate.active_catalog_path", _mock)


# --- regional catalog handling (see evals/catalog_guard.py) ---------------------------
def pytest_sessionstart(session: pytest.Session) -> None:
    from evals.catalog_guard import REQUIRE_ENV, catalogs_required, missing_catalogs

    if catalogs_required():
        missing = missing_catalogs()
        if missing:
            pytest.exit(
                f"{REQUIRE_ENV}=1 but regional catalog artifacts are missing: "
                f"{', '.join(missing)}. Provision them (docs/DEPLOYMENT.md) or unset the variable.",
                returncode=2,
            )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """With the ten prepared cities switched off, leave out the tests that plan with them."""
    from evals.catalog_guard import SKIP_REASON, missing_catalogs
    from evals.prepared_cities import uses_the_ten
    from gateway.catalog.regions import prepared_cities_excluded

    if _pg_admin_url() is not None:
        on_postgres = pytest.mark.skip(reason="checks a SQLite file; this run uses PostgreSQL")
        for item in items:
            if item.get_closest_marker("sqlite_only") is not None:
                item.add_marker(on_postgres)
    if prepared_cities_excluded():
        config.hook.pytest_deselected(items=[item for item in items if uses_the_ten(item.path)])
        items[:] = [item for item in items if not uses_the_ten(item.path)]
    if not missing_catalogs():
        return
    skip = pytest.mark.skip(reason=SKIP_REASON)
    for item in items:
        if item.get_closest_marker("requires_regional_catalogs") is not None:
            item.add_marker(skip)
