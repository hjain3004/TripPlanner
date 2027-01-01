"""Authenticated, user-scoped saved-trip routes (spec 17 §5, A4).

A saved trip is an immutable travel record: saving a finished plan stores the exact
report the user was looking at, and a later re-run appends a new revision instead of
changing an old one. Invariants the handlers exist to protect:

* **Authority comes from the session cookie, never the payload.** Request models are
  ``extra="forbid"`` and the store is always called with ``user.id``.
* **Wrong owner is indistinguishable from missing.** Every route answers a trip or
  planning-session id the caller does not own exactly as it answers one that does not
  exist.
* **Stored reports are returned verbatim.** A revision's ``report`` is the stored JSON
  parsed as a plain object; it is never re-validated through today's ``FinalReport``,
  which would silently coerce, default or drop fields of an older snapshot.
* **Nothing is reconstructed.** A plan whose in-memory result is gone (process
  restart) cannot be saved; the route says so rather than recomputing something the
  user never saw.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi import Path as UrlPath
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy.exc import OperationalError

import accounts.store as account_store
from accounts.models import ACCOUNTS_SCHEMA_VERSION, SavedTrip, TripRevision, User
from accounts.projection import build_user_wallet
from accounts.store import (
    AccountStore,
    PlanningJobConflictError,
    ReportTooLargeError,
    RerunInProgressError,
    RevisionLimitReachedError,
    RevisionMeta,
    SavedTripResult,
    StalePlanningSessionError,
    StalePostPlanWorkspaceError,
    TripIdempotencyConflictError,
    TripLimitReachedError,
    TripOverview,
    TripRevisionConflictError,
    UnknownRevisionError,
    UnknownTripError,
    UnknownUserError,
    trip_event_fingerprint,
)
from agents.confirmed_trip import compile_confirmed_input
from agents.models import FinalReport, JobError, TripIntakeRequest
from agents.places import place_name
from api.auth import current_user, get_store, now_utc, require_csrf
from api.confirmed_planning import build_travel_service
from api.job_manager import Finalizer, JobFinalizeError, job_manager
from api.limits import planning_slot
from core.strict import WholeNumbers
from planning.contracts import PlanningSession
from planning.repository import PlanningSessionRepository

# The largest row number SQLite can look up.
RevisionNumber = Annotated[int, UrlPath(ge=1, le=2**63 - 1)]

router = APIRouter(prefix="/account/trips", tags=["saved-trips"])

EventId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
TripTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


# --------------------------------------------------------------------------- #
# Errors                                                                        #
# --------------------------------------------------------------------------- #


SavedTripErrorCode = Literal[
    "IDEMPOTENCY_KEY_REUSED",
    "PLAN_RESULT_UNAVAILABLE",
    "PLANNING_BUSY",
    "PLANNING_IN_PROGRESS",
    "RATE_LIMITED",
    "REPORT_TOO_LARGE",
    "RERUN_IN_PROGRESS",
    "RERUN_NOT_FOUND",
    "REVISION_LIMIT_REACHED",
    "REVISION_NOT_FOUND",
    "SAVED_TRIP_INVALID",
    "SAVED_TRIPS_UNAVAILABLE",
    "SESSION_ALREADY_SAVED",
    "SESSION_EXPIRED",
    "SESSION_NOT_ATTACHED",
    "SESSION_NOT_CONFIRMED",
    "SESSION_NOT_FOUND",
    "STALE_SESSION",
    "TRIP_LIMIT_REACHED",
    "TRIP_NOT_FOUND",
    "TRIP_NOT_RERUNNABLE",
    "TRIP_REVISION_CONFLICT",
]


class ApiErrorBody(BaseModel):
    """The ``detail`` of every typed saved-trip failure.

    ``code`` is a closed set, so a generated client can switch on it exhaustively.
    ``trip_id`` is present only on ``SESSION_ALREADY_SAVED``.
    """

    model_config = ConfigDict(extra="forbid")

    code: SavedTripErrorCode
    message: str
    trip_id: str | None = None


class SavedTripErrorResponse(BaseModel):
    """A typed saved-trip failure as it goes over the wire (FastAPI wraps it in ``detail``)."""

    model_config = ConfigDict(extra="forbid")

    detail: ApiErrorBody


class AuthErrorResponse(BaseModel):
    """401 (no or expired session) and 403 (CSRF check) carry a plain-string detail."""

    model_config = ConfigDict(extra="forbid")

    detail: str


class ValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class RequestValidationErrorResponse(BaseModel):
    """FastAPI's own 422 for a malformed request (before any handler runs)."""

    detail: list[ValidationIssue]


_ERROR_MODELS: dict[int, Any] = {
    401: AuthErrorResponse,
    403: AuthErrorResponse,
    404: SavedTripErrorResponse,
    409: SavedTripErrorResponse,
    410: SavedTripErrorResponse,
    413: SavedTripErrorResponse,
    # A malformed request is FastAPI's shape; a well-formed but rejected one is ours.
    422: SavedTripErrorResponse | RequestValidationErrorResponse,
    429: SavedTripErrorResponse,
    503: SavedTripErrorResponse,
}


def _errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """The ``responses=`` declaration for a route's documented failure statuses."""
    return {status_code: {"model": _ERROR_MODELS[status_code]} for status_code in statuses}


def _error(status_code: int, code: SavedTripErrorCode, message: str, **extra: str) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message, **extra}
    )


def _trip_not_found() -> HTTPException:
    """One fixed response for "missing" and "not yours" alike."""
    return _error(status.HTTP_404_NOT_FOUND, "TRIP_NOT_FOUND", "No such saved trip.")


def _session_not_found() -> HTTPException:
    return _error(status.HTTP_404_NOT_FOUND, "SESSION_NOT_FOUND", "Planning session not found")


def _handle(call: Any) -> Any:
    """Run a store call, mapping its typed failures onto typed HTTP responses.

    Order matters: every store error below is a ``ValueError`` subclass, so the broad
    ``ValueError`` arm has to come last or it would swallow them and report a 422 for
    a genuine 404 or 409.
    """
    try:
        return call()
    except UnknownTripError as exc:
        raise _trip_not_found() from exc
    except UnknownRevisionError as exc:
        raise _error(status.HTTP_404_NOT_FOUND, "REVISION_NOT_FOUND", "No such revision.") from exc
    except RerunInProgressError as exc:
        raise _error(
            status.HTTP_409_CONFLICT,
            "RERUN_IN_PROGRESS",
            "This trip is already being planned again. Wait for it to finish.",
        ) from exc
    except UnknownUserError as exc:
        raise _trip_not_found() from exc
    except (TripIdempotencyConflictError, PlanningJobConflictError) as exc:
        raise _error(
            status.HTTP_409_CONFLICT,
            "IDEMPOTENCY_KEY_REUSED",
            "This client event id was already used for a different request.",
        ) from exc
    except TripLimitReachedError as exc:
        raise _error(
            status.HTTP_409_CONFLICT,
            "TRIP_LIMIT_REACHED",
            "You have reached the maximum number of saved trips. Delete one to save another.",
        ) from exc
    except RevisionLimitReachedError as exc:
        raise _error(
            status.HTTP_409_CONFLICT,
            "REVISION_LIMIT_REACHED",
            "This trip has reached its maximum number of revisions.",
        ) from exc
    except TripRevisionConflictError as exc:
        raise _error(
            status.HTTP_409_CONFLICT,
            "TRIP_REVISION_CONFLICT",
            "This trip changed while it was being updated. Please retry.",
        ) from exc
    except StalePostPlanWorkspaceError as exc:
        raise _error(
            status.HTTP_409_CONFLICT,
            cast(SavedTripErrorCode, "STALE_WORKSPACE"),
            "The selected post-plan result changed. Reload before saving.",
        ) from exc
    except ReportTooLargeError as exc:
        raise _error(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "REPORT_TOO_LARGE",
            "This plan is too large to store.",
        ) from exc
    except OperationalError as exc:
        # Lock contention or another operational fault. Never surface the driver
        # exception; the client should retry, not read a stack trace.
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "SAVED_TRIPS_UNAVAILABLE",
            "Saved trips are temporarily unavailable. Please retry.",
        ) from exc
    except ValueError as exc:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "SAVED_TRIP_INVALID",
            "That saved-trip request is not valid.",
        ) from exc


# --------------------------------------------------------------------------- #
# Wire models                                                                   #
# --------------------------------------------------------------------------- #


class SaveTripIn(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    title: TripTitle | None = None
    client_event_id: EventId
    source_result_id: str | None = None
    expected_workspace_version: int | None = Field(default=None, ge=1)


class AppendRevisionIn(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    client_event_id: EventId
    source_result_id: str | None = None
    expected_workspace_version: int | None = Field(default=None, ge=1)


class HeadlineCostOut(BaseModel):
    """The effective cost a stored report states, copied from it and never recomputed."""

    model_config = ConfigDict(extra="forbid")

    effective_cost_minor: int
    currency: str

    @classmethod
    def of(cls, revision: RevisionMeta) -> HeadlineCostOut | None:
        if revision.effective_cost_minor is None or revision.currency is None:
            return None
        return cls(effective_cost_minor=revision.effective_cost_minor, currency=revision.currency)


class RevisionSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int
    computed_at: str
    trace_id: str
    schema_version: str
    is_current_schema: bool
    cost: HeadlineCostOut | None = None  # None: the stored report does not state one

    @classmethod
    def of(cls, revision: RevisionMeta) -> RevisionSummaryOut:
        return cls(
            revision=revision.revision,
            computed_at=revision.created_at.isoformat(),
            trace_id=revision.trace_id,
            schema_version=revision.schema_version,
            is_current_schema=revision.schema_version == ACCOUNTS_SCHEMA_VERSION,
            cost=HeadlineCostOut.of(revision),
        )


class RevisionOut(RevisionSummaryOut):
    """One stored revision. ``report`` is the stored JSON object, verbatim."""

    report: dict[str, Any]

    @classmethod
    def of_stored(cls, revision: TripRevision) -> RevisionOut:
        summary = RevisionSummaryOut.of(RevisionMeta.of(revision))
        return cls(**summary.model_dump(), report=json.loads(revision.report_json))


class TripSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    origin_city: str
    destination_city: str
    start_date: date
    end_date: date
    created_at: str
    revision_count: int
    latest_revision: int
    latest_computed_at: str
    latest_cost: HeadlineCostOut | None = None

    @classmethod
    def of(cls, trip: SavedTrip, revisions: list[RevisionMeta]) -> TripSummaryOut:
        latest = revisions[-1]
        return cls(
            id=trip.id,
            title=trip.title,
            origin_city=trip.origin_city,
            destination_city=trip.destination_city,
            start_date=trip.start_date,
            end_date=trip.end_date,
            created_at=trip.created_at.isoformat(),
            revision_count=len(revisions),
            latest_revision=latest.revision,
            latest_computed_at=latest.created_at.isoformat(),
            latest_cost=HeadlineCostOut.of(latest),
        )


class TripDetailOut(TripSummaryOut):
    revisions: list[RevisionSummaryOut]

    @classmethod
    def detail(cls, overview: TripOverview) -> TripDetailOut:
        summary = TripSummaryOut.of(overview.trip, overview.revisions)
        return cls(
            **summary.model_dump(),
            revisions=[RevisionSummaryOut.of(m) for m in overview.revisions],
        )


class SavedTripCreatedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip: TripSummaryOut
    revision: RevisionOut


def _created(result: SavedTripResult) -> SavedTripCreatedOut:
    return SavedTripCreatedOut(
        trip=TripSummaryOut.of(result.trip, [RevisionMeta.of(result.revision)]),
        revision=RevisionOut.of_stored(result.revision),
    )


def _created_from_event(payload: str) -> SavedTripCreatedOut:
    """Rebuild the *original* save response from its recorded outcome."""
    data = json.loads(payload)
    return _created(
        SavedTripResult(
            trip=SavedTrip.model_validate(data["trip"]),
            revision=TripRevision.model_validate(data["revision"]),
        )
    )


# --------------------------------------------------------------------------- #
# Session and plan lookup                                                       #
# --------------------------------------------------------------------------- #


def _owned_session(store: AccountStore, user: User, session_id: str) -> PlanningSession:
    session = PlanningSessionRepository(store).get(user_id=user.id, session_id=session_id)
    if session is None:
        raise _session_not_found()
    # Same rule as the conversation API: attaching a trip exempts a session from
    # expiry for good, so an expired, unattached session must not be revivable.
    if session.expires_at <= now_utc() and session.saved_trip_id is None:
        raise _error(status.HTTP_410_GONE, "SESSION_EXPIRED", "Planning session has expired")
    return session


def _finished_report(session: PlanningSession, user: User, store: AccountStore) -> FinalReport:
    """The report the user is looking at, or a typed refusal. Never a reconstruction."""
    if not session.confirmed_briefs or session.planning_job_id is None:
        raise _error(
            status.HTTP_409_CONFLICT,
            "SESSION_NOT_CONFIRMED",
            "Confirm the trip brief and let planning finish before saving.",
        )
    state = job_manager.get_job(session.planning_job_id, store)
    if state is None or state.owner_id != user.id or state.session_id != session.id:
        _plan_unavailable()
    with state._lock:
        report = state.report
    if report is None:
        _plan_unavailable()
    return report


def _selected_report(
    store: AccountStore,
    user: User,
    session: PlanningSession,
    *,
    source_result_id: str | None,
    expected_workspace_version: int | None,
) -> tuple[FinalReport, str]:
    """Select an accepted CP4 result when a workspace exists; never fall back silently."""
    snapshot = store.get_post_plan_workspace(user_id=user.id, session_id=session.id)
    if snapshot is None:
        report = _finished_report(session, user, store)
        return report, report.model_dump_json()
    if source_result_id is None or expected_workspace_version is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "WORKSPACE_REVIEW_REQUIRED",
                "message": "Select the accepted post-plan result before saving.",
            },
        )
    if (
        snapshot.version != expected_workspace_version
        or snapshot.current_result_id != source_result_id
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "STALE_WORKSPACE",
                "message": "The accepted post-plan result changed. Reload before saving.",
            },
        )
    result = store.get_post_plan_result(
        user_id=user.id, session_id=session.id, result_id=source_result_id
    )
    if result is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "WORKSPACE_REVIEW_REQUIRED",
                "message": "Accepted result is unavailable.",
            },
        )
    try:
        return FinalReport.model_validate_json(result.report_json), result.report_json
    except ValidationError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "WORKSPACE_REBUILD_REQUIRED",
                "message": "Accepted result needs rebuilding.",
            },
        ) from exc


def _plan_unavailable() -> NoReturn:
    raise _error(
        status.HTTP_409_CONFLICT,
        "PLAN_RESULT_UNAVAILABLE",
        "This plan's result is no longer available to save. Plan the trip again.",
    )


def _already_saved(trip_id: str) -> HTTPException:
    return _error(
        status.HTTP_409_CONFLICT,
        "SESSION_ALREADY_SAVED",
        "This plan is already saved. Add the current plan to that trip as a new revision.",
        trip_id=trip_id,
    )


# --------------------------------------------------------------------------- #
# Routes                                                                        #
# --------------------------------------------------------------------------- #


@router.post(
    "",
    response_model=SavedTripCreatedOut,
    status_code=201,
    responses=_errors(401, 403, 404, 409, 410, 413, 422, 503),
)
def save_trip(
    request: Request,
    payload: SaveTripIn,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SavedTripCreatedOut:
    """Save the confirmed session's current plan as a new trip with revision 1."""
    require_csrf(request)
    # The fingerprint is the request's *intent*. The report it will store can differ
    # between honest retries (the user edited in between), so it must not be part of it.
    fingerprint = trip_event_fingerprint(
        "save",
        fields={
            "session_id": payload.session_id,
            "title": payload.title,
            "source_result_id": payload.source_result_id,
            "expected_workspace_version": payload.expected_workspace_version,
        },
    )

    def call() -> SavedTripCreatedOut:
        replay = store.trip_event_result(
            user_id=user.id,
            client_event_id=payload.client_event_id,
            request_fingerprint=fingerprint,
        )
        if replay is not None:
            return _created_from_event(replay)

        session = _owned_session(store, user, payload.session_id)
        if session.saved_trip_id is not None:
            raise _already_saved(session.saved_trip_id)
        report, report_json = _selected_report(
            store,
            user,
            session,
            source_result_id=payload.source_result_id,
            expected_workspace_version=payload.expected_workspace_version,
        )
        spec = report.trip_spec
        trip_id = uuid4().hex
        now = now_utc()
        attached = PlanningSession.model_validate(
            session.model_copy(
                update={
                    "saved_trip_id": trip_id,
                    "version": session.version + 1,
                    "updated_at": now,
                }
            ).model_dump()
        )
        try:
            result = store.save_trip_with_revision(
                user_id=user.id,
                trip_id=trip_id,
                title=payload.title
                or f"{place_name(spec.origin_city)} → {place_name(spec.destination_city)}"
                f" · {spec.start_date.isoformat()}",
                origin_city=spec.origin_city,
                destination_city=spec.destination_city,
                start_date=spec.start_date,
                end_date=spec.end_date,
                raw_request=compile_confirmed_input(session.confirmed_briefs[-1]).raw_request,
                trip_spec_json=spec.model_dump_json(),
                trace_id=report.trace_id,
                report_json=report_json,
                now=now,
                attach_session=PlanningSessionRepository.snapshot_of(attached),
                expected_session_version=session.version,
                post_plan_session_id=session.id if payload.source_result_id is not None else None,
                expected_post_plan_workspace_version=payload.expected_workspace_version,
                source_result_id=payload.source_result_id,
                client_event_id=payload.client_event_id,
                request_fingerprint=fingerprint,
            )
        except StalePlanningSessionError:
            # Someone advanced the session first. If that was a competing save the
            # session now names its trip; either way nothing of ours was written.
            current = _owned_session(store, user, payload.session_id)
            if current.saved_trip_id is not None:
                raise _already_saved(current.saved_trip_id) from None
            raise _error(
                status.HTTP_409_CONFLICT,
                "STALE_SESSION",
                "This planning session changed. Reload it and try again.",
            ) from None
        return _created(result)

    created: SavedTripCreatedOut = _handle(call)
    return created


@router.post(
    "/{trip_id}/revisions",
    response_model=RevisionOut,
    status_code=201,
    responses=_errors(401, 403, 404, 409, 410, 413, 422, 503),
)
def append_revision(
    request: Request,
    trip_id: str,
    payload: AppendRevisionIn,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> RevisionOut:
    """Append the attached session's *current* plan to the trip as the next revision."""
    require_csrf(request)
    fingerprint = trip_event_fingerprint(
        "append_revision",
        trip_id=trip_id,
        fields={
            "session_id": payload.session_id,
            "source_result_id": payload.source_result_id,
            "expected_workspace_version": payload.expected_workspace_version,
        },
    )

    def call() -> RevisionOut:
        store.get_trip(user.id, trip_id)  # 404 for missing and for not-yours alike
        replay = store.trip_event_result(
            user_id=user.id,
            client_event_id=payload.client_event_id,
            request_fingerprint=fingerprint,
        )
        if replay is not None:
            return RevisionOut.of_stored(TripRevision.model_validate_json(replay))

        session = _owned_session(store, user, payload.session_id)
        if session.saved_trip_id != trip_id:
            raise _error(
                status.HTTP_409_CONFLICT,
                "SESSION_NOT_ATTACHED",
                "That planning session is not the one this trip was saved from.",
            )
        report, report_json = _selected_report(
            store,
            user,
            session,
            source_result_id=payload.source_result_id,
            expected_workspace_version=payload.expected_workspace_version,
        )
        revision = store.add_revision(
            user_id=user.id,
            trip_id=trip_id,
            trace_id=report.trace_id,
            report_json=report_json,
            now=now_utc(),
            client_event_id=payload.client_event_id,
            post_plan_session_id=session.id if payload.source_result_id is not None else None,
            expected_post_plan_workspace_version=payload.expected_workspace_version,
            source_result_id=payload.source_result_id,
            request_fingerprint=fingerprint,
        )
        return RevisionOut.of_stored(revision)

    appended: RevisionOut = _handle(call)
    return appended


# --------------------------------------------------------------------------- #
# Read routes                                                                   #
# --------------------------------------------------------------------------- #


@router.get("", response_model=list[TripSummaryOut], responses=_errors(401, 503))
def list_trips(
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> list[TripSummaryOut]:
    """The caller's saved trips, newest first. Summaries only: no report bodies."""
    listing: list[TripSummaryOut] = _handle(
        lambda: [TripSummaryOut.of(o.trip, o.revisions) for o in store.trip_overviews(user.id)]
    )
    return listing


@router.get("/{trip_id}", response_model=TripDetailOut, responses=_errors(401, 404, 422, 503))
def get_trip(
    trip_id: str,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> TripDetailOut:
    detail: TripDetailOut = _handle(
        lambda: TripDetailOut.detail(store.trip_overview(user.id, trip_id))
    )
    return detail


@router.delete("/{trip_id}", status_code=204, responses=_errors(401, 403, 404, 409, 422, 503))
def delete_trip(
    request: Request,
    trip_id: str,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
    client_event_id: Annotated[EventId | None, Query()] = None,
) -> Response:
    """Hard-delete a trip, all its revisions and the planning session attached to it.

    There is no tombstone. With a ``client_event_id`` a retried delete replays as 204
    rather than reporting the 404 a genuine second delete gets.
    """
    require_csrf(request)
    removed: bool = _handle(
        lambda: store.delete_trip(
            user.id,
            trip_id,
            client_event_id=client_event_id,
            request_fingerprint=trip_event_fingerprint("delete", trip_id=trip_id),
            now=now_utc(),
        )
    )
    if not removed:
        raise _trip_not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{trip_id}/revisions/{revision}",
    response_model=RevisionOut,
    responses=_errors(401, 404, 422, 503),
)
def get_revision(
    trip_id: str,
    revision: RevisionNumber,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> RevisionOut:
    """One stored revision, with its report returned exactly as it was stored.

    The report is parsed as a plain JSON object and **not** validated through
    ``FinalReport``: a snapshot written under an older schema must read back as it
    was computed, flagged by ``is_current_schema``, not silently reshaped.
    """
    stored: RevisionOut = _handle(
        lambda: RevisionOut.of_stored(store.get_revision(user.id, trip_id, revision))
    )
    return stored


class ChecklistIn(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    done: list[Annotated[int, Field(ge=0)]] = Field(max_length=200)


class ChecklistOut(BaseModel):
    """The ticked steps, by their place in this version's ``booking_checklist``."""

    model_config = ConfigDict(extra="forbid")

    revision: int
    done: list[int]


@router.get(
    "/{trip_id}/revisions/{revision}/checklist",
    response_model=ChecklistOut,
    responses=_errors(401, 404, 422, 503),
)
def get_checklist(
    trip_id: str,
    revision: RevisionNumber,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> ChecklistOut:
    done: list[int] = _handle(lambda: store.checklist_ticks(user.id, trip_id, revision))
    return ChecklistOut(revision=revision, done=done)


@router.put(
    "/{trip_id}/revisions/{revision}/checklist",
    response_model=ChecklistOut,
    responses=_errors(401, 403, 404, 422, 503),
)
def put_checklist(
    request: Request,
    trip_id: str,
    revision: RevisionNumber,
    payload: ChecklistIn,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> ChecklistOut:
    """Keep the traveler's ticks. They are notes beside the plan: the plan stays as saved."""
    require_csrf(request)
    done: list[int] = _handle(
        lambda: store.set_checklist_ticks(user.id, trip_id, revision, payload.done, now=now_utc())
    )
    return ChecklistOut(revision=revision, done=done)


# --------------------------------------------------------------------------- #
# Re-run: fresh prices, appended server-side as the next revision                #
# --------------------------------------------------------------------------- #
#
# A re-run is a durable ``planning_jobs`` row (kind ``rerun``). Its start event id, the
# one-live-re-run-per-trip rule and its outcome all live in the accounts database, so
# they survive a restart: replaying a start returns the original job and dispatches
# nothing; a job left queued/running by a dead process reads as interrupted (code
# ``JOB_INTERRUPTED``) and the trip is simply unchanged; a new ``client_event_id`` is the
# explicit retry. The revision is appended by the job's finalizer *before* the job is
# published complete, idempotently on ``rerun:<job_id>``, so "complete" always means the
# revision exists and a half-written revision is impossible.


class RerunIn(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    client_event_id: EventId


class RerunStartedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str


class RerunErrorOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class RerunStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    status: Literal["queued", "running", "complete", "failed", "needs_clarification"]
    stage: str | None = None
    revision: int | None = None
    error: RerunErrorOut | None = None


def _append_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, UnknownTripError):
        return "TRIP_NOT_FOUND", "The trip was deleted before the re-run finished."
    if isinstance(exc, RevisionLimitReachedError):
        return "REVISION_LIMIT_REACHED", "This trip has reached its maximum number of revisions."
    if isinstance(exc, ReportTooLargeError):
        return "REPORT_TOO_LARGE", "This plan is too large to store."
    return "RERUN_NOT_SAVED", "The re-run finished but could not be saved."


def _rerun_finalizer(store: AccountStore, *, user_id: str, trip_id: str, job_id: str) -> Finalizer:
    """Append the finished plan as the next revision, once, before the job reads complete.

    Idempotent on the job id (``rerun:<job_id>``). Any failure is returned as a typed job
    failure; the trip is then unchanged.
    """

    def finalize(report: FinalReport) -> dict[str, int]:
        try:
            revision = store.add_revision(
                user_id=user_id,
                trip_id=trip_id,
                trace_id=report.trace_id,
                report_json=report.model_dump_json(),
                now=now_utc(),
                system_event_id=f"rerun:{job_id}",
                request_fingerprint=trip_event_fingerprint(
                    "rerun_complete", trip_id=trip_id, fields={"job_id": job_id}
                ),
                operation="rerun_complete",
            )
        except Exception as exc:  # a worker thread must never die with an unrecorded outcome
            code, message = _append_error(exc)
            raise JobFinalizeError(code, message) from exc
        return {"revision": revision.revision}

    return finalize


def _prepare_rerun(
    store: AccountStore, user: User, trip_id: str, job_id: str
) -> tuple[PlanningSession, tuple[Any, ...], dict[str, Any]]:
    """Everything a re-run needs, built before any job is recorded. Calls nothing external."""
    snapshot = store.planning_session_for_trip(user.id, trip_id)
    session: PlanningSession | None = None
    if snapshot is not None:
        try:
            session = PlanningSession.model_validate_json(snapshot.payload_json)
        except ValidationError:
            session = None  # a stored session we can no longer read cannot be planned from
    if session is None or not session.confirmed_briefs:
        raise _error(
            status.HTTP_409_CONFLICT,
            "TRIP_NOT_RERUNNABLE",
            "This trip has no confirmed brief to plan again from.",
        )
    # Fresh prices means fresh inputs: the caller's *current* wallet replaces the one
    # frozen in the brief; everything else about the confirmed brief is kept.
    wallet = build_user_wallet(store.wallet_entries(user.id))
    latest = session.confirmed_briefs[-1]
    confirmed = compile_confirmed_input(
        latest.model_copy(update={"brief": latest.brief.model_copy(update={"wallet": wallet})})
    )
    from agents.llm_factory import build_llm_client
    from api.main import (
        app,
        get_booking_date,
        get_kb,
        get_llm,
        get_place_registry,
        get_trace_dir,
    )

    kb = get_kb()
    service = build_travel_service(
        kb,
        plan_id=f"{session.id}:rerun:{job_id}",
        country=session.home.home_country,
        user_id=user.id,
        now=lambda: datetime.now(UTC),
    )
    request = TripIntakeRequest(raw_request=confirmed.raw_request, wallet=wallet)
    current_llm = (
        app.dependency_overrides[get_llm]() if get_llm in app.dependency_overrides else get_llm()
    )
    from agents.claude_client import AnthropicMessagesClient
    from agents.llm import RefusalLLMClient

    if isinstance(current_llm, (RefusalLLMClient, AnthropicMessagesClient)):
        planning_llm = build_llm_client("pipeline", plan_id=job_id, user_id=session.user_id)
    else:
        planning_llm = current_llm
    run_args = (
        request,
        kb,
        planning_llm,
        get_place_registry(),
        get_booking_date(),
        get_trace_dir(),
    )
    return (
        session,
        run_args,
        {
            "confirmed_input": confirmed,
            "inventory_service": service,
            "owner_id": session.user_id,
        },
    )


def _dispatch_rerun(job_id: str, run_args: tuple[Any, ...], run_kwargs: dict[str, Any]) -> None:
    from api.main import _run_job

    thread = threading.Thread(
        target=_run_job, args=(job_id, *run_args), kwargs=run_kwargs, daemon=True
    )
    thread.start()


@router.post(
    "/{trip_id}/reruns",
    response_model=RerunStartedOut,
    status_code=202,
    responses=_errors(401, 403, 404, 409, 422, 429, 503),
)
def start_rerun(
    request: Request,
    trip_id: str,
    payload: RerunIn,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> RerunStartedOut:
    """Plan a saved trip again with current prices; the result becomes the next revision."""
    require_csrf(request)
    overview: TripOverview = _handle(lambda: store.trip_overview(user.id, trip_id))
    fingerprint = trip_event_fingerprint("rerun", trip_id=trip_id)
    # A repeated start (a retry, a double click, a request replayed after a restart) is
    # answered from the stored job and dispatches nothing.
    prior = _handle(lambda: store.planning_job_for_start_event(user.id, payload.client_event_id))
    if prior is not None:
        if prior.start_fingerprint != fingerprint:
            raise _error(
                status.HTTP_409_CONFLICT,
                "IDEMPOTENCY_KEY_REUSED",
                "This client event id was already used for a different request.",
            )
        return RerunStartedOut(job_id=prior.job_id)
    if len(overview.revisions) >= account_store.revision_limit():
        raise _error(
            status.HTTP_409_CONFLICT,
            "REVISION_LIMIT_REACHED",
            "This trip has reached its maximum number of revisions.",
        )
    job_id = uuid4().hex
    with planning_slot(request, job_id, user_id=user.id):
        return _start_rerun(store, user, trip_id, job_id, payload.client_event_id, fingerprint)


def _start_rerun(
    store: AccountStore,
    user: User,
    trip_id: str,
    job_id: str,
    client_event_id: str,
    fingerprint: str,
) -> RerunStartedOut:
    # Its store reads (attached session, wallet) are database work like any other: a
    # locked database must be the typed 503, not an unmapped 500.
    session, run_args, run_kwargs = _handle(lambda: _prepare_rerun(store, user, trip_id, job_id))
    started_id, created = _handle(
        lambda: job_manager.start_job(
            job_id,
            owner_id=user.id,
            session_id=session.id,
            store=store,
            kind="rerun",
            trip_id=trip_id,
            start_event_id=client_event_id,
            start_fingerprint=fingerprint,
            one_live_per_trip=True,
            finalizer=_rerun_finalizer(store, user_id=user.id, trip_id=trip_id, job_id=job_id),
        )
    )
    if not created:  # a concurrent identical start won the race: it is the one that runs
        job_manager.release_slot(job_id)
        return RerunStartedOut(job_id=started_id)
    try:
        _dispatch_rerun(job_id, run_args, run_kwargs)
    except BaseException:
        # The row is committed but no worker will ever run: say so rather than leave it queued.
        job_manager.complete(
            job_id,
            "failed",
            error={
                "code": "RERUN_NOT_STARTED",
                "message": "The re-run could not be started.",
                "trace_id": "",
            },
        )
        raise
    return RerunStartedOut(job_id=job_id)


@router.get(
    "/{trip_id}/reruns/{job_id}",
    response_model=RerunStatusOut,
    responses=_errors(401, 404, 422, 503),
)
def rerun_status(
    trip_id: str,
    job_id: str,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> RerunStatusOut:
    """Progress of a re-run, read from the stored job: it survives a restart.

    A re-run whose worker was lost in a restart reads ``failed`` with code
    ``JOB_INTERRUPTED``; the trip is unchanged and nothing was repeated automatically.
    """
    _handle(lambda: store.get_trip(user.id, trip_id))
    state = _handle(lambda: job_manager.get_job(job_id, store))
    if (
        state is None
        or state.kind != "rerun"
        or state.owner_id != user.id
        or state.trip_id != trip_id
    ):
        raise _error(status.HTTP_404_NOT_FOUND, "RERUN_NOT_FOUND", "No such re-run.")
    error: RerunErrorOut | None = None
    if state.status == "failed":
        typed = JobError.model_validate(state.error) if state.error is not None else None
        error = (
            RerunErrorOut(code=typed.code, message=typed.message)
            if typed is not None
            else RerunErrorOut(code="PIPELINE_ERROR", message="Planning failed.")
        )
    return RerunStatusOut(
        job_id=job_id,
        status=cast(
            Literal["queued", "running", "complete", "failed", "needs_clarification"],
            state.status,
        ),
        stage=state.stage,
        revision=state.revision if state.status == "complete" else None,
        error=error,
    )
