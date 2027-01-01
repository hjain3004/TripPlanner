"""Orchestration boundary routing sample travel inventory through the gateway.

Builds typed spec 16 search requests from ``TripSpec``, selects the eligible
``SampleAdapter`` through the registry, applies the *same* winner-selection
rule the legacy ``agents.estimator`` uses, and maps the winning quote back
into a ``SpendLineItem`` using the same currency-conversion order — so this
function is a drop-in, numerically-identical alternative to
``agents.estimator.estimate_costed_trip`` (proven by
``evals/test_travel_gateway_parity.py``).

Gateway/provider objects (``FlightQuote``, ``HotelQuote``, ...) never leave
this module: everything downstream (``core.optimizer``,
``core.transfer.pathfinder``) still only sees ``SpendLineItem``/
``SampleFlight``/``SampleHotel`` — the same kernel input types the legacy
path already produces.

Production wiring: ``agents/pipeline.py`` still calls
``agents.estimator.estimate_costed_trip`` (the legacy path), not this
function. See DEVIATIONS.md's G1 "wiring decision" entry for the rationale
(conservative choice — this milestone proves the gateway seam works, it does
not yet have a product reason to become the request-time default).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

from agents.estimator import (
    area_by_id,
    destination_city,
    home_currency,
    per_diem_lines,
    poi_lines,
    preferred_cabin,
    price_in_home,
    sample_hotel_group_warning,
)
from agents.hotel_loyalty import hotel_loyalty_note
from agents.models import DraftItinerary, EstimatorResult
from agents.places import (
    far_landing_note,
    flight_airports,
    hotel_search_name,
    main_airport,
    place_name,
)
from core.awards.seat_reach import seat_point_routes
from core.db import KnowledgeBase
from core.itinerary.compose import haversine_km
from core.loyalty.catalog_loader import (
    kb_with_current_transfer_rates,
    load_loyalty_overlay_kb,
)
from core.models import (
    AwardChartEntry,
    AwardTarget,
    CostedTrip,
    LoyaltyProgram,
    PointValuation,
    Provenance,
    RecommendationKind,
    SpendCategory,
    SpendLineItem,
    TransferAdvice,
)
from core.transfer.pathfinder import find_transfer_plans
from core.trip_models import TripSpec
from gateway.travel.adapters.kiwi.normalize import PASSENGERS_CONFIRMED
from gateway.travel.adapters.sample import SampleAdapter
from gateway.travel.adapters.trivago.normalize import OCCUPANCY_CONFIRMED
from gateway.travel.contracts import (
    AwardQuote,
    AwardSearchRequest,
    Cabin,
    Completeness,
    FlightQuote,
    FlightSearchRequest,
    HotelQuote,
    HotelSearchRequest,
    TravelerMix,
)
from gateway.travel.live_orchestrator import (
    GatewayFetchBundle,
    GatewayProviderFactories,
    fetch_gateway_inventory_sync,
    run_coro_sync,
)
from gateway.travel.price_scope import flight_price_scope, hotel_price_scope, party_size
from gateway.travel.product import (
    MAX_AWARD_SIGHTINGS,
    AwardSeatSighting,
    GatewayDiagnostic,
    InventoryQuoteSummary,
    QuotePriceScope,
    TravelInventorySnapshot,
    TravelInventorySummary,
    award_sightings,
    is_economy_fare_note,
    refresh_inventory_freshness,
)
from gateway.travel.registry import get_default_travel_registry
from gateway.untrusted import public_https_url


def _traveler_mix(spec: TripSpec) -> TravelerMix:
    return TravelerMix(adults=spec.travelers)


def _flight_stops(quote: FlightQuote) -> int:
    """Recovers the seed's original stop count from SampleAdapter's
    deterministic duration_min encoding (duration_min = 240 + 120 * stops,
    see gateway/travel/adapters/sample.py). Used only for winner tie-
    breaking, matching the legacy estimator's (price, stops, id) ordering
    -- never for money."""
    return max(0, (quote.segments[0].duration_min - 240) // 120)


def _select_flight_winner(
    quotes: list[FlightQuote], spec: TripSpec
) -> tuple[FlightQuote | None, list[str]]:
    if not quotes:
        return None, [
            f"No live flight price was found from {place_name(spec.origin_city)} to "
            f"{place_name(spec.destination_city)}, so flights are not in the budget."
        ]
    winner = min(
        quotes,
        key=lambda q: (q.total_minor, _flight_stops(q), q.evidence.provider_quote_id or ""),
    )
    return winner, []


def _select_hotel_winner(
    quotes: list[HotelQuote], itinerary: DraftItinerary, kb: KnowledgeBase, city: str
) -> tuple[HotelQuote | None, list[str]]:
    if not quotes:
        return None, [f"No live hotel price was found for {city}, so a hotel is not in the budget."]
    # Casefold to match legacy KnowledgeBase.sample_hotels(city, style, area)'s
    # own casefold comparison (core/db.py) -- SampleAdapter does not filter by
    # area itself, so area matching happens here and must use the same
    # case-insensitive semantics as the direct-sample path.
    wanted_area = itinerary.hotel_area_id.casefold()
    exact = [q for q in quotes if (q.area_id or "").casefold() == wanted_area]
    if exact:
        return min(exact, key=lambda q: (q.total_minor, q.property_id)), []

    selected_area = area_by_id(kb, city, itinerary.hotel_area_id)
    centrality = selected_area.centrality_score if selected_area is not None else 1.0
    area_scores = {area.id: area.centrality_score for area in kb.areas(city)}
    winner = min(
        quotes,
        key=lambda q: (
            abs(area_scores.get(q.area_id or "", 1.0) - centrality),
            q.total_minor,
            q.property_id,
        ),
    )
    return winner, [
        f"No sample hotel exists in {itinerary.hotel_area_id}; "
        "used closest available area by centrality fallback."
    ]


def estimate_costed_trip_via_gateway(
    spec: TripSpec,
    itinerary: DraftItinerary,
    kb: KnowledgeBase,
    *,
    booking_date: date,
) -> EstimatorResult:
    home_ccy = home_currency(spec)
    now = datetime.combine(booking_date, datetime.min.time(), tzinfo=UTC)
    adapter = SampleAdapter(kb, now=lambda: now)
    registry = get_default_travel_registry()
    eligible = registry.select_providers(
        active_profile="student_noncommercial", domain="flight", country=spec.home_country
    )
    assert any(e.provider_id == "sample_travel_adapter" for e in eligible)

    cabin = preferred_cabin(spec.style)
    flight_quotes = asyncio.run(
        adapter.search_flights(
            FlightSearchRequest(
                origin=spec.origin_city,
                destination=spec.destination_city,
                depart_date=spec.start_date,
                return_date=spec.end_date,
                travelers=_traveler_mix(spec),
                cabin=cabin,
                currency=home_ccy,
            )
        )
    )
    flight_winner, flight_assumptions = _select_flight_winner(flight_quotes, spec)
    if flight_winner is None and cabin != "economy":
        fallback_quotes = asyncio.run(
            adapter.search_flights(
                FlightSearchRequest(
                    origin=spec.origin_city,
                    destination=spec.destination_city,
                    depart_date=spec.start_date,
                    return_date=spec.end_date,
                    travelers=_traveler_mix(spec),
                    cabin="economy",
                    currency=home_ccy,
                )
            )
        )
        alt, _ = _select_flight_winner(fallback_quotes, spec)
        if alt is not None:
            flight_winner = alt
            flight_assumptions = [
                f"No sample {cabin} cash flight exists for "
                f"{spec.origin_city}-{spec.destination_city}; "
                "using the cheapest economy fixture."
            ]

    city = destination_city(spec)
    hotel_quotes = asyncio.run(
        adapter.search_hotels(
            HotelSearchRequest(
                city=city,
                check_in=spec.start_date,
                check_out=spec.end_date,
                travelers=_traveler_mix(spec),
                rooms=1,
                area_ids=[itinerary.hotel_area_id],
                style=spec.style,
                currency=home_ccy,
            )
        )
    )
    hotel_winner, hotel_assumptions = _select_hotel_winner(hotel_quotes, itinerary, kb, city)
    if hotel_winner is not None:
        hotel_assumptions.extend(sample_hotel_group_warning(spec))

    lines: list[SpendLineItem] = []

    # EstimatorResult.flight/.hotel reconstruct the original SampleFlight/
    # SampleHotel seed row by id: a deliberate compatibility shim so
    # EstimatorResult's existing typed contract (flight: SampleFlight | None)
    # is unchanged for any other caller, not a design endorsement for future
    # gateway-native result types.
    legacy_flight = None
    if flight_winner is not None:
        candidates = kb.sample_flights(
            spec.origin_city, spec.destination_city, flight_winner.segments[0].cabin
        )
        legacy_flight = next(
            (f for f in candidates if f.id == flight_winner.evidence.provider_quote_id), None
        )
        lines.append(
            SpendLineItem(
                id=f"flight:{flight_winner.evidence.provider_quote_id}",
                label=f"{flight_winner.segments[0].marketing_airline} round-trip flight",
                category=SpendCategory.FLIGHTS,
                amount_minor=price_in_home(
                    flight_winner.total_minor, flight_winner.currency, home_ccy, kb
                )
                * spec.travelers,
                currency=home_ccy,
                available_channels=flight_winner.purchasable_channels,
                merchant_hint=flight_winner.segments[0].marketing_airline,
            )
        )

    legacy_hotel = None
    if hotel_winner is not None:
        nights = spec.nights
        # total_minor was built by SampleAdapter as price_per_night_minor * nights
        # (exact integer multiplication, no FX involved yet -- see Task 9), so
        # this division is exact. Converting the recovered per-night amount
        # first, then multiplying by nights, matches the legacy estimator's
        # floor-rounding order and is required for byte-identical parity when
        # a future sample corridor's hotel currency differs from home currency.
        per_night_original = hotel_winner.total_minor // nights
        legacy_hotel = next(
            (h for h in kb.sample_hotels(city, spec.style) if h.id == hotel_winner.property_id),
            None,
        )
        lines.append(
            SpendLineItem(
                id=f"hotel:{hotel_winner.property_id}",
                label=f"{hotel_winner.name} ({nights} nights)",
                category=SpendCategory.HOTELS,
                amount_minor=price_in_home(per_night_original, hotel_winner.currency, home_ccy, kb)
                * nights,
                currency=home_ccy,
                available_channels=hotel_winner.purchasable_channels,
                merchant_hint=hotel_winner.name,
            )
        )

    poi_line_items, poi_assumptions = poi_lines(spec, itinerary, kb)
    lines.extend(poi_line_items)
    per_diem_line_items, per_diem_assumptions = per_diem_lines(spec, kb)
    lines.extend(per_diem_line_items)

    return EstimatorResult(
        costed_trip=CostedTrip(
            id=f"{spec.origin_city}-{spec.destination_city}-{spec.start_date.isoformat()}",
            origin=spec.origin_city,
            destination=spec.destination_city,
            home_currency=home_ccy,
            booking_date=booking_date,
            trip_start_date=spec.start_date,
            lines=lines,
        ),
        flight=legacy_flight,
        hotel=legacy_hotel,
        assumptions=[
            *flight_assumptions,
            *hotel_assumptions,
            *poi_assumptions,
            *per_diem_assumptions,
        ],
    )


class GatewayEstimateResult:
    """Kernel estimator output plus display-safe inventory evidence."""

    def __init__(
        self,
        estimate: EstimatorResult,
        summary: TravelInventorySummary,
        snapshot: TravelInventorySnapshot | None = None,
    ) -> None:
        self.estimate = estimate
        self.summary = summary
        self.snapshot = snapshot


_PUBLIC_NOTES = {
    PASSENGERS_CONFIRMED: ("Kiwi priced this for the number of travelers you searched for."),
    OCCUPANCY_CONFIRMED: ("Trivago priced this for the rooms and guests you searched for."),
    "taxes_and_baggage_ancillaries_subject_to_kiwi_checkout": (
        "Bags and other extras may cost more. Check the final price with Kiwi before you pay."
    ),
    "timestamps_airport_local_without_tz_offset": (
        "Flight times are local to each airport. Time zones were not "
        "supplied; do not use these clock times to calculate flight duration."
    ),
    ("virtual_interline_or_multi_carrier_check_baggage_and_self_transfer"): (
        "This itinerary may use separate tickets. Check self-transfer, "
        "baggage collection and missed-connection protection before booking."
    ),
    "taxes_and_resort_fees_scope_unconfirmed_check_advertiser": (
        "Taxes and resort fees may cost extra. Check with the booking site before you pay."
    ),
    "arrival_adjusted_from_duration_due_to_local_clock_offset": (
        "An arrival time was adjusted using the provider's duration because "
        "time zones were missing. Confirm the local arrival time with the "
        "airline."
    ),
    "connection_adjusted_for_missing_timezone_offset": (
        "A connection time was adjusted because time zones were missing. "
        "Confirm connection times with the airline."
    ),
    "suspected_prompt_injection_redacted": (
        "Suspicious instructions in provider text were removed. Check the "
        "remaining details with the provider."
    ),
}


_PROVIDER_NAMES = {
    "kiwi": "Kiwi",
    "trivago": "Trivago",
    "openbnb": "Airbnb",
    "gondola": "Gondola",
    "seats_aero": "Seats.aero",
}


def not_asked_today(domain: str) -> str:
    what = "flights are" if domain == "flight" else "a hotel is"
    return (
        "Today's limit on live price searches is reached, so we did not look for a "
        f"{domain} price and {what} not in the budget. Try again tomorrow."
    )


def public_inventory_note(note: str) -> str:
    if note in _PUBLIC_NOTES:
        return _PUBLIC_NOTES[note]
    if note.startswith("gateway:"):
        parts = note.split(":")
        if len(parts) >= 4:
            domain, provider, result = parts[1:4]
            reason = parts[4] if len(parts) > 4 else result
            name = _PROVIDER_NAMES.get(provider, provider.replace("_", " "))
            if provider == "live_unusable":
                return f"None of the live {domain} prices that came back fit this trip."
            if reason == "budget_exhausted":
                return f"{name} was not asked: today's limit on live price searches is reached."
            if result == "disabled":
                return f"{name} was not asked for {domain} prices: it is switched off here."
            if reason == "no_results":
                return f"{name} had no {domain} prices for these dates."
            if result.startswith("ok"):
                return (
                    f"{domain.capitalize()} search from {name}: "
                    f"{result.replace('ok', 'returned', 1)}."
                )
            reason = ": ".join(parts[4:]).replace("_", " ") or result.replace("_", " ")
            return f"{name} could not be asked for {domain} prices ({reason})."
    if note.startswith("amenities:"):
        return "Amenities reported by the provider: " + note.split(":", 1)[1]
    if note.startswith("location:"):
        return "Location reported by the provider: " + note.split(":", 1)[1]
    if note.startswith("source_currency_differs_from_request:"):
        return (
            "The provider returned a different currency: "
            + note.split(":", 1)[1]
            + ". The source currency is retained."
        )
    return note.replace("_", " ")


def flight_label(quote: FlightQuote) -> str:
    """What a flight is called wherever it is paid for or booked."""
    airlines = " and ".join(dict.fromkeys(leg.marketing_airline for leg in quote.segments))
    # A sample flight is priced and shown as a return trip even though it holds one leg.
    returns = quote.trip_type == "round_trip" or quote.evidence.provider_id.startswith("sample_")
    # Said in the budget and the checklist too when it is not the cabin the traveler chose.
    cabin = " in economy" if any(map(is_economy_fare_note, quote.evidence.notes)) else ""
    return f"{airlines} {'round-trip flight' if returns else 'flight'}{cabin}"


def flight_price_note(*, provider_id: str, trip_type: str) -> str | None:
    """What a flight price covers. Sample prices are for the round trip, with one leg shown."""
    if provider_id.startswith("sample_"):
        return (
            "This is a sample round trip price for each traveler. "
            "It does not prove that the flight home is available."
        )
    if trip_type == "one_way":
        return "This price is for one way. It does not include the flight home."
    return None


def _summary_quote(
    domain: str,
    quote: FlightQuote | HotelQuote,
    *,
    selected: bool,
    scope: QuotePriceScope,
    kb: KnowledgeBase | None = None,
) -> InventoryQuoteSummary:
    evidence = quote.evidence
    limitations = [
        public_inventory_note(note)
        for note in evidence.notes
        # Saying who a price was searched for would contradict refusing it for this group.
        if scope.cost_eligible or note not in {PASSENGERS_CONFIRMED, OCCUPANCY_CONFIRMED}
    ]
    source_url = public_https_url(evidence.source_url)
    deep_link_url = public_https_url(evidence.deep_link_url)
    if evidence.source_url is not None and source_url is None:
        limitations.append("Provider source link was omitted because it was not a safe HTTPS URL.")
    if evidence.deep_link_url is not None and deep_link_url is None:
        limitations.append("Provider detail link was omitted because it was not a safe HTTPS URL.")
    if domain == "flight" and isinstance(quote, FlightQuote):
        price_note = flight_price_note(provider_id=evidence.provider_id, trip_type=quote.trip_type)
        if price_note is not None:
            limitations.append(price_note)
    if (
        domain == "hotel"
        and isinstance(quote, HotelQuote)
        and evidence.provider_id.startswith("sample_")
    ):
        limitations.append(
            "Sample hotel packaging is a nightly fixture estimate; verify room "
            "availability and taxes before booking."
        )
    if isinstance(quote, HotelQuote):
        if quote.rate_plan:
            limitations.append("Booking offer: " + quote.rate_plan + ".")
        limitations.append(
            "Cancellation: "
            + (quote.cancellation_summary or "terms not supplied; check before booking")
            + "."
        )
    elif quote.baggage_summary:
        limitations.append(
            # Kiwi counts the bags of everyone on the booking together.
            "Baggage reported by the provider"
            + (", for everyone together: " if party_size(quote.travelers) > 1 else ": ")
            + quote.baggage_summary.replace("personal=", "personal items: ")
            .replace("cabin=", "cabin bags: ")
            .replace("checked=", "checked bags: ")
            + "."
        )
    return InventoryQuoteSummary(
        domain=domain,
        quote_id=quote.id,
        provider_id=evidence.provider_id,
        provider_quote_id=evidence.provider_quote_id,
        property_name=quote.name if isinstance(quote, HotelQuote) else None,
        room_name=quote.room_name if isinstance(quote, HotelQuote) else None,
        flight_segments=quote.segments if isinstance(quote, FlightQuote) else [],
        source_url=source_url,
        deep_link_url=deep_link_url,
        attribution=evidence.attribution,
        retrieved_at=evidence.retrieved_at,
        expires_at=evidence.expires_at,
        status=evidence.status,
        needs_verification=evidence.needs_verification,
        completeness=evidence.completeness,
        source_amount_minor=quote.total_minor,
        source_currency=quote.currency,
        converted_amount_minor=None,
        price_scope=scope,
        selected=selected,
        alternative=not selected,
        limitations=limitations,
        hotel_loyalty=(
            hotel_loyalty_note(quote, scope=scope, kb=kb)
            if kb is not None and isinstance(quote, HotelQuote)
            else None
        ),
    )


def _with_point_routes(
    rows: list[AwardSeatSighting], spec: TripSpec, kb: KnowledgeBase, on_date: date
) -> list[AwardSeatSighting]:
    """Say which of the traveler's own points can reach each seat, by the rates we hold.

    Seats the points already cover come first, then seats with a known rate, then the rest.
    Only then is the list cut, so a seat within reach is not pushed out by cheaper ones.
    """
    wallet = spec.wallet
    if not rows or not (wallet.card_ids or wallet.points_balances):
        return rows[:MAX_AWARD_SIGHTINGS]
    rates = kb_with_current_transfer_rates(load_loyalty_overlay_kb(kb), on_date)
    names = {program.id: program.name for program in rates.programs()}
    matched = [
        row.model_copy(
            update={
                "point_routes": seat_point_routes(
                    row.program_id,
                    row.points_total,
                    card_ids=wallet.card_ids,
                    balances=wallet.points_balances,
                    edges=rates.transfer_edges(),
                    names=names,
                )
            }
        )
        for row in rows
    ]

    def reach(row: AwardSeatSighting) -> int:
        routes = row.point_routes or []
        return 0 if any(route.enough for route in routes) else 1 if routes else 2

    return sorted(matched, key=reach)[:MAX_AWARD_SIGHTINGS]


def estimate_confirmed_inventory(
    spec: TripSpec,
    itinerary: DraftItinerary,
    kb: KnowledgeBase,
    snapshot: TravelInventorySnapshot,
    *,
    booking_date: date,
) -> GatewayEstimateResult:
    """Map admitted quotes into the unchanged deterministic Kernel input.

    Sample quotes deliberately use the compatibility estimator to preserve the
    existing seed multiplier/FX-floor order.  Verified party-total quotes use
    one conversion and never manufacture a SampleFlight/SampleHotel row.
    """
    diagnostics = list(snapshot.diagnostics)
    current_flights = [quote for quote in snapshot.flights if quote.evidence.status != "stale"]
    current_hotels = [quote for quote in snapshot.hotels if quote.evidence.status != "stale"]
    eligible_flights = [
        quote
        for quote in current_flights
        if quote.id in snapshot.flight_scopes and snapshot.flight_scopes[quote.id].cost_eligible
    ]
    eligible_hotels = [
        quote
        for quote in current_hotels
        if quote.id in snapshot.hotel_scopes and snapshot.hotel_scopes[quote.id].cost_eligible
    ]
    live_flights = [q for q in eligible_flights if q.evidence.provider_id == "kiwi"]
    live_hotels = [q for q in eligible_hotels if q.evidence.provider_id == "trivago"]
    if spec.travelers > 1:
        # Found prices this group cannot use were set aside above; say why.
        if not live_flights and any(q.evidence.provider_id == "kiwi" for q in current_flights):
            diagnostics.append(_GROUP_FLIGHT_UNVERIFIED)
        if not live_hotels and any(q.evidence.provider_id == "trivago" for q in current_hotels):
            diagnostics.append(_GROUP_HOTEL_UNVERIFIED)
    home_ccy = home_currency(spec)
    flight, flight_diags = _select_live_flight_candidate(live_flights, spec, kb, home_ccy)
    rental_candidates = [q for q in current_hotels if q.evidence.provider_id == "openbnb"]
    hotel, hotel_diags = _select_rental_candidate(rental_candidates, spec, kb, home_ccy)
    if hotel is None and live_hotels:
        hotel, fallback_diags = _select_live_hotel_candidate(
            live_hotels, spec, kb, home_ccy, itinerary=itinerary
        )
        hotel_diags.extend(fallback_diags)
    diagnostics.extend(flight_diags)
    diagnostics.extend(hotel_diags)

    def usable_sample(quote: FlightQuote | HotelQuote) -> bool:
        return quote.evidence.provider_id.startswith("sample_") and (
            quote.currency == home_ccy or kb.fx_rate(quote.currency, home_ccy) is not None
        )

    if flight is None:
        flight = min(
            (q for q in eligible_flights if usable_sample(q)),
            key=lambda q: (q.total_minor, q.id),
            default=None,
        )
    if hotel is None:
        hotel = min(
            (q for q in eligible_hotels if usable_sample(q)),
            key=lambda q: (q.total_minor, q.id),
            default=None,
        )
    flight_scope = snapshot.flight_scopes.get(flight.id) if flight else None
    hotel_scope = snapshot.hotel_scopes.get(hotel.id) if hotel else None
    if flight is None and current_flights:
        diagnostics.append(
            GatewayDiagnostic(
                code="missing_price_scope",
                domain="flight",
                message=(
                    "Your budget has no flight in it, because no price we have is confirmed "
                    "for everyone on your trip."
                ),
            )
        )
    if hotel is None and current_hotels:
        diagnostics.append(
            GatewayDiagnostic(
                code="missing_price_scope",
                domain="hotel",
                message=(
                    "Your budget has no hotel in it, because no price we have is confirmed "
                    "for your rooms and guests."
                ),
            )
        )

    sample_group_notes = (
        sample_hotel_group_warning(spec)
        if hotel is not None and hotel.evidence.provider_id.startswith("sample_")
        else []
    )
    if snapshot.hotel_request.travelers.infants:
        sample_group_notes.append(
            "Infant fares and hotel capacity are not confirmed; verify them with the "
            "airline and hotel because the estimate may change."
        )
    # A total without the flight or the hotel looks cheaper than the trip is, so say it is missing.
    left_out: list[str] = []
    if flight is None:
        left_out.append(
            "No flight price we have can be used for this trip, so flights are not in the budget."
            if snapshot.flights
            else f"No live flight price was found from {place_name(spec.origin_city)} to "
            f"{place_name(spec.destination_city)}, so flights are not in the budget."
        )
    note = far_landing_note(flight, spec.destination_city) if flight is not None else None
    far = [note] if note else []
    if hotel is None:
        left_out.append(
            "No hotel price we have can be used for this trip, so a hotel is not in the budget."
            if snapshot.hotels
            else f"No live hotel price was found for {destination_city(spec)}, "
            "so a hotel is not in the budget."
        )
    only_sample = (flight is not None or hotel is not None) and all(
        quote is None or quote.evidence.provider_id.startswith("sample_")
        for quote in (flight, hotel)
    )
    if only_sample:
        home_ccy = home_currency(spec)
        external_lines: list[SpendLineItem] = []
        legacy_flight = None
        legacy_hotel = None
        flight_assumptions: list[str] = []
        hotel_assumptions: list[str] = []
        if flight is not None:
            flight_id = flight.evidence.provider_quote_id
            legacy_flight = next(
                (
                    row
                    for row in kb.sample_flights(
                        spec.origin_city, spec.destination_city, flight.segments[0].cabin
                    )
                    if row.id == flight_id
                ),
                None,
            )
            external_lines.append(
                SpendLineItem(
                    id=f"flight:{flight_id}",
                    label=flight_label(flight),
                    category=SpendCategory.FLIGHTS,
                    amount_minor=price_in_home(flight.total_minor, flight.currency, home_ccy, kb)
                    * spec.travelers,
                    currency=home_ccy,
                    available_channels=flight.purchasable_channels,
                    merchant_hint=flight.segments[0].marketing_airline,
                )
            )
            flight_assumptions.extend(flight.evidence.notes)
        if hotel is not None:
            legacy_hotel = next(
                (
                    row
                    for row in kb.sample_hotels(destination_city(spec), spec.style)
                    if row.id == hotel.property_id
                ),
                None,
            )
            external_lines.append(
                SpendLineItem(
                    id=f"hotel:{hotel.property_id}",
                    label=f"{hotel.name} ({spec.nights} nights)",
                    category=SpendCategory.HOTELS,
                    amount_minor=price_in_home(
                        hotel.total_minor // spec.nights, hotel.currency, home_ccy, kb
                    )
                    * spec.nights,
                    currency=home_ccy,
                    available_channels=hotel.purchasable_channels,
                    merchant_hint=hotel.name,
                )
            )
            hotel_assumptions.extend(hotel.evidence.notes)
        poi, poi_assumptions = poi_lines(spec, itinerary, kb)
        per_diem, per_diem_assumptions = per_diem_lines(spec, kb)
        external_lines.extend([*poi, *per_diem])
        estimate = EstimatorResult(
            costed_trip=CostedTrip(
                id=f"{spec.origin_city}-{spec.destination_city}-{spec.start_date.isoformat()}",
                origin=spec.origin_city,
                destination=spec.destination_city,
                home_currency=home_ccy,
                booking_date=booking_date,
                trip_start_date=spec.start_date,
                lines=external_lines,
            ),
            flight=legacy_flight,
            hotel=legacy_hotel,
            assumptions=[
                *left_out,
                *far,
                *flight_assumptions,
                *hotel_assumptions,
                *sample_group_notes,
                *poi_assumptions,
                *per_diem_assumptions,
            ],
        )
    else:
        home_ccy = home_currency(spec)
        admitted_lines: list[SpendLineItem] = []
        if flight is not None and flight_scope is not None:
            amount = price_in_home(flight.total_minor, flight.currency, home_ccy, kb)
            if flight.evidence.provider_id.startswith("sample_"):
                amount *= spec.travelers
            admitted_lines.append(
                SpendLineItem(
                    id=f"flight:{flight.id}",
                    label=flight_label(flight),
                    category=SpendCategory.FLIGHTS,
                    amount_minor=amount,
                    currency=home_ccy,
                    available_channels=flight.purchasable_channels,
                    # Lets card offers for that airline match, as they do on a sample-only trip.
                    merchant_hint=(
                        flight.segments[0].marketing_airline
                        if flight.evidence.provider_id.startswith("sample_")
                        else None
                    ),
                )
            )
        if hotel is not None and hotel_scope is not None:
            if hotel.evidence.provider_id.startswith("sample_"):
                amount = (
                    price_in_home(hotel.total_minor // spec.nights, hotel.currency, home_ccy, kb)
                    * spec.nights
                )
            else:
                amount = price_in_home(hotel.total_minor, hotel.currency, home_ccy, kb)
            admitted_lines.append(
                SpendLineItem(
                    id=f"hotel:{hotel.id}",
                    label=f"{hotel.name} ({spec.nights} nights)",
                    category=SpendCategory.HOTELS,
                    amount_minor=amount,
                    currency=home_ccy,
                    available_channels=hotel.purchasable_channels,
                    merchant_hint=(
                        hotel.name if hotel.evidence.provider_id.startswith("sample_") else None
                    ),
                )
            )
        poi, poi_assumptions = poi_lines(spec, itinerary, kb)
        per_diem, per_diem_assumptions = per_diem_lines(spec, kb)
        admitted_lines.extend([*poi, *per_diem])
        estimate = EstimatorResult(
            costed_trip=CostedTrip(
                id=f"{spec.origin_city}-{spec.destination_city}-{spec.start_date.isoformat()}",
                origin=spec.origin_city,
                destination=spec.destination_city,
                home_currency=home_ccy,
                booking_date=booking_date,
                trip_start_date=spec.start_date,
                lines=admitted_lines,
            ),
            assumptions=[
                *left_out,
                *far,
                *(filter(is_economy_fare_note, flight.evidence.notes) if flight else []),
                *sample_group_notes,
                *poi_assumptions,
                *per_diem_assumptions,
            ],
        )
    selected_flight_summary = (
        _summary_quote("flight", flight, selected=True, scope=flight_scope)
        if flight and flight_scope
        else None
    )
    selected_hotel_summary = (
        _summary_quote("hotel", hotel, selected=True, scope=hotel_scope, kb=kb)
        if hotel and hotel_scope
        else None
    )
    if selected_flight_summary is not None:
        flight_line = next(
            (line for line in estimate.costed_trip.lines if line.category is SpendCategory.FLIGHTS),
            None,
        )
        if flight_line is not None:
            selected_flight_summary = selected_flight_summary.model_copy(
                update={"converted_amount_minor": flight_line.amount_minor}
            )
    if selected_hotel_summary is not None:
        hotel_line = next(
            (line for line in estimate.costed_trip.lines if line.category is SpendCategory.HOTELS),
            None,
        )
        if hotel_line is not None:
            selected_hotel_summary = selected_hotel_summary.model_copy(
                update={"converted_amount_minor": hotel_line.amount_minor}
            )
    alternatives = [
        *[
            _summary_quote("flight", q, selected=False, scope=snapshot.flight_scopes[q.id])
            for q in snapshot.flights
            if (flight is None or q.id != flight.id) and q.id in snapshot.flight_scopes
        ],
        *[
            _summary_quote("hotel", q, selected=False, scope=snapshot.hotel_scopes[q.id], kb=kb)
            for q in snapshot.hotels
            if (hotel is None or q.id != hotel.id) and q.id in snapshot.hotel_scopes
        ],
    ]
    return GatewayEstimateResult(
        estimate=estimate,
        snapshot=snapshot,
        summary=TravelInventorySummary(
            flight=selected_flight_summary,
            hotel=selected_hotel_summary,
            alternatives=alternatives,
            flight_observations=snapshot.flight_observations,
            rental_discoveries=snapshot.rental_discoveries,
            # Display only: cached award seats never reach the costed trip or the transfer advice.
            award_sightings=_with_point_routes(
                award_sightings(
                    snapshot.awards, {program.id: program.name for program in kb.programs()}
                ),
                spec,
                kb,
                booking_date,
            ),
            diagnostics=diagnostics,
            limitations=[
                "Award guidance remains seed-backed reference only; verify "
                "availability before transfer.",
                *sample_group_notes,
                *[
                    item.message
                    for item in diagnostics
                    if item.code.startswith("award_") or item.code in _PRICE_REFUSALS
                ],
            ],
        ),
    )


# --------------------------------------------------------------------------- #
# Opt-in live gateway estimator & ephemeral award bridge                       #
# --------------------------------------------------------------------------- #

_GROUP_FLIGHT_UNVERIFIED = GatewayDiagnostic(
    code="group_price_unverified",
    domain="flight",
    provider_id="kiwi",
    message=(
        "We can't confirm that Kiwi's flight prices cover your whole group, "
        "so they aren't used in your budget."
    ),
)
_GROUP_HOTEL_UNVERIFIED = GatewayDiagnostic(
    code="room_capacity_unverified",
    domain="hotel",
    provider_id="trivago",
    message=(
        "We can't confirm that the hotel prices we found cover your whole group, "
        "so they aren't used in your budget."
    ),
)
_PRICE_REFUSALS = {"group_price_unverified", "room_capacity_unverified", "missing_price_scope"}

_COMPLETENESS_RANK: dict[Completeness, int] = {
    "complete": 0,
    "taxes_uncertain": 1,
    "fees_uncertain": 1,
    "partial": 2,
}


class LiveGatewayEstimate:
    """Deterministic estimator output paired with live inventory metadata and award quotes."""

    def __init__(
        self,
        *,
        estimate: EstimatorResult,
        inventory_summary: TravelInventorySummary,
        award_quotes: list[AwardQuote],
        provenance_flags: list[str],
        flight_line: SpendLineItem | None,
        hotel_line: SpendLineItem | None,
        flight_assumptions: list[str],
        hotel_assumptions: list[str],
        flight_is_round_trip: bool = True,
    ) -> None:
        self.estimate = estimate
        self.inventory_summary = inventory_summary
        self.award_quotes = award_quotes
        self.provenance_flags = provenance_flags
        self.flight_line = flight_line
        self.hotel_line = hotel_line
        self.flight_assumptions = flight_assumptions
        self.hotel_assumptions = hotel_assumptions
        self.flight_is_round_trip = flight_is_round_trip


def _can_convert_currency(currency: str, home_ccy: str, kb: KnowledgeBase) -> bool:
    return currency == home_ccy or kb.fx_rate(currency, home_ccy) is not None


def _select_live_flight_candidate(
    quotes: list[FlightQuote],
    spec: TripSpec,
    kb: KnowledgeBase,
    home_ccy: str,
) -> tuple[FlightQuote | None, list[GatewayDiagnostic]]:
    diags: list[GatewayDiagnostic] = []
    eligible: list[tuple[tuple[int, int, int, str], FlightQuote]] = []
    for quote in quotes:
        if (
            party_size(quote.travelers) != spec.travelers
            or not flight_price_scope(quote, needs_return=True).cost_eligible
        ):
            if spec.travelers > 1 and _GROUP_FLIGHT_UNVERIFIED not in diags:
                diags.append(_GROUP_FLIGHT_UNVERIFIED)
            continue
        if quote.evidence.status == "stale":
            continue
        if not _can_convert_currency(quote.currency, home_ccy, kb):
            diags.append(
                GatewayDiagnostic(
                    code="missing_fx_rate",
                    domain="flight",
                    provider_id=quote.evidence.provider_id,
                    message=(
                        f"Skipped {quote.evidence.provider_id} flight quote in "
                        f"{quote.currency}: no FX rate to {home_ccy}."
                    ),
                )
            )
            continue
        converted = price_in_home(quote.total_minor, quote.currency, home_ccy, kb)
        if quote.evidence.provider_id.startswith("sample_"):
            converted *= spec.travelers
        rank = (
            _COMPLETENESS_RANK[quote.evidence.completeness],
            converted,
            max(0, len(quote.segments) - 1),
            quote.id,
        )
        eligible.append((rank, quote))
    if not eligible:
        return None, diags
    eligible.sort(key=lambda item: item[0])
    return eligible[0][1], diags


def _hotel_area_matches(
    quote: HotelQuote,
    itinerary: DraftItinerary,
    kb: KnowledgeBase,
    city: str,
    within_km: float = 3.0,
) -> bool:
    requested = itinerary.hotel_area_id.removeprefix("area:")
    if quote.area_id is not None:
        return quote.area_id.removeprefix("area:") == requested
    if quote.lat is None or quote.lon is None:
        return False
    # Catalog plans already name a geographic cell; use that exact cell, not a city-wide match.
    parts = requested.split(":")
    if len(parts) == 4 and parts[0] == "geo-cell":
        try:
            lat, lon = float(parts[2]), float(parts[3])
        except ValueError:
            return False
        return lat <= quote.lat < lat + 0.1 and lon <= quote.lon < lon + 0.1
    anchors = [
        (p.lat, p.lon)
        for p in kb.pois(city)
        if p.area.removeprefix("area:") == requested and p.lat is not None and p.lon is not None
    ]
    if not anchors:
        middle = _middle_of(itinerary)
        if middle is None:
            return False
        anchors = [middle]
    lat = sum(p[0] for p in anchors) / len(anchors)
    lon = sum(p[1] for p in anchors) / len(anchors)
    return haversine_km(quote.lat, quote.lon, lat, lon) <= within_km


def _middle_of(itinerary: DraftItinerary) -> tuple[float, float] | None:
    """The planned stop with the others nearest around it, where an area has only a name."""
    stops = [
        (item.lat, item.lon)
        for day in itinerary.days
        for item in day.items
        if item.lat is not None and item.lon is not None
    ]
    return min(
        stops,
        key=lambda at: (sum(haversine_km(at[0], at[1], lat, lon) for lat, lon in stops), at),
        default=None,
    )


def _select_rental_candidate(
    quotes: list[HotelQuote], spec: TripSpec, kb: KnowledgeBase, home_ccy: str
) -> tuple[HotelQuote | None, list[GatewayDiagnostic]]:
    eligible: list[tuple[tuple[int, int, str], HotelQuote]] = []
    minimum = {"budget": 8000, "balanced": 9000, "luxury": 9600}[spec.style]
    diagnostics: list[GatewayDiagnostic] = []
    for quote in quotes:
        if (
            quote.evidence.provider_id != "openbnb"
            or quote.evidence.status == "stale"
            or party_size(quote.travelers) != spec.travelers
            or not hotel_price_scope(quote).cost_eligible
            or quote.review_score_scaled is None
            or quote.review_score_scaled < minimum
            or quote.review_count is None
            or quote.review_count < 3
        ):
            continue
        if not _can_convert_currency(quote.currency, home_ccy, kb):
            diagnostics.append(
                GatewayDiagnostic(
                    code="missing_fx_rate",
                    domain="hotel",
                    provider_id="openbnb",
                    message="Rental price has no available home-currency FX rate.",
                )
            )
            continue
        converted = price_in_home(quote.total_minor, quote.currency, home_ccy, kb)
        eligible.append(((converted, -quote.review_score_scaled, quote.id), quote))
    if eligible:
        diagnostics.append(
            GatewayDiagnostic(
                code="rental_citywide",
                domain="hotel",
                provider_id="openbnb",
                message="Rental was searched city-wide, not in your planned neighbourhood.",
            )
        )
        return min(eligible, key=lambda item: item[0])[1], diagnostics
    if quotes:
        diagnostics.append(
            GatewayDiagnostic(
                code="no_matching_stay",
                domain="hotel",
                provider_id="openbnb",
                message="No rental met the price and review requirements; "
                "a hotel fallback is used.",
            )
        )
    return None, diagnostics


def _select_live_hotel_candidate(
    quotes: list[HotelQuote],
    spec: TripSpec,
    kb: KnowledgeBase,
    home_ccy: str,
    *,
    itinerary: DraftItinerary,
) -> tuple[HotelQuote | None, list[GatewayDiagnostic]]:
    diags: list[GatewayDiagnostic] = []
    usable = [
        quote
        for quote in quotes
        if party_size(quote.travelers) == spec.travelers and hotel_price_scope(quote).cost_eligible
    ]
    if quotes and not usable and spec.travelers > 1:
        return None, [_GROUP_HOTEL_UNVERIFIED]
    eligible: list[tuple[tuple[int, int, int, str], HotelQuote]] = []
    for quote in usable:
        minimum_stars = {"budget": 1, "balanced": 3, "luxury": 5}[spec.style]
        if quote.star_rating is None or quote.star_rating < minimum_stars:
            continue
        if not _hotel_area_matches(quote, itinerary, kb, destination_city(spec)):
            continue
        if quote.evidence.status == "stale":
            continue
        if not _can_convert_currency(quote.currency, home_ccy, kb):
            diags.append(
                GatewayDiagnostic(
                    code="missing_fx_rate",
                    domain="hotel",
                    provider_id=quote.evidence.provider_id,
                    message=(
                        f"Skipped {quote.evidence.provider_id} hotel quote in "
                        f"{quote.currency}: no FX rate to {home_ccy}."
                    ),
                )
            )
            continue
        if quote.evidence.provider_id.startswith("sample_"):
            converted = (
                price_in_home(quote.total_minor // spec.nights, quote.currency, home_ccy, kb)
                * spec.nights
            )
        else:
            converted = price_in_home(quote.total_minor, quote.currency, home_ccy, kb)
        rank = (
            _COMPLETENESS_RANK[quote.evidence.completeness],
            1 if quote.evidence.needs_verification else 0,
            converted,
            quote.id,
        )
        eligible.append((rank, quote))
    if not eligible and not quotes:
        return None, diags
    if not eligible:
        diags.append(
            GatewayDiagnostic(
                code="no_matching_stay",
                domain="hotel",
                message=(
                    "No live stay has confirmed stars and location matching your comfort "
                    "level and planned area."
                ),
            )
        )
        return None, diags
    eligible.sort(key=lambda item: item[0])
    return eligible[0][1], diags


def _award_target_cabin(spec: TripSpec) -> Cabin:
    if spec.style == "luxury":
        return "business"
    return "economy"


def estimate_costed_trip_with_live_gateway(
    spec: TripSpec,
    itinerary: DraftItinerary,
    kb: KnowledgeBase,
    *,
    booking_date: date,
    plan_id: str,
    provider_factories: GatewayProviderFactories | None = None,
    budget_db_path: Path | str | None = None,
    now: Callable[[], datetime] | None = None,
) -> LiveGatewayEstimate:
    """Resolve cash/award travel evidence via enabled MCPs with SampleAdapter fallback."""
    home_ccy = home_currency(spec)
    clock = now or (lambda: datetime.now(UTC))
    city = destination_city(spec)
    cabin = preferred_cabin(spec.style)

    leaving, _ = flight_airports(spec.origin_city)
    landing, farther = flight_airports(spec.destination_city)
    flight_request = FlightSearchRequest(
        origin_airports=leaving,
        destination_airports=landing,
        farther_airports=farther,
        origin=spec.origin_city,
        destination=spec.destination_city,
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=_traveler_mix(spec),
        cabin=cabin,
        currency=home_ccy,
    )
    hotel_request = HotelSearchRequest(
        city=hotel_search_name(spec.destination_city),
        check_in=spec.start_date,
        check_out=spec.end_date,
        travelers=_traveler_mix(spec),
        rooms=1,
        area_ids=[itinerary.hotel_area_id],
        style=spec.style,
        currency=home_ccy,
    )
    award_request = AwardSearchRequest(
        origin_airports=leaving,
        destination_airports=landing,
        origin=spec.origin_city,
        destination=spec.destination_city,
        depart_date=spec.start_date,
        return_date=None,
        travelers=_traveler_mix(spec),
        cabin=_award_target_cabin(spec),
    )

    bundle: GatewayFetchBundle = fetch_gateway_inventory_sync(
        flight_request=flight_request,
        hotel_request=hotel_request,
        award_request=award_request,
        country=spec.home_country,
        booking_date=booking_date,
        plan_id=plan_id,
        now=clock,
        factories=provider_factories,
        budget_db_path=budget_db_path,
    )

    diagnostics = list(bundle.diagnostics)
    status_notes = [entry.as_assumption_string() for entry in bundle.statuses]
    provenance_flags: list[str] = []

    sample_adapter = SampleAdapter(kb, now=clock)
    sample_flights = run_coro_sync(sample_adapter.search_flights(flight_request))
    sample_flight_cabin_fallback = False
    if not sample_flights and cabin != "economy":
        sample_flights = run_coro_sync(
            sample_adapter.search_flights(flight_request.model_copy(update={"cabin": "economy"}))
        )
        if sample_flights:
            sample_flight_cabin_fallback = True
    sample_hotels = run_coro_sync(sample_adapter.search_hotels(hotel_request))

    flight_winner, flight_diags = _select_live_flight_candidate(bundle.flights, spec, kb, home_ccy)
    diagnostics.extend(flight_diags)
    flight_assumptions: list[str] = []
    if flight_winner is None:
        if bundle.flights:
            status_notes.append("gateway:flight:live_unusable:fallback:sample_travel_adapter")
        flight_winner, flight_assumptions = _select_flight_winner(sample_flights, spec)
        if sample_flight_cabin_fallback:
            flight_assumptions.insert(
                0,
                (
                    f"No sample {cabin} cash flight exists for this route; "
                    "pricing economy sample flight."
                ),
            )
    else:
        flight_assumptions.append(
            f"Using a saved flight price from {flight_winner.evidence.provider_id}. "
            "Check taxes, bags and availability before booking."
        )
        flight_assumptions.extend(
            public_inventory_note(note) for note in flight_winner.evidence.notes
        )
        if far := far_landing_note(flight_winner, spec.destination_city):
            flight_assumptions.insert(0, far)

    hotel_winner, hotel_diags = _select_live_hotel_candidate(
        bundle.hotels, spec, kb, home_ccy, itinerary=itinerary
    )
    diagnostics.extend(hotel_diags)
    hotel_assumptions: list[str] = []
    if hotel_winner is None:
        if bundle.hotels:
            status_notes.append("gateway:hotel:live_unusable:fallback:sample_travel_adapter")
        hotel_winner, hotel_assumptions = _select_hotel_winner(sample_hotels, itinerary, kb, city)
    else:
        hotel_assumptions.append(
            f"Using a saved hotel price from {hotel_winner.evidence.provider_id}. "
            "Check taxes, fees and availability before booking."
        )
        hotel_assumptions.append(
            f"Picked {hotel_winner.name}: {hotel_winner.star_rating} stars, matching the planned "
            "area (provider area, map cell, or within 3 km of the area's known stops); "
            "lowest price among matching stays with equivalent evidence."
        )
        hotel_assumptions.extend(
            public_inventory_note(note) for note in hotel_winner.evidence.notes
        )

    # Saying nothing was found would be untrue when nobody was asked.
    unasked = {s.domain for s in bundle.statuses if s.reason == "budget_exhausted"}
    if flight_winner is None and "flight" in unasked:
        flight_assumptions = [not_asked_today("flight")]
    if hotel_winner is None and "hotel" in unasked:
        hotel_assumptions = [not_asked_today("hotel")]

    lines: list[SpendLineItem] = []
    flight_line: SpendLineItem | None = None
    legacy_flight = None
    flight_amount_converted: int | None = None
    if flight_winner is not None:
        is_sample_f = flight_winner.evidence.provider_id.startswith("sample_")
        flight_amount_converted = price_in_home(
            flight_winner.total_minor, flight_winner.currency, home_ccy, kb
        )
        if is_sample_f:
            flight_amount_converted *= spec.travelers
            candidates = kb.sample_flights(
                spec.origin_city, spec.destination_city, flight_winner.segments[0].cabin
            )
            legacy_flight = next(
                (f for f in candidates if f.id == flight_winner.evidence.provider_quote_id),
                None,
            )
            f_line_id = f"flight:{flight_winner.evidence.provider_quote_id}"
            f_label = f"{flight_winner.segments[0].marketing_airline} round-trip flight"
        else:
            f_line_id = f"flight:{flight_winner.id}"
            f_label = (
                f"{flight_winner.segments[0].marketing_airline} "
                f"{flight_winner.trip_type.replace('_', '-')} flight"
            )
        flight_line = SpendLineItem(
            id=f_line_id,
            label=f_label,
            category=SpendCategory.FLIGHTS,
            amount_minor=flight_amount_converted,
            currency=home_ccy,
            available_channels=flight_winner.purchasable_channels or ["ota_generic"],
            merchant_hint=flight_winner.segments[0].marketing_airline,
        )
        lines.append(flight_line)
        if flight_winner.evidence.needs_verification:
            provenance_flags.append(
                f"The flight price from {flight_winner.evidence.provider_id} "
                "needs checking before booking."
            )

    hotel_line: SpendLineItem | None = None
    legacy_hotel = None
    hotel_amount_converted: int | None = None
    if hotel_winner is not None:
        is_sample_h = hotel_winner.evidence.provider_id.startswith("sample_")
        if is_sample_h:
            hotel_assumptions.extend(sample_hotel_group_warning(spec))
            nights = spec.nights
            per_night = hotel_winner.total_minor // nights
            hotel_amount_converted = (
                price_in_home(per_night, hotel_winner.currency, home_ccy, kb) * nights
            )
            legacy_hotel = next(
                (h for h in kb.sample_hotels(city, spec.style) if h.id == hotel_winner.property_id),
                None,
            )
            h_line_id = f"hotel:{hotel_winner.property_id}"
            h_label = f"{hotel_winner.name} ({nights} nights)"
        else:
            hotel_amount_converted = price_in_home(
                hotel_winner.total_minor, hotel_winner.currency, home_ccy, kb
            )
            h_line_id = f"hotel:{hotel_winner.id}"
            h_label = f"{hotel_winner.name} ({spec.nights} nights)"
        hotel_line = SpendLineItem(
            id=h_line_id,
            label=h_label,
            category=SpendCategory.HOTELS,
            amount_minor=hotel_amount_converted,
            currency=home_ccy,
            available_channels=hotel_winner.purchasable_channels or ["ota_generic"],
            merchant_hint=hotel_winner.name,
        )
        lines.append(hotel_line)
        if hotel_winner.evidence.needs_verification:
            provenance_flags.append(
                f"The hotel price from {hotel_winner.evidence.provider_id} "
                "needs checking before booking."
            )

    for award in bundle.awards:
        if award.evidence.needs_verification:
            provenance_flags.append(
                f"award:{award.evidence.provider_id}:{award.id}:needs_verification"
            )

    poi_line_items, poi_assumptions = poi_lines(spec, itinerary, kb)
    per_diem_line_items, per_diem_assumptions = per_diem_lines(spec, kb)
    lines.extend([*poi_line_items, *per_diem_line_items])

    estimate = EstimatorResult(
        costed_trip=CostedTrip(
            id=f"{spec.origin_city}-{spec.destination_city}-{spec.start_date.isoformat()}",
            origin=spec.origin_city,
            destination=spec.destination_city,
            home_currency=home_ccy,
            booking_date=booking_date,
            trip_start_date=spec.start_date,
            lines=lines,
        ),
        flight=legacy_flight,
        hotel=legacy_hotel,
        assumptions=[
            *status_notes,
            *flight_assumptions,
            *hotel_assumptions,
            *poi_assumptions,
            *per_diem_assumptions,
        ],
    )

    flight_scope = (
        flight_price_scope(flight_winner, needs_return=True)
        if flight_winner is not None
        else QuotePriceScope(basis="unknown")
    )
    hotel_scope = (
        hotel_price_scope(hotel_winner)
        if hotel_winner is not None
        else QuotePriceScope(basis="unknown")
    )

    selected_flight_sum = (
        _summary_quote("flight", flight_winner, selected=True, scope=flight_scope).model_copy(
            update={"converted_amount_minor": flight_amount_converted}
        )
        if flight_winner is not None
        else None
    )
    selected_hotel_sum = (
        _summary_quote("hotel", hotel_winner, selected=True, scope=hotel_scope, kb=kb).model_copy(
            update={"converted_amount_minor": hotel_amount_converted}
        )
        if hotel_winner is not None
        else None
    )

    alt_flights = [
        _summary_quote("flight", q, selected=False, scope=flight_price_scope(q, needs_return=True))
        for q in bundle.flights
        if flight_winner is None or q.id != flight_winner.id
    ]
    alt_hotels = [
        _summary_quote("hotel", q, selected=False, scope=hotel_price_scope(q), kb=kb)
        for q in bundle.hotels
        if hotel_winner is None or q.id != hotel_winner.id
    ]

    summary = TravelInventorySummary(
        flight=selected_flight_sum,
        hotel=selected_hotel_sum,
        alternatives=[*alt_flights[:10], *alt_hotels[:10]],
        diagnostics=diagnostics,
        limitations=[
            (
                "Check final prices, taxes, baggage and availability with the "
                "provider before booking. No booking has been made."
            ),
            *[public_inventory_note(note) for note in status_notes],
            # The status notes above already say which source was not reached.
            *[d.message for d in diagnostics if not d.code.startswith("provider_fallback_")],
            *[note for note in hotel_assumptions if note.startswith("Picked ")],
        ],
        reference_only_awards=len(bundle.awards) == 0,
    )

    return LiveGatewayEstimate(
        estimate=estimate,
        inventory_summary=refresh_inventory_freshness(summary, now=clock()),
        award_quotes=bundle.awards,
        provenance_flags=sorted(set(provenance_flags)),
        flight_line=flight_line,
        hotel_line=hotel_line,
        flight_assumptions=flight_assumptions,
        hotel_assumptions=hotel_assumptions,
        flight_is_round_trip=(flight_winner is None or flight_winner.trip_type == "round_trip"),
    )


def reprice_live_estimate_for_itinerary(
    spec: TripSpec,
    itinerary: DraftItinerary,
    kb: KnowledgeBase,
    previous: LiveGatewayEstimate,
    *,
    booking_date: date,
) -> LiveGatewayEstimate:
    """Recompute POI and per-diem lines on critic replan without re-fetching providers."""
    home_ccy = home_currency(spec)
    lines: list[SpendLineItem] = []
    if previous.flight_line is not None:
        lines.append(previous.flight_line)
    if previous.hotel_line is not None:
        lines.append(previous.hotel_line)
    poi_line_items, poi_assumptions = poi_lines(spec, itinerary, kb)
    per_diem_line_items, per_diem_assumptions = per_diem_lines(spec, kb)
    lines.extend([*poi_line_items, *per_diem_line_items])

    status_notes = [a for a in previous.estimate.assumptions if a.startswith("gateway:")]
    estimate = EstimatorResult(
        costed_trip=CostedTrip(
            id=previous.estimate.costed_trip.id,
            origin=spec.origin_city,
            destination=spec.destination_city,
            home_currency=home_ccy,
            booking_date=booking_date,
            trip_start_date=spec.start_date,
            lines=lines,
        ),
        flight=previous.estimate.flight,
        hotel=previous.estimate.hotel,
        assumptions=[
            *status_notes,
            *previous.flight_assumptions,
            *previous.hotel_assumptions,
            *poi_assumptions,
            *per_diem_assumptions,
        ],
    )
    return LiveGatewayEstimate(
        estimate=estimate,
        inventory_summary=previous.inventory_summary,
        award_quotes=previous.award_quotes,
        provenance_flags=previous.provenance_flags,
        flight_line=previous.flight_line,
        hotel_line=previous.hotel_line,
        flight_assumptions=previous.flight_assumptions,
        hotel_assumptions=previous.hotel_assumptions,
        flight_is_round_trip=previous.flight_is_round_trip,
    )


def _clone_kb_with_award_quotes(
    kb: KnowledgeBase,
    award_quotes: list[AwardQuote],
) -> tuple[KnowledgeBase, dict[str, int], list[AwardQuote]]:
    """Create an in-memory ephemeral KnowledgeBase copy augmented with valid AwardQuotes."""
    card_ids = [c.id for c in kb.cards()]
    valuations: list[PointValuation] = []
    baseline_by_currency: dict[str, int] = {}
    for cid in card_ids:
        card_vals = kb.valuations_for_card(cid)
        valuations.extend(card_vals)
        best = kb.best_valuation(cid)
        if best is not None:
            baseline_by_currency[cid] = best[0]
    voyager_best = kb.best_valuation("voyager-prime")
    if voyager_best is not None:
        baseline_by_currency["voyager-prime"] = voyager_best[0]

    existing_programs = {p.id: p for p in kb.programs()}
    ephemeral_programs: list[LoyaltyProgram] = list(existing_programs.values())
    ephemeral_awards: list[AwardChartEntry] = []
    usable_quotes: list[AwardQuote] = []

    for quote in award_quotes:
        party_size = max(1, quote.travelers.adults + quote.travelers.children)
        miles_cost = quote.miles_total // party_size
        if miles_cost <= 0:
            continue
        usable_quotes.append(quote)
        source_link = public_https_url(quote.evidence.deep_link_url) or public_https_url(
            quote.evidence.source_url
        )
        prov = Provenance(
            source_url=source_link,
            source_type="manual_curation",
            last_verified=quote.evidence.retrieved_at.date(),
            verified_by="UNVERIFIED",
            needs_verification=True,
            confidence=0.8,
            notes=f"Ephemeral gateway award quote from {quote.evidence.provider_id}",
        )
        if quote.program_id not in existing_programs:
            prog = LoyaltyProgram(
                id=quote.program_id,
                kind="airline",
                name=quote.program_id.replace("_", " ").title(),
                booking_url=source_link,
                provenance=prov,
            )
            existing_programs[quote.program_id] = prog
            ephemeral_programs.append(prog)
        elif source_link is not None:
            updated_prog = existing_programs[quote.program_id].model_copy(
                update={"booking_url": source_link}
            )
            existing_programs[quote.program_id] = updated_prog
            ephemeral_programs = [
                updated_prog if p.id == quote.program_id else p for p in ephemeral_programs
            ]
        ephemeral_awards.append(
            AwardChartEntry(
                id=quote.id,
                program_id=quote.program_id,
                origin=quote.origin,
                destination=quote.destination,
                cabin=quote.cabin,
                trip_type="one_way" if quote.return_date is None else "round_trip",
                miles_cost=miles_cost,
                fees_minor=quote.fees_minor // party_size,
                fees_currency=quote.fees_currency,
                provenance=prov,
            )
        )

    all_awards = [
        *list(getattr(kb, "_award_chart_entries", [])),
        *ephemeral_awards,
    ]
    ephemeral_kb = KnowledgeBase.from_models(
        cards=kb.cards(),
        reward_rules=kb.rules_for_cards(card_ids),
        offers=list(getattr(kb, "_offers", [])),
        point_valuations=valuations,
        fx_rates=list(getattr(kb, "_fx", {}).values()),
        pois=[],
        areas=[],
        sample_flights=[],
        sample_hotels=[],
        loyalty_programs=ephemeral_programs,
        transfer_edges=list(getattr(kb, "_transfer_edges", [])),
        transfer_bonuses=list(getattr(kb, "_transfer_bonuses", [])),
        award_chart_entries=all_awards,
    )
    return ephemeral_kb, baseline_by_currency, usable_quotes


def evaluate_live_awards(
    spec: TripSpec,
    estimate: EstimatorResult,
    kb: KnowledgeBase,
    base_advice: TransferAdvice | None,
    award_quotes: list[AwardQuote],
    *,
    booking_date: date,
    cash_flight_is_round_trip: bool = True,
) -> TransferAdvice | None:
    """Evaluate ephemeral Seats.aero AwardQuotes without mutating the SQLite KB."""
    if not award_quotes:
        return base_advice
    if not spec.wallet.points_balances:
        return base_advice

    flight_line = next(
        (line for line in estimate.costed_trip.lines if line.id.startswith("flight:")),
        None,
    )
    if flight_line is None or flight_line.amount_minor <= 0:
        return base_advice

    ephemeral_kb, card_baselines, usable_quotes = _clone_kb_with_award_quotes(kb, award_quotes)
    if not usable_quotes:
        return base_advice
    baselines: dict[str, int] = {"voyager-prime": 1_000_000, **card_baselines}
    usable_baselines = {
        cid: baselines[cid] for cid in spec.wallet.points_balances if cid in baselines
    }
    if not usable_baselines:
        return base_advice

    sample_q = usable_quotes[0]
    live_trip_type: Literal["one_way", "round_trip"] = (
        "one_way" if sample_q.return_date is None else "round_trip"
    )
    award_target = AwardTarget(
        origin=main_airport(spec.origin_city),
        destination=main_airport(spec.destination_city),
        cabin=sample_q.cabin,
        trip_type=live_trip_type,
        travelers=spec.travelers,
        home_currency=estimate.costed_trip.home_currency,
    )
    # Match one-way live awards against half of a round-trip cash ticket so savings are not doubled.
    cash_baseline_minor = (
        flight_line.amount_minor // 2
        if live_trip_type == "one_way" and cash_flight_is_round_trip
        else flight_line.amount_minor
    )
    live_advice = find_transfer_plans(
        award_target,
        spec.wallet,
        ephemeral_kb,
        usable_baselines,
        cash_baseline_minor,
        booking_date,
    )

    if live_advice.plans and (
        base_advice is None
        or base_advice.recommendation.kind != RecommendationKind.REDEEM
        or live_advice.recommendation.kind == RecommendationKind.REDEEM
    ):
        return live_advice
    if base_advice is None:
        return live_advice
    merged_infeasible = sorted(
        [*base_advice.infeasible, *live_advice.infeasible],
        key=lambda row: (row.award_id, "+".join(row.best_path), row.shortfall_currency),
    )
    return base_advice.model_copy(update={"infeasible": merged_infeasible})


def choose_window_dates(
    spec: TripSpec,
    *,
    plan_id: str,
    live: bool,
    provider_factories: GatewayProviderFactories | None = None,
    budget_db_path: Path | str | None = None,
    now: Callable[[], datetime] | None = None,
) -> tuple[TripSpec, list[str]]:
    """The trip moved to the cheapest day to leave in its window, and what was done."""
    from gateway.travel.date_search import cheapest_departure

    if spec.date_window_end is None:
        return spec, []
    if not live:
        return spec, [
            "Live flight prices are off, so the trip leaves on the first day of your window."
        ]
    leaving, _ = flight_airports(spec.origin_city)
    landing, farther = flight_airports(spec.destination_city)
    request = FlightSearchRequest(
        origin_airports=leaving,
        destination_airports=landing,
        farther_airports=farther,
        origin=spec.origin_city,
        destination=spec.destination_city,
        depart_date=spec.start_date,
        return_date=spec.end_date,
        travelers=_traveler_mix(spec),
        cabin=preferred_cabin(spec.style),
        currency=home_currency(spec),
    )
    choice = cheapest_departure(
        request,
        latest_end=spec.date_window_end,
        nights=spec.nights,
        country=spec.home_country,
        plan_id=plan_id,
        now=now or (lambda: datetime.now(UTC)),
        factories=provider_factories,
        budget_db_path=budget_db_path,
    )
    moved = spec.model_copy(
        update={
            "start_date": choice.depart,
            "end_date": choice.depart + timedelta(days=spec.nights),
        }
    )
    return moved, [choice.note] if choice.note else []

