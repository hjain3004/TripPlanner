from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from core.models import (
    Channel,
    CostedTrip,
    OptimizerResult,
    SampleFlight,
    SampleHotel,
    TransferAdvice,
    UserWallet,
)
from core.strict import WholeNumbers
from core.trip_models import (
    AddItem as AddItem,
)
from core.trip_models import (
    DraftItinerary as DraftItinerary,
)
from core.trip_models import (
    ItineraryDay as ItineraryDay,
)
from core.trip_models import (
    ItineraryEdit as ItineraryEdit,
)
from core.trip_models import (
    ItineraryItem as ItineraryItem,
)
from core.trip_models import (
    MoveItem as MoveItem,
)
from core.trip_models import (
    POIEvidence as POIEvidence,
)
from core.trip_models import (
    RemoveItem as RemoveItem,
)
from core.trip_models import (
    ReorderDay as ReorderDay,
)
from core.trip_models import (
    ReplaceItem as ReplaceItem,
)
from core.trip_models import (
    RetrievalContext as RetrievalContext,
)
from core.trip_models import (
    TripSpec as TripSpec,
)
from gateway.travel.product import TravelInventorySummary
from gateway.weather.contracts import WeatherContextOutcome, WeatherUnavailable


def _default_weather_context() -> WeatherContextOutcome:
    return WeatherContextOutcome(
        status="unavailable",
        unavailable=WeatherUnavailable(
            code="provider_disabled", request_kind="current_and_forecast"
        ),
        limitations=("weather_provider_disabled",),
    )


class PipelineStatus(str, Enum):
    NEEDS_CLARIFICATION = "needs_clarification"
    OK = "ok"
    ERROR = "error"


class SelectedHotelArea(BaseModel):
    id: str
    name: str
    reason: str


class BudgetTotals(BaseModel):
    gross_minor: int = Field(ge=0)
    discounts_minor: int = Field(ge=0)
    rewards_value_minor: int = Field(ge=0)
    forex_fees_minor: int = Field(ge=0)
    surcharges_minor: int = Field(default=0, ge=0)
    effective_cost_minor: int = Field(ge=0)
    cash_outlay_now_minor: int = Field(ge=0)
    deferred_value_minor: int = Field(ge=0)
    savings_pct_bp: int


class PaymentStrategyRow(BaseModel):
    line_id: str
    label: str
    card_id: str
    channel: str
    offers: list[str] = Field(default_factory=list)
    action_sentence: str
    why: str = ""


class HotelSelectionRecord(BaseModel):
    """The accepted hotel choice, separate from provider evidence."""

    source: Literal["inventory_quote", "user_provided_total"]
    quote_id: str | None = None
    provider_id: str | None = None
    amount_minor: int = Field(ge=0)
    currency: str
    covers: str
    payment_channel: Channel | None = None
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    recorded_at: datetime
    recorded_by: str
    session_id: str
    trip_id: str | None = None


class FlightSelectionRecord(BaseModel):
    """The accepted flight choice or traveler estimate, distinct from evidence."""

    source: Literal["inventory_quote", "user_provided_total"]
    quote_id: str | None = None
    provider_id: str | None = None
    amount_minor: int = Field(ge=0)
    currency: str
    covers: str
    amount_scope: Literal["party_total", "per_traveler"]
    payment_channel: Channel | None = None
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    recorded_at: datetime
    recorded_by: str
    session_id: str
    trip_id: str | None = None


class CriticIssue(BaseModel):
    severity: Literal["blocking", "warning"]
    kind: Literal[
        "hours",
        "geography",
        "pace",
        "budget",
        "dietary",
        "unsupported_claim",
    ]
    message: str
    poi_id: str | None = None


class CriticVerdict(BaseModel):
    passed: bool
    issues: list[CriticIssue] = Field(default_factory=list)

    @property
    def blocking_issues(self) -> list[CriticIssue]:
        return [issue for issue in self.issues if issue.severity == "blocking"]


class CriticResult(BaseModel):
    verdict: CriticVerdict
    caveats: list[str] = Field(default_factory=list)
    # True when the verdict is synthesized because the critic could not run. It is never a
    # pass: the trace records critic_skipped and the caveat says why.
    skipped: bool = False


class ExplainerOutput(BaseModel):
    summary: str
    itinerary_overview: str
    payment_overview: str
    caveats: list[str] = Field(default_factory=list)


class SectionState(str, Enum):
    FRESH = "fresh"
    STALE = "stale"
    RECOMPUTED = "recomputed"


class SectionFreshness(BaseModel):
    budget: SectionState = SectionState.FRESH
    payment_strategy: SectionState = SectionState.FRESH
    itinerary: SectionState = SectionState.FRESH
    prose: SectionState = SectionState.FRESH
    critic_verdict: SectionState = SectionState.FRESH
    edit_count: int = Field(default=0, ge=0)


class FinalReport(BaseModel):
    trip_spec: TripSpec
    itinerary: DraftItinerary
    hotel_area: SelectedHotelArea
    flights_pick: SampleFlight | None = None
    hotel_pick: SampleHotel | None = None
    costed_trip: CostedTrip
    optimizer_result: OptimizerResult
    budget_totals: BudgetTotals
    payment_strategy: list[PaymentStrategyRow]
    transfer_advice: TransferAdvice | None = None
    booking_checklist: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    provenance_warnings: list[str] = Field(default_factory=list)
    confidence: float
    over_budget: bool = False
    caveats: list[str] = Field(default_factory=list)
    summary: str = ""
    itinerary_overview: str = ""
    payment_overview: str = ""
    footer: str = ""
    trace_id: str
    status: PipelineStatus = PipelineStatus.OK
    region_capability: RegionCapability | None = None
    freshness: SectionFreshness = Field(default_factory=SectionFreshness)
    travel_inventory: TravelInventorySummary | None = None
    hotel_selection: HotelSelectionRecord | None = None
    flight_selection: FlightSelectionRecord | None = None
    weather_context: WeatherContextOutcome = Field(default_factory=_default_weather_context)


class TripIntakeRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    raw_request: str = Field(max_length=8_000)
    wallet: UserWallet | None = None
    # The place the traveler picked from the places offered for a request that named none.
    destination: str | None = Field(default=None, min_length=1, max_length=32)


class RecomputeRequest(WholeNumbers):
    job_id: str | None = Field(default=None, min_length=1, max_length=128)
    trip_spec: TripSpec
    itinerary: DraftItinerary
    edit: ItineraryEdit
    previous_freshness: SectionFreshness | None = None


class RefreshProseRequest(WholeNumbers):
    job_id: str | None = Field(default=None, min_length=1, max_length=128)
    trip_spec: TripSpec
    itinerary: DraftItinerary
    kernel_result: KernelResult
    previous_freshness: SectionFreshness | None = None


class DestinationIdea(BaseModel):
    """A place the traveler may choose, with the reason it fits what they asked for."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    why: str = Field(default="", max_length=200)


class PlanResponse(BaseModel):
    status: PipelineStatus
    trace_id: str = Field(default_factory=lambda: uuid4().hex)
    report: FinalReport | None = None
    unresolved: list[str] = Field(default_factory=list)
    destination_ideas: list[DestinationIdea] = Field(default_factory=list)
    error: str | None = None
    # A stable machine code for the failure (for example LLM_BUDGET_EXHAUSTED); None for the
    # generic pipeline error. Not part of the public contract: the job layer maps it.
    error_code: str | None = None


class JobError(BaseModel):
    code: str
    message: str
    trace_id: str


PIPELINE_STAGES: list[str] = [
    "intake",
    "itinerary",
    "costing",
    "optimizing",
    "critic",
    "explaining",
]


class PlanJobStatus(BaseModel):
    job_id: str
    status: Literal["queued", "running", "needs_clarification", "complete", "failed"]
    stage: (
        Literal[
            "intake",
            "itinerary",
            "costing",
            "optimizing",
            "transfer",
            "critic",
            "explaining",
        ]
        | None
    ) = None
    stage_index: int | None = None
    stages_total: int = len(PIPELINE_STAGES)
    unresolved: list[str] | None = None
    # Places that fit a request which named none; choosing one plans the trip there.
    destination_ideas: list[DestinationIdea] | None = None
    # While the job waits for a free planning slot: 1 means it starts next.
    queue_position: int | None = None
    report: FinalReport | None = None
    error: JobError | None = None


class TraceEvent(BaseModel):
    trace_id: str
    name: str
    started_at: datetime
    ended_at: datetime
    model: str | None = None
    tokens: dict[str, int] = Field(default_factory=dict)
    artifact_hash: str
    attributes: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def now(
        cls,
        *,
        trace_id: str,
        name: str,
        artifact_hash: str,
        model: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> TraceEvent:
        timestamp = datetime.now(UTC)
        return cls(
            trace_id=trace_id,
            name=name,
            started_at=timestamp,
            ended_at=timestamp,
            artifact_hash=artifact_hash,
            model=model,
            attributes=attributes or {},
        )


class PlannerResult(BaseModel):
    itinerary: DraftItinerary
    used_fallback: bool = False
    repair_attempted: bool = False
    revision_count: int = 0
    caveats: list[str] = Field(default_factory=list)


class EstimatorResult(BaseModel):
    costed_trip: CostedTrip
    flight: SampleFlight | None = None
    hotel: SampleHotel | None = None
    assumptions: list[str] = Field(default_factory=list)


class KernelResult(BaseModel):
    optimizer_result: OptimizerResult
    transfer_advice: TransferAdvice | None = None


class RegionCapability(BaseModel):
    region: str
    catalog_status: Literal["active", "absent", "provisioning", "stale"]
    place_count: int = 0
    budget_supported: bool = False
    known_gaps: list[str] = Field(default_factory=list)


class PlaceSearchRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    destination: str = Field(max_length=64)
    query: str = Field(default="", max_length=200)
    category: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=10, ge=1, le=50)


class PlaceSearchResult(BaseModel):
    poi_id: str
    name: str
    category: str
    area: str
    lat: float | None = None
    lon: float | None = None
    price_minor: int = 0
    currency: str = "INR"
    evidence: POIEvidence


class PlaceProviderDiagnostic(BaseModel):
    provider_id: str
    code: str
    message: str
    fallback_used: bool = True
    stop_reason: str | None = None


class PlaceSearchResponse(BaseModel):
    results: list[PlaceSearchResult]
    diagnostics: list[PlaceProviderDiagnostic] = Field(default_factory=list)
