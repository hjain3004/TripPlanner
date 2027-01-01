"""Conservative per-point values used when the traveler has not given their own."""

from __future__ import annotations

from collections.abc import Mapping

from core.currency import MICRO

_DEFAULT_CARD_HURDLES_USD: dict[str, int] = {
    "chase-ur": 12_500,
    "amex-mr-us": 12_000,
    "capital-one-miles": 11_000,
    "citi-typ": 11_000,
    "bilt-rewards": 12_500,
}

_DEFAULT_CARD_HURDLES_INR: dict[str, int] = {
    "hdfc-infinia": 1_000_000,  # Re 1.00 SmartBuy floor -> INR 1,000,000 micro-INR/pt
    "hdfc-diners-club-black": 1_000_000,
    "hdfc-regalia-gold": 500_000,  # Re 0.50 SmartBuy floor
    "axis-atlas": 1_000_000,  # Axis: "1 EDGE Mile is equal to Re 1"
    "amex-mr-in": 700_000,
}


def default_point_value_micro(
    card_id: str, currency: str, fx_rates: Mapping[tuple[str, str], int] | None = None
) -> int:
    """Millionths of one major unit of ``currency`` that a point is worth by default.

    Values are kept in rupees and dollars; for any other currency the dollar value is converted
    when a rate is known, and used unchanged when it is not.
    """
    ccy = currency.strip().upper()
    if ccy == "INR":
        return _DEFAULT_CARD_HURDLES_INR.get(card_id, 600_000)
    dollars = _DEFAULT_CARD_HURDLES_USD.get(card_id, 10_000)
    rate = (fx_rates or {}).get(("USD", ccy))
    return dollars if ccy == "USD" or rate is None else dollars * rate // MICRO
