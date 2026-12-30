"""Internal and display-safe G3.4 inventory products.

Raw adapter objects are intentionally kept behind these contracts.  The public
summary is additive to the Kernel report and contains no SDK payloads.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, cast

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from core.awards.seat_reach import SeatPointRoute
from gateway.travel.contracts import (
    AwardQuote,
    Cabin,
    FlightPriceObservation,
    FlightQuote,
    FlightSearchRequest,
    FlightSegment,
    HotelQuote,
    HotelSearchRequest,
    Status,
    TravelerMix,
)
from gateway.travel.freshness import compute_status
from gateway.travel.mcp_readonly import currency_exponent
from gateway.untrusted import require_public_https_url

PublicUrl = Annotated[str, AfterValidator(require_public_https_url)]


class QuotePriceScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    basis: Literal["sample_per_traveler_trip", "sample_nightly_stay", "party_total", "unknown"]
    scope_verified: bool = False
    travelers: int | None = Field(default=None, ge=1)
    rooms: int | None = Field(default=None, ge=1)

    @property
    def cost_eligible(self) -> bool:
        return self.basis in {"sample_per_traveler_trip", "sample_nightly_stay"} or (
            self.basis == "party_total" and self.scope_verified
        )


class GatewayDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    code: str
    domain: Literal["flight", "hotel", "general"]
    message: str
    provider_id: str | None = None


class HotelLoyaltyNote(BaseModel):
    """The hotel program a stay belongs to. Reference data that nobody has approved yet."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    program_id: str
    program_name: str
    matched_brand: str
    # What the same price would earn on the hotel's own site, when that can be worked out.
    direct_points: int | None = Field(default=None, gt=0)
    message: str
    source_url: PublicUrl | None = None
    last_verified: date
    confidence: float = Field(ge=0, le=1)
    needs_verification: Literal[True] = True


class InventoryQuoteSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: Literal["flight", "hotel"]
    quote_id: str
    provider_id: str
    provider_quote_id: str | None = None
    property_name: str | None = None
    room_name: str | None = None
    flight_segments: list[FlightSegment] = Field(default_factory=list)
    status: str
    needs_verification: bool
    source_url: PublicUrl | None = None
    deep_link_url: PublicUrl | None = None
    attribution: str | None = None
    retrieved_at: AwareDatetime
    expires_at: AwareDatetime | None = None
    completeness: str
    source_amount_minor: int
    source_currency: str
    converted_amount_minor: int | None = None
    price_scope: QuotePriceScope
    selected: bool = False
    alternative: bool = True
    limitations: list[str] = Field(default_factory=list)
    # Left out of the answer entirely for flights and independent hotels.
    hotel_loyalty: HotelLoyaltyNote | None = Field(
        default=None, exclude_if=lambda note: note is None
    )

    @model_validator(mode="after")
    def public_evidence_is_honest(self) -> InventoryQuoteSummary:
        if self.provider_id.startswith("sample_") and self.status == "live":
            raise ValueError("sample evidence cannot claim live status")
        return self


class RentalDiscovery(BaseModel):
    """A rental listing whose price cannot be used as a payable stay total."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    provider_id: Literal["openbnb"] = "openbnb"
    listing_id: str | None = None
    title: str | None = None
    reason: str
    advertised_nightly_minor: int | None = Field(default=None, gt=0)
    currency: str | None = None
    source_url: PublicUrl | None = None
    check_in: date
    check_out: date
    travelers: TravelerMix
    retrieved_at: AwareDatetime
    origin: Literal["synthetic_fixture", "openbnb_stdio_live", "openbnb_hosted_live"]
    limitations: list[str] = Field(default_factory=list)


class AwardSeatSighting(BaseModel):
    """Award seats somebody saw earlier. Never a price in the budget, never a bookable offer."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    sighting_id: str
    provider_id: str
    program_id: str
    program_name: str
    origin: str
    destination: str
    depart_date: date
    cabin: Cabin
    travelers: int = Field(ge=1)
    seats_seen: int | None = Field(default=None, ge=0)
    # For the whole party, one way.
    points_total: int = Field(gt=0)
    # Only when the source reported the full taxes; never a zero standing in for "unknown".
    fees_minor: int | None = Field(default=None, ge=0)
    fees_currency: str | None = None
    stops: int | None = Field(default=None, ge=0)
    # As the source gave them. Both times are local to their own airport.
    flight_numbers: str | None = Field(default=None, exclude_if=lambda v: v is None)
    departs_local: str | None = Field(default=None, exclude_if=lambda v: v is None)
    arrives_local: str | None = Field(default=None, exclude_if=lambda v: v is None)
    total_minutes: int | None = Field(default=None, gt=0, exclude_if=lambda v: v is None)
    # Only when a wait between flights is longer than three hours.
    long_layover_airport: str | None = Field(default=None, exclude_if=lambda v: v is None)
    long_layover_minutes: int | None = Field(default=None, gt=0, exclude_if=lambda v: v is None)
    # The traveler's own points that can get here by a stored rate. Empty means no rate is known;
    # left out means the traveler has no cards or points to look at.
    point_routes: list[SeatPointRoute] | None = Field(default=None, exclude_if=lambda v: v is None)
    last_seen_at: AwareDatetime
    retrieved_at: AwareDatetime
    status: Literal["cached", "stale"]
    needs_verification: Literal[True] = True
    source_url: PublicUrl | None = None
    attribution: str | None = None


# The source's words for these read badly; every other program id reads fine capitalized.
_JOINED_PROGRAM_IDS = {
    "flyingblue": "Flying Blue",
    "virginatlantic": "Virgin Atlantic",
    "lifemiles": "LifeMiles",
    "singapore": "KrisFlyer",
}
MAX_AWARD_SIGHTINGS = 6


LONG_LAYOVER_NOTE = "long_layover:"
_ECONOMY_FARE = "The flight is priced in economy, because our sample prices have no "


def economy_fare_note(cabin: str) -> str:
    """Goes with an economy price wherever it stands in for the cabin the traveler chose."""
    name = "premium economy" if cabin == "premium" else cabin
    seat = f"{'An' if name[0] in 'aeiou' else 'A'} {name} seat"
    return f"{_ECONOMY_FARE}{name} fare for this route. {seat} usually costs more."


def is_economy_fare_note(note: str) -> bool:
    return note.startswith(_ECONOMY_FARE)



def _long_layover(quote: AwardQuote) -> tuple[str | None, int | None]:
    for note in quote.evidence.notes:
        airport, _, minutes = note.removeprefix(LONG_LAYOVER_NOTE).partition(":")
        if note.startswith(LONG_LAYOVER_NOTE) and minutes.isdigit():
            return airport, int(minutes)
    return None, None


def _award_note(quote: AwardQuote, label: str) -> str | None:
    prefix = f"{label}:"
    for note in quote.evidence.notes:
        if note.startswith(prefix):
            return note.removeprefix(prefix) or None
    return None


def _award_number(quote: AwardQuote, label: str) -> int | None:
    value = _award_note(quote, label)
    return int(value) if value is not None and value.isdigit() else None


def award_stops(quote: AwardQuote) -> int | None:
    return _award_number(quote, "stops")


def award_order(quote: AwardQuote) -> tuple[int, int, int, str, str]:
    """Fewest points first; then fewest stops and the shortest journey, unknown ones last."""
    stops, minutes = award_stops(quote), _award_number(quote, "total_minutes")
    return (
        quote.miles_total,
        sys.maxsize if stops is None else stops,
        sys.maxsize if minutes is None else minutes,
        quote.program_id,
        quote.id,
    )


def award_sightings(
    quotes: list[AwardQuote], program_names: Mapping[str, str]
) -> list[AwardSeatSighting]:
    """Every seat as a display-only row, best first. ``MAX_AWARD_SIGHTINGS`` are shown."""
    rows: list[AwardSeatSighting] = []
    for quote in sorted(quotes, key=award_order):
        if quote.miles_total <= 0:
            continue
        evidence = quote.evidence
        link = evidence.deep_link_url or evidence.source_url
        # The page shows two-decimal money, so other currencies' taxes are left as "not given".
        fees_known = (
            evidence.completeness == "complete" and currency_exponent(quote.fees_currency) == 2
        )
        layover_airport, layover_minutes = _long_layover(quote)
        rows.append(
            AwardSeatSighting(
                sighting_id=quote.id,
                provider_id=evidence.provider_id,
                program_id=quote.program_id,
                program_name=program_names.get(quote.program_id)
                or _JOINED_PROGRAM_IDS.get(quote.program_id)
                or quote.program_id.replace("_", " ").title(),
                origin=quote.origin,
                destination=quote.destination,
                depart_date=quote.depart_date,
                cabin=quote.cabin,
                travelers=max(1, quote.travelers.adults + quote.travelers.children),
                seats_seen=quote.seats_available,
                points_total=quote.miles_total,
                fees_minor=quote.fees_minor if fees_known else None,
                fees_currency=quote.fees_currency if fees_known else None,
                stops=award_stops(quote),
                flight_numbers=_award_note(quote, "flights"),
                departs_local=_award_note(quote, "departs_local"),
                arrives_local=_award_note(quote, "arrives_local"),
                total_minutes=_award_number(quote, "total_minutes"),
                long_layover_airport=layover_airport,
                long_layover_minutes=layover_minutes,
                last_seen_at=evidence.retrieved_at
                - timedelta(seconds=evidence.cache_age_seconds or 0),
                retrieved_at=evidence.retrieved_at,
                status="stale" if evidence.status == "stale" else "cached",
                source_url=link if link is not None and link.startswith("https://") else None,
                attribution=evidence.attribution,
            )
        )
    return rows


class TravelInventorySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flight: InventoryQuoteSummary | None = None
    hotel: InventoryQuoteSummary | None = None
    alternatives: list[InventoryQuoteSummary] = Field(default_factory=list)
    flight_observations: list[FlightPriceObservation] = Field(default_factory=list)
    rental_discoveries: list[RentalDiscovery] = Field(default_factory=list)
    # Left out of the answer entirely when nothing was seen.
    award_sightings: list[AwardSeatSighting] = Field(
        default_factory=list, exclude_if=lambda rows: not rows
    )
    diagnostics: list[GatewayDiagnostic] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    reference_only_awards: bool = True
    inventory_revision: int = Field(default=1, ge=1)


def refresh_inventory_freshness(
    inventory: TravelInventorySummary,
    *,
    now: datetime | None = None,
) -> TravelInventorySummary:
    """Age copies of retained evidence; never refresh, change amounts or drop sources."""
    instant = now or datetime.now(UTC)

    def age(quote: InventoryQuoteSummary | None) -> InventoryQuoteSummary | None:
        if quote is None:
            return None
        status = compute_status(
            source_status=cast(Status, quote.status),
            retrieved_at=quote.retrieved_at,
            expires_at=quote.expires_at,
            now=instant,
        )
        return quote.model_copy(update={"status": status})

    def without_ended_rates(row: AwardSeatSighting) -> AwardSeatSighting:
        if row.point_routes is None:
            return row
        today = instant.date()
        kept = [r for r in row.point_routes if r.rate_last_day is None or today <= r.rate_last_day]
        return row.model_copy(update={"point_routes": kept})

    return inventory.model_copy(
        update={
            "award_sightings": [without_ended_rates(row) for row in inventory.award_sightings],
            "flight": age(inventory.flight),
            "hotel": age(inventory.hotel),
            "alternatives": [age(quote) for quote in inventory.alternatives],
        }
    )


class TravelInventorySnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flight_request: FlightSearchRequest
    hotel_request: HotelSearchRequest
    flights: list[FlightQuote] = Field(default_factory=list)
    flight_observations: list[FlightPriceObservation] = Field(default_factory=list)
    rental_discoveries: list[RentalDiscovery] = Field(default_factory=list)
    hotels: list[HotelQuote] = Field(default_factory=list)
    awards: list[AwardQuote] = Field(default_factory=list, exclude_if=lambda rows: not rows)
    flight_scopes: dict[str, QuotePriceScope] = Field(default_factory=dict)
    hotel_scopes: dict[str, QuotePriceScope] = Field(default_factory=dict)
    diagnostics: list[GatewayDiagnostic] = Field(default_factory=list)
    retrieved_at: AwareDatetime
    expires_at: AwareDatetime | None = None
    inventory_revision: int = Field(default=1, ge=1)

    def is_current(self, now: datetime) -> bool:
        return self.expires_at is None or now < self.expires_at

    def status(
        self,
        quote_status: Status,
        retrieved_at: datetime,
        now: datetime,
        expires_at: datetime | None,
    ) -> Status:
        return compute_status(
            source_status=quote_status, retrieved_at=retrieved_at, expires_at=expires_at, now=now
        )
