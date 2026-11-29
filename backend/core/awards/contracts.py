"""Typed frozen contracts for partner award charts, buy-points offers, and booking roadmaps.

All financial quantities (taxes, YQ, cash fares, purchase costs, cancel fees, net savings)
use exact integer minor units and basis points. Zero float money arithmetic.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.models import Provenance

CabinClass = Literal["economy", "premium", "business", "first"]


def _norm_iata(value: str) -> str:
    cleaned = value.strip().upper()
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise ValueError(f"IATA airport code must be 3 letters, got {value!r}")
    return cleaned


def _norm_currency(value: str) -> str:
    cleaned = value.strip().upper()
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise ValueError(f"currency must be 3-letter ISO 4217 code, got {value!r}")
    return cleaned


class AirportCoord(BaseModel):
    """Airport reference coordinates stored as integer micro-degrees."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    iata: str
    name: str = Field(min_length=1)
    country: str = Field(min_length=2, max_length=3)
    region: str = Field(min_length=1)
    lat_micro_deg: int
    lon_micro_deg: int

    @field_validator("iata")
    @classmethod
    def _validate_iata(cls, value: str) -> str:
        return _norm_iata(value)


class DistanceAwardBand(BaseModel):
    """Distance- or zone-banded award cost for a specific cabin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    min_miles: int = Field(ge=0)
    max_miles: int = Field(gt=0)
    cabin: CabinClass
    miles_one_way: int = Field(gt=0)

    @model_validator(mode="after")
    def _valid_band_range(self) -> Self:
        if self.min_miles > self.max_miles:
            raise ValueError("min_miles cannot exceed max_miles")
        return self


class PartnerAwardChart(BaseModel):
    """Reference partner award chart covering alliance or bilateral ticketing edges."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    program_name: str = Field(min_length=1)
    pricing_model: Literal["distance_band", "zone_fixed", "dynamic_saver_floor"]
    operating_carriers: list[str] = Field(min_length=1)
    bands: list[DistanceAwardBand] = Field(min_length=1)
    typical_yq_minor: int = Field(ge=0)
    yq_currency: str
    notes: str = ""
    provenance: Provenance

    @field_validator("yq_currency")
    @classmethod
    def _validate_yq_ccy(cls, value: str) -> str:
        return _norm_currency(value)


class ProgramOperationalRules(BaseModel):
    """Operational constraints, transfer lags, lockouts, and fees for a loyalty program."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    min_account_age_days: int = Field(default=0, ge=0)
    yq_pass_through_level: Literal["none", "low", "moderate", "high"]
    phone_booking_recommended: bool = False
    typical_transfer_lag_hours_us: int = Field(ge=0)
    typical_transfer_lag_hours_in: int = Field(ge=0)
    cancel_fee_minor: int = Field(ge=0)
    cancel_fee_currency: str
    hard_expiry_months: int | None = Field(default=None, gt=0)
    cross_check_programs: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    provenance: Provenance

    @field_validator("cancel_fee_currency")
    @classmethod
    def _validate_cancel_ccy(cls, value: str) -> str:
        return _norm_currency(value)


class BuyPointsOffer(BaseModel):
    """Promotional purchase terms for buying airline/hotel points (direct or bridged)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    base_price_per_1000_minor: int = Field(gt=0)
    currency: str
    bonus_bp: int = Field(default=0, ge=0)
    discount_bp: int = Field(default=0, ge=0, le=9_999)
    annual_purchase_cap_points: int = Field(gt=0)
    min_purchase_points: int = Field(ge=0)
    increment_points: int = Field(gt=0)
    bridge_to_program_ids: list[str] = Field(default_factory=list)
    provenance: Provenance

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        return _norm_currency(value)


class AwardRoadmapStep(BaseModel):
    """Ordered actionable step in an award booking roadmap."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_number: int = Field(ge=1)
    blocking: bool
    title: str = Field(min_length=1)
    detail: str = Field(min_length=1)


class AwardBookingRoadmap(BaseModel):
    """Actionable booking plan comparing existing points transfer, buying points, and cash."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    origin: str
    destination: str
    operating_carrier: str
    booking_program_id: str
    travel_date: date
    cabin: CabinClass
    miles_required: int = Field(ge=0)
    taxes_yq_minor: int = Field(ge=0)
    cash_fare_minor: int = Field(ge=0)
    currency: str
    recommended_funding_mode: Literal[
        "TRANSFER_EXISTING", "BUY_POINTS", "CASH", "HYBRID_TOP_UP"
    ]
    source_points_needed: int = Field(ge=0)
    active_bonus_bp: int = Field(ge=0)
    effective_cash_outlay_minor: int
    net_savings_minor: int
    steps: list[AwardRoadmapStep] = Field(min_length=1)
    risks_and_gotchas: list[str] = Field(default_factory=list)
    provenance_warnings: list[str] = Field(default_factory=list)

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        return _norm_currency(value)


class MatchedAwardMechanism(BaseModel):
    """One candidate partner chart or buy-points bridge explaining an award claim."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str
    program_name: str
    pricing_model: Literal["distance_band", "zone_fixed", "dynamic_saver_floor"]
    required_miles: int = Field(gt=0)
    estimated_taxes_yq_minor: int = Field(ge=0)
    estimated_cash_total_minor: int = Field(ge=0)
    currency: str
    funding_path: str
    match_score: int
    summary: str
    caveats: list[str] = Field(default_factory=list)
    provenance_warnings: list[str] = Field(default_factory=list)


class AwardClaimExplanation(BaseModel):
    """Structured reverse-engineering explanation for a claimed mileage or cash deal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claim_plausible: bool
    route_distance_miles: int = Field(ge=0)
    matched_mechanisms: list[MatchedAwardMechanism] = Field(default_factory=list)
    best_explanation: str
    yq_arbitrage_note: str | None = None
    hidden_catches: list[str] = Field(default_factory=list)
    provenance_warnings: list[str] = Field(default_factory=list)
