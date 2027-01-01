"""SQLAlchemy schema for user-owned data (builds ahead of spec 17).

Storage pattern mirrors ``core/db.py``: one table per model, the columns worth
indexing broken out as real columns, plus a ``payload`` TEXT column holding the
canonical ``model_dump_json()`` for lossless round-trip.

**Isolation is deliberate.** ``core.db.seed_database`` opens with
``Base.metadata.drop_all(engine)``. Accounts therefore get their own
``DeclarativeBase`` and their own database file, so re-seeding reference data can
never destroy user data. Nothing in this module ever drops a table.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import cast

from sqlalchemy import Engine, Index, Table, Text, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from core.runtime_paths import state_path
from storage.database import (
    create_database_engine,
    create_sqlite_engine,
    database_url,
)

logger = logging.getLogger(__name__)

ACCOUNTS_DB_PATH = state_path("accounts.sqlite", Path(__file__).parent / "accounts.sqlite")


class AccountsBase(DeclarativeBase):
    pass


class UserRow(AccountsBase):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True, index=True)
    payload: Mapped[str] = mapped_column(Text)


class UserProfileRow(AccountsBase):
    __tablename__ = "user_profiles"
    user_id: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[str] = mapped_column(Text)


class WalletEntryRow(AccountsBase):
    __tablename__ = "wallet_entries"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    card_id: Mapped[str] = mapped_column(index=True)
    payload: Mapped[str] = mapped_column(Text)
    # Optimistic-concurrency version. ``server_default`` is what makes adding
    # this column migration-safe: a row written before A3 reads back as 1
    # rather than NULL, and no existing account data is rewritten.
    version: Mapped[int] = mapped_column(index=True, server_default="1", default=1)


class WalletMutationEventRow(AccountsBase):
    """Durable idempotency record for one wallet mutation.

    Owned by ``accounts`` rather than folded into a planning session: a create
    has no pre-existing row to hold a processed-event list, wallet events target
    different entries rather than one aggregate, and a replay must be able to
    return the *original outcome* and detect a conflicting reuse — neither of
    which a bare list of ids can express.

    The composite primary key is what makes event identity ``(user_id,
    client_event_id)``, so two users can reuse the same textual id without
    colliding, and a genuine concurrent double-submit hits the key instead of
    applying twice.
    """

    __tablename__ = "wallet_mutation_events"
    user_id: Mapped[str] = mapped_column(primary_key=True)
    client_event_id: Mapped[str] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(index=True)
    operation: Mapped[str] = mapped_column()
    entry_id: Mapped[str | None] = mapped_column(nullable=True)
    result_payload: Mapped[str] = mapped_column(Text)
    # Advisory only, and nullable: this package never reads an ambient clock,
    # so it is set only when the caller supplies `now`. Event identity is
    # (user_id, client_event_id) plus the fingerprint, never the timestamp.
    created_at: Mapped[str | None] = mapped_column(index=True, nullable=True)


class TripMutationEventRow(AccountsBase):
    """Durable idempotency record for one saved-trip mutation (A4).

    Same shape and reasoning as ``WalletMutationEventRow``: the composite primary
    key makes event identity ``(user_id, client_event_id)``, so two users may reuse
    a textual id and a genuine concurrent double-submit hits the key instead of
    applying twice. ``result_payload`` is the original outcome, so a replay answers
    identically. ``trip_id`` is nullable because a delete event outlives its trip.
    """

    __tablename__ = "trip_mutation_events"
    user_id: Mapped[str] = mapped_column(primary_key=True)
    client_event_id: Mapped[str] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(index=True)
    operation: Mapped[str] = mapped_column()
    trip_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
    result_payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str | None] = mapped_column(index=True, nullable=True)


class PostPlanWorkspaceRow(AccountsBase):
    """Current working state of a planning session (one row per session, CAS-updated)."""

    __tablename__ = "post_plan_workspaces"
    session_id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    version: Mapped[int] = mapped_column()
    current_result_id: Mapped[str] = mapped_column()
    expires_at: Mapped[str] = mapped_column(index=True)  # ISO datetime, for sweeping
    saved_trip_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
    payload: Mapped[str] = mapped_column(Text)


class PostPlanResultRow(AccountsBase):
    """An accepted report. Insert-only: the store exposes no update or delete for it."""

    __tablename__ = "post_plan_results"
    result_id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    session_id: Mapped[str] = mapped_column(index=True)
    report_sha256: Mapped[str] = mapped_column()
    payload: Mapped[str] = mapped_column(Text)


class PostPlanOperationRow(AccountsBase):
    """A reservation / terminal outcome. ``(user_id, event_key)`` is the idempotency key."""

    __tablename__ = "post_plan_operations"
    user_id: Mapped[str] = mapped_column(primary_key=True)
    event_key: Mapped[str] = mapped_column(primary_key=True)
    operation_id: Mapped[str] = mapped_column(unique=True, index=True)
    session_id: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(index=True)
    proposal_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
    decision: Mapped[str | None] = mapped_column(nullable=True)
    action_kind: Mapped[str | None] = mapped_column(nullable=True)
    interpreter_calls: Mapped[int] = mapped_column(default=0)
    planner_calls: Mapped[int] = mapped_column(default=0)
    provider_calls: Mapped[int] = mapped_column(default=0)
    payload: Mapped[str] = mapped_column(Text)


class PlanningJobRow(AccountsBase):
    """A durable planning job (one row per job, updated only by its current execution).

    ``(user_id, start_event_id)`` is the idempotency key of a re-run start; SQLite treats
    NULLs as distinct, so confirmed jobs (no start event) never collide. A job row is only
    ever updated in place with a status guard, never upserted: a late completion for a
    deleted user, trip or job finds no row and writes nothing.
    """

    __tablename__ = "planning_jobs"
    __table_args__ = (
        Index("uq_planning_jobs_user_start_event", "user_id", "start_event_id", unique=True),
    )
    job_id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    session_id: Mapped[str] = mapped_column(index=True)
    trip_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
    kind: Mapped[str] = mapped_column()
    status: Mapped[str] = mapped_column(index=True)
    process_id: Mapped[str] = mapped_column()
    start_event_id: Mapped[str | None] = mapped_column(nullable=True)
    expires_at: Mapped[str] = mapped_column(index=True)  # ISO datetime, for sweeping
    payload: Mapped[str] = mapped_column(Text)


class PlanningQueueRow(AccountsBase):
    """A planning slot: ``running`` while a worker plans, ``waiting`` until one is free.

    Shared by every process (through PostgreSQL), so the site-wide limit on plans running
    at once holds however many processes serve it. ``owner_key`` is ``user:<id>`` or
    ``address:<ip>``: no personal data beyond what the rate limiter already keys on, and
    the row is deleted the moment the plan ends.
    """

    __tablename__ = "planning_queue"
    job_id: Mapped[str] = mapped_column(primary_key=True)
    owner_key: Mapped[str] = mapped_column(index=True)
    process_id: Mapped[str] = mapped_column(index=True)
    state: Mapped[str] = mapped_column(index=True)  # "waiting" or "running"
    enqueued_at: Mapped[str] = mapped_column(index=True)  # ISO datetime: queue order


class PlanningWorkerRow(AccountsBase):
    """One serving process and when it last said it was alive."""

    __tablename__ = "planning_workers"
    process_id: Mapped[str] = mapped_column(primary_key=True)
    heartbeat_at: Mapped[str] = mapped_column(index=True)  # ISO datetime
    # Which machine, and which start of the server on it. A process that starts on a host
    # where an earlier start left rows knows those processes are gone, without waiting
    # for their heartbeats to go stale (a crash and a quick restart).
    host: Mapped[str] = mapped_column(index=True, default="")
    generation: Mapped[str] = mapped_column(default="")


class RateLimitRow(AccountsBase):
    """One rate-limit allowance shared by every serving process (api/limits.py).

    ``key_hash`` is a SHA-256 of the policy and caller, so no address or email is stored.
    ``full_at`` is the Unix time at which the allowance is full again; a row whose moment has
    passed carries no information and is deleted.
    """

    __tablename__ = "rate_limits"
    key_hash: Mapped[str] = mapped_column(primary_key=True)
    full_at: Mapped[float] = mapped_column(index=True)


class SavedTripRow(AccountsBase):
    __tablename__ = "saved_trips"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    created_at: Mapped[str] = mapped_column(index=True)  # ISO datetime string
    payload: Mapped[str] = mapped_column(Text)


class TripRevisionRow(AccountsBase):
    __tablename__ = "trip_revisions"
    # One revision number per trip, enforced by the database. The store also
    # serialises numbering with BEGIN IMMEDIATE; this index is the backstop that
    # makes a duplicate number impossible rather than merely unlikely.
    __table_args__ = (
        Index("uq_trip_revisions_trip_revision", "trip_id", "revision", unique=True),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    trip_id: Mapped[str] = mapped_column(index=True)
    revision: Mapped[int] = mapped_column(index=True)
    payload: Mapped[str] = mapped_column(Text)


class ChecklistTicksRow(AccountsBase):
    """Which booking steps the traveler has ticked on one saved version."""

    __tablename__ = "checklist_ticks"
    trip_id: Mapped[str] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    payload: Mapped[str] = mapped_column(Text)


def create_accounts_engine(db_path: Path = ACCOUNTS_DB_PATH, *, url: str | None = None) -> Engine:
    """Open (creating if needed) the accounts database. Never drops.

    With ``TRIPWISE_DATABASE_URL`` set (or ``url`` given) the tables live in that
    PostgreSQL database and ``db_path`` is ignored; otherwise they live in the SQLite
    file at ``db_path``, as before.
    """
    url = url if url is not None else database_url()
    if url is not None:
        engine = create_database_engine(url)
        from storage.migrations import upgrade_accounts_schema

        upgrade_accounts_schema(engine)
        return engine
    # secure_delete: without it a deleted account stays readable in the file's free pages.
    engine = create_sqlite_engine(str(db_path), secure_delete=True)
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode = WAL")
    AccountsBase.metadata.create_all(engine)
    _migrate_existing_accounts_schema(engine)
    return engine


def _migrate_existing_accounts_schema(engine: Engine) -> None:
    """Apply additive account-schema changes that ``create_all`` cannot apply.

    SQLAlchemy's ``create_all`` creates missing tables but deliberately does not
    alter an existing table. A3 added ``wallet_entries.version`` after account
    databases could already exist, so add that column explicitly with a
    non-null default. The idempotency table is already created by ``create_all``
    when absent; this hook keeps its indexes in place for both old and new DBs.
    """
    columns = {column["name"] for column in inspect(engine).get_columns("wallet_entries")}
    if "version" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE wallet_entries "
                    "ADD COLUMN version INTEGER NOT NULL DEFAULT 1"
                )
            )
    wallet_table = cast(Table, WalletEntryRow.__table__)
    for index in wallet_table.indexes:
        index.create(bind=engine, checkfirst=True)
    _ensure_unique_revision_index(engine)


def _ensure_unique_revision_index(engine: Engine) -> None:
    """Add the A4 ``(trip_id, revision)`` unique index to a pre-A4 database.

    Additive and idempotent. Rows are never rewritten: if an old database already
    holds duplicate numbers (possible only through the pre-A4 race), the index is
    skipped with a warning rather than failing startup or renumbering a stored
    revision. Numbering stays serialised by the store either way.
    """
    # ``get_store`` opens the database on every request, so the common case (index
    # already present) must cost one catalogue lookup, not a scan of every revision.
    existing = {index["name"] for index in inspect(engine).get_indexes("trip_revisions")}
    if "uq_trip_revisions_trip_revision" in existing:
        return
    with engine.begin() as connection:
        duplicates = connection.execute(
            text(
                "SELECT 1 FROM trip_revisions GROUP BY trip_id, revision "
                "HAVING COUNT(*) > 1 LIMIT 1"
            )
        ).first()
        if duplicates is not None:
            logger.warning(
                "trip_revisions holds duplicate (trip_id, revision) rows; "
                "the unique revision index was not created"
            )
            return
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_trip_revisions_trip_revision "
                "ON trip_revisions (trip_id, revision)"
            )
        )


class UserCredentialRow(AccountsBase):
    __tablename__ = "user_credentials"
    user_id: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[str] = mapped_column(Text)


class SessionRow(AccountsBase):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(unique=True, index=True)
    expires_at: Mapped[str] = mapped_column(index=True)  # ISO datetime, for sweeping
    payload: Mapped[str] = mapped_column(Text)


class TravelPreferenceRow(AccountsBase):
    __tablename__ = "travel_preferences"
    user_id: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[str] = mapped_column(Text)


class PlanningSessionRow(AccountsBase):
    __tablename__ = "planning_sessions"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    status: Mapped[str] = mapped_column()
    version: Mapped[int] = mapped_column()
    updated_at: Mapped[str] = mapped_column(index=True)  # ISO datetime string
    expires_at: Mapped[str] = mapped_column(index=True)  # ISO datetime string
    saved_trip_id: Mapped[str | None] = mapped_column(index=True, nullable=True)
    payload: Mapped[str] = mapped_column(Text)
