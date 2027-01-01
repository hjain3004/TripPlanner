"""Account database initialization and lock failure regression checks."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from accounts.store import AccountStore
from api.auth import get_store
from api.main import app


@pytest.mark.sqlite_only
def test_account_store_reuses_engine_and_configures_sqlite(tmp_path: Path) -> None:
    first = AccountStore.open(tmp_path / "accounts.sqlite")
    second = AccountStore.open(tmp_path / "accounts.sqlite")
    assert first._engine is second._engine
    with first._engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert connection.execute(text("PRAGMA busy_timeout")).scalar() > 0
        assert connection.execute(text("PRAGMA secure_delete")).scalar() == 1


def test_account_database_lock_returns_503() -> None:
    def locked() -> AccountStore:
        raise OperationalError("database", {}, Exception("database is locked"))

    app.dependency_overrides[get_store] = locked
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            result = client.get("/auth/me")
        assert result.status_code == 503
        assert "database is locked" not in result.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.sqlite_only
def test_real_sqlite_write_lock_returns_503(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "locked.sqlite"
    store = AccountStore.open(path)
    with store._engine.connect() as connection:
        connection.execute(text("PRAGMA busy_timeout=50"))
    locker = sqlite3.connect(path)
    locker.execute("BEGIN IMMEDIATE")
    app.dependency_overrides[get_store] = lambda: store
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/auth/register",
                json={"email": "locking@example.invalid", "password": "long-password-123"},
            )
        assert response.status_code == 503, response.text
        assert "locked" not in response.text
    finally:
        locker.rollback()
        locker.close()
        app.dependency_overrides.clear()
