"""A4 closure — SQLite WAL preserves reads and reports genuinely blocked writes.

A second connection holds ``BEGIN EXCLUSIVE``. In WAL mode readers still see a
consistent snapshot, while competing writes must fail with a typed 503. Authentication
is overridden so the lock reaches the route's own database access.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from accounts.models import User
from accounts.store import AccountStore
from api.auth import current_user, get_store
from api.main import app
from evals.a4_support import PlanningKit, csrf, finished_plan, signed_in_client

FORBIDDEN = ("sqlite", "sqlalchemy", "operationalerror", "traceback", "locked")


@contextmanager
def exclusive_lock(path: Path) -> Iterator[None]:
    """Hold SQLite's exclusive lock from an independent connection."""
    holder = sqlite3.connect(path, isolation_level=None, timeout=0)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        yield
    finally:
        holder.execute("ROLLBACK")
        holder.close()


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


def _user_id(client: TestClient) -> str:
    return str(client.get("/auth/me").json()["id"])


def _arrange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[TestClient, AccountStore, Path, dict[str, Any], str]:
    """A saved trip, then the same database reopened with a 0.2 s busy timeout."""
    client, store = signed_in_client(tmp_path)
    kit = PlanningKit(monkeypatch, tmp_path)
    session, _job = finished_plan(client, kit)
    created = client.post(
        "/account/trips",
        headers=csrf(client),
        json={"session_id": session["id"], "client_event_id": "save-1"},
    )
    assert created.status_code == 201, created.text
    path = tmp_path / "accounts.sqlite"
    user_id = client.get("/auth/me").json()["id"]
    user = store.get_user(user_id)
    assert isinstance(user, User)
    impatient = AccountStore(create_engine(f"sqlite:///{path}", connect_args={"timeout": 0.2}))
    app.dependency_overrides[get_store] = lambda: impatient
    app.dependency_overrides[current_user] = lambda: user
    return client, impatient, path, session, str(created.json()["trip"]["id"])


def _assert_typed_unavailable(response: Any) -> None:
    assert response.status_code == 503, (response.status_code, response.text)
    assert response.json()["detail"]["code"] == "SAVED_TRIPS_UNAVAILABLE"
    lowered = response.text.lower()
    for word in FORBIDDEN:
        assert word not in lowered, word


@pytest.mark.sqlite_only
def test_wal_reads_remain_available_and_blocked_writes_return_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _store, path, session, trip_id = _arrange(tmp_path, monkeypatch)
    headers = csrf(client)
    calls = {
        "list": lambda: client.get("/account/trips"),
        "detail": lambda: client.get(f"/account/trips/{trip_id}"),
        "revision": lambda: client.get(f"/account/trips/{trip_id}/revisions/1"),
        "save": lambda: client.post(
            "/account/trips",
            headers=headers,
            json={"session_id": session["id"], "client_event_id": "again"},
        ),
        "append": lambda: client.post(
            f"/account/trips/{trip_id}/revisions",
            headers=headers,
            json={"session_id": session["id"], "client_event_id": "app"},
        ),
        "delete": lambda: client.delete(
            f"/account/trips/{trip_id}?client_event_id=del", headers=headers
        ),
        "rerun_start": lambda: client.post(
            f"/account/trips/{trip_id}/reruns", headers=headers, json={"client_event_id": "rr"}
        ),
        "rerun_status": lambda: client.get(f"/account/trips/{trip_id}/reruns/some-job"),
    }

    with exclusive_lock(path):
        outcomes = {name: call() for name, call in calls.items()}

    for name in ("list", "detail", "revision"):
        assert outcomes[name].status_code == 200, name
    # A duplicate first-save is rejected before any write; an unknown job remains unknown.
    assert outcomes["save"].status_code == 409
    assert outcomes["rerun_status"].status_code == 404
    for name in ("append", "delete", "rerun_start"):
        try:
            _assert_typed_unavailable(outcomes[name])
        except AssertionError as exc:
            raise AssertionError(f"{name}: {exc}") from exc
    # Nothing was left half-done: the lock released, the trip is intact and usable.
    assert client.get(f"/account/trips/{trip_id}").status_code == 200


@pytest.mark.sqlite_only
def test_wal_read_during_rerun_does_not_duplicate_the_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A WAL reader can finish while a writer holds a lock, then create just one job."""
    client, store, path, _session, trip_id = _arrange(tmp_path, monkeypatch)
    kit = PlanningKit(monkeypatch, tmp_path)
    original = store.planning_session_for_trip

    def locked_read(user_id: str, tid: str) -> Any:
        with exclusive_lock(path):  # the lock appears exactly at this read
            return original(user_id, tid)

    monkeypatch.setattr(store, "planning_session_for_trip", locked_read)
    headers = csrf(client)
    body = {"client_event_id": "rr-1"}

    kit.queue_run()
    contended = client.post(f"/account/trips/{trip_id}/reruns", headers=headers, json=body)
    assert contended.status_code == 202, contended.text
    reruns = [j for j in store.planning_jobs(_user_id(client)) if j.kind == "rerun"]
    assert len(reruns) == 1
    monkeypatch.setattr(store, "planning_session_for_trip", original)
    retry = client.post(f"/account/trips/{trip_id}/reruns", headers=headers, json=body)
    assert retry.status_code == 202, retry.text
    assert retry.json()["job_id"] == contended.json()["job_id"]
    assert len([j for j in store.planning_jobs(_user_id(client)) if j.kind == "rerun"]) == 1
