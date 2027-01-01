"""Authenticated CP2 conversational planning API.

This module is a thin HTTP adapter around the pure planning domain and the
bounded CP3 assistant service. It owns no provider discovery. In particular,
the only transition that starts the legacy planner is an explicit, successful
confirmation of a server-assembled Trip Brief.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from accounts.models import (
    JOB_INTERRUPTED_CODE,
    ConstraintPreferences,
    ExperiencePreferences,
    FlightPreferences,
    OptimizationPreferences,
    RhythmPreferences,
    StayPreferences,
    TravelPreferenceProfile,
    User,
)
from accounts.projection import build_user_wallet
from accounts.store import AccountStore, ReportTooLargeError, StalePlanningSessionError
from agents.interview_assistant import INTERPRETABLE_QUESTIONS, get_interview_llm
from agents.llm import LLMClient
from agents.models import FinalReport, JobError, PlanJobStatus, SectionState
from agents.pipeline import build_region_capability
from agents.places import home_country_of
from agents.refinements import RefinementLimitReached
from api.access import limited
from api.auth import current_user, get_store, now_utc, require_csrf
from api.interview_assistance import (
    AssistanceIdempotencyConflict,
    AssistanceInProgress,
    fingerprint,
    interpret_answer,
    recover_interrupted_requests,
    run_adaptive_review,
)
from api.job_manager import job_manager
from api.limits import PLANNING_LIMIT_RESPONSES, RATE_LIMIT_RESPONSES, planning_slot
from core.models import UserWallet
from core.strict import WholeNumbers
from core.trip_models import HOME_CURRENCY_BY_COUNTRY, ItineraryEdit
from planning.answers import (
    AnswerPayload,
    InterviewAnswer,
    QuestionId,
    TripEssentialsPayload,
)
from planning.assistance import AnswerCandidate, AssistanceDiagnostic, InterviewContradiction
from planning.brief import (
    BriefAlreadyConfirmedError,
    BriefMismatchError,
    BriefNotReadyError,
    assemble_trip_brief,
    confirm_trip_brief,
)
from planning.contracts import (
    ConversationEvent,
    PlanningSession,
    PlanningSessionStatus,
    ProfileUpdateProposal,
    TravelerHomeContext,
    TripBrief,
)
from planning.policy import (
    BackNavigationError,
    DelegationNotAllowedError,
    PartyMismatchError,
    PlanningPolicyError,
    StaleSessionVersionError,
    UnexpectedQuestionError,
    amend_answer,
    go_back,
    interview_progress,
    next_question,
    record_answer,
    start_interview,
)
from planning.question_catalog import DEFAULT_QUESTION_CATALOG, QuestionDefinition
from planning.repository import PlanningSessionRepository
from storage.database import database_url, held_across_processes

router = APIRouter(prefix="/planning", tags=["planning"])


class _ConfirmLockEntry:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.references = 0


_CONFIRM_LOCKS: dict[str, _ConfirmLockEntry] = {}
_CONFIRM_LOCKS_GUARD = threading.Lock()
_MAX_CONFIRM_LOCKS = 1024
_PREFERENCES_LOCK = threading.Lock()


@contextmanager
def _confirmation_guard(session_id: str) -> Iterator[None]:
    """One confirmation of a session at a time, in this process and in every other."""
    with _thread_confirmation_guard(session_id):
        if database_url() is None:  # one process: the thread lock is the whole guard
            yield
            return
        with held_across_processes(AccountStore.open().engine, f"planning-confirm:{session_id}"):
            yield


@contextmanager
def _thread_confirmation_guard(session_id: str) -> Iterator[None]:
    with _CONFIRM_LOCKS_GUARD:
        entry = _CONFIRM_LOCKS.setdefault(session_id, _ConfirmLockEntry())
        entry.references += 1
        # Waiting callers count as references too. Eviction therefore cannot
        # create two locks for one session id while a waiter holds an old ref.
        if len(_CONFIRM_LOCKS) > _MAX_CONFIRM_LOCKS:
            for key, candidate in list(_CONFIRM_LOCKS.items()):
                if key != session_id and candidate.references == 0:
                    del _CONFIRM_LOCKS[key]
                    if len(_CONFIRM_LOCKS) <= _MAX_CONFIRM_LOCKS:
                        break
    try:
        with entry.lock:
            yield
    finally:
        with _CONFIRM_LOCKS_GUARD:
            entry.references -= 1
            if entry.references == 0 and len(_CONFIRM_LOCKS) > _MAX_CONFIRM_LOCKS:
                # Opportunistically trim the oldest idle entries. No active or
                # waiting entry is ever removed.
                for key, candidate in list(_CONFIRM_LOCKS.items()):
                    if candidate.references == 0:
                        del _CONFIRM_LOCKS[key]
                        if len(_CONFIRM_LOCKS) <= _MAX_CONFIRM_LOCKS:
                            break


class ErrorOut(BaseModel):
    code: str
    message: str


class AnswerRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    question_id: QuestionId
    expected_version: int = Field(ge=0)
    payload: AnswerPayload | None = None
    delegated: bool = False
    memory_scope: Literal["trip_only", "propose_profile_update"] = "trip_only"
    client_event_id: str = Field(min_length=1, max_length=128)


class SkipRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    question_id: QuestionId
    expected_version: int = Field(ge=0)
    client_event_id: str = Field(min_length=1, max_length=128)


class BackRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    client_event_id: str = Field(min_length=1, max_length=128)


class AmendRequest(AnswerRequest):
    expected_version: int = Field(ge=0)


class InterpretRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    question_id: QuestionId
    expected_version: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=1000)
    client_event_id: str = Field(min_length=1, max_length=128)


class VersionRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)


class ConfirmRequest(VersionRequest):
    brief: TripBrief
    client_event_id: str = Field(min_length=1, max_length=128)


class PreferencePatch(WholeNumbers):
    """Partial group replacement. Unspecified groups are preserved."""

    model_config = ConfigDict(extra="forbid")
    flight: FlightPreferences | None = None
    stay: StayPreferences | None = None
    rhythm: RhythmPreferences | None = None
    experiences: ExperiencePreferences | None = None
    constraints: ConstraintPreferences | None = None
    optimization: OptimizationPreferences | None = None


class ControlOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    value: str
    label: str


class SelectControl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal[
        "purpose_party",
        "budget_objective",
        "flight",
        "stay",
        "rhythm",
        "experiences_food",
    ]
    allow_skip: bool
    options: list[ControlOption]


class TripEssentialsControl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal["trip_essentials"]
    allow_skip: Literal[False]
    fields: list[
        Literal[
            "origin",
            "destination",
            "start_date",
            "end_date",
            "travelers",
            "date_flexibility_days",
        ]
    ]
    options: list[ControlOption] = Field(default_factory=list)
    optional_fields: list[Literal["date_flexibility_days"]] = Field(default_factory=list)


class HardConstraintsControl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal["hard_constraints"]
    allow_skip: Literal[False]
    fields: list[
        Literal[
            "has_constraints",
            "dietary",
            "accessibility",
            "exclusions",
            "immovable_events",
        ]
    ]
    options: list[ControlOption] = Field(default_factory=list)


class AdaptiveTextControl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal["text"]
    allow_skip: bool
    options: list[ControlOption] = Field(default_factory=list)


QuestionControl = Annotated[
    SelectControl | TripEssentialsControl | HardConstraintsControl | AdaptiveTextControl,
    Field(discriminator="type"),
]


class QuestionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: QuestionId
    prompt: str
    phase: str
    answer_kind: str
    required: bool
    allow_delegate: bool
    control: QuestionControl


class ProgressOut(BaseModel):
    completed: int
    minimum_total: int
    maximum_total: int
    status: PlanningSessionStatus


class SessionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    user_id: str
    status: PlanningSessionStatus
    version: int
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    current_question: QuestionOut | None
    suggested_question_ids: list[QuestionId]
    progress: ProgressOut
    answers: dict[QuestionId, InterviewAnswer]
    events: list[ConversationEvent]
    assistance_status: str
    interview_llm_calls: int = 0
    assistance_pending: bool = False
    assistance_diagnostics: list[AssistanceDiagnostic] = Field(default_factory=list)
    pending_answer: AnswerCandidate | None = None
    contradictions: list[InterviewContradiction] = Field(default_factory=list)
    pending_profile_updates: list[ProfileUpdateProposal]
    # The wallet this session will actually plan with. Snapshotted from the
    # account's wallet entries when the session started (A3) -- deliberately
    # the session's copy rather than a live re-read, so the review step shows
    # what confirmation will really use even if the account changed since.
    wallet: UserWallet
    brief: TripBrief | None = None
    planning_job_id: str | None = None
    planning_error: str | None = None
    # The saved trip this session's plan was stored as, so a reloaded page knows it is saved.
    saved_trip_id: str | None = None
    question_catalog: list[QuestionOut] = Field(default_factory=list)


class SessionSummaryOut(BaseModel):
    """Enough to recognise a trip and pick it up again; never the answers themselves."""

    model_config = ConfigDict(extra="forbid")
    id: str
    status: PlanningSessionStatus
    updated_at: datetime
    origin: str | None = None
    destination: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    answered: int
    saved_trip_id: str | None = None


class PreferenceOut(BaseModel):
    profile: TravelPreferenceProfile


class ConfirmOut(SessionOut):
    job_id: str


class ConfirmedEditRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    edit: ItineraryEdit
    expected_inventory_revision: int = Field(ge=1)


class ConfirmedProseRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")
    expected_inventory_revision: int = Field(ge=1)


PreferenceSection = Literal[
    "flight", "stay", "rhythm", "experiences", "constraints", "optimization"
]


def _question_out(definition: QuestionDefinition | None) -> QuestionOut | None:
    if definition is None:
        return None
    # Controls are declarative and closed; the client renders them without
    # parsing assistant prose. Option vocabularies remain in the typed payload
    # models and are intentionally not duplicated as business logic here.
    option_sets: dict[str, list[dict[str, str]]] = {
        "purpose_party": [
            {"value": value, "label": label}
            for value, label in (
                ("leisure", "Leisure"),
                ("work", "Work"),
                ("celebration", "Celebration"),
                ("family", "Family"),
                ("mixed", "A mix"),
            )
        ],
        "budget_objective": [
            {"value": value, "label": label}
            for value, label in (
                ("lowest_cash", "Lowest cash"),
                ("highest_value", "Best value"),
                ("convenience", "Convenience"),
                ("balanced", "Balanced"),
            )
        ],
        "flight": [
            {"value": value, "label": label}
            for value, label in (
                ("economy", "Economy"),
                ("premium_economy", "Premium economy"),
                ("business", "Business"),
                ("first", "First"),
                ("no_preference", "No preference"),
            )
        ],
        "stay": [
            {"value": value, "label": label}
            for value, label in (
                ("location", "Location first"),
                ("price", "Price first"),
                ("balanced", "Balanced"),
                ("no_preference", "No preference"),
            )
        ],
        "rhythm": [
            {"value": value, "label": label}
            for value, label in (
                ("relaxed", "Relaxed"),
                ("moderate", "Moderate"),
                ("packed", "Packed"),
                ("no_preference", "No preference"),
            )
        ],
        "experiences_food": [
            {"value": value, "label": label}
            for value, label in (
                ("iconic", "Iconic highlights"),
                ("balanced", "A mix"),
                ("local", "Local and hidden"),
                ("no_preference", "No preference"),
            )
        ],
    }
    options = [ControlOption(**option) for option in option_sets.get(definition.answer_kind, [])]
    control: QuestionControl
    if definition.answer_kind == "trip_essentials":
        control = TripEssentialsControl(
            type="trip_essentials",
            fields=[
                "origin",
                "destination",
                "start_date",
                "end_date",
                "travelers",
            ],
            allow_skip=False,
            optional_fields=["date_flexibility_days"],
        )
    elif definition.answer_kind == "hard_constraints":
        control = HardConstraintsControl(
            type="hard_constraints",
            fields=[
                "has_constraints",
                "dietary",
                "accessibility",
                "exclusions",
                "immovable_events",
            ],
            allow_skip=False,
        )
    elif definition.answer_kind == "adaptive_detail":
        control = AdaptiveTextControl(type="text", allow_skip=definition.allow_delegate)
    else:
        # Every non-structured answer kind is a closed select control above.
        control = SelectControl(
            type=definition.answer_kind,
            allow_skip=definition.allow_delegate,
            options=options,
        )
    return QuestionOut(
        id=definition.id,
        prompt=definition.prompt,
        phase=definition.phase,
        answer_kind=definition.answer_kind,
        required=definition.required,
        allow_delegate=definition.allow_delegate,
        control=control,
    )


def _session_out(session: PlanningSession) -> SessionOut:
    brief: TripBrief | None = None
    if session.status is PlanningSessionStatus.REVIEWING:
        brief = assemble_trip_brief(session)
    elif session.confirmed_briefs:
        brief = session.confirmed_briefs[-1].brief
    progress = interview_progress(session)
    catalog: list[QuestionOut] = []
    for definition in DEFAULT_QUESTION_CATALOG:
        rendered = _question_out(definition)
        if rendered is not None:
            catalog.append(rendered)
    current_question = _question_out(next_question(session))
    if current_question and current_question.id in session.personalized_wording:
        current_question = current_question.model_copy(
            update={"prompt": session.personalized_wording[current_question.id]}
        )
    return SessionOut(
        id=session.id,
        user_id=session.user_id,
        status=session.status,
        version=session.version,
        created_at=session.created_at,
        updated_at=session.updated_at,
        expires_at=session.expires_at,
        current_question=current_question,
        suggested_question_ids=session.suggested_question_ids,
        progress=ProgressOut(**progress.model_dump()),
        answers=session.answers,
        events=session.events,
        assistance_status=session.assistance_status.value,
        interview_llm_calls=session.interview_llm_calls,
        assistance_pending=any(
            row.status == "reserved" for row in session.assistance_requests.values()
        ),
        assistance_diagnostics=session.assistance_diagnostics,
        pending_answer=session.pending_answer,
        contradictions=session.contradictions,
        pending_profile_updates=session.pending_profile_updates,
        wallet=session.wallet,
        brief=brief,
        planning_job_id=session.planning_job_id,
        planning_error=session.planning_error,
        saved_trip_id=session.saved_trip_id,
        question_catalog=catalog,
    )


def interview_llm(session_id: str, user: Annotated[User, Depends(current_user)]) -> LLMClient:
    """The interview's model, charged to the signed-in traveler and this planning session."""
    return get_interview_llm(user_id=user.id, session_id=session_id)


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _repo(store: AccountStore) -> PlanningSessionRepository:
    return PlanningSessionRepository(store)


def _get_session(repo: PlanningSessionRepository, user: User, session_id: str) -> PlanningSession:
    session = repo.get(user_id=user.id, session_id=session_id)
    if session is None:
        raise _error(404, "SESSION_NOT_FOUND", "Planning session not found")
    if session.expires_at <= now_utc() and session.saved_trip_id is None:
        raise _error(410, "SESSION_EXPIRED", "Planning session has expired")
    return session


def _append_event(
    session: PlanningSession,
    *,
    event_id: str,
    kind: Literal[
        "assistant_question",
        "user_answer",
        "assistant_acknowledgement",
        "brief_review",
        "system_progress",
        "error",
    ],
    text: str,
    now: datetime,
    question_id: QuestionId | None = None,
) -> PlanningSession:
    if any(event.id == event_id for event in session.events):
        return session
    candidate = session.model_copy(
        update={
            "events": [
                *session.events,
                ConversationEvent(
                    id=event_id,
                    kind=kind,
                    text=text,
                    question_id=question_id,
                    created_at=now,
                ),
            ]
        }
    )
    return PlanningSession.model_validate(candidate.model_dump())


def _profile_for_user(
    store: AccountStore, user: User
) -> tuple[TravelerHomeContext, TravelPreferenceProfile | None, UserWallet]:
    profile = store.get_profile(user.id)
    preferences = store.get_travel_preferences(user.id)
    entries = store.wallet_entries(user.id)
    wallet = build_user_wallet(entries)
    if profile is None:
        return TravelerHomeContext(home_country="IN", home_currency="INR"), preferences, wallet
    return (
        TravelerHomeContext(
            home_country=profile.home_country,
            home_currency=profile.home_currency,
            default_origin=profile.origin_city,
        ),
        preferences,
        wallet,
    )


@router.get("/preferences", response_model=PreferenceOut)
def get_preferences(
    user: Annotated[User, Depends(current_user)], store: Annotated[AccountStore, Depends(get_store)]
) -> PreferenceOut:
    profile = store.get_travel_preferences(user.id)
    if profile is None:
        now = now_utc()
        profile = TravelPreferenceProfile(user_id=user.id, updated_at=now)
    return PreferenceOut(profile=profile)


@router.patch("/preferences", response_model=PreferenceOut)
def patch_preferences(
    body: PreferencePatch,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> PreferenceOut:
    require_csrf(request)
    with _PREFERENCES_LOCK, held_across_processes(store.engine, f"preferences:{user.id}"):
        existing = store.get_travel_preferences(user.id)
        now = now_utc()
        if existing is None:
            existing = TravelPreferenceProfile(user_id=user.id, updated_at=now)
        # Use model instances, not ``model_dump`` dictionaries, so Pydantic's
        # nested validators remain authoritative during the replacement.
        updates = {name: getattr(body, name) for name in body.model_fields_set}
        candidate = existing.model_copy(update={**updates, "updated_at": now})
        profile = TravelPreferenceProfile.model_validate(candidate.model_dump())
        store.put_travel_preferences(profile)
    return PreferenceOut(profile=profile)


@router.put("/preferences", response_model=PreferenceOut)
def replace_preferences(
    body: TravelPreferenceProfile,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> PreferenceOut:
    require_csrf(request)
    if body.user_id != user.id:
        raise _error(403, "USER_SCOPE", "Preference profile belongs to another user")
    profile = body.model_copy(update={"updated_at": now_utc()})
    store.put_travel_preferences(profile)
    return PreferenceOut(profile=profile)


@router.delete("/preferences/{section}", response_model=PreferenceOut)
def remove_preferences(
    section: PreferenceSection,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> PreferenceOut:
    """Explicitly remove one durable preference group; never an implicit reset."""
    require_csrf(request)
    with _PREFERENCES_LOCK, held_across_processes(store.engine, f"preferences:{user.id}"):
        existing = store.get_travel_preferences(user.id)
        now = now_utc()
        if existing is None:
            existing = TravelPreferenceProfile(user_id=user.id, updated_at=now)
        empty_groups: dict[str, Any] = {
            "flight": FlightPreferences(),
            "stay": StayPreferences(),
            "rhythm": RhythmPreferences(),
            "experiences": ExperiencePreferences(),
            "constraints": ConstraintPreferences(),
            "optimization": OptimizationPreferences(),
        }
        candidate = existing.model_copy(update={section: empty_groups[section], "updated_at": now})
        profile = TravelPreferenceProfile.model_validate(candidate.model_dump())
        store.put_travel_preferences(profile)
    return PreferenceOut(profile=profile)


@router.post(
    "/sessions",
    response_model=SessionOut,
    status_code=201,
    responses=RATE_LIMIT_RESPONSES,
    dependencies=[Depends(limited("sessions"))],
)
def create_session(
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SessionOut:
    require_csrf(request)
    home, preferences, wallet = _profile_for_user(store, user)
    now = now_utc()
    session = start_interview(
        user_id=user.id,
        session_id=uuid4().hex,
        home=home,
        wallet=wallet,
        profile_defaults=preferences,
        now=now,
        expires_at=now + timedelta(days=30),
    )
    first_question = next_question(session)
    session = _append_event(
        session,
        event_id=f"{session.id}:question:0",
        kind="assistant_question",
        question_id=session.current_question_id,
        text=first_question.prompt if first_question is not None else "Let's plan your trip.",
        now=now,
    )
    _repo(store).create(session)
    return _session_out(session)


# A planner's list, not a history: older sessions stay reachable by their own link.
_LISTED_SESSIONS = 10


@router.get("/sessions", response_model=list[SessionSummaryOut])
def list_sessions(
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> list[SessionSummaryOut]:
    """The caller's started trips, most recent first, so one can be picked up again."""
    now = now_utc()
    started = [
        session
        for session in _repo(store).list_for_user(user.id)
        if session.answers and (session.expires_at > now or session.saved_trip_id is not None)
    ]
    started.sort(key=lambda session: (session.updated_at, session.id), reverse=True)
    summaries: list[SessionSummaryOut] = []
    for session in started[:_LISTED_SESSIONS]:
        answer = session.answers.get(QuestionId.TRIP_ESSENTIALS)
        trip = answer.payload if answer is not None else None
        essentials = trip if isinstance(trip, TripEssentialsPayload) else None
        summaries.append(
            SessionSummaryOut(
                id=session.id,
                status=session.status,
                updated_at=session.updated_at,
                origin=essentials.origin if essentials else None,
                destination=essentials.destination if essentials else None,
                start_date=essentials.start_date if essentials else None,
                end_date=essentials.end_date if essentials else None,
                answered=len(session.answers),
                saved_trip_id=session.saved_trip_id,
            )
        )
    return summaries


@router.get("/sessions/{session_id}", response_model=SessionOut)
def read_session(
    session_id: str,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SessionOut:
    repo = _repo(store)
    session = _get_session(repo, user, session_id)
    # Recovery is deterministic: a reserved/interrupted review never dispatches
    # again. CAS prevents overwriting an in-flight successful result.
    try:
        stalled = now_utc() - session.updated_at >= timedelta(seconds=30)
        recovered = recover_interrupted_requests(repo, session, now_utc())
        if recovered != session:
            stalled = True
        session = recovered
        active = any(row.status == "reserved" for row in session.assistance_requests.values())
        if session.status is PlanningSessionStatus.AWAITING_ASSISTANT and stalled and not active:
            session = run_adaptive_review(repo, session, None, now_utc)
    except (StalePlanningSessionError, AssistanceInProgress):
        session = _get_session(repo, user, session_id)
    return _session_out(session)


def _typed_answer(body: AnswerRequest, *, now: datetime) -> InterviewAnswer:
    try:
        return InterviewAnswer(
            question_id=body.question_id,
            payload=body.payload,
            delegated=body.delegated,
            memory_scope=body.memory_scope,
            client_event_id=body.client_event_id,
            answered_at=now,
        )
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise _error(422, "INVALID_ANSWER", message) from None


def _home_of_starting_city(
    session: PlanningSession, answer: InterviewAnswer, *, home_saved: bool
) -> PlanningSession:
    """Without a saved home country, a trip is priced in the money of the city it starts from."""
    trip = answer.payload
    if home_saved or not isinstance(trip, TripEssentialsPayload):
        return session
    country = home_country_of(trip.origin)
    if country is None:
        return session
    home = TravelerHomeContext(
        home_country=country, home_currency=HOME_CURRENCY_BY_COUNTRY[country]
    )
    return session.model_copy(update={"home": home})


def _apply_answer(
    session: PlanningSession,
    body: AnswerRequest,
    *,
    now: datetime,
    home_saved: bool,
) -> PlanningSession:
    answer = _typed_answer(body, now=now)
    updated = record_answer(session, answer, expected_version=body.expected_version, now=now)
    updated = _home_of_starting_city(updated, answer, home_saved=home_saved)
    updated = updated.model_copy(
        update={
            "pending_answer": None,
            "contradictions": [
                c for c in updated.contradictions if body.question_id not in c.answer_ids
            ],
        }
    )
    updated = _append_event(
        updated,
        event_id=f"event:{body.client_event_id}",
        kind="user_answer",
        question_id=body.question_id,
        text="Answer recorded.",
        now=now,
    )
    if updated.current_question_id is not None:
        definition = next_question(updated)
        if definition is None:
            raise PlanningPolicyError("current question is missing from catalog")
        updated = _append_event(
            updated,
            event_id=f"{updated.id}:question:{updated.version}",
            kind="assistant_question",
            question_id=updated.current_question_id,
            text=updated.personalized_wording.get(definition.id, definition.prompt),
            now=now,
        )
    return updated


def _answer_fingerprint(action: str, body: AnswerRequest) -> str:
    """What this event asks for. The version is left out: a retry may carry a newer one."""
    asked = body.model_dump(mode="json", exclude={"client_event_id", "expected_version"})
    return fingerprint({"action": action, **asked})


def _already_done(session: PlanningSession, event_id: str, asked: str) -> bool:
    if event_id not in session.processed_event_ids:
        return False
    if session.event_fingerprints.get(event_id, asked) != asked:
        raise _error(409, "IDEMPOTENCY_CONFLICT", "Event id belongs to another request")
    return True


def _with_fingerprint(session: PlanningSession, event_id: str, asked: str) -> PlanningSession:
    return session.model_copy(
        update={"event_fingerprints": {**session.event_fingerprints, event_id: asked}}
    )


@router.post("/sessions/{session_id}/answers", response_model=SessionOut)
def answer_session(
    session_id: str,
    body: AnswerRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
    llm: Annotated[LLMClient, Depends(interview_llm)],
) -> SessionOut:
    require_csrf(request)
    repo = _repo(store)
    session = _get_session(repo, user, session_id)
    asked = _answer_fingerprint("answer", body)
    if _already_done(session, body.client_event_id, asked):
        return _session_out(session)
    if any(row.status == "reserved" for row in session.assistance_requests.values()):
        raise _error(409, "ASSISTANCE_IN_PROGRESS", "Tailored assistance is in progress")
    try:
        updated = _apply_answer(
            session, body, now=now_utc(), home_saved=store.get_profile(user.id) is not None
        )
        updated = _with_fingerprint(updated, body.client_event_id, asked)
        repo.save(updated, expected_version=session.version)
        if updated.status is PlanningSessionStatus.AWAITING_ASSISTANT:
            updated = run_adaptive_review(repo, updated, llm, now_utc)
    except (StaleSessionVersionError, StalePlanningSessionError) as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    except PartyMismatchError as exc:
        raise _error(422, "PARTY_MISMATCH", str(exc)) from None
    except (UnexpectedQuestionError, DelegationNotAllowedError, PlanningPolicyError) as exc:
        raise _error(422, "INVALID_ANSWER", str(exc)) from None
    return _session_out(updated)


@router.post("/sessions/{session_id}/skip", response_model=SessionOut)
def skip_session(
    session_id: str,
    body: SkipRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
    llm: Annotated[LLMClient, Depends(interview_llm)],
) -> SessionOut:
    require_csrf(request)
    body_as_answer = AnswerRequest(
        question_id=body.question_id,
        expected_version=body.expected_version,
        delegated=True,
        client_event_id=body.client_event_id,
    )
    return answer_session(session_id, body_as_answer, request, user, store, llm)


@router.post(
    "/sessions/{session_id}/interpret",
    response_model=SessionOut,
    responses=RATE_LIMIT_RESPONSES,
    dependencies=[Depends(limited("model"))],
)
def interpret_session(
    session_id: str,
    body: InterpretRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
    llm: Annotated[LLMClient, Depends(interview_llm)],
) -> SessionOut:
    require_csrf(request)
    repo = _repo(store)
    session = _get_session(repo, user, session_id)
    key = f"interpret:{body.client_event_id}"
    existing = session.assistance_requests.get(key)
    if existing:
        request_hash = fingerprint(
            {
                "question_id": body.question_id.value,
                "text": body.text,
                "expected_version": body.expected_version,
            }
        )
        if existing.fingerprint != request_hash:
            raise _error(409, "IDEMPOTENCY_CONFLICT", "Event id belongs to another request")
        return _session_out(session)
    if body.question_id not in INTERPRETABLE_QUESTIONS or not body.text.strip():
        raise _error(422, "TYPED_ANSWER_REQUIRED", "Use typed controls for this answer")
    eligible = (
        session.status is PlanningSessionStatus.INTERVIEWING
        and body.question_id == session.current_question_id
    ) or (session.status is PlanningSessionStatus.REVIEWING and body.question_id in session.answers)
    if not eligible or session.confirmed_briefs:
        raise _error(
            422,
            "INVALID_QUESTION",
            "Only the current or an unconfirmed review answer can be interpreted",
        )
    try:
        updated = interpret_answer(
            repo,
            session,
            llm,
            question_id=body.question_id,
            text=body.text,
            client_event_id=body.client_event_id,
            expected_version=body.expected_version,
            clock=now_utc,
        )
    except AssistanceIdempotencyConflict as exc:
        raise _error(409, "IDEMPOTENCY_CONFLICT", str(exc)) from None
    except (StaleSessionVersionError, StalePlanningSessionError) as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    except AssistanceInProgress as exc:
        raise _error(409, "ASSISTANCE_IN_PROGRESS", str(exc)) from None
    return _session_out(updated)


@router.post("/sessions/{session_id}/amend", response_model=SessionOut)
def amend_session(
    session_id: str,
    body: AmendRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SessionOut:
    require_csrf(request)
    repo = _repo(store)
    session = _get_session(repo, user, session_id)
    if session.status is not PlanningSessionStatus.REVIEWING:
        raise _error(409, "NOT_REVIEWING", "Only a reviewable session can be amended")
    asked = _answer_fingerprint("amend", body)
    if _already_done(session, body.client_event_id, asked):
        return _session_out(session)
    if body.expected_version != session.version:
        raise _error(409, "STALE_SESSION", "Session version is stale")
    try:
        answer = _typed_answer(body, now=now_utc())
        updated = amend_answer(
            session, answer, expected_version=body.expected_version, now=now_utc()
        )
        updated = _home_of_starting_city(
            updated, answer, home_saved=store.get_profile(user.id) is not None
        )
        updated = PlanningSession.model_validate(
            updated.model_copy(
                update={
                    "pending_answer": None,
                    "contradictions": [
                        c for c in updated.contradictions if body.question_id not in c.answer_ids
                    ],
                }
            ).model_dump()
        )
        updated = _with_fingerprint(updated, body.client_event_id, asked)
        repo.save(updated, expected_version=session.version)
    except StalePlanningSessionError as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    except PartyMismatchError as exc:
        raise _error(422, "PARTY_MISMATCH", str(exc)) from None
    except PlanningPolicyError as exc:
        raise _error(422, "INVALID_AMENDMENT", str(exc)) from None
    return _session_out(updated)


@router.post("/sessions/{session_id}/back", response_model=SessionOut)
def back_session(
    session_id: str,
    body: BackRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SessionOut:
    require_csrf(request)
    repo = _repo(store)
    session = _get_session(repo, user, session_id)
    asked = fingerprint({"action": "back"})
    if _already_done(session, body.client_event_id, asked):
        return _session_out(session)
    try:
        updated = go_back(session, expected_version=body.expected_version, now=now_utc())
        updated = updated.model_copy(
            update={"processed_event_ids": [*updated.processed_event_ids, body.client_event_id]}
        )
        updated = _with_fingerprint(updated, body.client_event_id, asked)
        updated = PlanningSession.model_validate(updated.model_dump())
        repo.save(updated, expected_version=session.version)
    except (StaleSessionVersionError, StalePlanningSessionError) as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    except (BackNavigationError, PlanningPolicyError) as exc:
        raise _error(422, "INVALID_BACK", str(exc)) from None
    return _session_out(updated)


@router.post(
    "/sessions/{session_id}/profile-updates/{proposal_id}/approve", response_model=SessionOut
)
def approve_profile_update(
    session_id: str,
    proposal_id: str,
    body: VersionRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SessionOut:
    require_csrf(request)
    repo = _repo(store)
    session = _get_session(repo, user, session_id)
    if body.expected_version != session.version:
        raise _error(409, "STALE_SESSION", "Session version is stale")
    proposal = next(
        (p for p in session.pending_profile_updates if p.proposal_id == proposal_id), None
    )
    if proposal is None:
        raise _error(404, "PROPOSAL_NOT_FOUND", "Profile update proposal not found")
    # Persist only after an explicit user action.  A failed profile write
    # raises before the trip/session answer is changed.
    store.put_travel_preferences(proposal.candidate_profile)
    updated = session.model_copy(
        update={
            "pending_profile_updates": [
                p for p in session.pending_profile_updates if p.proposal_id != proposal_id
            ],
            "version": session.version + 1,
            "updated_at": now_utc(),
        }
    )
    updated = PlanningSession.model_validate(updated.model_dump())
    try:
        repo.save(updated, expected_version=session.version)
    except StalePlanningSessionError as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    return _session_out(updated)


@router.get("/sessions/{session_id}/review", response_model=SessionOut)
def review_session(
    session_id: str,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> SessionOut:
    session = _get_session(_repo(store), user, session_id)
    if session.status is not PlanningSessionStatus.REVIEWING:
        raise _error(409, "NOT_READY", "Session is not ready for review")
    return _session_out(session)


def _start_legacy_job(session: PlanningSession, job_id: str) -> None:
    # Imports are local to avoid api.main <-> this router import cycles.  This
    # is the existing non-live pipeline boundary; no provider is touched here.
    from api.confirmed_planning import start_confirmed_job

    start_confirmed_job(session, job_id)


@router.post(
    "/sessions/{session_id}/confirm",
    response_model=ConfirmOut,
    status_code=202,
    responses=PLANNING_LIMIT_RESPONSES,
)
def confirm_session(
    session_id: str,
    body: ConfirmRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> ConfirmOut:
    require_csrf(request)
    repo = _repo(store)
    with _confirmation_guard(session_id):
        session = _get_session(repo, user, session_id)
        if session.contradictions and not session.confirmed_briefs:
            raise _error(
                422,
                "UNRESOLVED_CONTRADICTIONS",
                "Review the conflicting answers before confirming",
            )
        if session.planning_job_id is not None:
            # Repeating one confirmation always answers with the job it started.
            repeated = body.client_event_id in session.processed_event_ids
            if repeated or not _job_is_dead(session, store):
                return ConfirmOut(
                    **_session_out(session).model_dump(), job_id=session.planning_job_id
                )
            # Its worker is gone or it failed, so this confirmation starts a new job.
            session = session.model_copy(
                update={"status": PlanningSessionStatus.FAILED, "planning_job_id": None}
            )
        if (
            body.client_event_id in session.processed_event_ids
            and session.confirmed_briefs
            and session.status is not PlanningSessionStatus.FAILED
        ):
            raise _error(409, "CONFIRMATION_IN_PROGRESS", "Confirmation is already being processed")
        job_id = uuid4().hex
        with planning_slot(request, job_id, user_id=user.id):
            return _confirm_and_start(repo, session, body, user=user, store=store, job_id=job_id)


def _job_is_dead(session: PlanningSession, store: AccountStore) -> bool:
    """Whether the session's job can no longer produce a plan and should not be handed out."""
    if session.saved_trip_id is not None or session.planning_job_id is None:
        return False  # a saved trip keeps its session as it was
    state = job_manager.get_job(session.planning_job_id, store)
    if state is None:
        return now_utc() - session.updated_at >= _JOB_RECORD_GRACE
    return state.to_status(session.planning_job_id).status in ("failed", "needs_clarification")


def _confirm_and_start(
    repo: PlanningSessionRepository,
    session: PlanningSession,
    body: ConfirmRequest,
    *,
    user: User,
    store: AccountStore,
    job_id: str,
) -> ConfirmOut:
    """Record the confirmation and start its worker. The session's confirm lock is held."""
    try:
        if session.status is PlanningSessionStatus.FAILED and session.confirmed_briefs:
            if body.expected_version != session.version:
                raise StaleSessionVersionError("Session version is stale")
            existing_json = session.confirmed_briefs[-1].brief.model_dump_json()
            if body.brief.model_dump_json() != existing_json:
                raise BriefMismatchError("brief does not match the confirmed snapshot")
            confirmed = session.model_copy(
                update={"version": session.version + 1, "updated_at": now_utc()}
            )
        else:
            confirmed = confirm_trip_brief(
                session,
                body.brief,
                expected_version=body.expected_version,
                now=now_utc(),
            )
        confirmed = confirmed.model_copy(
            update={
                "status": PlanningSessionStatus.PLANNING,
                "planning_job_id": job_id,
                "planning_error": None,
                "processed_event_ids": (
                    confirmed.processed_event_ids
                    if body.client_event_id in confirmed.processed_event_ids
                    else [*confirmed.processed_event_ids, body.client_event_id]
                ),
                "updated_at": now_utc(),
                "events": [
                    *confirmed.events,
                    ConversationEvent(
                        id=f"event:{body.client_event_id}",
                        kind="system_progress",
                        text="Trip confirmed. Planning has started.",
                        created_at=now_utc(),
                    ),
                ],
            }
        )
        confirmed = PlanningSession.model_validate(confirmed.model_dump())
        repo.save(confirmed, expected_version=session.version)
    except (BriefNotReadyError, BriefMismatchError) as exc:
        raise _error(422, "BRIEF_NOT_READY", str(exc)) from None
    except BriefAlreadyConfirmedError as exc:
        raise _error(409, "ALREADY_CONFIRMED", str(exc)) from None
    except StaleSessionVersionError as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    except StalePlanningSessionError as exc:
        raise _error(409, "STALE_SESSION", str(exc)) from None
    try:
        # The job row is committed (queued) before anything is dispatched, so a restart
        # at any later point leaves a record that says what happened.
        job_manager.create_job(job_id, owner_id=user.id, session_id=session.id, store=store)
        _start_legacy_job(confirmed, job_id)
    except Exception:
        # No worker will ever run this job: close its row (a no-op if it was never created).
        job_manager.complete(
            job_id,
            "failed",
            error={
                "code": "PLANNING_START_FAILED",
                "message": "Planning job could not be started; retry confirmation.",
                "trace_id": "",
            },
        )
        failed = confirmed.model_copy(
            update={
                "status": PlanningSessionStatus.FAILED,
                "planning_job_id": None,
                "planning_error": "Planning job could not be started; retry confirmation.",
                "version": confirmed.version + 1,
                "updated_at": now_utc(),
            }
        )
        failed = PlanningSession.model_validate(failed.model_dump())
        try:
            repo.save(failed, expected_version=confirmed.version)
        except StalePlanningSessionError:
            pass
        raise _error(
            503,
            "PLANNING_START_FAILED",
            failed.planning_error or "Planning job could not be started",
        ) from None
    return ConfirmOut(**_session_out(confirmed).model_dump(), job_id=job_id)


# How long a confirmed session may say "planning" with no job record before that is reported
# as an interruption: far longer than the gap between the confirmation being saved and the
# job row being committed (milliseconds), short enough that a restart is not shown as "queued".
_JOB_RECORD_GRACE = timedelta(seconds=120)


@router.get("/sessions/{session_id}/job", response_model=PlanJobStatus)
def session_job(
    session_id: str,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> PlanJobStatus:
    session = _get_session(_repo(store), user, session_id)
    if session.planning_job_id is None:
        raise _error(404, "JOB_NOT_STARTED", "Planning has not started")
    state = job_manager.get_job(session.planning_job_id, store)
    if state is None:
        if (now_utc() - session.updated_at) < _JOB_RECORD_GRACE:
            return PlanJobStatus(job_id=session.planning_job_id, status="queued")
        # The session says planning started but no job record exists and none can still
        # be on its way. Either the service stopped between accepting the confirmation and
        # recording the job, or the finished job was swept after its retention. Say which
        # it can be; do not report "queued" forever.
        if session.saved_trip_id is not None:
            status = PlanJobStatus(
                job_id=session.planning_job_id,
                status="failed",
                error=JobError(
                    code="JOB_EXPIRED",
                    message=(
                        "This plan's working copy has expired. The saved trip keeps its "
                        "revisions; plan again to refresh it."
                    ),
                    trace_id="",
                ),
            )
        else:
            status = PlanJobStatus(
                job_id=session.planning_job_id,
                status="failed",
                error=JobError(
                    code=JOB_INTERRUPTED_CODE,
                    message=(
                        "Planning could not be found after the service restarted. Whether it "
                        "started cannot be established, and nothing was repeated "
                        "automatically. Start planning again."
                    ),
                    trace_id="",
                ),
            )
    else:
        status = state.to_status(session.planning_job_id)
    if (
        # Unanswered questions stop a confirmed plan too: reopen the review so it can be fixed.
        status.status in ("failed", "needs_clarification")
        and session.status is PlanningSessionStatus.PLANNING
        and session.saved_trip_id is None  # a saved trip's session is retained, not failed
    ):
        failed = PlanningSession.model_validate(
            session.model_dump(
                mode="python",
                exclude={"planning_job_id", "planning_error", "status", "version", "updated_at"},
            )
            | {
                "status": PlanningSessionStatus.FAILED,
                "planning_job_id": None,
                "planning_error": (
                    status.error.message
                    if status.error
                    else " ".join(status.unresolved or []) or "Planning failed."
                ),
                "version": session.version + 1,
                "updated_at": now_utc(),
            }
        )
        try:
            _repo(store).save(failed, expected_version=session.version)
        except StalePlanningSessionError:
            pass
    if status.report is not None and status.report.travel_inventory is not None:
        from gateway.travel.product import refresh_inventory_freshness

        status = status.model_copy(
            update={
                "report": status.report.model_copy(
                    update={
                        "travel_inventory": refresh_inventory_freshness(
                            status.report.travel_inventory, now=now_utc()
                        )
                    }
                )
            }
        )
    return status


def _owned_job_report(session: PlanningSession, user: User, store: AccountStore) -> tuple[Any, Any]:
    if session.planning_job_id is None:
        raise _error(404, "JOB_NOT_STARTED", "Planning has not started")
    state = job_manager.get_job(session.planning_job_id, store)
    if state is None or state.owner_id != user.id or state.session_id != session.id:
        raise _error(404, "JOB_NOT_FOUND", "Planning job not found")
    if state.report is None or state.report.travel_inventory is None:
        raise _error(409, "INVENTORY_REVIEW_REQUIRED", "Inventory evidence is not available")
    return state, state.report


@router.post(
    "/sessions/{session_id}/recompute",
    response_model=FinalReport,
    responses=RATE_LIMIT_RESPONSES,
    dependencies=[Depends(limited("compute"))],
)
def recompute_confirmed_session(
    session_id: str,
    body: ConfirmedEditRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> Any:
    require_csrf(request)
    session = _get_session(_repo(store), user, session_id)
    if store.get_post_plan_workspace(user_id=user.id, session_id=session_id) is not None:
        raise _error(
            409,
            "WORKSPACE_REVIEW_REQUIRED",
            "This session is controlled by its post-plan workspace; use its versioned actions.",
        )
    state, report = _owned_job_report(session, user, store)
    current_revision = report.travel_inventory.inventory_revision
    if body.expected_inventory_revision != current_revision:
        raise _error(
            409,
            "INVENTORY_REVIEW_REQUIRED",
            "Inventory evidence changed; review the current report",
        )
    from agents.post_plan_execution import recompute_confirmed_edit

    # Flight/hotel lines were admitted from provider evidence when the job completed.
    # Rebuild the report from those exact lines and run the kernel once on the final
    # costed trip, so every total, allocation and transfer recommendation matches
    # the prices the user sees.
    try:
        updated = recompute_confirmed_edit(
            report, body.edit, kb=get_kb_for_conversation(), now=now_utc()
        )
    except RefinementLimitReached as exc:
        raise _error(409, "REFINEMENT_LIMIT_REACHED", str(exc)) from exc
    except ValueError:  # as in POST /plan/recompute: a refused change, not a server fault
        raise _error(
            422,
            "INVALID_EDIT",
            "That change does not fit your current plan, so nothing was changed.",
        ) from None
    _persist_edit(store, session, user, updated, current_revision)
    return updated


def _persist_edit(
    store: AccountStore,
    session: PlanningSession,
    user: User,
    report: FinalReport,
    expected_inventory_revision: int,
) -> None:
    """Make an edited report the job's current report, durably and only from the revision
    the traveler reviewed (a concurrent edit or a restart-time change loses cleanly)."""
    assert session.planning_job_id is not None
    try:
        applied = job_manager.replace_report(
            session.planning_job_id,
            store=store,
            owner_id=user.id,
            report=report,
            expected_inventory_revision=expected_inventory_revision,
        )
    except ReportTooLargeError:
        raise _error(409, "REPORT_TOO_LARGE", "This plan is too large to store.") from None
    if not applied:
        raise _error(
            409,
            "INVENTORY_REVIEW_REQUIRED",
            "Inventory evidence changed; review the current report",
        )


def get_kb_for_conversation() -> Any:
    from api.main import get_kb

    return get_kb()


@router.post(
    "/sessions/{session_id}/refresh-prose",
    response_model=FinalReport,
    responses=RATE_LIMIT_RESPONSES,
    dependencies=[Depends(limited("model"))],
)
def refresh_confirmed_session_prose(
    session_id: str,
    body: ConfirmedProseRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> FinalReport:
    require_csrf(request)
    session = _get_session(_repo(store), user, session_id)
    if store.get_post_plan_workspace(user_id=user.id, session_id=session_id) is not None:
        raise _error(
            409,
            "WORKSPACE_REVIEW_REQUIRED",
            "This session is controlled by its post-plan workspace; use its versioned actions.",
        )
    state, report = _owned_job_report(session, user, store)
    if body.expected_inventory_revision != report.travel_inventory.inventory_revision:
        raise _error(
            409,
            "INVENTORY_REVIEW_REQUIRED",
            "Inventory evidence changed; review the current report",
        )
    from pathlib import Path

    from agents.explainer import run_explainer
    from agents.models import EstimatorResult, KernelResult
    from agents.retrieval import retrieve_candidates
    from api.main import get_kb, get_llm

    estimate = EstimatorResult(
        costed_trip=report.costed_trip,
        flight=report.flights_pick,
        hotel=report.hotel_pick,
    )
    kernel = KernelResult(
        optimizer_result=report.optimizer_result,
        transfer_advice=report.transfer_advice,
    )
    refreshed = run_explainer(
        report.trip_spec,
        report.itinerary,
        estimate,
        kernel,
        retrieve_candidates(report.trip_spec, get_kb()),
        critic_caveats=report.caveats,
        trace_id=report.trace_id,
        llm=get_llm(),
        region_capability=build_region_capability(
            report.trip_spec.destination_city, Path("catalogs")
        ),
        # The words now describe the plan as edited; every other section keeps its state.
        freshness=report.freshness.model_copy(update={"prose": SectionState.FRESH}),
        kb=get_kb(),
    )
    refreshed = refreshed.model_copy(
        update={
            "travel_inventory": report.travel_inventory,
            "weather_context": report.weather_context,
            "hotel_selection": report.hotel_selection,
            "flight_selection": report.flight_selection,
        }
    )
    _persist_edit(store, session, user, refreshed, report.travel_inventory.inventory_revision)
    return refreshed
