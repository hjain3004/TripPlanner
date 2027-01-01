"""Bounded, profile-aware inventory selection for confirmed trips."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Protocol, cast

from gateway.travel.adapters.seats_aero.adapter import ANONYMOUS_MAX_ADVANCE_DAYS, SeatsAeroAdapter
from gateway.travel.contracts import (
    AwardQuote,
    AwardSearchRequest,
    FlexibleFlightSearchRequest,
    FlightPriceObservation,
    FlightQuote,
    FlightSearchRequest,
    HotelQuote,
    HotelSearchRequest,
)
from gateway.travel.freshness import compute_status
from gateway.travel.price_scope import flight_price_scope, hotel_price_scope
from gateway.travel.product import (
    LONG_LAYOVER_NOTE,
    GatewayDiagnostic,
    QuotePriceScope,
    RentalDiscovery,
    TravelInventorySnapshot,
    award_order,
    award_stops,
    economy_fare_note,
)
from gateway.travel.protocol import Domain, TravelProviderAdapter
from gateway.travel.registry import TravelProviderRegistry
from gateway.untrusted import public_https_url

AWARD_PROVIDER_ID = "seats_aero"
# The cash prices are already in hand by now, so a slow award search is not worth a longer wait.
AWARD_WAIT_S = 30.0
# How far either side of the trip to look when no seat was seen on the day itself.
AWARD_CALENDAR_DAYS = 7
MAX_OTHER_AWARD_DAYS = 3


class _RentalSearchAdapter(Protocol):
    async def search_rental_stays(self, request: HotelSearchRequest) -> Any: ...


def _reaches_destination(quote: FlightQuote, request: FlightSearchRequest) -> bool:
    """Whether the first leg or an unbroken chain of legs goes from origin to destination."""
    if not request.leaves_from(quote.segments[0].origin):
        return False
    at = quote.segments[0].origin
    for segment in quote.segments:
        if segment.origin != at:
            return False
        at = segment.destination
        if request.lands_at(at) or at in request.farther_airports:
            return True
    return False


def _in_economy(quote: FlightQuote, *, instead_of: str) -> FlightQuote:
    """The same price, saying that it is not for the cabin the traveler chose."""
    notes = [economy_fare_note(instead_of), *quote.evidence.notes]
    return quote.model_copy(update={"evidence": quote.evidence.model_copy(update={"notes": notes})})


class TravelInventoryService:
    def __init__(
        self,
        *,
        registry: TravelProviderRegistry,
        adapters: dict[str, TravelProviderAdapter],
        plan_id: str,
        country: str,
        now: Callable[[], datetime],
        active_profile: str = "student_noncommercial",
    ) -> None:
        self.registry = registry
        self.adapters = dict(adapters)
        self.plan_id = plan_id
        self.country = country
        self.now = now
        self.active_profile = active_profile

    def _eligible(self, domain: str) -> list[tuple[str, TravelProviderAdapter]]:
        rows: list[tuple[str, TravelProviderAdapter]] = []
        for entry in self.registry.select_providers(
            active_profile=self.active_profile, domain=cast(Domain, domain), country=self.country
        ):
            adapter = self.adapters.get(entry.provider_id)
            if entry.monthly_cost_minor != 0 or adapter is None:
                continue
            if adapter.capabilities.provider_id != entry.provider_id:
                continue
            if domain not in adapter.capabilities.domains:
                continue
            rows.append((entry.provider_id, adapter))
        return rows

    async def search(
        self,
        flight: FlightSearchRequest,
        hotel: HotelSearchRequest,
        *,
        domains: set[str] | None = None,
        rental: HotelSearchRequest | None = None,
        award: AwardSearchRequest | None = None,
    ) -> TravelInventorySnapshot:
        requested = {"flight", "hotel"} if domains is None else set(domains)
        if not requested <= {"flight", "hotel"}:
            raise ValueError("unsupported inventory domain")
        if rental is not None and (
            rental.city != hotel.city
            or rental.check_in != hotel.check_in
            or rental.check_out != hotel.check_out
            or rental.travelers != hotel.travelers
            or rental.rooms != hotel.rooms
            or rental.currency != hotel.currency
            or rental.property_kinds != {"vacation_rental"}
            or rental.area_ids
        ):
            raise ValueError("rental request must match the confirmed stay scope")
        retrieved = self.now()
        flights: list[FlightQuote] = []
        flight_observations: list[FlightPriceObservation] = []
        hotels: list[HotelQuote] = []
        rentals: list[RentalDiscovery] = []
        diagnostics: list[GatewayDiagnostic] = []
        scopes: dict[str, QuotePriceScope] = {}
        hotel_scopes: dict[str, QuotePriceScope] = {}
        for provider_id, adapter in self._eligible("flight") if "flight" in requested else []:
            try:
                candidates = await adapter.search_flights(flight)
                if (
                    not candidates
                    and provider_id.startswith("sample_")
                    and flight.cabin != "economy"
                ):
                    # A budget without any flight looks cheaper than the trip is.
                    candidates = [
                        _in_economy(quote, instead_of=flight.cabin)
                        for quote in await adapter.search_flights(
                            flight.model_copy(update={"cabin": "economy"})
                        )
                    ]
            except Exception:
                diagnostics.append(
                    GatewayDiagnostic(
                        code="provider_unavailable",
                        domain="flight",
                        provider_id=provider_id,
                        message="Flight inventory was unavailable; using an eligible fallback.",
                    )
                )
                continue
            for quote in candidates:
                if flight.nonstop_only and not self._sample_stops_allowed(adapter, quote):
                    diagnostics.append(
                        GatewayDiagnostic(
                            code="unsupported_preference",
                            domain="flight",
                            provider_id=provider_id,
                            message=(
                                "The eligible sample inventory has no confirmed nonstop option."
                            ),
                        )
                    )
                    continue
                if quote.travelers != flight.travelers or (
                    # Our own sample prices have one fixed currency; the costing step converts them.
                    quote.currency != flight.currency and not provider_id.startswith("sample_")
                ):
                    diagnostics.append(
                        GatewayDiagnostic(
                            code="mismatched_response",
                            domain="flight",
                            provider_id=provider_id,
                            message="Flight response did not match the confirmed request.",
                        )
                    )
                    continue
                if not _reaches_destination(quote, flight):
                    continue
                if not provider_id.startswith("sample_") and any(
                    segment.cabin != flight.cabin for segment in quote.segments
                ):
                    continue
                if (
                    not provider_id.startswith("sample_")
                    and flight.return_date is not None
                    and quote.trip_type != "round_trip"
                ):
                    continue
                if quote.evidence.provider_id != provider_id:
                    continue
                flights.append(quote)
                scopes[quote.id] = flight_price_scope(
                    quote, needs_return=flight.return_date is not None
                )
            if provider_id.startswith("sample_"):
                break
        for provider_id, adapter in self._eligible("flight_trend") if "flight" in requested else []:
            exact_dates = FlexibleFlightSearchRequest(
                origin=flight.origin,
                destination=flight.destination,
                depart_window_start=flight.depart_date,
                depart_window_end=flight.depart_date,
                return_window_start=flight.return_date,
                return_window_end=flight.return_date,
                travelers=flight.travelers,
                cabin=flight.cabin,
                nearby_airports=flight.nearby_airports,
                nonstop_only=flight.nonstop_only,
                currency=flight.currency,
                max_date_pairs=1,
            )
            try:
                observed = await adapter.search_flight_price_trends(exact_dates)
            except Exception:
                diagnostics.append(
                    GatewayDiagnostic(
                        code="provider_unavailable",
                        domain="flight",
                        provider_id=provider_id,
                        message="Flight discovery unavailable; eligible budget fallback remains.",
                    )
                )
                continue
            for item in observed[:20]:
                if (
                    item.evidence.provider_id == provider_id
                    and item.origin == flight.origin
                    and item.destination == flight.destination
                    and item.depart_date == flight.depart_date
                    and item.return_date == flight.return_date
                    and item.cabin == flight.cabin
                    and item.evidence.status != "stale"
                    and (not flight.nonstop_only or item.stops == 0)
                ):
                    # Observations stay separate from quotes regardless of currency.
                    flight_observations.append(item)
        for provider_id, adapter in self._eligible("hotel") if "hotel" in requested else []:
            if provider_id == "openbnb" and (
                rental is not None or hotel.property_kinds != {"vacation_rental"}
            ):
                continue
            try:
                hotel_candidates = await adapter.search_hotels(hotel)
            except Exception:
                diagnostics.append(
                    GatewayDiagnostic(
                        code="provider_unavailable",
                        domain="hotel",
                        provider_id=provider_id,
                        message="Hotel inventory was unavailable; using an eligible fallback.",
                    )
                )
                continue
            for hotel_quote in hotel_candidates:
                if (
                    hotel_quote.travelers != hotel.travelers
                    or (
                        hotel_quote.currency != hotel.currency
                        and not provider_id.startswith("sample_")
                        and not (
                            adapter.capabilities.source_currency_alternatives
                            and hotel_quote.evidence.completeness != "complete"
                            and not hotel_quote.purchasable_channels
                        )
                    )
                    or hotel_quote.check_in != hotel.check_in
                    or hotel_quote.check_out != hotel.check_out
                ):
                    diagnostics.append(
                        GatewayDiagnostic(
                            code="mismatched_response",
                            domain="hotel",
                            provider_id=provider_id,
                            message="Hotel response did not match the confirmed request.",
                        )
                    )
                    continue
                if hotel_quote.evidence.provider_id != provider_id:
                    continue
                hotels.append(hotel_quote)
                hotel_scopes[hotel_quote.id] = hotel_price_scope(hotel_quote)
            # Incomplete provider evidence is useful for display, but must not
            # prevent a cost-eligible sample fallback from being searched.
            if provider_id.startswith("sample_"):
                break
        if rental is not None and "hotel" in requested:
            rental_attempted = False
            for provider_id, adapter in self._eligible("hotel"):
                if provider_id != "openbnb":
                    continue
                rental_attempted = True
                try:
                    outcome = await cast(_RentalSearchAdapter, adapter).search_rental_stays(rental)
                    for item in outcome.incomplete:
                        rentals.append(
                            RentalDiscovery(
                                listing_id=item.listing_id,
                                title=item.title,
                                reason=item.reason,
                                advertised_nightly_minor=item.advertised_nightly_minor,
                                currency=item.currency,
                                source_url=public_https_url(item.url),
                                check_in=rental.check_in,
                                check_out=rental.check_out,
                                travelers=rental.travelers,
                                retrieved_at=retrieved,
                                origin=outcome.origin,
                                limitations=[
                                    "Discovery only; total, fees and availability "
                                    "require verification.",
                                    "The provider did not filter for your planned neighborhood.",
                                ],
                            )
                        )
                    for quote in outcome.quotes:
                        if (
                            quote.evidence.provider_id != "openbnb"
                            or quote.check_in != rental.check_in
                            or quote.check_out != rental.check_out
                            or quote.travelers != rental.travelers
                        ):
                            continue
                        hotels.append(quote)
                        hotel_scopes[quote.id] = hotel_price_scope(quote)
                    if not outcome.incomplete and not outcome.quotes:
                        diagnostics.append(
                            GatewayDiagnostic(
                                code="no_results",
                                domain="hotel",
                                provider_id="openbnb",
                                message="No rental listings were returned.",
                            )
                        )
                except Exception:
                    diagnostics.append(
                        GatewayDiagnostic(
                            code="provider_unavailable",
                            domain="hotel",
                            provider_id="openbnb",
                            message=(
                                "Rental discovery cannot search two rooms; hotel options "
                                "remain, but their two-room totals are not verified."
                                if rental.rooms > 1
                                else "Rental discovery was unavailable; eligible fallback remains."
                            ),
                        )
                    )
                break
            if not rental_attempted:
                diagnostics.append(
                    GatewayDiagnostic(
                        code="provider_unavailable",
                        domain="hotel",
                        provider_id="openbnb",
                        message=(
                            "Rental discovery is unavailable; "
                            "live access requires separate approval."
                        ),
                    )
                )
        if hotel.rooms > 1 and hotels:
            diagnostics.append(
                GatewayDiagnostic(
                    code="missing_price_scope",
                    domain="hotel",
                    message="Our sample hotel prices are for one room only.",
                )
            )
        awards, award_diagnostics = (
            await self._search_awards(award, nonstop_only=flight.nonstop_only)
            if award is not None and "flight" in requested
            else ([], [])
        )
        diagnostics.extend(award_diagnostics)
        return TravelInventorySnapshot(
            flight_request=flight,
            hotel_request=hotel,
            awards=awards,
            flights=flights,
            flight_observations=flight_observations,
            rental_discoveries=rentals,
            hotels=hotels,
            flight_scopes=scopes,
            hotel_scopes=hotel_scopes,
            diagnostics=diagnostics,
            retrieved_at=retrieved,
            expires_at=retrieved + timedelta(minutes=15),
        )

    async def _search_awards(
        self, request: AwardSearchRequest, *, nonstop_only: bool
    ) -> tuple[list[AwardQuote], list[GatewayDiagnostic]]:
        """One bounded look at cached award seats; every problem becomes a note, never an error.

        Uses the same source, 60-day horizon, call budget and retry rule as the quick planner.
        Nothing here touches the flight or hotel results.
        """

        def note(code: str, message: str) -> list[GatewayDiagnostic]:
            return [
                GatewayDiagnostic(
                    code=code, domain="general", provider_id=AWARD_PROVIDER_ID, message=message
                )
            ]

        adapter = dict(self._eligible("award")).get(AWARD_PROVIDER_ID)
        if adapter is None:
            return [], []
        days_ahead = (request.depart_date - self.now().date()).days
        if not 0 <= days_ahead <= ANONYMOUS_MAX_ADVANCE_DAYS:
            return [], note(
                "award_outside_search_window",
                "Award seats were not checked: that search only covers trips leaving in the "
                f"next {ANONYMOUS_MAX_ADVANCE_DAYS} days.",
            )
        # One time limit for this search and the smaller one that may follow it.
        deadline = asyncio.get_running_loop().time() + AWARD_WAIT_S
        try:
            async with asyncio.timeout_at(deadline):
                found = await adapter.search_awards(request)
        except Exception:
            return [], note(
                "award_search_unavailable",
                "Award seats could not be checked this time. "
                "Your prices and plan are not affected.",
            )
        awards = [
            quote
            for quote in found
            if quote.evidence.provider_id == AWARD_PROVIDER_ID
            and quote.miles_total > 0
            and request.leaves_from(quote.origin)
            and request.lands_at(quote.destination)
            and quote.depart_date == request.depart_date
            and quote.return_date is None
            and quote.cabin == request.cabin
            and quote.travelers == request.travelers
            and (not nonstop_only or award_stops(quote) == 0)
        ]
        if not awards:
            other_days = await self._other_award_days(
                adapter, request, nonstop_only=nonstop_only, deadline=deadline
            )
            message = "No award seats were seen for this route, date and cabin."
            if other_days:
                days = ", ".join(f"{day.day} {day:%B}" for day in other_days)
                message += f" Some were seen on other days: {days}. Check before you change dates."
            return [], note("award_none_seen", message)
        return await self._with_long_layover(adapter, awards, deadline=deadline), []

    @staticmethod
    async def _other_award_days(
        adapter: TravelProviderAdapter,
        request: AwardSearchRequest,
        *,
        nonstop_only: bool,
        deadline: float,
    ) -> list[date]:
        """The nearest days with seats, from one more search. Nothing at all if it fails."""
        if not isinstance(adapter, SeatsAeroAdapter):
            return []
        reach = timedelta(days=AWARD_CALENDAR_DAYS)
        try:
            async with asyncio.timeout_at(deadline):
                found = await adapter.search_award_calendar(
                    request,
                    first_date=request.depart_date - reach,
                    last_date=request.depart_date + reach,
                )
        except Exception:
            return []
        days = {
            quote.depart_date
            for quote in found
            if quote.miles_total > 0
            and quote.depart_date != request.depart_date
            and (not nonstop_only or award_stops(quote) == 0)
        }
        nearest = sorted(days, key=lambda day: (abs(day - request.depart_date), day))
        return sorted(nearest[:MAX_OTHER_AWARD_DAYS])

    @staticmethod
    async def _with_long_layover(
        adapter: TravelProviderAdapter, awards: list[AwardQuote], *, deadline: float
    ) -> list[AwardQuote]:
        """Ask once about the cheapest award that changes planes, and note a long wait."""
        connecting = [quote for quote in awards if (award_stops(quote) or 0) > 0]
        if not connecting or not isinstance(adapter, SeatsAeroAdapter):
            return awards
        cheapest = min(connecting, key=award_order)
        try:
            async with asyncio.timeout_at(deadline):
                layovers = await adapter.get_layovers(cheapest)
        except Exception:
            return awards
        longest = max(layovers, key=lambda wait: wait.minutes, default=None)
        if longest is None or not longest.is_long:
            return awards
        evidence = cheapest.evidence.model_copy(
            update={
                "notes": [
                    *cheapest.evidence.notes,
                    f"{LONG_LAYOVER_NOTE}{longest.airport}:{longest.minutes}",
                ]
            }
        )
        noted = cheapest.model_copy(update={"evidence": evidence})
        return [noted if quote is cheapest else quote for quote in awards]

    @staticmethod
    def _sample_stops_allowed(adapter: TravelProviderAdapter, quote: FlightQuote) -> bool:
        kb = getattr(adapter, "kb", None)
        if kb is None or not quote.evidence.provider_quote_id:
            return True
        rows = kb.sample_flights(
            quote.segments[0].origin,
            quote.segments[0].destination,
            quote.segments[0].cabin,
        )
        row = next(
            (candidate for candidate in rows if candidate.id == quote.evidence.provider_quote_id),
            None,
        )
        return row is None or row.stops == 0

    def revalidate(self, snapshot: TravelInventorySnapshot) -> TravelInventorySnapshot:
        now = self.now()
        expired = snapshot.expires_at is not None and now >= snapshot.expires_at

        def age(
            quote: FlightQuote | HotelQuote | FlightPriceObservation | AwardQuote,
        ) -> FlightQuote | HotelQuote | FlightPriceObservation | AwardQuote:
            evidence = quote.evidence
            status = (
                "stale"
                if expired
                else compute_status(
                    source_status=evidence.status,
                    retrieved_at=evidence.retrieved_at,
                    expires_at=evidence.expires_at,
                    now=now,
                )
            )
            return quote.model_copy(
                update={"evidence": evidence.model_copy(update={"status": status})}
            )

        return snapshot.model_copy(
            update={
                "flights": [age(quote) for quote in snapshot.flights],
                "hotels": [age(quote) for quote in snapshot.hotels],
                "awards": [age(quote) for quote in snapshot.awards],
                "flight_observations": [age(item) for item in snapshot.flight_observations],
                "diagnostics": [
                    *snapshot.diagnostics,
                    GatewayDiagnostic(
                        code="stale_inventory",
                        domain="general",
                        message="Inventory evidence expired before final assembly.",
                    ),
                ]
                if expired
                else snapshot.diagnostics,
            }
        )
