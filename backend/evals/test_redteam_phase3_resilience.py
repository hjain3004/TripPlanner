"""Full disks, busy databases, failing providers and crowded searches."""

from __future__ import annotations

import asyncio
import errno
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agents.models import PlaceSearchRequest
from evals.test_gondola_circuit_breaker import (
    _adapter,
    _always_fails,
    _flight_request,
    _hotel_request,
)
from evals.test_recurring_welcome_publication import Rig, capture, offer_json, page
from gateway.travel.adapters.gondola.budget import LEDGER_SCHEMA as GONDOLA_LEDGER_SCHEMA
from gateway.travel.adapters.gondola.budget import GondolaBudgetExhaustedError, GondolaCallBudget
from gateway.travel.errors import TravelGatewayError
from ingestion.award_profile_publication import CATALOG_FILE, init_award_profile_catalog
from ingestion.seed_writer import SeedWriter
from ingestion.storage import FinancialIngestionStore, IngestionStoreError
from ingestion.welcome_publication import read_catalog_rows
from storage.ledger import connect as ledger_connect


def _full_disk(*_args: Any, **_kwargs: Any) -> Any:
    raise OSError(errno.ENOSPC, "No space left on device")


def test_a_publication_interrupted_by_a_full_disk_is_finished_by_trying_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, [capture(page(), offer_json())])
    proposal = rig.acquire().proposal_ids[0]
    rig.approve(proposal)
    with monkeypatch.context() as broken:
        broken.setattr(rig.world.store, "record_publication_event", _full_disk)
        with pytest.raises(OSError, match="No space"):
            rig.publisher.publish(proposal)

    record = rig.publisher.publish(proposal)
    assert [e["publication_id"] for e in rig.publisher.history()] == [record.publication_id]
    assert list(read_catalog_rows(rig.catalog_dir)) == [record.offer_id]
    rig.publisher.rollback(record.publication_id)
    assert read_catalog_rows(rig.catalog_dir) == {}


def test_a_failed_first_catalog_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "profiles"
    real = Path.write_bytes

    def second_write_fails(self: Path, data: bytes) -> int:
        if self.name != CATALOG_FILE:
            _full_disk()
        return real(self, data)

    with monkeypatch.context() as broken:
        broken.setattr(Path, "write_bytes", second_write_fails)
        with pytest.raises(OSError, match="No space"):
            init_award_profile_catalog(target)
    assert not (target / CATALOG_FILE).exists()
    init_award_profile_catalog(target)


def test_a_lock_that_could_not_be_written_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = SeedWriter(state_dir=tmp_path / "state", now=lambda: datetime.now(UTC))
    with monkeypatch.context() as broken:
        broken.setattr("ingestion.seed_writer.json.dumps", _full_disk)
        with pytest.raises(OSError, match="No space"), writer.locked(tmp_path):
            pass
    assert not list(tmp_path.rglob("*.lock"))
    with writer.locked(tmp_path):
        pass


def test_a_busy_financial_store_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "ingestion.sqlite"
    store = FinancialIngestionStore(path)
    connect = sqlite3.connect
    holder = connect(path, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(
        "ingestion.storage.sqlite3.connect",
        lambda *args, **options: connect(*args, **{**options, "timeout": 0.05}),
    )
    try:
        with pytest.raises(IngestionStoreError, match="busy"):
            store.get_proposal("any")
    finally:
        holder.close()


def test_an_unsupported_search_spends_nothing_and_a_retry_is_counted() -> None:
    adapter = _adapter()
    with pytest.raises(TravelGatewayError):
        asyncio.run(adapter.search_flights(_flight_request()))
    assert adapter._budget.calls_used("plan-1") == 0

    failing = _adapter(fetch_hotels=_always_fails)
    with pytest.raises(TravelGatewayError):
        asyncio.run(failing.search_hotels(_hotel_request()))
    assert failing._budget.calls_used("plan-1") == 2


def test_an_answer_that_cannot_be_read_counts_as_a_failure() -> None:
    async def nonsense(_request: Any) -> Any:
        return [object()]

    adapter = _adapter(fetch_hotels=nonsense)
    before = adapter._circuit_breaker
    recorded: list[str] = []
    before.record_success = lambda: recorded.append("success")  # type: ignore[method-assign]
    with pytest.raises(Exception):  # noqa: B017 - any refusal will do
        asyncio.run(adapter.search_hotels(_hotel_request()))
    assert recorded == []


def test_an_unreadable_call_ledger_is_reported_as_spent(tmp_path: Path) -> None:
    budget = GondolaCallBudget(tmp_path / "ledger.sqlite")
    budget.calls_used("plan-1")
    db = ledger_connect(str(tmp_path / "ledger.sqlite"), schema=GONDOLA_LEDGER_SCHEMA)
    try:
        with db:
            db.execute("DROP TABLE gondola_call_counts")
    finally:
        db.close()
    with pytest.raises(GondolaBudgetExhaustedError):
        budget.calls_used("plan-1")


@pytest.mark.requires_regional_catalogs
def test_a_second_place_search_does_not_read_the_whole_catalog_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import agents.search as search
    from api.main import get_kb

    converted: list[str] = []
    real = search._map_candidate_to_poi_and_evidence

    def counted(candidate: Any, *args: Any) -> Any:
        converted.append(candidate.place_id)
        return real(candidate, *args)

    request = PlaceSearchRequest(destination="SIN", query="museum", limit=15)
    first = search.search_catalog_places(request, get_kb())
    monkeypatch.setattr(search, "_map_candidate_to_poi_and_evidence", counted)
    second = search.search_catalog_places(request, get_kb())
    assert second == first
    assert len(converted) <= 15
