from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from core.models import POI, Area, OptimizationPrefs, UserWallet
from core.place_codes import normalize_place_code

HOME_CURRENCY_BY_COUNTRY = {"IN": "INR", "AE": "AED", "US": "USD"}

# A trip is as long as the traveler wants. The ceiling only keeps dates and searches sane:
# a year is longer than any trip, and no live search or day plan is built past it.
MIN_TRIP_NIGHTS = 1
MAX_TRIP_NIGHTS = 365


def trip_length_problem(nights: int) -> str | None:
    """Why a number of nights cannot be planned, or None when it can."""
    if nights < MIN_TRIP_NIGHTS:
        return "the trip must end at least one day after it starts"
    if nights > MAX_TRIP_NIGHTS:
        return f"a trip can be at most {MAX_TRIP_NIGHTS} nights long"
    return None


class TripSpec(BaseModel):
    home_country: Literal["IN", "AE", "US"]
    origin_city: str
    destination_city: str
    start_date: date
    end_date: date
    travelers: int = Field(gt=0)
    budget_minor: int | None = Field(default=None, ge=0)
    budget_currency: str = "INR"
    style: Literal["budget", "balanced", "luxury"]
    interests: list[str] = Field(default_factory=list)
    pace: Literal["relaxed", "moderate", "packed"] = "moderate"
    dietary: list[str] = Field(default_factory=list)
    wallet: UserWallet
    optimization: OptimizationPrefs = Field(default_factory=OptimizationPrefs)
    unresolved: list[str] = Field(default_factory=list)
    # With a window, start_date is the earliest day to leave and the trip may start on any day
    # that still ends by this date; the day with the lowest fare found is used.
    date_window_end: date | None = None

    @property
    def nights(self) -> int:
        return (self.end_date - self.start_date).days

    @field_validator("origin_city", "destination_city")
    @classmethod
    def normalize_iata(cls, value: str) -> str:
        return normalize_place_code(value)

    @field_validator("budget_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_trip_length(self) -> TripSpec:
        if (problem := trip_length_problem(self.nights)) is not None:
            raise ValueError(problem)
        if self.date_window_end is not None:
            if self.date_window_end < self.end_date:
                raise ValueError("the travel window must end on or after the trip's end date")
            if (self.date_window_end - self.start_date).days > 2 * MAX_TRIP_NIGHTS:
                raise ValueError("the travel window is too long")
        return self


class TransitSegment(BaseModel):
    duration_min: int
    status: Literal["routed", "estimated"]
    source: str


class Rejection(BaseModel):
    code: str
    place_id: str
    detail: str


class ItineraryItem(BaseModel):
    poi_id: str
    start_hint: str | None = None
    meal_slots: list[str] = Field(default_factory=list)
    start_time: str | None = Field(default=None, exclude=True)
    end_time: str | None = Field(default=None, exclude=True)
    name: str | None = None
    category: str | None = None
    lat: float | None = None
    lon: float | None = None
    travel_from_previous: TransitSegment | None = None
    evidence: POIEvidence | None = None


class ItineraryDay(BaseModel):
    date: date
    items: list[ItineraryItem] = Field(default_factory=list)
    unmet_needs: list[str] = Field(default_factory=list)
    rejections: list[Rejection] = Field(default_factory=list)


class DraftItinerary(BaseModel):
    hotel_area_id: str
    days: list[ItineraryDay] = Field(min_length=1)
    notes: list[str] = Field(default_factory=list)
    itinerary_quality: Literal["llm", "fallback"] = "llm"
    unverified_suggestions: list[str] = Field(default_factory=list)


class POIEvidence(BaseModel):
    poi_id: str
    status: Literal["live", "cached", "estimated", "stale", "verify_required"]
    last_verified: date
    licence_id: str | None = None
    attribution: str | None = None
    needs_verification: bool


class RetrievalContext(BaseModel):
    pois: list[POI]
    areas: list[Area]
    poi_rows: list[str]
    area_rows: list[str]
    poi_provenance: list[POIEvidence] = Field(default_factory=list)


class MoveItem(BaseModel):
    op: Literal["move_item"] = "move_item"
    poi_id: str
    from_day_index: int = Field(ge=0)
    to_day_index: int = Field(ge=0)
    position: int = Field(ge=0)


class RemoveItem(BaseModel):
    op: Literal["remove_item"] = "remove_item"
    poi_id: str
    day_index: int = Field(ge=0)


class ReorderDay(BaseModel):
    op: Literal["reorder_day"] = "reorder_day"
    day_index: int = Field(ge=0)
    poi_ids: list[str]


class AddItem(BaseModel):
    op: Literal["add_item"] = "add_item"
    poi_id: str
    day_index: int = Field(ge=0)
    position: int = Field(ge=0)


class ReplaceItem(BaseModel):
    op: Literal["replace_item"] = "replace_item"
    old_poi_id: str
    new_poi_id: str
    day_index: int = Field(ge=0)


ItineraryEdit = Annotated[
    MoveItem | RemoveItem | ReorderDay | AddItem | ReplaceItem,
    Field(discriminator="op"),
]
