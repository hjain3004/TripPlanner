"""``AccountStore`` — the only write boundary for user-owned data (spec 17, pending).

``backend/core/`` is a read facade and must never import this module. Everything
that mutates user state passes through the typed methods here, which keeps the
optimizer deterministic and keeps user writes out of the kernel's path.

Determinism: no method reads the clock or a random seed implicitly. Timestamps
arrive as an explicit ``now`` argument and identifiers may be supplied by the
caller — the same injection style the pipeline uses for ``booking_date``.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import uuid4

from sqlalchemy import Engine, Select, delete, event, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from accounts import passwords
from accounts.db import (
    ACCOUNTS_DB_PATH,
    ChecklistTicksRow,
    PlanningJobRow,
    PlanningQueueRow,
    PlanningSessionRow,
    PlanningWorkerRow,
    PostPlanOperationRow,
    PostPlanResultRow,
    PostPlanWorkspaceRow,
    SavedTripRow,
    SessionRow,
    TravelPreferenceRow,
    TripMutationEventRow,
    TripRevisionRow,
    UserCredentialRow,
    UserProfileRow,
    UserRow,
    WalletEntryRow,
    WalletMutationEventRow,
    create_accounts_engine,
)
from accounts.models import (
    JOB_INTERRUPTED_CODE,
    MAX_INTERPRETER_CALLS_PER_SESSION,
    MAX_POST_PLAN_RECORDS_PER_SESSION,
    MAX_REPORT_BYTES,
    MAX_REVISIONS_PER_TRIP,
    MAX_SAVED_TRIPS,
    MAX_SCOPED_REPLANS_PER_SESSION,
    PLANNING_JOB_RETENTION_DAYS,
    ChecklistTicks,
    PlanningJob,
    PlanningJobRecord,
    PlanningJobStatus,
    PlanningSessionSnapshot,
    PostPlanOperation,
    PostPlanResult,
    PostPlanWorkspaceSnapshot,
    SavedTrip,
    SignIn,
    TravelPreferenceProfile,
    TripMutationEvent,
    TripRevision,
    User,
    UserCredential,
    UserExport,
    UserProfile,
    WalletEntry,
    WalletMutationEvent,
    normalize_new_email,
)
from accounts.models import (
    Session as SessionRecord,
)
from storage.database import begin_exclusive, database_url, json_get


class DuplicateEmailError(ValueError):
    """Raised when an email is already registered to another user."""


class UnknownUserError(ValueError):
    """Raised when an operation names a user id that does not exist."""


class UnknownTripError(ValueError):
    """Raised when no saved trip with that id is owned by this user.

    Deliberately indistinguishable from "the trip exists but belongs to someone
    else", and the message carries no owner information, so the API can never be
    used to probe for another user's trip ids.
    """


class TripRevisionConflictError(ValueError):
    """Raised when a revision number could not be allocated after one retry."""


class UnknownRevisionError(ValueError):
    """Raised when a trip the user owns has no revision with that number."""


class TripIdempotencyConflictError(ValueError):
    """Raised when a client event id is reused for a materially different trip request."""


class TripLimitReachedError(ValueError):
    """Raised when a user already holds the maximum number of saved trips."""


class RevisionLimitReachedError(ValueError):
    """Raised when a trip already holds the maximum number of revisions."""


class ReportTooLargeError(ValueError):
    """Raised when a report to be stored exceeds the per-revision size bound."""


class PlanningJobConflictError(ValueError):
    """A re-run start event id was reused for a different request."""


class RerunInProgressError(ValueError):
    """The trip already has a live re-run."""


class UnknownPlanningSessionError(ValueError):
    """No planning session with that id is owned by this user (same as missing)."""


class PostPlanWorkspaceNotFoundError(ValueError):
    """No post-plan workspace for this user and session. Wrong owner reads as missing."""


class StalePostPlanWorkspaceError(ValueError):
    """The workspace is no longer at the version the caller expected."""

    def __init__(self, message: str, *, current_version: int | None = None) -> None:
        super().__init__(message)
        self.current_version = current_version


class StalePostPlanBaseError(ValueError):
    """The proposal was made against a result that is no longer the current one."""


class PostPlanOperationConflictError(ValueError):
    """An event id was reused for a materially different post-plan request."""


class PostPlanOperationInProgressError(ValueError):
    """Another operation on this workspace is still reserved (running)."""


class PostPlanOperationNotReservedError(ValueError):
    """The operation is not (or is no longer) reserved: a late or duplicate completion."""


class PostPlanProposalStateError(ValueError):
    """The proposal is unknown, or already has its single terminal decision."""


class PostPlanQuotaError(ValueError):
    """A per-session post-plan budget is exhausted."""

    def __init__(self, quota: str, message: str) -> None:
        super().__init__(message)
        self.quota = quota


class StaleProfileSectionError(ValueError):
    """The approved profile section changed after the proposal was created."""


TripOperation = Literal["save", "append_revision", "delete", "rerun_complete"]


EventSource = Literal["client", "system"]


def _event_key(source: EventSource, event_id: str) -> str:
    """The stored identity of an event: its namespace plus the raw id."""
    return f"{source}:{event_id}"


def _split_event_key(key: str) -> tuple[EventSource, str]:
    source, _, rest = key.partition(":")
    if source == "system":
        return "system", rest
    if source == "client":
        return "client", rest
    return "client", key  # defensive: an un-namespaced legacy row is a client id


def _resolve_event_key(client_event_id: str | None, system_event_id: str | None) -> str | None:
    if client_event_id is not None and system_event_id is not None:
        raise ValueError("a mutation names at most one of client_event_id and system_event_id")
    if client_event_id is not None:
        return _event_key("client", client_event_id)
    if system_event_id is not None:
        return _event_key("system", system_event_id)
    return None


def revision_limit() -> int:
    """The per-trip revision cap, read at call time (tests lower it)."""
    return MAX_REVISIONS_PER_TRIP


def trip_event_fingerprint(
    operation: str,
    *,
    trip_id: str | None = None,
    fields: dict[str, object] | None = None,
) -> str:
    """Canonical identity of a saved-trip mutation request.

    Callers that know the *intent* of the request (the API, which sees a session id
    and a title rather than the report it will compute) pass their own fingerprint,
    because a retry of the same intent legitimately arrives with a different report.
    The clock and server-generated ids are never part of it.
    """
    canonical = json.dumps(
        {"operation": operation, "trip_id": trip_id, "fields": fields or {}},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


_COST_PATH = "$.budget_totals.effective_cost_minor"
_GROSS_PATH = "$.budget_totals.gross_minor"
_CURRENCY_PATH = "$.costed_trip.home_currency"


def _checked_cost(
    cost: object, gross: object, currency: object
) -> tuple[int | None, str | None]:
    """The amount with its currency, or nothing. A zero gross means no line had a price,
    so the zero effective cost beside it is "unknown", not "free"."""
    if type(cost) is int and type(gross) is int and gross > 0 and isinstance(currency, str):
        return cost, currency
    return None, None


def _headline_cost(report_json: str) -> tuple[int | None, str | None]:
    try:
        report = json.loads(report_json)
        return _checked_cost(
            report["budget_totals"]["effective_cost_minor"],
            report["budget_totals"]["gross_minor"],
            report["costed_trip"]["home_currency"],
        )
    except (ValueError, KeyError, TypeError):
        return None, None


@dataclass(frozen=True)
class RevisionMeta:
    """A revision without its report: what a list or detail view needs."""

    revision: int
    trace_id: str
    schema_version: str
    created_at: datetime
    # The headline figure exactly as the stored report states it; both ``None`` when the
    # report carries none or priced nothing. Never recomputed or defaulted to zero.
    effective_cost_minor: int | None = None
    currency: str | None = None

    @classmethod
    def of(cls, revision: TripRevision) -> RevisionMeta:
        cost, currency = _headline_cost(revision.report_json)
        return cls(
            revision=revision.revision,
            trace_id=revision.trace_id,
            schema_version=revision.schema_version,
            created_at=revision.created_at,
            effective_cost_minor=cost,
            currency=currency,
        )


@dataclass(frozen=True)
class TripOverview:
    """A saved trip and the metadata of its revisions, oldest first."""

    trip: SavedTrip
    revisions: list[RevisionMeta]


@dataclass(frozen=True)
class SavedTripResult:
    """A newly saved trip together with its first revision."""

    trip: SavedTrip
    revision: TripRevision


class PlanningSessionExistsError(ValueError):
    """Raised when a caller tries to create an existing planning-session ID."""


class StalePlanningSessionError(ValueError):
    """Raised when a compare-and-swap session version no longer matches."""


class WalletFullError(ValueError):
    """The wallet already holds as many cards as it may."""


class WalletEntryNotFoundError(ValueError):
    """Raised when no wallet entry with that id is owned by this user.

    Deliberately indistinguishable from "the entry exists but belongs to
    someone else": the API must never disclose another user's entry ids.
    """


class StaleWalletEntryError(ValueError):
    """Raised when a compare-and-swap wallet version no longer matches."""


class WalletIdempotencyConflictError(ValueError):
    """Raised when a client event id is reused for a materially different request.

    A genuine retry resends the same intent and replays. Reusing the same id for
    a different operation, target, precondition or payload is a client bug, and
    silently applying it would be a second unintended mutation.
    """


def wallet_event_fingerprint(
    operation: str,
    *,
    entry_id: str | None = None,
    expected_version: int | None = None,
    fields: dict[str, object] | None = None,
) -> str:
    """Canonical identity of a wallet mutation request.

    Deliberately excludes the caller's clock and any server-generated entry id:
    a retry of the same intent arrives with a later ``now`` and would generate a
    different uuid, and folding either in would make every honest retry look
    like a conflict. For a create, ``entry_id`` is excluded for that reason; for
    an update or delete it is part of the target and is included.
    """
    canonical = json.dumps(
        {
            "operation": operation,
            "entry_id": entry_id,
            "expected_version": expected_version,
            "fields": fields or {},
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class _Unset:
    """Sentinel distinguishing "field omitted" from "field set to null".

    ``update_wallet_entry`` is a patch: an omitted ``last4`` must be left as it
    is, while an explicit ``None`` clears it. ``None`` alone cannot express both.
    """

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<unset>"


UNSET = _Unset()


MAX_FAILED_ATTEMPTS = 10
LOCKOUT_DURATION = timedelta(minutes=15)
SESSION_TTL = timedelta(days=14)
LAST_SEEN_PRECISION = timedelta(minutes=1)  # one write a minute, not one per request
# A serving process says it is alive every WORKER_HEARTBEAT; after WORKER_STALE_AFTER of
# silence its queued and running plans are treated as lost.
WORKER_HEARTBEAT = timedelta(seconds=15)
WORKER_STALE_AFTER = timedelta(seconds=45)
QueueAdmission = Literal["running", "waiting", "owner_full", "queue_full"]


def hash_token(token: str) -> str:
    """SHA-256 hex of a session token. The raw token is never persisted."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


_account_engine_lock = threading.RLock()


@lru_cache(maxsize=128)
def _cached_accounts_engine(db_path: Path, url: str | None = None) -> Engine:
    engine = create_accounts_engine(db_path, url=url)

    @event.listens_for(engine, "engine_disposed")
    def _invalidate_disposed_engine(_engine: Engine) -> None:
        # Explicit disposal may precede a database replacement or schema change.
        # A later open must initialize again rather than reuse a stale cache entry.
        with _account_engine_lock:
            _cached_accounts_engine.cache_clear()

    return engine


class AccountStore:
    """Typed read/write access to user-owned data."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine

    @classmethod
    def open(cls, db_path: Path = ACCOUNTS_DB_PATH) -> AccountStore:
        url = database_url()
        with _account_engine_lock:
            if url is not None:
                # One shared database: the path of a local file no longer matters.
                return cls(_cached_accounts_engine(ACCOUNTS_DB_PATH, url))
            return cls(_cached_accounts_engine(Path(db_path).resolve()))

    # -- users -------------------------------------------------------------- #

    def create_user(
        self, *, email: str, now: datetime, user_id: str | None = None
    ) -> User:
        user = User(id=user_id or uuid4().hex, email=email, created_at=now)
        with Session(self._engine) as session:
            existing = session.scalar(
                select(UserRow).where(UserRow.email == user.email)
            )
            if existing is not None:
                raise DuplicateEmailError(f"email already registered: {user.email}")
            session.add(
                UserRow(id=user.id, email=user.email, payload=user.model_dump_json())
            )
            try:
                session.commit()
            except IntegrityError as exc:  # a concurrent registration of the same address won
                raise DuplicateEmailError(f"email already registered: {user.email}") from exc
        return user

    def register_user(self, *, email: str, password: str, now: datetime) -> User:
        """Create a user and their password together, or neither.

        The password is hashed before the address is looked up, so a taken address takes as
        long to refuse as a new one takes to accept.
        """
        password_hash = passwords.hash_password(password)
        user = User(id=uuid4().hex, email=normalize_new_email(email), created_at=now)
        credential = UserCredential(
            user_id=user.id, password_hash=password_hash, updated_at=now, failed_attempts=0
        )
        with Session(self._engine) as session:
            self._begin_write(session)
            addresses = {user.email, email.strip().lower()}
            if session.scalar(select(UserRow).where(UserRow.email.in_(addresses))) is not None:
                raise DuplicateEmailError("email already registered")
            session.add(UserRow(id=user.id, email=user.email, payload=user.model_dump_json()))
            session.flush()
            session.add(
                UserCredentialRow(user_id=user.id, payload=credential.model_dump_json())
            )
            session.commit()
        return user

    def get_user(self, user_id: str) -> User | None:
        with Session(self._engine) as session:
            row = session.get(UserRow, user_id)
            return None if row is None else User.model_validate_json(row.payload)

    def get_user_by_email(self, email: str) -> User | None:
        # Accounts made before addresses were normalized keep the spelling they were made with.
        typed = email.strip().lower()
        with Session(self._engine) as session:
            row = session.scalar(select(UserRow).where(UserRow.email == typed))
            if row is None:
                needle = unicodedata.normalize("NFKC", typed).lower()
                row = session.scalar(select(UserRow).where(UserRow.email == needle))
            return None if row is None else User.model_validate_json(row.payload)

    def _require_user(self, session: Session, user_id: str) -> UserRow:
        # Every caller goes on to write a row this user owns. Holding the write lock from the
        # check to the commit is what stops a concurrent account deletion leaving it behind.
        if not session.in_transaction():
            self._begin_write(session)
        row = session.get(UserRow, user_id)
        if row is None:
            raise UnknownUserError(f"no such user: {user_id}")
        return row

    # -- profiles ----------------------------------------------------------- #

    def put_profile(self, profile: UserProfile) -> UserProfile:
        """Insert or replace the single profile row for a user."""
        with Session(self._engine) as session:
            self._require_user(session, profile.user_id)
            row = session.get(UserProfileRow, profile.user_id)
            if row is None:
                session.add(
                    UserProfileRow(
                        user_id=profile.user_id, payload=profile.model_dump_json()
                    )
                )
            else:
                row.payload = profile.model_dump_json()
            session.commit()
        return profile

    def get_profile(self, user_id: str) -> UserProfile | None:
        with Session(self._engine) as session:
            row = session.get(UserProfileRow, user_id)
            return (
                None if row is None else UserProfile.model_validate_json(row.payload)
            )

    # -- travel preferences (consent-based, CP1) ----------------------------- #

    def put_travel_preferences(
        self, preferences: TravelPreferenceProfile
    ) -> TravelPreferenceProfile:
        """Insert or replace the single travel-preferences row for a user.

        Callers submit a fully validated replacement profile — this store
        never merges partial updates itself.
        """
        with Session(self._engine) as session:
            self._require_user(session, preferences.user_id)
            row = session.get(TravelPreferenceRow, preferences.user_id)
            if row is None:
                session.add(
                    TravelPreferenceRow(
                        user_id=preferences.user_id,
                        payload=preferences.model_dump_json(),
                    )
                )
            else:
                row.payload = preferences.model_dump_json()
            session.commit()
        return preferences

    def get_travel_preferences(self, user_id: str) -> TravelPreferenceProfile | None:
        with Session(self._engine) as session:
            row = session.get(TravelPreferenceRow, user_id)
            return (
                None
                if row is None
                else TravelPreferenceProfile.model_validate_json(row.payload)
            )

    # -- planning sessions (opaque snapshots, CP1) --------------------------- #

    def create_planning_session_snapshot(
        self, snapshot: PlanningSessionSnapshot
    ) -> PlanningSessionSnapshot:
        """Insert a brand-new planning-session snapshot. Never overwrites."""
        with Session(self._engine) as session:
            self._require_user(session, snapshot.user_id)
            if session.get(PlanningSessionRow, snapshot.id) is not None:
                raise PlanningSessionExistsError(
                    f"planning session already exists: {snapshot.id}"
                )
            session.add(
                PlanningSessionRow(
                    id=snapshot.id,
                    user_id=snapshot.user_id,
                    status=snapshot.status,
                    version=snapshot.version,
                    updated_at=snapshot.updated_at.isoformat(),
                    expires_at=snapshot.expires_at.isoformat(),
                    saved_trip_id=snapshot.saved_trip_id,
                    payload=snapshot.model_dump_json(),
                )
            )
            session.commit()
        return snapshot

    def get_planning_session_snapshot(
        self, *, user_id: str, session_id: str
    ) -> PlanningSessionSnapshot | None:
        """The snapshot for one session, scoped to its owner. ``None`` otherwise.

        A session id that exists but belongs to a different user is
        indistinguishable from a session that does not exist — ownership
        scoping never leaks existence.
        """
        with Session(self._engine) as session:
            row = session.get(PlanningSessionRow, session_id)
            if row is None or row.user_id != user_id:
                return None
            return PlanningSessionSnapshot.model_validate_json(row.payload)

    def put_planning_session_snapshot(
        self, snapshot: PlanningSessionSnapshot, *, expected_version: int
    ) -> PlanningSessionSnapshot:
        """Atomic compare-and-swap update. Raises rather than overwriting stale data.

        Issues exactly one SQLAlchemy ``update`` whose ``WHERE`` matches the
        session id, the caller-asserted owner, and the expected current
        version. A mismatch on any of the three (wrong id, wrong owner, or a
        version someone else already advanced) yields ``rowcount == 0`` and
        this never retries or falls back to an overwrite — the caller must
        re-read and resubmit.
        """
        if snapshot.version != expected_version + 1:
            raise ValueError(
                f"snapshot.version ({snapshot.version}) must equal "
                f"expected_version + 1 ({expected_version + 1})"
            )
        with Session(self._engine) as session:
            result = session.execute(
                update(PlanningSessionRow)
                .where(
                    PlanningSessionRow.id == snapshot.id,
                    PlanningSessionRow.user_id == snapshot.user_id,
                    PlanningSessionRow.version == expected_version,
                )
                .values(
                    status=snapshot.status,
                    version=snapshot.version,
                    updated_at=snapshot.updated_at.isoformat(),
                    expires_at=snapshot.expires_at.isoformat(),
                    saved_trip_id=snapshot.saved_trip_id,
                    payload=snapshot.model_dump_json(),
                )
            )
            if result.rowcount != 1:  # type: ignore[attr-defined]
                session.rollback()
                raise StalePlanningSessionError(
                    f"planning session {snapshot.id} was not at version "
                    f"{expected_version} for user {snapshot.user_id}"
                )
            session.commit()
        return snapshot

    def planning_session_snapshots(self, user_id: str) -> list[PlanningSessionSnapshot]:
        """Every planning-session snapshot for a user, ordered by ``(updated_at, id)``."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(PlanningSessionRow).where(PlanningSessionRow.user_id == user_id)
            ).all()
            snapshots = [
                PlanningSessionSnapshot.model_validate_json(r.payload) for r in rows
            ]
        return sorted(snapshots, key=lambda s: (s.updated_at, s.id))

    def planning_session_for_trip(
        self, user_id: str, trip_id: str
    ) -> PlanningSessionSnapshot | None:
        """The planning session this user's trip was saved from, if it still exists."""
        with Session(self._engine) as session:
            row = session.scalar(
                select(PlanningSessionRow).where(
                    PlanningSessionRow.user_id == user_id,
                    PlanningSessionRow.saved_trip_id == trip_id,
                )
            )
            if row is None:
                return None
            return PlanningSessionSnapshot.model_validate_json(row.payload)

    def delete_expired_planning_sessions(self, *, now: datetime) -> int:
        """Hard-delete abandoned sessions past expiry. Returns how many were removed.

        A session attached to a saved trip (``saved_trip_id`` set) is
        retained with that trip rather than swept as abandoned, regardless
        of its own ``expires_at``.
        """
        with Session(self._engine) as session:
            expired = list(
                session.scalars(
                    select(PlanningSessionRow.id).where(
                        PlanningSessionRow.expires_at < now.isoformat(),
                        PlanningSessionRow.saved_trip_id.is_(None),
                    )
                )
            )
            # A workspace follows its parent session: it is swept with it.
            self._delete_post_plan_rows(session, user_id=None, session_ids=expired)
            if expired:
                session.execute(
                    delete(PlanningJobRow).where(PlanningJobRow.session_id.in_(expired))
                )
            result = session.execute(
                delete(PlanningSessionRow).where(
                    PlanningSessionRow.expires_at < now.isoformat(),
                    PlanningSessionRow.saved_trip_id.is_(None),
                )
            )
            session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # -- wallet ------------------------------------------------------------- #

    # -- wallet mutation idempotency ---------------------------------------- #

    def _replay_wallet_event(
        self,
        session: Session,
        *,
        user_id: str,
        client_event_id: str,
        fingerprint: str,
    ) -> str | None:
        """Return the original result payload for a replayed event, else ``None``.

        Raises on a reused id whose request fingerprint differs, because
        applying it would be a second, unintended mutation.
        """
        row = session.get(WalletMutationEventRow, (user_id, client_event_id))
        if row is None:
            return None
        if row.fingerprint != fingerprint:
            raise WalletIdempotencyConflictError(
                f"client event {client_event_id} was already used for a "
                f"materially different wallet request"
            )
        return row.result_payload

    def _record_wallet_event(
        self,
        session: Session,
        *,
        user_id: str,
        client_event_id: str,
        fingerprint: str,
        operation: str,
        entry_id: str | None,
        result_payload: str,
        now: datetime | None,
    ) -> None:
        """Stage the event alongside the mutation so both commit together.

        Staging rather than committing separately is what keeps the promise that
        a failed or stale operation is never recorded as a success: if the
        mutation raises, this row never reaches the database.
        """
        session.add(
            WalletMutationEventRow(
                user_id=user_id,
                client_event_id=client_event_id,
                fingerprint=fingerprint,
                operation=operation,
                entry_id=entry_id,
                result_payload=result_payload,
                created_at=now.isoformat() if now is not None else None,
            )
        )

    def _replay_after_race(
        self, *, user_id: str, client_event_id: str, fingerprint: str
    ) -> str:
        """Resolve a composite-key collision from two concurrent identical requests.

        The primary key, not the earlier read, is the real guard. When it fires
        the other request already committed, so re-read and replay its result
        rather than letting an IntegrityError reach the caller.
        """
        with Session(self._engine) as session:
            payload = self._replay_wallet_event(
                session,
                user_id=user_id,
                client_event_id=client_event_id,
                fingerprint=fingerprint,
            )
        if payload is None:  # pragma: no cover - key fired but row absent
            raise WalletIdempotencyConflictError(
                f"client event {client_event_id} collided but could not be replayed"
            )
        return payload

    def add_wallet_entry(
        self,
        *,
        user_id: str,
        card_id: str,
        nickname: str,
        now: datetime,
        last4: str | None = None,
        statement_day: int | None = None,
        opened_on: date | None = None,
        points_balances: dict[str, int] | None = None,
        entry_id: str | None = None,
        client_event_id: str | None = None,
        max_entries: int | None = None,
    ) -> WalletEntry:
        fingerprint = wallet_event_fingerprint(
            "create",
            fields={
                "card_id": card_id,
                "nickname": nickname,
                "last4": last4,
                "statement_day": statement_day,
                "opened_on": opened_on,
                "points_balances": dict(points_balances or {}),
            },
        )
        entry = WalletEntry(
            id=entry_id or uuid4().hex,
            user_id=user_id,
            card_id=card_id,
            nickname=nickname,
            last4=last4,
            statement_day=statement_day,
            opened_on=opened_on,
            points_balances=dict(points_balances or {}),
            added_at=now,
        )
        with Session(self._engine) as session:
            self._require_user(session, user_id)
            if client_event_id is not None:
                replayed = self._replay_wallet_event(
                    session,
                    user_id=user_id,
                    client_event_id=client_event_id,
                    fingerprint=fingerprint,
                )
                if replayed is not None:
                    return WalletEntry.model_validate_json(replayed)
            # Counted under the write lock, so cards added at the same moment cannot all fit.
            held = session.scalar(
                select(func.count())
                .select_from(WalletEntryRow)
                .where(WalletEntryRow.user_id == user_id)
            )
            if max_entries is not None and (held or 0) >= max_entries:
                raise WalletFullError(f"a wallet holds up to {max_entries} cards")
            session.add(
                WalletEntryRow(
                    id=entry.id,
                    user_id=entry.user_id,
                    card_id=entry.card_id,
                    payload=entry.model_dump_json(),
                    version=entry.version,
                )
            )
            if client_event_id is not None:
                self._record_wallet_event(
                    session,
                    user_id=user_id,
                    client_event_id=client_event_id,
                    fingerprint=fingerprint,
                    operation="create",
                    entry_id=entry.id,
                    result_payload=entry.model_dump_json(),
                    now=now,
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if client_event_id is None:
                    raise
                return WalletEntry.model_validate_json(
                    self._replay_after_race(
                        user_id=user_id,
                        client_event_id=client_event_id,
                        fingerprint=fingerprint,
                    )
                )
        return entry

    def set_points_balances(
        self, *, user_id: str, entry_id: str, balances: dict[str, int]
    ) -> WalletEntry:
        """Replace (not merge) the stored balance map for one wallet entry.

        Owner-scoped convenience wrapper over ``update_wallet_entry``. It reads
        the current version and immediately writes, so it does **not** give the
        caller compare-and-swap protection against a concurrent edit; the API
        deliberately uses ``update_wallet_entry`` with an explicit
        ``expected_version`` instead. Kept for internal callers and tests.
        """
        with Session(self._engine) as session:
            row = session.scalar(
                select(WalletEntryRow).where(
                    WalletEntryRow.id == entry_id,
                    WalletEntryRow.user_id == user_id,
                )
            )
            if row is None:
                raise WalletEntryNotFoundError(
                    f"no wallet entry {entry_id} for this user"
                )
            current_version = WalletEntry.model_validate_json(row.payload).version
        return self.update_wallet_entry(
            user_id=user_id,
            entry_id=entry_id,
            expected_version=current_version,
            points_balances=balances,
        )

    def update_wallet_entry(
        self,
        *,
        user_id: str,
        entry_id: str,
        expected_version: int,
        nickname: str | _Unset = UNSET,
        last4: str | None | _Unset = UNSET,
        statement_day: int | None | _Unset = UNSET,
        opened_on: date | None | _Unset = UNSET,
        points_balances: dict[str, int] | None | _Unset = UNSET,
        client_event_id: str | None = None,
        now: datetime | None = None,
    ) -> WalletEntry:
        """Owner-scoped compare-and-swap patch of the safe metadata fields.

        Mirrors ``put_planning_session_snapshot``: the ``WHERE`` carries the
        entry id, the asserted owner, **and** the expected version, so a wrong
        owner and a stale version both yield ``rowcount == 0`` instead of an
        overwrite. Never retries and never falls back to a blind write — the
        caller must re-read and resubmit.

        ``id``, ``user_id``, ``card_id`` and ``added_at`` are immutable here.
        Omitted fields are left alone; an explicit ``None`` clears a nullable one.
        """
        if expected_version < 1:
            raise ValueError("expected_version must be >= 1")

        changes: dict[str, object] = {}
        if not isinstance(nickname, _Unset):
            changes["nickname"] = nickname
        if not isinstance(last4, _Unset):
            changes["last4"] = last4
        if not isinstance(statement_day, _Unset):
            changes["statement_day"] = statement_day
        if not isinstance(opened_on, _Unset):
            changes["opened_on"] = opened_on
        if not isinstance(points_balances, _Unset):
            changes["points_balances"] = (
                dict(points_balances) if points_balances is not None else {}
            )

        fingerprint = wallet_event_fingerprint(
            "update",
            entry_id=entry_id,
            expected_version=expected_version,
            fields=dict(changes),
        )

        with Session(self._engine) as session:
            # The replay check precedes the existence and version checks on
            # purpose. A retry of an update that already succeeded arrives with
            # the *original* expected_version, which is now stale, and may even
            # target a row since deleted. Checking staleness first would reject
            # exactly the retry idempotency exists to absorb.
            if client_event_id is not None:
                replayed = self._replay_wallet_event(
                    session,
                    user_id=user_id,
                    client_event_id=client_event_id,
                    fingerprint=fingerprint,
                )
                if replayed is not None:
                    return WalletEntry.model_validate_json(replayed)

            current_row = session.scalar(
                select(WalletEntryRow).where(
                    WalletEntryRow.id == entry_id,
                    WalletEntryRow.user_id == user_id,
                )
            )
            if current_row is None:
                raise WalletEntryNotFoundError(
                    f"no wallet entry {entry_id} for this user"
                )

            current = WalletEntry.model_validate_json(current_row.payload)
            if current.version != expected_version:
                raise StaleWalletEntryError(
                    f"wallet entry {entry_id} is at version {current.version}, "
                    f"not {expected_version}"
                )

            candidate = current.model_copy(
                update={**changes, "version": current.version + 1}
            )
            # model_copy skips validators, so round-trip the JSON to re-validate.
            # This raises *before* any write, so a rejected patch cannot advance
            # the version.
            updated = WalletEntry.model_validate_json(candidate.model_dump_json())

            result = session.execute(
                update(WalletEntryRow)
                .where(
                    WalletEntryRow.id == entry_id,
                    WalletEntryRow.user_id == user_id,
                    WalletEntryRow.version == expected_version,
                )
                .values(payload=updated.model_dump_json(), version=updated.version)
            )
            if result.rowcount != 1:  # type: ignore[attr-defined]
                session.rollback()
                raise StaleWalletEntryError(
                    f"wallet entry {entry_id} was not at version {expected_version} "
                    f"for this user"
                )
            if client_event_id is not None:
                self._record_wallet_event(
                    session,
                    user_id=user_id,
                    client_event_id=client_event_id,
                    fingerprint=fingerprint,
                    operation="update",
                    entry_id=entry_id,
                    result_payload=updated.model_dump_json(),
                    now=now,
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if client_event_id is None:
                    raise
                return WalletEntry.model_validate_json(
                    self._replay_after_race(
                        user_id=user_id,
                        client_event_id=client_event_id,
                        fingerprint=fingerprint,
                    )
                )
        return updated

    def remove_wallet_entry(
        self,
        *,
        user_id: str,
        entry_id: str,
        client_event_id: str | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Owner-scoped delete. Returns whether a row was actually removed.

        Returns ``False`` both when the entry does not exist and when it belongs
        to a different user — the two are deliberately indistinguishable so the
        API cannot be used to probe for another user's entry ids.

        With a ``client_event_id``, a replay returns the *original* outcome: a
        retried successful delete reports ``True`` again rather than the
        ``False`` a genuine second delete would produce.
        """
        fingerprint = wallet_event_fingerprint("delete", entry_id=entry_id)

        with Session(self._engine) as session:
            if client_event_id is not None:
                replayed = self._replay_wallet_event(
                    session,
                    user_id=user_id,
                    client_event_id=client_event_id,
                    fingerprint=fingerprint,
                )
                if replayed is not None:
                    return bool(json.loads(replayed)["removed"])

            result = session.execute(
                delete(WalletEntryRow).where(
                    WalletEntryRow.id == entry_id,
                    WalletEntryRow.user_id == user_id,
                )
            )
            removed = bool(result.rowcount == 1)  # type: ignore[attr-defined]
            if client_event_id is not None:
                self._record_wallet_event(
                    session,
                    user_id=user_id,
                    client_event_id=client_event_id,
                    fingerprint=fingerprint,
                    operation="delete",
                    entry_id=entry_id,
                    result_payload=json.dumps({"removed": removed}),
                    now=now,
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if client_event_id is None:
                    raise
                return bool(
                    json.loads(
                        self._replay_after_race(
                            user_id=user_id,
                            client_event_id=client_event_id,
                            fingerprint=fingerprint,
                        )
                    )["removed"]
                )
        return removed

    def wallet_mutation_events(self, user_id: str) -> list[WalletMutationEvent]:
        """This user's recorded wallet mutations, ordered by ``client_event_id``.

        Ordered by the event id rather than ``created_at`` because that column is
        nullable advisory metadata (this package takes no ambient clock), so it
        cannot provide a total order.
        """
        with Session(self._engine) as session:
            rows = session.scalars(
                select(WalletMutationEventRow).where(
                    WalletMutationEventRow.user_id == user_id
                )
            ).all()
            events = [
                WalletMutationEvent(
                    user_id=r.user_id,
                    client_event_id=r.client_event_id,
                    operation=r.operation,
                    entry_id=r.entry_id,
                    fingerprint=r.fingerprint,
                    result_payload=r.result_payload,
                    created_at=(
                        datetime.fromisoformat(r.created_at)
                        if r.created_at is not None
                        else None
                    ),
                )
                for r in rows
            ]
        return sorted(events, key=lambda e: e.client_event_id)

    def wallet_entries(self, user_id: str) -> list[WalletEntry]:
        """Every card the user holds, ordered by ``(card_id, id)``.

        The order is part of the contract: the ``UserWallet`` projection folds
        these rows, and the optimizer's output must be byte-reproducible.
        """
        with Session(self._engine) as session:
            rows = session.scalars(
                select(WalletEntryRow).where(WalletEntryRow.user_id == user_id)
            ).all()
            entries = [WalletEntry.model_validate_json(r.payload) for r in rows]
        return sorted(entries, key=lambda e: (e.card_id, e.id))

    # -- saved-trip idempotency ---------------------------------------------- #

    @staticmethod
    def _begin_write(session: Session) -> None:
        """Take the accounts write lock up front so check-then-write is atomic.

        SQLite: its file write lock (``BEGIN IMMEDIATE``). PostgreSQL: an advisory lock
        every accounts writer takes, so the same serialisation holds across processes.

        Replay, limit and numbering decisions all read before they write; under
        deferred locking two writers could both pass the same check. Acquiring the
        lock first makes the second writer wait, then see the first one's rows.
        """
        begin_exclusive(session, "tripwise-accounts")

    @staticmethod
    def _replay_trip_event(
        session: Session, *, user_id: str, client_event_id: str, fingerprint: str
    ) -> str | None:
        row = session.get(TripMutationEventRow, (user_id, client_event_id))
        if row is None:
            return None
        if row.fingerprint != fingerprint:
            raise TripIdempotencyConflictError(
                f"client event {client_event_id} was already used for a "
                f"materially different saved-trip request"
            )
        return row.result_payload

    @staticmethod
    def _record_trip_event(
        session: Session,
        *,
        user_id: str,
        client_event_id: str,
        fingerprint: str,
        operation: TripOperation,
        trip_id: str | None,
        result_payload: str,
        now: datetime | None,
    ) -> None:
        session.add(
            TripMutationEventRow(
                user_id=user_id,
                client_event_id=client_event_id,
                fingerprint=fingerprint,
                operation=operation,
                trip_id=trip_id,
                result_payload=result_payload,
                created_at=now.isoformat() if now is not None else None,
            )
        )

    def trip_event_result(
        self, *, user_id: str, client_event_id: str, request_fingerprint: str
    ) -> str | None:
        """The stored outcome of a previously applied event, else ``None``.

        Lets the API recognise an honest retry *before* it applies state checks that
        the original success has since changed (for example "this session is already
        saved"). Raises on a reused id whose fingerprint differs.
        """
        with Session(self._engine) as session:
            return self._replay_trip_event(
                session,
                user_id=user_id,
                client_event_id=_event_key("client", client_event_id),
                fingerprint=request_fingerprint,
            )

    def trip_mutation_events(self, user_id: str) -> list[TripMutationEvent]:
        """This user's recorded saved-trip mutations, ordered by ``client_event_id``."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(TripMutationEventRow).where(TripMutationEventRow.user_id == user_id)
            ).all()
            keyed = [(r, *_split_event_key(r.client_event_id)) for r in rows]
            events = [
                TripMutationEvent(
                    user_id=r.user_id,
                    client_event_id=raw_id,
                    source=source,
                    operation=r.operation,
                    trip_id=r.trip_id,
                    fingerprint=r.fingerprint,
                    result_payload=r.result_payload,
                    created_at=(
                        datetime.fromisoformat(r.created_at)
                        if r.created_at is not None
                        else None
                    ),
                )
                for r, source, raw_id in keyed
            ]
        return sorted(events, key=lambda e: (e.source, e.client_event_id))

    @staticmethod
    def _check_report_size(report_json: str) -> None:
        if len(report_json.encode("utf-8")) > MAX_REPORT_BYTES:
            raise ReportTooLargeError(
                f"report exceeds the {MAX_REPORT_BYTES}-byte storage limit"
            )

    # -- saved trips (append-only) ------------------------------------------ #

    def save_trip(
        self,
        *,
        user_id: str,
        title: str,
        origin_city: str,
        destination_city: str,
        start_date: date,
        end_date: date,
        raw_request: str,
        trip_spec_json: str,
        now: datetime,
        trip_id: str | None = None,
    ) -> SavedTrip:
        trip = SavedTrip(
            id=trip_id or uuid4().hex,
            user_id=user_id,
            title=title,
            origin_city=origin_city,
            destination_city=destination_city,
            start_date=start_date,
            end_date=end_date,
            raw_request=raw_request,
            trip_spec_json=trip_spec_json,
            created_at=now,
        )
        with Session(self._engine) as session:
            self._require_user(session, user_id)
            session.add(
                SavedTripRow(
                    id=trip.id,
                    user_id=trip.user_id,
                    created_at=trip.created_at.isoformat(),
                    payload=trip.model_dump_json(),
                )
            )
            session.commit()
        return trip

    def save_trip_with_revision(
        self,
        *,
        user_id: str,
        title: str,
        origin_city: str,
        destination_city: str,
        start_date: date,
        end_date: date,
        raw_request: str,
        trip_spec_json: str,
        trace_id: str,
        report_json: str,
        now: datetime,
        trip_id: str | None = None,
        attach_session: PlanningSessionSnapshot | None = None,
        expected_session_version: int | None = None,
        post_plan_session_id: str | None = None,
        expected_post_plan_workspace_version: int | None = None,
        source_result_id: str | None = None,
        client_event_id: str | None = None,
        request_fingerprint: str | None = None,
    ) -> SavedTripResult:
        """Create a trip and its first revision, atomically and idempotently.

        One transaction covers the replay check, the size and count limits, the
        trip, revision 1, the optional compare-and-swap attach of the originating
        planning session, and the idempotency record. If the session was advanced by
        someone else the whole save rolls back, so a lost race never leaves a trip
        the session does not point at.
        """
        fingerprint = request_fingerprint or trip_event_fingerprint(
            "save",
            fields={
                "title": title,
                "origin_city": origin_city,
                "destination_city": destination_city,
                "start_date": start_date,
                "end_date": end_date,
                "raw_request": raw_request,
                "trip_spec_json": trip_spec_json,
                "report_sha256": hashlib.sha256(report_json.encode("utf-8")).hexdigest(),
            },
        )
        event_key = _resolve_event_key(client_event_id, None)
        trip = SavedTrip(
            id=trip_id or uuid4().hex,
            user_id=user_id,
            title=title,
            origin_city=origin_city,
            destination_city=destination_city,
            start_date=start_date,
            end_date=end_date,
            raw_request=raw_request,
            trip_spec_json=trip_spec_json,
            created_at=now,
        )
        revision = TripRevision(
            id=uuid4().hex,
            trip_id=trip.id,
            revision=1,
            trace_id=trace_id,
            report_json=report_json,
            created_at=now,
        )
        if attach_session is not None:
            if (
                expected_session_version is None
                or attach_session.user_id != user_id
                or attach_session.saved_trip_id != trip.id
                or attach_session.version != expected_session_version + 1
            ):
                raise ValueError("attach_session must point at the new trip and advance by one")
        result_payload = json.dumps(
            {
                "trip": json.loads(trip.model_dump_json()),
                "revision": json.loads(revision.model_dump_json()),
            }
        )

        def replayed(payload: str) -> SavedTripResult:
            data = json.loads(payload)
            return SavedTripResult(
                trip=SavedTrip.model_validate(data["trip"]),
                revision=TripRevision.model_validate(data["revision"]),
            )

        with Session(self._engine) as session:
            self._begin_write(session)
            if event_key is not None:
                prior = self._replay_trip_event(
                    session,
                    user_id=user_id,
                    client_event_id=event_key,
                    fingerprint=fingerprint,
                )
                if prior is not None:
                    return replayed(prior)
            self._check_report_size(report_json)
            self._require_user(session, user_id)
            if post_plan_session_id is not None:
                workspace_row = session.get(PostPlanWorkspaceRow, post_plan_session_id)
                if (
                    workspace_row is None
                    or workspace_row.user_id != user_id
                    or expected_post_plan_workspace_version is None
                    or source_result_id is None
                    or workspace_row.version != expected_post_plan_workspace_version
                    or workspace_row.current_result_id != source_result_id
                ):
                    raise StalePostPlanWorkspaceError(
                        "the selected post-plan result changed",
                        current_version=workspace_row.version if workspace_row else -1,
                    )
            held = session.scalar(
                select(func.count())
                .select_from(SavedTripRow)
                .where(SavedTripRow.user_id == user_id)
            )
            if int(held or 0) >= MAX_SAVED_TRIPS:
                raise TripLimitReachedError(
                    f"at most {MAX_SAVED_TRIPS} saved trips are kept per user"
                )
            if attach_session is not None:
                outcome = session.execute(
                    update(PlanningSessionRow)
                    .where(
                        PlanningSessionRow.id == attach_session.id,
                        PlanningSessionRow.user_id == user_id,
                        PlanningSessionRow.version == expected_session_version,
                    )
                    .values(
                        status=attach_session.status,
                        version=attach_session.version,
                        updated_at=attach_session.updated_at.isoformat(),
                        expires_at=attach_session.expires_at.isoformat(),
                        saved_trip_id=attach_session.saved_trip_id,
                        payload=attach_session.model_dump_json(),
                    )
                )
                if outcome.rowcount != 1:  # type: ignore[attr-defined]
                    raise StalePlanningSessionError(
                        f"planning session {attach_session.id} was not at version "
                        f"{expected_session_version} for this user"
                    )
            session.add(
                SavedTripRow(
                    id=trip.id,
                    user_id=trip.user_id,
                    created_at=trip.created_at.isoformat(),
                    payload=trip.model_dump_json(),
                )
            )
            session.add(
                TripRevisionRow(
                    id=revision.id,
                    trip_id=revision.trip_id,
                    revision=revision.revision,
                    payload=revision.model_dump_json(),
                )
            )
            if event_key is not None:
                self._record_trip_event(
                    session,
                    user_id=user_id,
                    client_event_id=event_key,
                    fingerprint=fingerprint,
                    operation="save",
                    trip_id=trip.id,
                    result_payload=result_payload,
                    now=now,
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if event_key is None:
                    raise
                with Session(self._engine) as again:
                    prior = self._replay_trip_event(
                        again,
                        user_id=user_id,
                        client_event_id=event_key,
                        fingerprint=fingerprint,
                    )
                if prior is None:
                    raise
                return replayed(prior)
        return SavedTripResult(trip=trip, revision=revision)

    def get_trip(self, user_id: str, trip_id: str) -> SavedTrip:
        """One trip, scoped to its owner. Wrong owner reads as missing."""
        with Session(self._engine) as session:
            row = self._owned_trip_row(session, user_id, trip_id)
            return SavedTrip.model_validate_json(row.payload)

    @staticmethod
    def _owned_trip_row(session: Session, user_id: str, trip_id: str) -> SavedTripRow:
        row = session.scalar(
            select(SavedTripRow).where(
                SavedTripRow.id == trip_id, SavedTripRow.user_id == user_id
            )
        )
        if row is None:
            raise UnknownTripError(f"no saved trip {trip_id} for this user")
        return row

    @staticmethod
    def _highest_revision(session: Session, trip_id: str) -> int:
        highest = session.scalar(
            select(func.max(TripRevisionRow.revision)).where(
                TripRevisionRow.trip_id == trip_id
            )
        )
        return int(highest or 0)

    def add_revision(
        self,
        *,
        user_id: str,
        trip_id: str,
        trace_id: str,
        report_json: str,
        now: datetime,
        revision_id: str | None = None,
        client_event_id: str | None = None,
        system_event_id: str | None = None,
        post_plan_session_id: str | None = None,
        expected_post_plan_workspace_version: int | None = None,
        source_result_id: str | None = None,
        request_fingerprint: str | None = None,
        operation: Literal["append_revision", "rerun_complete"] = "append_revision",
    ) -> TripRevision:
        """Append a computed result to a trip this user owns. Never mutates one.

        Saved trips are immutable: re-running a trip produces revision N+1 so the
        provenance and ``last_verified`` values of every earlier run survive intact.

        Everything happens in one ``BEGIN IMMEDIATE`` transaction, in this order:
        replay, size, ownership, revision limit, numbering, insert. Replay comes
        first so a retried append that already succeeded is never rejected by the
        limit it consumed. A second writer waits for the lock instead of computing
        the same ``max + 1``; the unique ``(trip_id, revision)`` index is the
        backstop, retried once and then surfaced as a typed error — a raw driver
        exception never leaves the store.
        """
        fingerprint = request_fingerprint or trip_event_fingerprint(
            operation,
            trip_id=trip_id,
            fields={
                "trace_id": trace_id,
                "report_sha256": hashlib.sha256(report_json.encode("utf-8")).hexdigest(),
            },
        )
        event_key = _resolve_event_key(client_event_id, system_event_id)
        for _attempt in range(2):
            with Session(self._engine) as session:
                self._begin_write(session)
                if event_key is not None:
                    prior = self._replay_trip_event(
                        session,
                        user_id=user_id,
                        client_event_id=event_key,
                        fingerprint=fingerprint,
                    )
                    if prior is not None:
                        return TripRevision.model_validate_json(prior)
                self._check_report_size(report_json)
                self._owned_trip_row(session, user_id, trip_id)
                if post_plan_session_id is not None:
                    workspace_row = session.get(PostPlanWorkspaceRow, post_plan_session_id)
                    if (
                        workspace_row is None
                        or workspace_row.user_id != user_id
                        or expected_post_plan_workspace_version is None
                        or source_result_id is None
                        or workspace_row.version != expected_post_plan_workspace_version
                        or workspace_row.current_result_id != source_result_id
                    ):
                        raise StalePostPlanWorkspaceError(
                            "the selected post-plan result changed",
                            current_version=workspace_row.version if workspace_row else -1,
                        )
                held = session.scalar(
                    select(func.count())
                    .select_from(TripRevisionRow)
                    .where(TripRevisionRow.trip_id == trip_id)
                )
                if int(held or 0) >= MAX_REVISIONS_PER_TRIP:
                    raise RevisionLimitReachedError(
                        f"at most {MAX_REVISIONS_PER_TRIP} revisions are kept per trip"
                    )
                revision = TripRevision(
                    id=revision_id or uuid4().hex,
                    trip_id=trip_id,
                    revision=self._highest_revision(session, trip_id) + 1,
                    trace_id=trace_id,
                    report_json=report_json,
                    created_at=now,
                )
                session.add(
                    TripRevisionRow(
                        id=revision.id,
                        trip_id=revision.trip_id,
                        revision=revision.revision,
                        payload=revision.model_dump_json(),
                    )
                )
                if event_key is not None:
                    self._record_trip_event(
                        session,
                        user_id=user_id,
                        client_event_id=event_key,
                        fingerprint=fingerprint,
                        operation=operation,
                        trip_id=trip_id,
                        result_payload=revision.model_dump_json(),
                        now=now,
                    )
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    if event_key is not None:
                        with Session(self._engine) as again:
                            prior = self._replay_trip_event(
                                again,
                                user_id=user_id,
                                client_event_id=event_key,
                                fingerprint=fingerprint,
                            )
                        if prior is not None:
                            return TripRevision.model_validate_json(prior)
                    continue
            return revision
        raise TripRevisionConflictError(
            f"could not allocate a revision number for trip {trip_id}"
        )

    def _revision_metas(
        self, session: Session, trip_ids: list[str]
    ) -> dict[str, list[RevisionMeta]]:
        """Revision metadata for several trips without materialising any report.

        A revision row's payload embeds the whole report (up to 2 MiB), so a list
        view that parsed payloads would read every report a user has ever saved.
        ``json_get`` pulls just the small fields inside the database.
        """
        if not trip_ids:
            return {}
        report = json_get(TripRevisionRow.payload, "$.report_json", as_text=True)
        rows = session.execute(
            select(
                TripRevisionRow.trip_id,
                TripRevisionRow.revision,
                json_get(TripRevisionRow.payload, "$.trace_id"),
                json_get(TripRevisionRow.payload, "$.schema_version"),
                json_get(TripRevisionRow.payload, "$.created_at"),
                json_get(report, _COST_PATH),
                json_get(report, _GROSS_PATH),
                json_get(report, _CURRENCY_PATH),
            ).where(TripRevisionRow.trip_id.in_(trip_ids))
        ).all()
        grouped: dict[str, list[RevisionMeta]] = {trip_id: [] for trip_id in trip_ids}
        for trip_id, number, trace_id, schema_version, created_at, cost, gross, currency in rows:
            effective_cost_minor, home_currency = _checked_cost(cost, gross, currency)
            grouped[trip_id].append(
                RevisionMeta(
                    revision=int(number),
                    trace_id=str(trace_id),
                    schema_version=str(schema_version),
                    created_at=datetime.fromisoformat(str(created_at)),
                    effective_cost_minor=effective_cost_minor,
                    currency=home_currency,
                )
            )
        for metas in grouped.values():
            metas.sort(key=lambda m: m.revision)
        return grouped

    def trip_overviews(self, user_id: str) -> list[TripOverview]:
        """Every trip this user saved with revision metadata, newest trip first."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(SavedTripRow).where(SavedTripRow.user_id == user_id)
            ).all()
            trips = sorted(
                (SavedTrip.model_validate_json(r.payload) for r in rows),
                key=lambda t: (t.created_at, t.id),
                reverse=True,
            )
            metas = self._revision_metas(session, [t.id for t in trips])
        return [TripOverview(trip=t, revisions=metas[t.id]) for t in trips]

    def trip_overview(self, user_id: str, trip_id: str) -> TripOverview:
        """One trip this user owns with revision metadata. Wrong owner reads as missing."""
        with Session(self._engine) as session:
            row = self._owned_trip_row(session, user_id, trip_id)
            trip = SavedTrip.model_validate_json(row.payload)
            metas = self._revision_metas(session, [trip_id])
        return TripOverview(trip=trip, revisions=metas[trip_id])

    def get_revision(self, user_id: str, trip_id: str, revision: int) -> TripRevision:
        """One stored revision, verbatim. Ownership is proven before the row is read."""
        with Session(self._engine) as session:
            self._owned_trip_row(session, user_id, trip_id)
            row = session.scalar(
                select(TripRevisionRow).where(
                    TripRevisionRow.trip_id == trip_id,
                    TripRevisionRow.revision == revision,
                )
            )
            if row is None:
                raise UnknownRevisionError(f"no revision {revision} of trip {trip_id}")
            return TripRevision.model_validate_json(row.payload)

    def checklist_ticks(self, user_id: str, trip_id: str, revision: int) -> list[int]:
        """The ticked steps of one saved version this user owns, in order."""
        with Session(self._engine) as session:
            self._owned_trip_row(session, user_id, trip_id)
            row = session.get(ChecklistTicksRow, (trip_id, revision))
            if row is not None:
                return ChecklistTicks.model_validate_json(row.payload).done
            exists = session.scalar(
                select(TripRevisionRow.id).where(
                    TripRevisionRow.trip_id == trip_id, TripRevisionRow.revision == revision
                )
            )
            if exists is None:
                raise UnknownRevisionError(f"no revision {revision} of trip {trip_id}")
            return []

    def set_checklist_ticks(
        self, user_id: str, trip_id: str, revision: int, done: Iterable[int], *, now: datetime
    ) -> list[int]:
        """Replace the ticked steps of one saved version. The saved plan is not touched."""
        with Session(self._engine) as session:
            self._begin_write(session)
            self._owned_trip_row(session, user_id, trip_id)
            stored = session.scalar(
                select(TripRevisionRow.payload).where(
                    TripRevisionRow.trip_id == trip_id, TripRevisionRow.revision == revision
                )
            )
            if stored is None:
                raise UnknownRevisionError(f"no revision {revision} of trip {trip_id}")
            report = json.loads(TripRevision.model_validate_json(stored).report_json)
            steps = report.get("booking_checklist")
            count = len(steps) if isinstance(steps, list) else 0
            ticked = sorted(set(done))
            if ticked and not 0 <= ticked[0] <= ticked[-1] < count:
                raise ValueError("a ticked step is not on this version's checklist")
            ticks = ChecklistTicks(trip_id=trip_id, revision=revision, done=ticked, updated_at=now)
            session.merge(
                ChecklistTicksRow(
                    trip_id=trip_id,
                    revision=revision,
                    user_id=user_id,
                    payload=ticks.model_dump_json(),
                )
            )
            session.commit()
        return ticked

    def _export_checklist_ticks(self, user_id: str) -> list[ChecklistTicks]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(ChecklistTicksRow)
                .where(ChecklistTicksRow.user_id == user_id)
                .order_by(ChecklistTicksRow.trip_id, ChecklistTicksRow.revision)
            ).all()
            return [ChecklistTicks.model_validate_json(row.payload) for row in rows]

    def trips(self, user_id: str) -> list[SavedTrip]:
        """Every saved trip for a user, ordered by ``(created_at, id)``."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(SavedTripRow).where(SavedTripRow.user_id == user_id)
            ).all()
            trips = [SavedTrip.model_validate_json(r.payload) for r in rows]
        return sorted(trips, key=lambda t: (t.created_at, t.id))

    def revisions(self, user_id: str, trip_id: str) -> list[TripRevision]:
        """Every revision of a trip this user owns, oldest first."""
        with Session(self._engine) as session:
            self._owned_trip_row(session, user_id, trip_id)
        return self._revisions_of_trip(trip_id)

    def _revisions_of_trip(self, trip_id: str) -> list[TripRevision]:
        """Unscoped read. Internal: callers must already have proved ownership."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(TripRevisionRow).where(TripRevisionRow.trip_id == trip_id)
            ).all()
            revisions = [TripRevision.model_validate_json(r.payload) for r in rows]
        return sorted(revisions, key=lambda r: r.revision)

    def latest_revision(self, user_id: str, trip_id: str) -> TripRevision | None:
        stored = self.revisions(user_id, trip_id)
        return stored[-1] if stored else None

    def delete_trip(
        self,
        user_id: str,
        trip_id: str,
        *,
        client_event_id: str | None = None,
        request_fingerprint: str | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Hard-delete one trip and its revisions. ``False`` if not this user's.

        With a ``client_event_id`` a replay returns the *original* outcome, so a
        retried successful delete reports ``True`` again rather than the ``False`` a
        genuine second delete would produce.
        """
        fingerprint = request_fingerprint or trip_event_fingerprint("delete", trip_id=trip_id)
        event_key = _resolve_event_key(client_event_id, None)
        with Session(self._engine) as session:
            self._begin_write(session)
            if event_key is not None:
                prior = self._replay_trip_event(
                    session,
                    user_id=user_id,
                    client_event_id=event_key,
                    fingerprint=fingerprint,
                )
                if prior is not None:
                    return bool(json.loads(prior)["removed"])
            owned = session.scalar(
                select(SavedTripRow.id).where(
                    SavedTripRow.id == trip_id, SavedTripRow.user_id == user_id
                )
            )
            removed = owned is not None
            if removed:
                session.execute(
                    delete(TripRevisionRow).where(TripRevisionRow.trip_id == trip_id)
                )
                session.execute(
                    delete(ChecklistTicksRow).where(ChecklistTicksRow.trip_id == trip_id)
                )
                # The trip's own save/append/rerun outcomes carry its report, so
                # they go with it. Delete events are kept (trip_id is already NULL)
                # so a retried DELETE can still replay as "removed".
                session.execute(
                    delete(TripMutationEventRow).where(
                        TripMutationEventRow.user_id == user_id,
                        TripMutationEventRow.trip_id == trip_id,
                    )
                )
                # A planning session attached to the trip is retained only *with*
                # the trip (its expiry exemption); it dies with it.
                attached = list(
                    session.scalars(
                        select(PlanningSessionRow.id).where(
                            PlanningSessionRow.user_id == user_id,
                            PlanningSessionRow.saved_trip_id == trip_id,
                        )
                    )
                )
                self._delete_post_plan_rows(session, user_id=None, session_ids=attached)
                session.execute(
                    delete(PlanningJobRow).where(
                        PlanningJobRow.user_id == user_id,
                        (PlanningJobRow.trip_id == trip_id)
                        | PlanningJobRow.session_id.in_(attached),
                    )
                )
                session.execute(
                    delete(PlanningSessionRow).where(
                        PlanningSessionRow.user_id == user_id,
                        PlanningSessionRow.saved_trip_id == trip_id,
                    )
                )
                session.execute(
                    delete(SavedTripRow).where(
                        SavedTripRow.id == trip_id, SavedTripRow.user_id == user_id
                    )
                )
            if event_key is not None:
                self._record_trip_event(
                    session,
                    user_id=user_id,
                    client_event_id=event_key,
                    fingerprint=fingerprint,
                    operation="delete",
                    trip_id=None,
                    result_payload=json.dumps({"removed": removed}),
                    now=now,
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if event_key is None:
                    raise
                with Session(self._engine) as again:
                    prior = self._replay_trip_event(
                        again,
                        user_id=user_id,
                        client_event_id=event_key,
                        fingerprint=fingerprint,
                    )
                if prior is None:
                    raise
                return bool(json.loads(prior)["removed"])
        return removed

    # -- post-plan workspace (CP4) -------------------------------------------- #
    #
    # Every method here runs in one BEGIN IMMEDIATE transaction, checks idempotent
    # replay before any version or quota check, and never inserts when a parent row is
    # missing: a late completion can therefore neither overwrite newer state nor
    # recreate data that was deleted while it ran.

    @staticmethod
    def _workspace_row(
        session: Session, user_id: str, session_id: str
    ) -> PostPlanWorkspaceRow:
        row = session.get(PostPlanWorkspaceRow, session_id)
        if row is None or row.user_id != user_id:
            raise PostPlanWorkspaceNotFoundError("no post-plan workspace for this session")
        return row

    @staticmethod
    def _operation_key(operation: PostPlanOperation) -> str:
        return _event_key(operation.event_source, operation.event_id)

    @staticmethod
    def _store_operation(row: PostPlanOperationRow, operation: PostPlanOperation) -> None:
        row.status = operation.status
        row.proposal_id = operation.proposal_id
        row.decision = operation.decision
        row.action_kind = operation.action_kind
        row.interpreter_calls = operation.interpreter_calls
        row.planner_calls = operation.planner_calls
        row.provider_calls = operation.provider_calls
        row.payload = operation.model_dump_json()

    @staticmethod
    def _new_operation_row(operation: PostPlanOperation) -> PostPlanOperationRow:
        row = PostPlanOperationRow(
            user_id=operation.user_id,
            event_key=_event_key(operation.event_source, operation.event_id),
            operation_id=operation.operation_id,
            session_id=operation.session_id,
            kind=operation.kind,
            status=operation.status,
            proposal_id=operation.proposal_id,
            decision=operation.decision,
            action_kind=operation.action_kind,
            interpreter_calls=operation.interpreter_calls,
            planner_calls=operation.planner_calls,
            provider_calls=operation.provider_calls,
            payload=operation.model_dump_json(),
        )
        return row

    def get_post_plan_workspace(
        self, *, user_id: str, session_id: str
    ) -> PostPlanWorkspaceSnapshot | None:
        with Session(self._engine) as session:
            row = session.get(PostPlanWorkspaceRow, session_id)
            if row is None or row.user_id != user_id:
                return None
            return PostPlanWorkspaceSnapshot.model_validate_json(row.payload)

    def get_post_plan_result(
        self, *, user_id: str, session_id: str, result_id: str
    ) -> PostPlanResult | None:
        """One accepted report, only if it belongs to this user's session."""
        with Session(self._engine) as session:
            row = session.get(PostPlanResultRow, result_id)
            if row is None or row.user_id != user_id or row.session_id != session_id:
                return None
            return PostPlanResult.model_validate_json(row.payload)

    def get_post_plan_operation(
        self,
        *,
        user_id: str,
        event_id: str,
        event_source: Literal["client", "system"] = "client",
    ) -> PostPlanOperation | None:
        with Session(self._engine) as session:
            row = session.get(PostPlanOperationRow, (user_id, _event_key(event_source, event_id)))
            return None if row is None else PostPlanOperation.model_validate_json(row.payload)

    def get_post_plan_operation_by_id(
        self, *, user_id: str, session_id: str, operation_id: str
    ) -> PostPlanOperation | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(PostPlanOperationRow).where(
                    PostPlanOperationRow.operation_id == operation_id,
                    PostPlanOperationRow.user_id == user_id,
                    PostPlanOperationRow.session_id == session_id,
                )
            )
            return None if row is None else PostPlanOperation.model_validate_json(row.payload)

    def post_plan_operations(self, *, user_id: str, session_id: str) -> list[PostPlanOperation]:
        """This session's operations, oldest first."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(PostPlanOperationRow).where(
                    PostPlanOperationRow.user_id == user_id,
                    PostPlanOperationRow.session_id == session_id,
                )
            ).all()
            operations = [PostPlanOperation.model_validate_json(r.payload) for r in rows]
        return sorted(operations, key=lambda o: (o.created_at, o.operation_id))

    def create_post_plan_workspace(
        self,
        *,
        workspace: PostPlanWorkspaceSnapshot,
        result: PostPlanResult,
        operation: PostPlanOperation,
    ) -> tuple[PostPlanWorkspaceSnapshot, bool]:
        """Create a session's workspace with its first accepted result, exactly once.

        Returns ``(workspace, created)``. A replayed event, or a second initialisation
        of a session that already has a workspace, returns the existing one untouched.
        """
        user_id, session_id = workspace.user_id, workspace.session_id
        if not (
            result.user_id == user_id == operation.user_id
            and result.session_id == session_id == operation.session_id
            and workspace.current_result_id == result.result_id
            and operation.kind == "initialize"
        ):
            raise ValueError("workspace, first result and initialise operation must agree")
        self._check_report_size(result.report_json)
        with Session(self._engine) as session:
            self._begin_write(session)
            prior = session.get(PostPlanOperationRow, (user_id, self._operation_key(operation)))
            if prior is not None:
                if PostPlanOperation.model_validate_json(prior.payload).fingerprint != (
                    operation.fingerprint
                ):
                    raise PostPlanOperationConflictError(
                        f"event {operation.event_id} was already used for a different request"
                    )
                existing = self._workspace_row(session, user_id, session_id)
                return PostPlanWorkspaceSnapshot.model_validate_json(existing.payload), False
            current = session.get(PostPlanWorkspaceRow, session_id)
            if current is not None:
                if current.user_id != user_id:
                    raise UnknownPlanningSessionError(f"no planning session {session_id}")
                return PostPlanWorkspaceSnapshot.model_validate_json(current.payload), False
            self._require_user(session, user_id)
            owner = session.get(PlanningSessionRow, session_id)
            if owner is None or owner.user_id != user_id:
                raise UnknownPlanningSessionError(f"no planning session {session_id}")
            session.add(
                PostPlanResultRow(
                    result_id=result.result_id,
                    user_id=user_id,
                    session_id=session_id,
                    report_sha256=result.report_sha256,
                    payload=result.model_dump_json(),
                )
            )
            session.add(
                PostPlanWorkspaceRow(
                    session_id=session_id,
                    user_id=user_id,
                    version=workspace.version,
                    current_result_id=workspace.current_result_id,
                    expires_at=workspace.expires_at.isoformat(),
                    saved_trip_id=workspace.saved_trip_id,
                    payload=workspace.model_dump_json(),
                )
            )
            first = operation.model_copy(
                update={"status": "complete", "result_id": result.result_id}
            )
            session.add(self._new_operation_row(first))
            session.commit()
        return workspace, True

    def reserve_post_plan_operation(
        self,
        *,
        user_id: str,
        session_id: str,
        operation: PostPlanOperation,
        expected_workspace_version: int,
        expected_session_version: int,
    ) -> PostPlanOperation:
        """Reserve an operation (and its call budget) before anything is dispatched.

        In one write transaction: replay an identical earlier request (before any stale
        check), verify the workspace and session versions, refuse a second concurrent
        operation, enforce the per-session budgets, record the single terminal decision
        on the proposal an approve/reject targets, and advance the workspace version.
        """
        if operation.user_id != user_id or operation.session_id != session_id:
            raise ValueError("operation identity does not match the request")
        if operation.status != "reserved":
            raise ValueError("only a reserved operation can be reserved")
        with Session(self._engine) as session:
            self._begin_write(session)
            prior = session.get(PostPlanOperationRow, (user_id, self._operation_key(operation)))
            if prior is not None:
                stored = PostPlanOperation.model_validate_json(prior.payload)
                if stored.fingerprint != operation.fingerprint:
                    raise PostPlanOperationConflictError(
                        f"event {operation.event_id} was already used for a different request"
                    )
                return stored
            workspace_row = self._workspace_row(session, user_id, session_id)
            if workspace_row.version != expected_workspace_version:
                raise StalePostPlanWorkspaceError(
                    f"workspace is at version {workspace_row.version}, not "
                    f"{expected_workspace_version}",
                    current_version=workspace_row.version,
                )
            owner = session.get(PlanningSessionRow, session_id)
            if owner is None or owner.user_id != user_id:
                raise UnknownPlanningSessionError(f"no planning session {session_id}")
            if owner.version != expected_session_version:
                raise StalePlanningSessionError(
                    f"planning session {session_id} is at version {owner.version}, not "
                    f"{expected_session_version}"
                )
            running = session.scalar(
                select(func.count())
                .select_from(PostPlanOperationRow)
                .where(
                    PostPlanOperationRow.user_id == user_id,
                    PostPlanOperationRow.session_id == session_id,
                    PostPlanOperationRow.status == "reserved",
                )
            )
            if int(running or 0) > 0:
                raise PostPlanOperationInProgressError(
                    "another operation on this workspace is still running"
                )
            self._enforce_post_plan_budgets(session, user_id, session_id, operation)
            if operation.kind in {"approve", "reject"}:
                self._claim_proposal(session, user_id, session_id, operation, workspace_row)
            snapshot = PostPlanWorkspaceSnapshot.model_validate_json(workspace_row.payload)
            advanced = snapshot.model_copy(
                update={"version": snapshot.version + 1, "updated_at": operation.created_at}
            )
            workspace_row.version = advanced.version
            workspace_row.payload = advanced.model_dump_json()
            reserved = operation.model_copy(
                update={
                    "reserved_workspace_version": advanced.version,
                    "expected_workspace_version": expected_workspace_version,
                    "expected_session_version": expected_session_version,
                    "base_result_id": operation.base_result_id or snapshot.current_result_id,
                }
            )
            session.add(self._new_operation_row(reserved))
            session.commit()
        return reserved

    @staticmethod
    def _enforce_post_plan_budgets(
        session: Session, user_id: str, session_id: str, operation: PostPlanOperation
    ) -> None:
        scope = (
            PostPlanOperationRow.user_id == user_id,
            PostPlanOperationRow.session_id == session_id,
        )
        records = int(
            session.scalar(select(func.count()).select_from(PostPlanOperationRow).where(*scope))
            or 0
        )
        if records >= MAX_POST_PLAN_RECORDS_PER_SESSION:
            raise PostPlanQuotaError("records", "this session has reached its post-plan record cap")
        if operation.interpreter_calls:
            used = int(
                session.scalar(
                    select(
                        func.coalesce(func.sum(PostPlanOperationRow.interpreter_calls), 0)
                    ).where(*scope)
                )
                or 0
            )
            if used + operation.interpreter_calls > MAX_INTERPRETER_CALLS_PER_SESSION:
                raise PostPlanQuotaError(
                    "interpreter_calls", "this session has used its interpretation budget"
                )
        if operation.kind == "approve" and operation.action_kind == "scoped_itinerary_replan":
            replans = int(
                session.scalar(
                    select(func.count())
                    .select_from(PostPlanOperationRow)
                    .where(
                        *scope,
                        PostPlanOperationRow.kind == "approve",
                        PostPlanOperationRow.action_kind == "scoped_itinerary_replan",
                    )
                )
                or 0
            )
            if replans >= MAX_SCOPED_REPLANS_PER_SESSION:
                raise PostPlanQuotaError(
                    "scoped_replans", "this session has used its scoped-replan budget"
                )

    @staticmethod
    def _claim_proposal(
        session: Session,
        user_id: str,
        session_id: str,
        operation: PostPlanOperation,
        workspace_row: PostPlanWorkspaceRow,
    ) -> None:
        """Record the proposal's single terminal decision (approve or reject), atomically."""
        proposal_row = session.scalar(
            select(PostPlanOperationRow).where(
                PostPlanOperationRow.operation_id == operation.proposal_id,
                PostPlanOperationRow.user_id == user_id,
                PostPlanOperationRow.session_id == session_id,
                PostPlanOperationRow.kind == "propose",
            )
        )
        if proposal_row is None:
            raise PostPlanProposalStateError("no such proposal")
        proposal = PostPlanOperation.model_validate_json(proposal_row.payload)
        if proposal.status != "complete" or proposal.decision != "pending":
            raise PostPlanProposalStateError("this proposal has already been decided")
        if proposal.base_result_id != workspace_row.current_result_id:
            raise StalePostPlanBaseError("the plan changed since this proposal was made")
        decision: Literal["approved", "rejected"] = (
            "approved" if operation.kind == "approve" else "rejected"
        )
        decided = proposal.model_copy(update={"decision": decision})
        proposal_row.decision = decision
        proposal_row.payload = decided.model_dump_json()

    def commit_post_plan_operation(
        self,
        *,
        user_id: str,
        session_id: str,
        event_id: str,
        event_source: Literal["client", "system"] = "client",
        fingerprint: str,
        expected_workspace_version: int,
        workspace: PostPlanWorkspaceSnapshot,
        session: PlanningSessionSnapshot,
        report_json: str | None,
        outcome_json: str = "{}",
        updated_at: datetime | None = None,
        profile_update: TravelPreferenceProfile | None = None,
        profile_section: str | None = None,
        profile_base_fingerprint: str | None = None,
    ) -> PostPlanOperation:
        """Complete a reserved operation: workspace, session, result and outcome, atomically.

        ``expected_workspace_version`` is the version the reservation returned. If anything
        else has happened to the workspace since (a recovery marking it interrupted, a
        deletion, another writer) the commit fails and writes nothing, so a late
        completion can never replace newer state. A duplicate completion of an already
        complete operation returns it unchanged.
        """
        key = _event_key(event_source, event_id)
        with Session(self._engine) as db:
            self._begin_write(db)
            operation_row = db.get(PostPlanOperationRow, (user_id, key))
            if operation_row is None or operation_row.session_id != session_id:
                raise PostPlanOperationNotReservedError("no such operation")
            operation = PostPlanOperation.model_validate_json(operation_row.payload)
            if operation.fingerprint != fingerprint:
                raise PostPlanOperationConflictError(
                    f"event {event_id} was already used for a different request"
                )
            if operation.status == "complete":
                return operation
            if operation.status != "reserved":
                raise PostPlanOperationNotReservedError(
                    f"the operation is {operation.status}; a late completion cannot apply"
                )
            workspace_row = self._workspace_row(db, user_id, session_id)
            if (
                workspace_row.version != expected_workspace_version
                or operation.reserved_workspace_version != expected_workspace_version
            ):
                raise StalePostPlanWorkspaceError(
                    "the workspace changed while this operation ran",
                    current_version=workspace_row.version,
                )
            if (
                session.user_id != user_id
                or session.id != session_id
                or workspace.user_id != user_id
                or workspace.session_id != session_id
                or session.version != operation.expected_session_version + 1
            ):
                raise ValueError(
                    "commit identity or session version does not match the reservation"
                )
            if profile_update is not None:
                if profile_section is None or profile_base_fingerprint is None:
                    raise ValueError("profile section and base fingerprint are required")
                profile_row = db.get(TravelPreferenceRow, user_id)
                current_profile = (
                    TravelPreferenceProfile.model_validate_json(profile_row.payload)
                    if profile_row is not None
                    else TravelPreferenceProfile(
                        user_id=user_id, updated_at=profile_update.updated_at
                    )
                )
                current_section = getattr(current_profile, profile_section)
                current_fingerprint = hashlib.sha256(
                    json.dumps(
                        current_section.model_dump(mode="json"),
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                ).hexdigest()
                if current_fingerprint != profile_base_fingerprint:
                    raise StaleProfileSectionError(
                        "the approved preference section changed while this action was pending"
                    )
                if profile_update.user_id != user_id:
                    raise ValueError("profile owner does not match operation owner")
                if profile_row is None:
                    db.add(
                        TravelPreferenceRow(
                            user_id=user_id, payload=profile_update.model_dump_json()
                        )
                    )
                else:
                    profile_row.payload = profile_update.model_dump_json()
            outcome = db.execute(
                update(PlanningSessionRow)
                .where(
                    PlanningSessionRow.id == session_id,
                    PlanningSessionRow.user_id == user_id,
                    PlanningSessionRow.version == operation.expected_session_version,
                )
                .values(
                    status=session.status,
                    version=session.version,
                    updated_at=session.updated_at.isoformat(),
                    expires_at=session.expires_at.isoformat(),
                    saved_trip_id=session.saved_trip_id,
                    payload=session.model_dump_json(),
                )
            )
            if outcome.rowcount != 1:  # type: ignore[attr-defined]
                raise StalePlanningSessionError(
                    f"planning session {session_id} changed while this operation ran"
                )
            result_id = workspace_row.current_result_id
            if report_json is not None:
                self._check_report_size(report_json)
                result_id = workspace.current_result_id
                if result_id == workspace_row.current_result_id:
                    raise ValueError("a new report needs a new result id")
                db.add(
                    PostPlanResultRow(
                        result_id=result_id,
                        user_id=user_id,
                        session_id=session_id,
                        report_sha256=hashlib.sha256(report_json.encode("utf-8")).hexdigest(),
                        payload=PostPlanResult(
                            result_id=result_id,
                            user_id=user_id,
                            session_id=session_id,
                            created_at=workspace.updated_at,
                            report_sha256=hashlib.sha256(report_json.encode("utf-8")).hexdigest(),
                            report_json=report_json,
                        ).model_dump_json(),
                    )
                )
            elif workspace.current_result_id != workspace_row.current_result_id:
                raise ValueError("a commit without a report cannot change the current result")
            committed = workspace.model_copy(update={"version": expected_workspace_version + 1})
            workspace_row.version = committed.version
            workspace_row.current_result_id = committed.current_result_id
            workspace_row.expires_at = committed.expires_at.isoformat()
            workspace_row.saved_trip_id = committed.saved_trip_id
            workspace_row.payload = committed.model_dump_json()
            finished = operation.model_copy(
                update={
                    "status": "complete",
                    "result_id": result_id,
                    "payload_json": outcome_json,
                    "decision": "pending" if operation.kind == "propose" else operation.decision,
                    "updated_at": updated_at or workspace.updated_at,
                }
            )
            self._store_operation(operation_row, finished)
            db.commit()
        return finished

    def fail_post_plan_operation(
        self,
        *,
        user_id: str,
        session_id: str,
        event_id: str,
        event_source: Literal["client", "system"] = "client",
        fingerprint: str,
        expected_workspace_version: int,
        error_code: str,
        updated_at: datetime,
        status: Literal["failed", "interrupted"] = "failed",
    ) -> PostPlanOperation:
        """End a reserved operation without a result. Its consumed budget is kept."""
        key = _event_key(event_source, event_id)
        with Session(self._engine) as db:
            self._begin_write(db)
            operation_row = db.get(PostPlanOperationRow, (user_id, key))
            if operation_row is None or operation_row.session_id != session_id:
                raise PostPlanOperationNotReservedError("no such operation")
            operation = PostPlanOperation.model_validate_json(operation_row.payload)
            if operation.fingerprint != fingerprint:
                raise PostPlanOperationConflictError("fingerprint does not match the operation")
            if operation.status != "reserved":
                return operation
            workspace_row = self._workspace_row(db, user_id, session_id)
            if workspace_row.version != expected_workspace_version:
                raise StalePostPlanWorkspaceError(
                    "the workspace changed while this operation ran",
                    current_version=workspace_row.version,
                )
            snapshot = PostPlanWorkspaceSnapshot.model_validate_json(workspace_row.payload)
            advanced = snapshot.model_copy(
                update={"version": snapshot.version + 1, "updated_at": updated_at}
            )
            workspace_row.version = advanced.version
            workspace_row.payload = advanced.model_dump_json()
            ended = operation.model_copy(
                update={"status": status, "error_code": error_code, "updated_at": updated_at}
            )
            self._store_operation(operation_row, ended)
            db.commit()
        return ended

    def interrupt_stale_post_plan_operations(
        self,
        *,
        user_id: str,
        session_id: str,
        active_operation_ids: frozenset[str],
        updated_at: datetime,
    ) -> list[PostPlanOperation]:
        """Mark reserved operations this process is not running as interrupted.

        A reservation that outlived its worker (a restart) must never be dispatched
        again. It keeps its consumed budget; the traveler retries with a *new* action.
        """
        interrupted: list[PostPlanOperation] = []
        with Session(self._engine) as db:
            self._begin_write(db)
            rows = db.scalars(
                select(PostPlanOperationRow).where(
                    PostPlanOperationRow.user_id == user_id,
                    PostPlanOperationRow.session_id == session_id,
                    PostPlanOperationRow.status == "reserved",
                )
            ).all()
            stale = [
                r for r in rows if r.operation_id not in active_operation_ids
            ]
            if not stale:
                return []
            workspace_row = self._workspace_row(db, user_id, session_id)
            snapshot = PostPlanWorkspaceSnapshot.model_validate_json(workspace_row.payload)
            for row in stale:
                operation = PostPlanOperation.model_validate_json(row.payload)
                ended = operation.model_copy(
                    update={
                        "status": "interrupted",
                        "error_code": "OPERATION_INTERRUPTED",
                        "updated_at": updated_at,
                    }
                )
                self._store_operation(row, ended)
                interrupted.append(ended)
            advanced = snapshot.model_copy(
                update={"version": snapshot.version + 1, "updated_at": updated_at}
            )
            workspace_row.version = advanced.version
            workspace_row.payload = advanced.model_dump_json()
            db.commit()
        return interrupted

    @staticmethod
    def _delete_post_plan_rows(
        session: Session, *, user_id: str | None, session_ids: list[str]
    ) -> None:
        """Hard-delete workspaces, results and operations for sessions (or a whole user)."""
        for model in (PostPlanOperationRow, PostPlanResultRow, PostPlanWorkspaceRow):
            if user_id is not None:
                session.execute(delete(model).where(model.user_id == user_id))
            elif session_ids:
                session.execute(delete(model).where(model.session_id.in_(session_ids)))


    # -- durable planning jobs ----------------------------------------------- #
    #
    # One row per owned planning job. Every write is a status-guarded UPDATE inside a
    # BEGIN IMMEDIATE transaction and never an upsert, so a stale or late execution
    # cannot overwrite a newer state, and a completion that races account, trip or
    # session deletion finds no row and recreates nothing. No transaction is held open
    # while the pipeline runs: the worker commits one short transaction per stage and
    # one at the end. ``process_id`` identifies the process running the job; a queued or
    # running row owned by any other process has lost its worker and is marked
    # ``interrupted`` rather than left "running" forever. Nothing here dispatches work.

    _ACTIVE_JOB_STATUSES = ("queued", "running")

    @staticmethod
    def _job_from_row(row: PlanningJobRow) -> PlanningJob:
        return PlanningJob.model_validate_json(row.payload)

    @staticmethod
    def _store_job(row: PlanningJobRow, job: PlanningJob) -> None:
        row.status = job.status
        row.process_id = job.process_id
        row.trip_id = job.trip_id
        row.start_event_id = job.start_event_id
        row.expires_at = (
            job.updated_at + timedelta(days=PLANNING_JOB_RETENTION_DAYS)
        ).isoformat()
        row.payload = job.model_dump_json()

    @staticmethod
    def interrupted_message(job: PlanningJob) -> str:
        if not job.calls_may_have_started:
            return (
                "Planning was interrupted (the service restarted or its worker stopped) before "
                "any planning stage had begun, so no model or provider call was started. "
                "Nothing was repeated automatically; start planning again."
            )
        where = f" during the {job.stage} stage" if job.stage else ""
        return (
            f"Planning was interrupted{where} (the service restarted or its worker stopped). "
            "Model or provider calls may already have been made and cannot be confirmed. "
            "Nothing was repeated automatically; start planning again."
        )

    def _interrupt_orphans(
        self,
        db: Session,
        *,
        process_id: str,
        now: datetime,
        job_id: str | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
        trip_id: str | None = None,
        own_worker_alive: bool = True,
    ) -> list[str]:
        """Mark live-looking jobs whose worker is gone interrupted. Write lock held.

        A job of another process has lost its worker. A job of *this* process has lost its
        too when the caller knows no worker handle is registered for it (``own_worker_alive``
        false), e.g. the worker died or could not write its final state.
        """
        query = select(PlanningJobRow).where(
            PlanningJobRow.status.in_(self._ACTIVE_JOB_STATUSES)
        )
        # Another serving process that is still alive keeps its jobs.
        other_and_dead = (PlanningJobRow.process_id != process_id) & (
            PlanningJobRow.process_id.not_in(self._live_workers(now))
        )
        if own_worker_alive:
            query = query.where(other_and_dead)
        else:
            query = query.where((PlanningJobRow.process_id == process_id) | other_and_dead)
        for column, value in (
            (PlanningJobRow.job_id, job_id),
            (PlanningJobRow.user_id, user_id),
            (PlanningJobRow.session_id, session_id),
            (PlanningJobRow.trip_id, trip_id),
        ):
            if value is not None:
                query = query.where(column == value)
        marked: list[str] = []
        for row in db.scalars(query).all():
            job = self._job_from_row(row)
            ended = job.model_copy(
                update={
                    "status": "interrupted",
                    "error_code": JOB_INTERRUPTED_CODE,
                    "error_message": "",
                    "updated_at": now,
                    "finished_at": now,
                }
            )
            ended = ended.model_copy(update={"error_message": self.interrupted_message(job)})
            self._store_job(row, ended)
            marked.append(job.job_id)
        return marked

    def interrupt_orphaned_planning_jobs(self, *, process_id: str, now: datetime) -> list[str]:
        """Startup sweep: queued/running jobs of processes that are no longer alive."""
        with Session(self._engine) as db:
            self._begin_write(db)
            marked = self._interrupt_orphans(db, process_id=process_id, now=now)
            db.commit()
        return marked

    def start_planning_job(
        self,
        job: PlanningJob,
        *,
        one_live_per_trip: bool = False,
        live_job_ids: frozenset[str] = frozenset(),
    ) -> tuple[PlanningJob, bool]:
        """Persist a new queued job before anything is dispatched. ``(job, created)``.

        A repeated start event returns the original job and ``created=False`` (never a
        second dispatch); the same event id for a different request is a conflict. The
        owner must exist at insert time, so a job can never be created for a deleted user.
        """
        with Session(self._engine) as db:
            self._begin_write(db)
            if db.get(UserRow, job.user_id) is None:
                raise UnknownUserError(f"no such user: {job.user_id}")
            if job.start_event_id is not None:
                prior_row = db.scalar(
                    select(PlanningJobRow).where(
                        PlanningJobRow.user_id == job.user_id,
                        PlanningJobRow.start_event_id == job.start_event_id,
                    )
                )
                if prior_row is not None:
                    prior = self._job_from_row(prior_row)
                    if prior.start_fingerprint != job.start_fingerprint:
                        raise PlanningJobConflictError(
                            "this client event id was already used for a different request"
                        )
                    return prior, False
            existing = db.get(PlanningJobRow, job.job_id)
            if existing is not None:
                if existing.user_id != job.user_id:
                    raise PlanningJobConflictError("job id already in use")
                return self._job_from_row(existing), False
            if one_live_per_trip and job.trip_id is not None:
                self._interrupt_orphans(
                    db, process_id=job.process_id, now=job.created_at, trip_id=job.trip_id
                )
                # A row of this very process whose worker is gone (it could not write its
                # final state) must not block the trip until someone happens to poll it.
                for stuck in db.scalars(
                    select(PlanningJobRow.job_id).where(
                        PlanningJobRow.trip_id == job.trip_id,
                        PlanningJobRow.kind == "rerun",
                        PlanningJobRow.status.in_(self._ACTIVE_JOB_STATUSES),
                    )
                ).all():
                    if stuck not in live_job_ids:
                        self._interrupt_orphans(
                            db,
                            process_id=job.process_id,
                            now=job.created_at,
                            job_id=stuck,
                            own_worker_alive=False,
                        )
                live = db.scalar(
                    select(PlanningJobRow.job_id).where(
                        PlanningJobRow.trip_id == job.trip_id,
                        PlanningJobRow.kind == "rerun",
                        PlanningJobRow.status.in_(self._ACTIVE_JOB_STATUSES),
                    )
                )
                if live is not None:
                    db.commit()  # keep the interruptions just recorded
                    raise RerunInProgressError("this trip is already being planned again")
            row = PlanningJobRow(
                job_id=job.job_id,
                user_id=job.user_id,
                session_id=job.session_id,
                kind=job.kind,
                status=job.status,
                process_id=job.process_id,
                expires_at="",
                payload="",
            )
            self._store_job(row, job)
            db.add(row)
            db.commit()
        return job, True

    def get_planning_job(
        self, job_id: str, *, process_id: str, now: datetime, worker_alive: bool = True
    ) -> PlanningJob | None:
        """The job, with a lost worker reported as ``interrupted`` (never ``running``).

        ``worker_alive`` says whether this process holds a live worker handle for the job; a
        queued/running row of this process without one has no worker and is interrupted too.
        """
        with Session(self._engine) as db:
            row = db.get(PlanningJobRow, job_id)
            if row is None:
                return None
            if row.status not in self._ACTIVE_JOB_STATUSES or (
                row.process_id == process_id and worker_alive
            ):
                return self._job_from_row(row)
            if row.process_id != process_id and db.scalar(
                self._live_workers(now).where(PlanningWorkerRow.process_id == row.process_id)
            ):
                return self._job_from_row(row)  # running in another live process
        with Session(self._engine) as db:
            self._begin_write(db)
            self._interrupt_orphans(
                db,
                process_id=process_id,
                now=now,
                job_id=job_id,
                own_worker_alive=worker_alive,
            )
            db.commit()
            row = db.get(PlanningJobRow, job_id)
            return None if row is None else self._job_from_row(row)

    def advance_planning_job(
        self, job_id: str, *, process_id: str, stage: str, stage_index: int, now: datetime
    ) -> bool:
        """Record a stage start. Refused (``False``) unless this process still owns a live job."""
        with Session(self._engine) as db:
            self._begin_write(db)
            row = db.get(PlanningJobRow, job_id)
            if (
                row is None
                or row.process_id != process_id
                or row.status not in self._ACTIVE_JOB_STATUSES
            ):
                return False
            job = self._job_from_row(row).model_copy(
                update={
                    "status": "running",
                    "stage": stage,
                    "stage_index": stage_index,
                    "calls_may_have_started": True,
                    "updated_at": now,
                }
            )
            self._store_job(row, job)
            db.commit()
        return True

    def finish_planning_job(
        self,
        job_id: str,
        *,
        process_id: str,
        status: PlanningJobStatus,
        now: datetime,
        report_json: str | None = None,
        unresolved: list[str] | None = None,
        error: dict[str, str] | None = None,
        inventory_snapshot_json: str | None = None,
        revision: int | None = None,
    ) -> bool:
        """Publish a terminal outcome once, only from the process that owns the live job.

        ``False`` means nothing was written: the job was interrupted, already finished,
        deleted with its user/trip/session, or belongs to another process. A report or
        snapshot over the storage limit is published as a typed failure instead.
        """
        update: dict[str, object] = {}
        for value in (report_json, inventory_snapshot_json):
            if value is not None and len(value.encode("utf-8")) > MAX_REPORT_BYTES:
                status = "failed"
                report_json = inventory_snapshot_json = None
                error = {
                    "code": "REPORT_TOO_LARGE",
                    "message": "This plan is too large to store.",
                    "trace_id": (error or {}).get("trace_id", ""),
                }
                break
        with Session(self._engine) as db:
            self._begin_write(db)
            row = db.get(PlanningJobRow, job_id)
            if (
                row is None
                or row.process_id != process_id
                or row.status not in self._ACTIVE_JOB_STATUSES
            ):
                return False
            update = {
                "status": status,
                "unresolved": unresolved,
                "report_json": report_json,
                "inventory_snapshot_json": inventory_snapshot_json,
                "revision": revision,
                "updated_at": now,
                "finished_at": now,
            }
            if error is not None:
                update |= {
                    "error_code": error.get("code"),
                    "error_message": error.get("message"),
                    "error_trace_id": error.get("trace_id", ""),
                }
            job = self._job_from_row(row).model_copy(update=update)
            self._store_job(row, job)
            db.commit()
        return True

    def replace_planning_job_report(
        self,
        job_id: str,
        *,
        user_id: str,
        report_json: str,
        expected_inventory_revision: int,
        now: datetime,
    ) -> bool:
        """Replace a finished job's current report (a traveler's edit), atomically.

        The compare-and-swap is the report's own inventory revision, checked inside the
        write transaction, so two edits against the same revision cannot both apply.
        ``False`` means nothing was written: no such job for this user, not finished, or
        the stored report is no longer at the expected revision.
        """
        self._check_report_size(report_json)
        with Session(self._engine) as db:
            self._begin_write(db)
            row = db.get(PlanningJobRow, job_id)
            if row is None or row.user_id != user_id or row.status != "complete":
                return False
            job = self._job_from_row(row)
            if job.report_json is None:
                return False
            current = json.loads(job.report_json).get("travel_inventory") or {}
            if current.get("inventory_revision") != expected_inventory_revision:
                return False
            self._store_job(
                row, job.model_copy(update={"report_json": report_json, "updated_at": now})
            )
            db.commit()
        return True

    def planning_job_for_start_event(
        self, user_id: str, start_event_id: str
    ) -> PlanningJob | None:
        """The job a re-run start event already created for this user, if any."""
        with Session(self._engine) as db:
            row = db.scalar(
                select(PlanningJobRow).where(
                    PlanningJobRow.user_id == user_id,
                    PlanningJobRow.start_event_id == start_event_id,
                )
            )
            return None if row is None else self._job_from_row(row)

    def planning_jobs(self, user_id: str) -> list[PlanningJob]:
        with Session(self._engine) as db:
            rows = db.scalars(
                select(PlanningJobRow).where(PlanningJobRow.user_id == user_id)
            ).all()
            items = [self._job_from_row(r) for r in rows]
        return sorted(items, key=lambda j: (j.created_at, j.job_id))

    # -- serving processes and the planning queue ---------------------------- #
    #
    # Several processes may serve the site. Each records a heartbeat; a planning job or
    # queue slot belongs to a process, and a process silent for WORKER_STALE_AFTER has
    # lost its workers. The queue holds the site-wide limit on plans running at once:
    # ``running`` rows hold a slot, ``waiting`` rows wait for one in arrival order.

    _QUEUE_LOCK = "tripwise-planning-queue"

    def heartbeat_worker(
        self, process_id: str, *, now: datetime, host: str = "", generation: str = ""
    ) -> None:
        """Record that ``process_id`` is alive. The first beat of a new server start on a
        host also retires every process an earlier start left there, with its slots."""
        with Session(self._engine) as db:
            begin_exclusive(db, self._QUEUE_LOCK)
            row = db.get(PlanningWorkerRow, process_id)
            if row is None:
                if host:
                    earlier = select(PlanningWorkerRow.process_id).where(
                        PlanningWorkerRow.host == host,
                        PlanningWorkerRow.generation != generation,
                    )
                    db.execute(
                        delete(PlanningQueueRow).where(PlanningQueueRow.process_id.in_(earlier))
                    )
                    db.execute(
                        delete(PlanningWorkerRow).where(
                            PlanningWorkerRow.host == host,
                            PlanningWorkerRow.generation != generation,
                        )
                    )
                db.add(
                    PlanningWorkerRow(
                        process_id=process_id,
                        heartbeat_at=now.isoformat(),
                        host=host,
                        generation=generation,
                    )
                )
            else:
                row.heartbeat_at = now.isoformat()
            db.commit()

    def deregister_worker(self, process_id: str) -> None:
        """A clean shutdown: this process's slots go at once, not after the silence."""
        with Session(self._engine) as db:
            begin_exclusive(db, self._QUEUE_LOCK)
            db.execute(delete(PlanningQueueRow).where(PlanningQueueRow.process_id == process_id))
            db.execute(delete(PlanningWorkerRow).where(PlanningWorkerRow.process_id == process_id))
            db.commit()

    @staticmethod
    def _live_workers(now: datetime) -> Select[str]:
        return select(PlanningWorkerRow.process_id).where(
            PlanningWorkerRow.heartbeat_at >= (now - WORKER_STALE_AFTER).isoformat()
        )

    def _purge_dead_slots(self, db: Session, *, process_id: str, now: datetime) -> None:
        """Queue lock held. Drop slots of processes that stopped, never this one's."""
        db.execute(
            delete(PlanningQueueRow).where(
                PlanningQueueRow.process_id != process_id,
                PlanningQueueRow.process_id.not_in(self._live_workers(now)),
            )
        )

    def enqueue_planning(
        self,
        job_id: str,
        *,
        owner_key: str,
        process_id: str,
        now: datetime,
        max_running: int,
        max_waiting: int,
        per_owner: int,
    ) -> QueueAdmission:
        """Take a slot (``running``), a place in line (``waiting``), or neither."""
        with Session(self._engine) as db:
            begin_exclusive(db, self._QUEUE_LOCK)
            self._purge_dead_slots(db, process_id=process_id, now=now)
            mine = db.scalar(
                select(func.count())
                .select_from(PlanningQueueRow)
                .where(PlanningQueueRow.owner_key == owner_key)
            )
            if int(mine or 0) >= per_owner:
                db.commit()
                return "owner_full"
            running = int(
                db.scalar(
                    select(func.count())
                    .select_from(PlanningQueueRow)
                    .where(PlanningQueueRow.state == "running")
                )
                or 0
            )
            waiting = int(
                db.scalar(
                    select(func.count())
                    .select_from(PlanningQueueRow)
                    .where(PlanningQueueRow.state == "waiting")
                )
                or 0
            )
            if running < max_running and waiting == 0:
                state: QueueAdmission = "running"
            elif waiting < max_waiting:
                state = "waiting"
            else:
                db.commit()
                return "queue_full"
            db.add(
                PlanningQueueRow(
                    job_id=job_id,
                    owner_key=owner_key,
                    process_id=process_id,
                    state=state,
                    enqueued_at=now.isoformat(),
                )
            )
            db.commit()
        return state

    def claim_planning_turn(
        self, job_id: str, *, process_id: str, now: datetime, max_running: int
    ) -> bool | None:
        """Start the longest-waiting plans while slots are free. ``None``: not in the queue."""
        with Session(self._engine) as db:
            row = db.get(PlanningQueueRow, job_id)
            if row is None:
                return None
            if row.state == "running":
                return True
            # Cheap check first: while every slot is busy, no need to take the lock.
            running_now = db.scalar(
                select(func.count())
                .select_from(PlanningQueueRow)
                .where(PlanningQueueRow.state == "running")
            )
            if int(running_now or 0) >= max_running:
                return False
        with Session(self._engine) as db:
            begin_exclusive(db, self._QUEUE_LOCK)
            self._purge_dead_slots(db, process_id=process_id, now=now)
            running = int(
                db.scalar(
                    select(func.count())
                    .select_from(PlanningQueueRow)
                    .where(PlanningQueueRow.state == "running")
                )
                or 0
            )
            free = max(0, max_running - running)
            if free:
                for waiting in db.scalars(
                    select(PlanningQueueRow)
                    .where(PlanningQueueRow.state == "waiting")
                    .order_by(PlanningQueueRow.enqueued_at, PlanningQueueRow.job_id)
                    .limit(free)
                ).all():
                    waiting.state = "running"
            db.commit()
            row = db.get(PlanningQueueRow, job_id)
            return None if row is None else row.state == "running"

    def planning_queue_position(self, job_id: str) -> int | None:
        """1 for the next plan to start; ``None`` when the job is not waiting."""
        with Session(self._engine) as db:
            row = db.get(PlanningQueueRow, job_id)
            if row is None or row.state != "waiting":
                return None
            ahead = db.scalar(
                select(func.count())
                .select_from(PlanningQueueRow)
                .where(
                    PlanningQueueRow.state == "waiting",
                    (PlanningQueueRow.enqueued_at < row.enqueued_at)
                    | (
                        (PlanningQueueRow.enqueued_at == row.enqueued_at)
                        & (PlanningQueueRow.job_id < row.job_id)
                    ),
                )
            )
            return int(ahead or 0) + 1

    def release_planning_slot(self, job_id: str) -> None:
        with Session(self._engine) as db:
            db.execute(delete(PlanningQueueRow).where(PlanningQueueRow.job_id == job_id))
            db.commit()

    def planning_slot_counts(self) -> tuple[int, int]:
        """``(running, waiting)`` across the whole site."""
        with Session(self._engine) as db:
            rows = db.execute(
                select(PlanningQueueRow.state, func.count()).group_by(PlanningQueueRow.state)
            ).all()
        counts = {str(state): int(count) for state, count in rows}
        return counts.get("running", 0), counts.get("waiting", 0)

    def delete_expired_planning_jobs(self, *, now: datetime) -> int:
        """Sweep jobs past their retention. A live job is never swept."""
        with Session(self._engine) as db:
            self._begin_write(db)
            result = db.execute(
                delete(PlanningJobRow).where(
                    PlanningJobRow.expires_at < now.isoformat(),
                    PlanningJobRow.status.notin_(self._ACTIVE_JOB_STATUSES),
                )
            )
            db.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # -- privacy ------------------------------------------------------------ #

    def _export_post_plan_workspaces(self, user_id: str) -> list[PostPlanWorkspaceSnapshot]:
        with Session(self._engine) as db:
            rows = db.scalars(
                select(PostPlanWorkspaceRow).where(PostPlanWorkspaceRow.user_id == user_id)
            ).all()
            items = [PostPlanWorkspaceSnapshot.model_validate_json(r.payload) for r in rows]
        return sorted(items, key=lambda w: w.session_id)

    def _export_post_plan_results(self, user_id: str) -> list[PostPlanResult]:
        with Session(self._engine) as db:
            rows = db.scalars(
                select(PostPlanResultRow).where(PostPlanResultRow.user_id == user_id)
            ).all()
            items = [PostPlanResult.model_validate_json(r.payload) for r in rows]
        return sorted(items, key=lambda r: (r.session_id, r.created_at, r.result_id))

    def _export_post_plan_operations(self, user_id: str) -> list[PostPlanOperation]:
        with Session(self._engine) as db:
            rows = db.scalars(
                select(PostPlanOperationRow).where(PostPlanOperationRow.user_id == user_id)
            ).all()
            items = [PostPlanOperation.model_validate_json(r.payload) for r in rows]
        return sorted(items, key=lambda o: (o.session_id, o.created_at, o.operation_id))

    def _sign_ins(self, user_id: str) -> list[SignIn]:
        with Session(self._engine) as db:
            rows = db.scalars(select(SessionRow).where(SessionRow.user_id == user_id)).all()
            records = [SessionRecord.model_validate_json(r.payload) for r in rows]
        return [
            SignIn(
                created_at=r.created_at,
                last_seen_at=r.last_seen_at,
                expires_at=r.expires_at,
                revoked_at=r.revoked_at,
            )
            for r in sorted(records, key=lambda r: (r.created_at, r.id))
        ]

    def export_user(self, user_id: str, *, now: datetime) -> UserExport:
        """Every row held about a user, in the layer's deterministic order."""
        user = self.get_user(user_id)
        if user is None:
            raise UnknownUserError(f"no such user: {user_id}")
        trips = self.trips(user_id)
        revisions: list[TripRevision] = []
        for trip in trips:
            revisions.extend(self._revisions_of_trip(trip.id))
        return UserExport(
            user=user,
            profile=self.get_profile(user_id),
            wallet_entries=self.wallet_entries(user_id),
            wallet_mutation_events=self.wallet_mutation_events(user_id),
            trips=trips,
            revisions=revisions,
            checklist_ticks=self._export_checklist_ticks(user_id),
            trip_mutation_events=self.trip_mutation_events(user_id),
            post_plan_workspaces=self._export_post_plan_workspaces(user_id),
            post_plan_results=self._export_post_plan_results(user_id),
            post_plan_operations=self._export_post_plan_operations(user_id),
            travel_preferences=self.get_travel_preferences(user_id),
            planning_sessions=self.planning_session_snapshots(user_id),
            planning_jobs=[
                PlanningJobRecord(**job.model_dump(exclude={"process_id"}))
                for job in self.planning_jobs(user_id)
            ],
            sign_ins=self._sign_ins(user_id),
            exported_at=now,
        )

    def delete_user(self, user_id: str) -> None:
        """Erase a user and everything they own. Idempotent."""
        with Session(self._engine) as session:
            # Take the write lock first and find the revisions to erase *inside* the
            # transaction: a trip listed before the lock could miss one saved in
            # between, leaving its full report behind after account deletion.
            self._begin_write(session)
            session.execute(
                delete(TripRevisionRow).where(
                    TripRevisionRow.trip_id.in_(
                        select(SavedTripRow.id).where(SavedTripRow.user_id == user_id)
                    )
                )
            )
            session.execute(delete(ChecklistTicksRow).where(ChecklistTicksRow.user_id == user_id))
            session.execute(delete(SavedTripRow).where(SavedTripRow.user_id == user_id))
            session.execute(
                delete(TripMutationEventRow).where(TripMutationEventRow.user_id == user_id)
            )
            session.execute(
                delete(WalletEntryRow).where(WalletEntryRow.user_id == user_id)
            )
            session.execute(
                delete(WalletMutationEventRow).where(
                    WalletMutationEventRow.user_id == user_id
                )
            )
            session.execute(
                delete(UserProfileRow).where(UserProfileRow.user_id == user_id)
            )
            session.execute(
                delete(TravelPreferenceRow).where(
                    TravelPreferenceRow.user_id == user_id
                )
            )
            self._delete_post_plan_rows(session, user_id=user_id, session_ids=[])
            session.execute(delete(PlanningJobRow).where(PlanningJobRow.user_id == user_id))
            session.execute(
                delete(PlanningSessionRow).where(
                    PlanningSessionRow.user_id == user_id
                )
            )
            session.execute(delete(SessionRow).where(SessionRow.user_id == user_id))
            session.execute(
                delete(UserCredentialRow).where(UserCredentialRow.user_id == user_id)
            )
            session.execute(delete(UserRow).where(UserRow.id == user_id))
            session.commit()

    # -- credentials -------------------------------------------------------- #

    def set_password(self, user_id: str, plaintext: str, *, now: datetime) -> None:
        """Set or replace a password and revoke every existing session."""
        credential = UserCredential(
            user_id=user_id,
            password_hash=passwords.hash_password(plaintext),
            updated_at=now,
            failed_attempts=0,
            locked_until=None,
        )
        with Session(self._engine) as session:
            self._require_user(session, user_id)
            row = session.get(UserCredentialRow, user_id)
            if row is None:
                session.add(
                    UserCredentialRow(
                        user_id=user_id, payload=credential.model_dump_json()
                    )
                )
            else:
                row.payload = credential.model_dump_json()

            session_rows = session.scalars(
                select(SessionRow).where(SessionRow.user_id == user_id)
            ).all()
            for session_row in session_rows:
                record = SessionRecord.model_validate_json(session_row.payload)
                if record.revoked_at is None:
                    session_row.payload = record.model_copy(
                        update={"revoked_at": now}
                    ).model_dump_json()
            session.commit()

    def get_credential(self, user_id: str) -> UserCredential | None:
        with Session(self._engine) as session:
            row = session.get(UserCredentialRow, user_id)
            return (
                None
                if row is None
                else UserCredential.model_validate_json(row.payload)
            )

    def authenticate(
        self, email: str, plaintext: str, *, now: datetime
    ) -> User | None:
        """Return the user on success, ``None`` otherwise — never a reason.

        Timing is uniform: when the user or credential is missing, or the account
        is locked, we still burn one Argon2 verification against a fixed dummy
        hash, so the caller cannot distinguish the cases by response time.
        """
        user = self.get_user_by_email(email)
        credential = None if user is None else self.get_credential(user.id)
        if (
            user is None
            or user.status != "active"
            or credential is None
            or (credential.locked_until is not None and now < credential.locked_until)
        ):
            passwords.dummy_verify(plaintext)
            return None

        ok = passwords.verify_password(plaintext, credential.password_hash)
        with Session(self._engine) as session:
            # Re-read under the write lock: guesses sent in parallel must each be counted,
            # and none may succeed once another has locked the account or changed the password.
            self._begin_write(session)
            row = session.get(UserCredentialRow, user.id)
            if row is None:
                return None
            current = UserCredential.model_validate_json(row.payload)
            if current.password_hash != credential.password_hash or (
                current.locked_until is not None and now < current.locked_until
            ):
                return None
            if ok:
                updated = current.model_copy(
                    update={"failed_attempts": 0, "locked_until": None}
                )
            else:
                attempts = current.failed_attempts + 1
                locked = (
                    now + LOCKOUT_DURATION if attempts >= MAX_FAILED_ATTEMPTS else None
                )
                updated = current.model_copy(
                    update={"failed_attempts": attempts, "locked_until": locked}
                )
            row.payload = updated.model_dump_json()
            session.commit()

        return user if ok else None

    # -- sessions ----------------------------------------------------------- #

    def create_session(
        self,
        user_id: str,
        *,
        now: datetime,
        ttl: timedelta = SESSION_TTL,
        session_id: str | None = None,
        token: str | None = None,
    ) -> tuple[SessionRecord, str]:
        """Mint a session. Returns the record and the raw token.

        This is the only moment the raw token exists in the process; the caller
        puts it in an httpOnly cookie and drops it. Only its hash is stored.
        """
        raw = token or secrets.token_urlsafe(32)
        record = SessionRecord(
            id=session_id or uuid4().hex,
            user_id=user_id,
            token_hash=hash_token(raw),
            created_at=now,
            last_seen_at=now,
            expires_at=now + ttl,
        )
        with Session(self._engine) as session:
            self._require_user(session, user_id)
            session.add(
                SessionRow(
                    id=record.id,
                    user_id=record.user_id,
                    token_hash=record.token_hash,
                    expires_at=record.expires_at.isoformat(),
                    payload=record.model_dump_json(),
                )
            )
            session.commit()
        return record, raw

    def session_for_token(self, token: str, *, now: datetime) -> SessionRecord | None:
        """The live session for a token, or None if absent, expired, or revoked."""
        with Session(self._engine) as session:
            row = session.scalar(
                select(SessionRow).where(SessionRow.token_hash == hash_token(token))
            )
            if row is None:
                return None
            record = SessionRecord.model_validate_json(row.payload)
            if not record.is_valid_at(now):
                return None
            seen = record.model_copy(update={"last_seen_at": now})
            if now - record.last_seen_at >= LAST_SEEN_PRECISION:
                # Only if the row is unchanged since it was read: a plain overwrite could
                # undo a sign-out or password change that landed in between.
                session.execute(
                    update(SessionRow)
                    .where(SessionRow.id == record.id, SessionRow.payload == row.payload)
                    .values(payload=seen.model_dump_json())
                )
                session.commit()
        return seen

    def revoke_session(self, session_id: str, *, now: datetime) -> None:
        with Session(self._engine) as session:
            row = session.get(SessionRow, session_id)
            if row is None:
                return
            record = SessionRecord.model_validate_json(row.payload)
            if record.revoked_at is None:
                row.payload = record.model_copy(
                    update={"revoked_at": now}
                ).model_dump_json()
                session.commit()

    def revoke_all_sessions(
        self, user_id: str, *, now: datetime, except_session_id: str | None = None
    ) -> int:
        """Revoke every live session for a user. Returns how many were revoked."""
        revoked = 0
        with Session(self._engine) as session:
            rows = session.scalars(
                select(SessionRow).where(SessionRow.user_id == user_id)
            ).all()
            for row in rows:
                if row.id == except_session_id:
                    continue
                record = SessionRecord.model_validate_json(row.payload)
                if record.revoked_at is None:
                    row.payload = record.model_copy(
                        update={"revoked_at": now}
                    ).model_dump_json()
                    revoked += 1
            session.commit()
        return revoked

    def sweep_expired_sessions(self, *, now: datetime) -> int:
        """Hard-delete sessions past expiry. Returns how many were removed."""
        with Session(self._engine) as session:
            result = session.execute(
                delete(SessionRow).where(SessionRow.expires_at <= now.isoformat())
            )
            session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]
