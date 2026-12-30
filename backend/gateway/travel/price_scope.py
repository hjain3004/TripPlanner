"""Which found prices may count toward a trip's cost, and for whom.

The only place this is decided. A provider's price counts only for the kinds of group its real
answers were checked for, and is used exactly as given: never multiplied by travelers, rooms or
nights. The checks are described in ``reports/live_price_search.md``.
"""

from __future__ import annotations

from gateway.travel.adapters.kiwi.normalize import PASSENGERS_CONFIRMED
from gateway.travel.adapters.trivago.normalize import OCCUPANCY_CONFIRMED
from gateway.travel.contracts import FlightQuote, HotelQuote, TravelerMix
from gateway.travel.product import QuotePriceScope


def party_size(travelers: TravelerMix) -> int:
    return travelers.adults + travelers.children + travelers.infants


def _guests_checked(quote: HotelQuote) -> bool:
    """One room, for one adult, two adults, or two adults with one child of two or older.

    Two rooms stay out: the links name them and most totals double, but some booking sites'
    totals look like the price of a single room, and the cheapest offer is the one picked.
    """
    travelers = quote.travelers
    guests = (travelers.adults, travelers.children, travelers.infants)
    return quote.rooms == 1 and guests in {(1, 0, 0), (2, 0, 0), (2, 1, 0)}


def flight_price_scope(quote: FlightQuote, *, needs_return: bool) -> QuotePriceScope:
    travelers = party_size(quote.travelers)
    provider = quote.evidence.provider_id
    if provider.startswith("sample_"):
        return QuotePriceScope(
            basis="sample_per_traveler_trip", scope_verified=True, travelers=travelers
        )
    return QuotePriceScope(
        basis="party_total",
        # Kiwi's price is the total for the adults and children it repeats back. An answer with
        # a child under two has not been checked.
        scope_verified=(
            provider == "kiwi"
            and quote.travelers.adults >= 1
            and quote.travelers.infants == 0
            and (not needs_return or quote.trip_type == "round_trip")
            and PASSENGERS_CONFIRMED in quote.evidence.notes
        ),
        travelers=travelers,
    )


def hotel_price_scope(quote: HotelQuote) -> QuotePriceScope:
    travelers = party_size(quote.travelers)
    provider = quote.evidence.provider_id
    if provider.startswith("sample_"):
        # Sample rates are for one room.
        one_room = quote.rooms == 1
        return QuotePriceScope(
            basis="sample_nightly_stay" if one_room else "unknown",
            scope_verified=one_room,
            travelers=travelers,
            rooms=quote.rooms,
        )
    if provider == "openbnb":
        verified = (
            quote.property_kind == "vacation_rental"
            and quote.rooms == 1
            and quote.evidence.completeness != "partial"
            and quote.evidence.deep_link_url is not None
            and "Provider states the total is before taxes." not in quote.evidence.notes
        )
        return QuotePriceScope(
            basis="party_total" if verified else "unknown",
            scope_verified=verified,
            travelers=travelers,
            rooms=quote.rooms,
        )
    if (
        provider != "trivago"
        or quote.evidence.completeness == "partial"
        or not quote.purchasable_channels
    ):
        return QuotePriceScope(basis="unknown", travelers=travelers, rooms=quote.rooms)
    return QuotePriceScope(
        basis="party_total",
        # A group's price counts only when the offer's own link names the same rooms and guests.
        scope_verified=_guests_checked(quote)
        and (travelers == 1 or OCCUPANCY_CONFIRMED in quote.evidence.notes),
        travelers=travelers,
        rooms=quote.rooms,
    )
