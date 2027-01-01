"""The shared PostgreSQL database: the ledger connection and its locks.

The translation tests run everywhere. The rest need a server and run only when
``TRIPWISE_TEST_POSTGRES_URL`` is set (CI's PostgreSQL job sets it); every other store
test in the suite then runs against PostgreSQL too.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

import psycopg
import pytest

from agents.llm import LLMBudgetExceeded
from agents.llm_budget import LLMSpendLedger, SpendCaps, forget_user_spend
from gateway.travel.adapters.gondola.budget import GondolaBudgetExhaustedError, GondolaCallBudget
from gateway.weather.budget import WeatherCallBudget
from storage.database import (
    DatabaseConfigError,
    advisory_key,
    database_url,
    normalize_url,
)
from storage.ledger import _to_pg
from storage.ledger import connect as ledger_connect

needs_postgres = pytest.mark.skipif(
    not os.environ.get("TRIPWISE_TEST_POSTGRES_URL"),
    reason="needs TRIPWISE_TEST_POSTGRES_URL (a PostgreSQL server)",
)


def test_question_marks_become_placeholders_but_not_inside_strings() -> None:
    sql = "SELECT * FROM t WHERE a = ? AND b = 'what?' AND c LIKE '50%'"
    assert _to_pg(sql) == "SELECT * FROM t WHERE a = %s AND b = 'what?' AND c LIKE '50%%'"


def test_create_table_widens_numbers_for_postgres() -> None:
    sql = "CREATE TABLE IF NOT EXISTS x (id INTEGER PRIMARY KEY AUTOINCREMENT, n INTEGER, t REAL)"
    assert _to_pg(sql) == (
        "CREATE TABLE IF NOT EXISTS x "
        "(id BIGSERIAL PRIMARY KEY, n BIGINT, t DOUBLE PRECISION)"
    )


def test_only_postgres_urls_are_accepted() -> None:
    assert normalize_url("postgres://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    with pytest.raises(DatabaseConfigError):
        normalize_url("mysql://u@h/db")


def _raw_url() -> str:
    url = database_url()
    assert url is not None
    return url.replace("postgresql+psycopg://", "postgresql://")


@needs_postgres
def test_each_ledger_keeps_its_tables_in_its_own_schema(tmp_path: Path) -> None:
    budget = WeatherCallBudget(tmp_path / "ignored.sqlite")
    assert budget.reserve_call("plan-1") is True
    assert not (tmp_path / "ignored.sqlite").exists()
    with psycopg.connect(_raw_url()) as conn:
        row = conn.execute(
            "SELECT calls_used FROM weather_calls.weather_call_counts WHERE plan_id = 'plan-1'"
        ).fetchone()
    assert row == (1,)


@needs_postgres
def test_a_held_ledger_lock_gives_the_typed_error_not_a_driver_error(tmp_path: Path) -> None:
    budget = GondolaCallBudget(tmp_path / "ignored.sqlite", busy_timeout_s=0.05)
    with psycopg.connect(_raw_url()) as blocker:
        blocker.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key("gondola_calls"),))
        with pytest.raises(GondolaBudgetExhaustedError):
            budget.reserve_call("plan-contended")
        blocker.rollback()
    assert budget.reserve_call("plan-contended") is True


@needs_postgres
def test_missing_tables_raise_what_sqlite_raises(tmp_path: Path) -> None:
    """The ledgers fail closed on sqlite3.OperationalError, so a dropped table must raise it."""
    conn = ledger_connect(str(tmp_path / "x.sqlite"), schema="missing_table_check")
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("SELECT * FROM no_such_table")
    finally:
        conn.close()


@needs_postgres
def test_deleting_an_account_before_any_model_call_succeeds(tmp_path: Path) -> None:
    forget_user_spend(tmp_path / "spend.sqlite", "someone")  # no ledger table yet


@needs_postgres
def test_the_daily_claude_cap_holds_across_many_writers(tmp_path: Path) -> None:
    """Sixteen writers, each with its own ledger and connection, one shared daily cap."""
    caps = SpendCaps(
        per_plan_micro_usd=10_000,
        per_day_micro_usd=50_000,
        per_month_micro_usd=1_000_000,
        lifetime_micro_usd=1_000_000,
        paid_plans_per_user_per_day=1_000,
    )
    accepted: list[str] = []
    guard = threading.Lock()

    def writer(index: int) -> None:
        ledger = LLMSpendLedger(tmp_path / "ignored.sqlite3", caps)
        for attempt in range(4):
            try:
                reservation = ledger.reserve(
                    plan_id=f"plan-{index}-{attempt}",
                    user_id=f"user-{index}",
                    node="planner",
                    model="m",
                    amount_micro_usd=2_000,
                )
            except LLMBudgetExceeded:
                continue
            with guard:
                accepted.append(reservation)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    ledger = LLMSpendLedger(tmp_path / "ignored.sqlite3", caps)
    assert len(accepted) == 25  # 25 x 2,000 = the 50,000 daily cap, not one more
    assert ledger.lifetime_committed_micro_usd() == 50_000


def test_not_ready_when_the_shared_database_cannot_be_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from api.main import app

    # Port 9 (discard) refuses at once; nothing listens there for PostgreSQL.
    monkeypatch.setenv("TRIPWISE_DATABASE_URL", "postgresql://nobody@127.0.0.1:9/none")
    # No lifespan: startup itself would refuse to run against an unreachable database.
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["accounts_db"] == "failed"


@needs_postgres
def test_the_migrations_build_exactly_the_tables_the_code_declares(tmp_path: Path) -> None:
    """A model change without its Alembic revision fails here, not on the server."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from accounts.db import AccountsBase
    from accounts.store import AccountStore

    engine = AccountStore.open(tmp_path / "ignored.sqlite").engine
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, AccountsBase.metadata) == []
