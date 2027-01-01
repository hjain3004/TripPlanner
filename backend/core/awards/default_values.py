"""What a point is worth when the traveler has not said, from a page somebody can open.

There is no fallback: points without a sourced value have none, and callers leave them out and say
so (owner, 2026-12-31: no made-up numbers anywhere). A card's own value in the knowledge base comes
first; these rows cover airline, hotel and bank points that are not a single card.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from core.currency import MICRO

if TYPE_CHECKING:
    from core.db import KnowledgeBase


@dataclass(frozen=True)
class PointValue:
    """Millionths of one major unit of ``currency`` for one point."""

    micro: int
    currency: str
    source_url: str
    read_on: date


# travelwith.cc publishes its values as open data for reuse with credit and a date.
_OPEN_DATA = "https://travelwith.cc/valuations"
_CHASE = "https://creditcards.chase.com/rewards-credit-cards/sapphire/reserve"
_CAPITAL_ONE = "https://www.capitalone.com/credit-cards/venture/"
_CITI = "https://www.citi.com/credit-cards/citi-double-cash-credit-card"
_READ_ON = date(2026, 12, 31)


def _rupees(micro: int) -> PointValue:
    return PointValue(micro, "INR", _OPEN_DATA, _READ_ON)


POINT_VALUES: dict[str, PointValue] = {
    "aa-aadvantage": _rupees(1_000_000),
    "accor-all": _rupees(2_000_000),
    "aeroplan": _rupees(1_000_000),
    "alaska-mileage-plan": _rupees(1_000_000),
    "amex-mr-in": _rupees(500_000),
    "ana-mileage-club": _rupees(1_000_000),
    "airasia-rewards": _rupees(230_000),
    "avianca-lifemiles": _rupees(1_000_000),
    "ba-avios": _rupees(1_000_000),
    "cathay-asia-miles": _rupees(1_000_000),
    "club-itc": _rupees(1_000_000),
    "emirates-skywards": _rupees(900_000),
    "etihad-guest": _rupees(1_000_000),
    "finnair-avios": _rupees(1_000_000),
    "flying-blue": _rupees(1_000_000),
    "hilton-honors": _rupees(400_000),
    "ihg-one-rewards": _rupees(550_000),
    "jal-mileage-bank": _rupees(1_100_000),
    "jetblue-trueblue": _rupees(1_100_000),
    "krisflyer": _rupees(1_100_000),
    "maharaja-club": _rupees(1_000_000),
    "marriott-bonvoy": _rupees(500_000),
    "miles-and-more": _rupees(1_000_000),
    "qantas-ff": _rupees(1_000_000),
    "qatar-avios": _rupees(1_000_000),
    "radisson-rewards": _rupees(220_000),
    "shangri-la-circle": _rupees(6_350_000),
    "spiceclub": _rupees(500_000),
    "thai-royal-orchid": _rupees(1_000_000),
    "turkish-miles-and-smiles": _rupees(1_000_000),
    "united-mileageplus": _rupees(1_000_000),
    "vietnam-lotusmiles": _rupees(1_000_000),
    "virgin-atlantic": _rupees(1_000_000),
    "world-of-hyatt": _rupees(1_500_000),
    "wyndham-rewards": _rupees(650_000),
    # The banks' own pages: one point is one cent.
    "capital-one-miles": PointValue(10_000, "USD", _CAPITAL_ONE, _READ_ON),
    "chase-ur": PointValue(10_000, "USD", _CHASE, _READ_ON),
    "citi-typ": PointValue(10_000, "USD", _CITI, _READ_ON),
}


def _convert(micro: int, base: str, quote: str, rates: Mapping[tuple[str, str], int]) -> int | None:
    if base == quote:
        return micro
    if rate := rates.get((base, quote)):
        return micro * rate // MICRO
    if rate := rates.get((quote, base)):
        return micro * MICRO // rate
    return None


def default_point_value_micro(
    points_id: str,
    currency: str,
    fx_rates: Mapping[tuple[str, str], int] | None = None,
    kb: KnowledgeBase | None = None,
) -> int | None:
    """Millionths of one ``currency`` for a point, or None when no page we have says."""
    ccy = currency.strip().upper()
    rates = fx_rates or {}
    card = kb.best_valuation_obj(points_id) if kb is not None else None
    if card is not None and card.provenance.source_url:
        return _convert(card.value_micro_major_per_point, card.currency, ccy, rates)
    known = POINT_VALUES.get(points_id)
    return None if known is None else _convert(known.micro, known.currency, ccy, rates)
