"""Account persistence models — user identity, wallet holdings, and saved trips.

Builds ahead of ``docs/specs/17_accounts_and_persistence.md`` (see DEVIATIONS §A1).

Two invariants are load-bearing here:

1. **No payment-instrument secrets.** These models store a *card product reference*
   (a knowledge-base slug), never an instrument. ``FORBIDDEN_FIELD_NAMES`` plus
   ``extra="forbid"`` make that a schema rule rather than a convention: an unknown
   field is a hard validation error, and a declared forbidden field fails the test
   suite.
2. **Money is never a float.** Points balances are ``int`` counts; any minor-unit
   amount follows the spec-01 integer convention.
"""

from __future__ import annotations

import json
import unicodedata
from datetime import date, datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.strict import WholeNumbers

# Bumped when a stored JSON payload's shape changes incompatibly. Written onto
# every ``SavedTrip`` / ``TripRevision`` so a future reader knows how to parse a
# snapshot it did not write.
ACCOUNTS_SCHEMA_VERSION = "1"

# Saved-trip storage bounds (A4, DEVIATIONS D11). They bound disk use and the size
# of a privacy export; they are product limits, not security boundaries.
MAX_SAVED_TRIPS = 50
MAX_REVISIONS_PER_TRIP = 25
MAX_REPORT_BYTES = 2 * 1024 * 1024

# Post-plan (CP4) per-session bounds. Tier C defaults: they bound LLM use, replanning
# work and stored records, and are enforced inside the reserving transaction so a
# consumed slot can never be silently forgotten and re-dispatched.
MAX_INTERPRETER_CALLS_PER_SESSION = 20
MAX_SCOPED_REPLANS_PER_SESSION = 10
MAX_POST_PLAN_RECORDS_PER_SESSION = 100

# Durable planning jobs: a finished job (report included) is kept this long after its
# last update, then swept. It bounds disk use and privacy exposure; it is not an archive.
# A saved trip's revisions, not the job, are the long-term record of a plan.
PLANNING_JOB_RETENTION_DAYS = 30

# Field names that may never appear on a stored account model. ``password_hash``
# is deliberately absent — the (separate, later) auth plan owns credential storage
# and will add it to ``User``. ``password`` in the clear is forbidden forever.
FORBIDDEN_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "pan",
        "card_number",
        "cardnumber",
        "primary_account_number",
        "expiry",
        "expiry_date",
        "exp_month",
        "exp_year",
        "cvv",
        "cvc",
        "csc",
        "security_code",
        "pin",
        "password",
        "bank_password",
        "loyalty_password",
        "net_banking_password",
    }
)


class AccountModel(BaseModel):
    """Base for every stored account model: unknown fields are a hard error.

    ``extra="forbid"`` is the first line of the no-secrets invariant — a caller
    that tries to smuggle ``pan=...`` through gets a ``ValidationError`` instead
    of a silently ignored kwarg.
    """

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- #
# 1. Identity                                                                   #
# --------------------------------------------------------------------------- #


def normalize_new_email(value: str) -> str:
    """The one stored form of an address given at sign-up, or ``ValueError``.

    NFKC makes look-alike spellings of one address the same address. Invisible characters and
    empty domain parts are refused: nobody can receive mail there, and they hide duplicates.
    """
    normalized = unicodedata.normalize("NFKC", value.strip()).lower()
    local, _, domain = normalized.partition("@")
    if (
        not local
        or "@" in domain
        or "." not in domain
        or not all(domain.split("."))
        or any(c.isspace() or unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in normalized)
    ):
        raise ValueError("must be an email address")
    return normalized


class User(AccountModel):
    """A person with an account. Credentials are NOT stored here (see module doc)."""

    id: str
    email: str
    created_at: datetime
    status: Literal["active", "disabled"] = "active"

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        local, _, domain = normalized.partition("@")
        if not local or not domain or "." not in domain:
            raise ValueError("email must be of the form local@domain.tld")
        return normalized


class UserProfile(AccountModel):
    """Personal details attached to a user. One row per user."""

    user_id: str
    display_name: str
    home_country: Literal["IN", "AE", "US"]
    home_currency: str
    origin_city: str | None = None  # IATA, e.g. "DEL"
    updated_at: datetime

    @field_validator("home_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency must be a 3-letter ISO 4217 code")
        return normalized

    @field_validator("origin_city")
    @classmethod
    def normalize_iata(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("origin_city must be a 3-letter IATA code")
        return normalized


# --------------------------------------------------------------------------- #
# 1b. Travel preferences — consent-based, typed, provenance-carrying (CP1)      #
# --------------------------------------------------------------------------- #

# The closed set of *human-consent* provenance for a remembered preference.
# There is deliberately no "llm_inferred" member: a model's guess about what
# the user wants is never durable state on its own — only an explicit profile
# edit or an in-trip confirmation earns a place here.
PreferenceSource = Literal["user_profile_edit", "user_confirmed_from_trip"]
T = TypeVar("T")


class PreferenceValue(AccountModel, Generic[T]):
    """One remembered preference value plus who put it there and when."""

    value: T
    source: PreferenceSource
    updated_at: datetime


Cabin = Literal["economy", "premium_economy", "business", "first"]
SeatPreference = Literal["aisle", "window", "middle", "no_preference"]
SchedulePreference = Literal[
    "morning", "afternoon", "evening", "overnight", "no_preference"
]
PacePreference = Literal["relaxed", "moderate", "packed"]
OptimizationObjective = Literal[
    "lowest_cash", "highest_value", "convenience", "balanced"
]


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def _clean_list_preference(
    pref: PreferenceValue[list[str]] | None, *, casefold: bool
) -> PreferenceValue[list[str]] | None:
    """Strip, drop-empty, optionally casefold, and de-dupe a list preference.

    De-duplication preserves first-seen order — the order a user listed
    things in is itself a (weak) signal of priority, and a stable order keeps
    this model deterministic to round-trip.
    """
    if pref is None:
        return None
    cleaned = [entry.strip() for entry in pref.value]
    cleaned = [entry for entry in cleaned if entry]
    if casefold:
        cleaned = [entry.casefold() for entry in cleaned]
    cleaned = _dedupe_preserve_order(cleaned)
    return pref.model_copy(update={"value": cleaned})


class FlightPreferences(AccountModel):
    cabin: PreferenceValue[Cabin] | None = None
    max_stops: PreferenceValue[Annotated[int, Field(ge=0, le=3)]] | None = None
    schedule: PreferenceValue[SchedulePreference] | None = None
    checked_baggage: PreferenceValue[bool] | None = None
    airport_flexible: PreferenceValue[bool] | None = None
    seat: PreferenceValue[SeatPreference] | None = None


class StayPreferences(AccountModel):
    lodging_styles: PreferenceValue[list[str]] | None = None
    location_priorities: PreferenceValue[list[str]] | None = None
    room_needs: PreferenceValue[list[str]] | None = None
    location_price_tradeoff: (
        PreferenceValue[Literal["location", "price", "balanced"]] | None
    ) = None
    loyalty_programs: PreferenceValue[list[str]] | None = None

    @field_validator(
        "lodging_styles", "location_priorities", "room_needs", "loyalty_programs"
    )
    @classmethod
    def _clean_lists(
        cls, value: PreferenceValue[list[str]] | None
    ) -> PreferenceValue[list[str]] | None:
        # Display case (venue chains, loyalty program names) is meaningful —
        # only interests/dietary/accessibility-style taxonomy values casefold.
        return _clean_list_preference(value, casefold=False)


class RhythmPreferences(AccountModel):
    pace: PreferenceValue[PacePreference] | None = None
    day_start: PreferenceValue[Literal["early", "normal", "late"]] | None = None
    evening_style: PreferenceValue[Literal["quiet", "flexible", "late"]] | None = None
    downtime_minutes: PreferenceValue[Annotated[int, Field(ge=0, le=360)]] | None = None
    transit_tolerance_minutes: (
        PreferenceValue[Annotated[int, Field(ge=0, le=240)]] | None
    ) = None
    day_trip_appetite: PreferenceValue[Literal["none", "one", "multiple"]] | None = None


class ExperiencePreferences(AccountModel):
    interests: PreferenceValue[list[str]] | None = None
    food_interests: PreferenceValue[list[str]] | None = None
    iconic_local_balance: (
        PreferenceValue[Literal["iconic", "balanced", "local"]] | None
    ) = None
    nightlife: PreferenceValue[bool] | None = None
    shopping: PreferenceValue[bool] | None = None

    @field_validator("interests", "food_interests")
    @classmethod
    def _clean_lists(
        cls, value: PreferenceValue[list[str]] | None
    ) -> PreferenceValue[list[str]] | None:
        return _clean_list_preference(value, casefold=True)


class ConstraintPreferences(AccountModel):
    dietary: PreferenceValue[list[str]] | None = None
    accessibility: PreferenceValue[list[str]] | None = None

    @field_validator("dietary", "accessibility")
    @classmethod
    def _clean_lists(
        cls, value: PreferenceValue[list[str]] | None
    ) -> PreferenceValue[list[str]] | None:
        return _clean_list_preference(value, casefold=True)


class OptimizationPreferences(AccountModel):
    objective: PreferenceValue[OptimizationObjective] | None = None
    points_priority: (
        PreferenceValue[Literal["save_points", "use_points", "best_value"]] | None
    ) = None


class TravelPreferenceProfile(AccountModel, WholeNumbers):
    """One user's remembered travel preferences, grouped by domain.

    Every leaf is an optional ``PreferenceValue`` — absence means "never
    told us," not a default choice the system silently assumed.
    """

    user_id: str
    flight: FlightPreferences = Field(default_factory=FlightPreferences)
    stay: StayPreferences = Field(default_factory=StayPreferences)
    rhythm: RhythmPreferences = Field(default_factory=RhythmPreferences)
    experiences: ExperiencePreferences = Field(default_factory=ExperiencePreferences)
    constraints: ConstraintPreferences = Field(default_factory=ConstraintPreferences)
    optimization: OptimizationPreferences = Field(
        default_factory=OptimizationPreferences
    )
    updated_at: datetime


# --------------------------------------------------------------------------- #
# 2. Wallet holdings                                                            #
# --------------------------------------------------------------------------- #


class WalletEntry(AccountModel):
    """One card product the user holds.

    ``card_id`` is a knowledge-base slug (``core.models.Card.id``, e.g.
    ``"hdfc-infinia"``) — the optimizer resolves earn rules by product, so a real
    card number would buy nothing and would pull this project into PCI-DSS scope.
    ``last4`` is a human disambiguator only.

    ``opened_on`` exists so a later feature can reason about welcome-bonus windows;
    nothing in this layer interprets it.
    """

    id: str
    user_id: str
    card_id: str
    nickname: str
    last4: str | None = None
    statement_day: int | None = Field(default=None, ge=1, le=31)
    opened_on: date | None = None
    points_balances: dict[str, int] = Field(default_factory=dict)
    added_at: datetime
    version: int = Field(default=1, ge=1)

    @field_validator("last4")
    @classmethod
    def check_last4(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if len(normalized) != 4 or not normalized.isdigit():
            raise ValueError("last4 must be exactly four digits (never a full PAN)")
        return normalized

    @field_validator("points_balances")
    @classmethod
    def check_balances(cls, value: dict[str, int]) -> dict[str, int]:
        for currency_id, balance in value.items():
            if balance < 0:
                raise ValueError(f"points balance for {currency_id} must be >= 0")
        return value


# --------------------------------------------------------------------------- #
# 3. Saved trips (immutable snapshots)                                          #
# --------------------------------------------------------------------------- #


def _require_json_object(value: str, field_name: str) -> str:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{field_name} must be a JSON object")
    return value


class SavedTrip(AccountModel):
    """A trip the user asked for. The stored input half of a saved plan.

    ``trip_spec_json`` is the canonical ``TripSpec.model_dump_json()`` exactly as
    submitted. It is stored as bytes rather than a typed model so the snapshot
    cannot drift when ``TripSpec`` changes — see the plan's Task 3 rationale.
    """

    id: str
    user_id: str
    title: str
    origin_city: str
    destination_city: str
    start_date: date
    end_date: date
    raw_request: str
    trip_spec_json: str
    schema_version: str = ACCOUNTS_SCHEMA_VERSION
    created_at: datetime

    @field_validator("origin_city", "destination_city")
    @classmethod
    def normalize_iata(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("city must be a 3-letter IATA code")
        return normalized

    @field_validator("trip_spec_json")
    @classmethod
    def check_trip_spec_json(cls, value: str) -> str:
        return _require_json_object(value, "trip_spec_json")

    @model_validator(mode="after")
    def check_date_order(self) -> SavedTrip:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not precede start_date")
        return self


class TripRevision(AccountModel):
    """One computed result for a saved trip. Append-only; never mutated.

    ``report_json`` is the canonical ``FinalReport.model_dump_json()`` produced by
    the pipeline, kept verbatim so the provenance and ``last_verified`` values the
    plan was computed with are preserved exactly.
    """

    id: str
    trip_id: str
    revision: int = Field(ge=1)
    trace_id: str
    report_json: str
    schema_version: str = ACCOUNTS_SCHEMA_VERSION
    created_at: datetime

    @field_validator("report_json")
    @classmethod
    def check_report_json(cls, value: str) -> str:
        return _require_json_object(value, "report_json")


# --------------------------------------------------------------------------- #
# 3b. Planning sessions — opaque conversational-interview snapshots (CP1)       #
# --------------------------------------------------------------------------- #


class PlanningSessionSnapshot(AccountModel):
    """The account-side row for one resumable conversational interview.

    Deliberately opaque: ``payload_json`` is the canonical
    ``planning.contracts.PlanningSession.model_dump_json()`` verbatim, so this
    layer never has to know the interview domain's shape. The other fields
    are exactly the columns worth indexing for ownership scoping, optimistic
    concurrency, and expiry sweeping — see ``planning/repository.py``, the
    only place that reads/writes ``payload_json`` as a typed session.
    """

    id: str
    user_id: str
    status: Literal[
        "interviewing",
        "awaiting_assistant",
        "reviewing",
        "confirmed",
        "planning",
        "complete",
        "failed",
        "abandoned",
    ]
    version: int = Field(ge=0)
    updated_at: datetime
    expires_at: datetime
    saved_trip_id: str | None = None
    payload_json: str

    @field_validator("payload_json")
    @classmethod
    def check_payload_json(cls, value: str) -> str:
        return _require_json_object(value, "payload_json")


# --------------------------------------------------------------------------- #
# 3c. Post-plan workspace (CP4) — opaque to this layer                           #
# --------------------------------------------------------------------------- #
#
# ``accounts`` stores these as opaque JSON and never imports the report, brief or
# inventory models: orchestration alone understands what is inside.


class PostPlanWorkspaceSnapshot(AccountModel):
    """The current working state of one planning session after its plan exists.

    ``version`` advances on every transition (an operation being reserved, and again
    when it commits), which is what makes a competing or late writer fail its
    compare-and-swap. ``current_result_id`` names the exact accepted report.
    """

    session_id: str
    user_id: str
    version: int = Field(ge=1)
    current_result_id: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    saved_trip_id: str | None = None
    payload_json: str

    @field_validator("payload_json")
    @classmethod
    def check_payload_json(cls, value: str) -> str:
        return _require_json_object(value, "payload_json")


class PostPlanResult(AccountModel):
    """One accepted report, immutable. ``report_json`` is stored byte for byte."""

    result_id: str
    user_id: str
    session_id: str
    created_at: datetime
    report_sha256: str
    report_json: str
    schema_version: str = ACCOUNTS_SCHEMA_VERSION

    @field_validator("report_json")
    @classmethod
    def check_report_json(cls, value: str) -> str:
        return _require_json_object(value, "report_json")


PostPlanOperationKind = Literal["initialize", "propose", "approve", "reject", "save"]
PostPlanOperationStatus = Literal["reserved", "complete", "failed", "interrupted"]


class PostPlanOperation(AccountModel):
    """One post-plan operation: a durable reservation, then its terminal outcome.

    A ``propose`` operation *is* the durable proposal (its id is the proposal id and
    ``decision`` records its single terminal decision). ``approve``/``reject`` operations
    reference it by ``proposal_id``. Consumed call slots are recorded when the operation
    is reserved, before anything is dispatched, and are never returned.
    """

    operation_id: str
    user_id: str
    session_id: str
    kind: PostPlanOperationKind
    event_id: str = Field(min_length=1, max_length=200)
    event_source: Literal["client", "system"] = "client"
    fingerprint: str
    status: PostPlanOperationStatus = "reserved"
    expected_workspace_version: int = Field(ge=0)
    expected_session_version: int = Field(ge=0)
    reserved_workspace_version: int | None = None
    base_result_id: str | None = None
    proposal_id: str | None = None
    result_id: str | None = None
    action_kind: str | None = None
    decision: Literal["pending", "approved", "rejected"] | None = None
    interpreter_calls: int = Field(default=0, ge=0)
    planner_calls: int = Field(default=0, ge=0)
    provider_calls: int = Field(default=0, ge=0)
    error_code: str | None = None
    payload_json: str = "{}"
    created_at: datetime
    updated_at: datetime

    @field_validator("payload_json")
    @classmethod
    def check_payload_json(cls, value: str) -> str:
        return _require_json_object(value, "payload_json")


# --------------------------------------------------------------------------- #
# 4. Privacy — the full picture of what is held about one user                  #
# --------------------------------------------------------------------------- #


class WalletMutationEvent(AccountModel):
    """One recorded wallet mutation, for idempotency and subject-access export.

    ``result_payload`` holds the outcome the original request returned (a
    ``WalletEntry`` for a create/update, ``{"removed": bool}`` for a delete), so
    a replay can answer identically. That makes it personal data, which is why
    it appears in the export and is erased with the account.
    """

    user_id: str
    client_event_id: str
    operation: Literal["create", "update", "delete"]
    entry_id: str | None = None
    fingerprint: str
    result_payload: str
    created_at: datetime | None = None


class TripMutationEvent(AccountModel):
    """One recorded saved-trip mutation, for idempotency and subject-access export.

    ``result_payload`` is the outcome the original request returned (a saved trip
    and first revision, a revision, or ``{"removed": bool}``), so it is personal
    data: it appears in the export and is erased with the account.
    """

    user_id: str
    client_event_id: str
    # "client" ids come from a request; "system" ids are minted internally (the
    # re-run completion). They live in separate namespaces, so a caller can never
    # choose an id that blocks an internal event.
    source: Literal["client", "system"] = "client"
    operation: Literal["save", "append_revision", "delete", "rerun_complete"]
    trip_id: str | None = None
    fingerprint: str
    result_payload: str
    created_at: datetime | None = None


PlanningJobStatus = Literal[
    "queued", "running", "needs_clarification", "complete", "failed", "interrupted"
]
PlanningJobKind = Literal["confirmed", "rerun"]
JOB_INTERRUPTED_CODE = "JOB_INTERRUPTED"


class PlanningJobRecord(AccountModel):
    """One user-owned planning job: its lifecycle state and, when finished, its report.

    ``interrupted`` is persisted, not inferred: it means the process that was running
    the job is gone and the job did not finish. Whether provider or model calls were
    already made cannot be established, so the record says only what is known
    (``calls_may_have_started``: planning had begun) and nothing re-dispatches it. The
    traveler retries through the ordinary confirm / re-run action, which creates a new
    job. Only bounded metadata is stored: the report as the traveler saw it and the
    admitted-inventory snapshot, never credentials or raw provider bodies.
    """

    job_id: str = Field(min_length=1, max_length=64)
    user_id: str
    session_id: str
    kind: PlanningJobKind
    trip_id: str | None = None
    status: PlanningJobStatus = "queued"
    stage: str | None = None
    stage_index: int | None = None
    unresolved: list[str] | None = None
    report_json: str | None = None
    inventory_snapshot_json: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    error_trace_id: str | None = None
    revision: int | None = None
    start_event_id: str | None = Field(default=None, min_length=1, max_length=200)
    start_fingerprint: str | None = None
    calls_may_have_started: bool = False
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None


class PlanningJob(PlanningJobRecord):
    """The stored job, which also names the server process running it (never exported)."""

    process_id: str


class ChecklistTicks(AccountModel):
    """The booking steps ticked on one saved version, by their place in its checklist.

    A saved version never changes, so a step's place in it does not either.
    """

    trip_id: str
    revision: int = Field(ge=1)
    done: list[int] = Field(default_factory=list)
    updated_at: datetime


class SignIn(AccountModel):
    """One session as shown to its owner: when, never the token hash."""

    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


class UserExport(AccountModel):
    """Everything the system stores about one user, for subject-access export."""

    user: User
    profile: UserProfile | None = None
    wallet_entries: list[WalletEntry] = Field(default_factory=list)
    wallet_mutation_events: list[WalletMutationEvent] = Field(default_factory=list)
    trips: list[SavedTrip] = Field(default_factory=list)
    revisions: list[TripRevision] = Field(default_factory=list)
    checklist_ticks: list[ChecklistTicks] = Field(default_factory=list)
    trip_mutation_events: list[TripMutationEvent] = Field(default_factory=list)
    post_plan_workspaces: list[PostPlanWorkspaceSnapshot] = Field(default_factory=list)
    post_plan_results: list[PostPlanResult] = Field(default_factory=list)
    post_plan_operations: list[PostPlanOperation] = Field(default_factory=list)
    travel_preferences: TravelPreferenceProfile | None = None
    planning_sessions: list[PlanningSessionSnapshot] = Field(default_factory=list)
    planning_jobs: list[PlanningJobRecord] = Field(default_factory=list)
    sign_ins: list[SignIn] = Field(default_factory=list)
    exported_at: datetime


# --------------------------------------------------------------------------- #
# 5. Credentials and sessions (spec 17 §4)                                      #
# --------------------------------------------------------------------------- #


class UserCredential(AccountModel):
    """Secrets live here, never on ``User``, so a read path never loads one."""

    user_id: str
    password_hash: str                      # Argon2id; encodes salt and params
    algorithm: Literal["argon2id"] = "argon2id"
    updated_at: datetime
    failed_attempts: int = Field(default=0, ge=0)
    locked_until: datetime | None = None


class Session(AccountModel):
    """A server-side session. ``token_hash`` only — the raw token is NEVER stored."""

    id: str
    user_id: str
    token_hash: str                         # SHA-256 hex of the cookie token
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None

    @field_validator("token_hash")
    @classmethod
    def check_token_hash(cls, value: str) -> str:
        if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("token_hash must be 64 lowercase hex characters (SHA-256)")
        return value

    def is_valid_at(self, now: datetime) -> bool:
        return self.revoked_at is None and now < self.expires_at
