"""Which hotel program a stay belongs to, and what booking it on another site gives up."""

from __future__ import annotations

from core.db import KnowledgeBase
from core.loyalty import (
    compare_direct_vs_ota_hotel,
    default_hotel_brand_rules,
    match_hotel_brand,
)
from core.models import Channel
from core.optimizer.wording import group_indian
from gateway.travel.contracts import HotelQuote
from gateway.travel.product import HotelLoyaltyNote, QuotePriceScope

FX_ONE = 1_000_000


def hotel_loyalty_note(
    quote: HotelQuote, *, scope: QuotePriceScope, kb: KnowledgeBase
) -> HotelLoyaltyNote | None:
    """The program behind a hotel's name, or nothing for an independent hotel.

    The points are what the same price would earn on the hotel's own site. They are given
    only for a price that covers the whole stay, and only when its currency can be converted.
    """
    match = match_hotel_brand(quote.name)
    if match is None:
        return None
    rule = next(r for r in default_hotel_brand_rules() if r.chain_id == match.chain_id)
    on_booking_site = Channel.OTA_GENERIC in quote.purchasable_channels
    points: int | None = None
    if on_booking_site and scope.basis == "party_total" and scope.scope_verified:
        rate = kb.fx_rate("USD", quote.currency)
        fx_micro = FX_ONE if quote.currency == "USD" else rate.rate_micro if rate else None
        if fx_micro:
            points = compare_direct_vs_ota_hotel(
                direct_cash_minor=quote.total_minor,
                ota_cash_minor=quote.total_minor,
                currency=quote.currency,
                chain_rule=rule,
                fx_usd_to_booking_currency_micro=fx_micro,
            ).direct_loyalty_points_earned
    if not on_booking_site:
        message = "Check that this booking earns the program's points before you pay."
    elif points:
        message = (
            "A stay booked on another site usually earns none of these points. At the same price "
            f"on the hotel's own site, you would earn about {group_indian(str(points))} points."
        )
    else:
        message = (
            "A stay booked on another site usually earns none of these points. "
            "Compare the price on the hotel's own site."
        )
    return HotelLoyaltyNote(
        program_id=match.program_id,
        program_name=rule.chain_name,
        matched_brand=match.matched_brand,
        direct_points=points or None,
        message=message,
        source_url=rule.provenance.source_url,
        last_verified=rule.provenance.last_verified,
        confidence=min(match.confidence, rule.provenance.confidence),
    )
