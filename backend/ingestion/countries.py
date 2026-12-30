"""What differs between the countries whose cards the app can hold."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal

Country = Literal["IN", "AE", "US"]


@dataclass(frozen=True)
class Money:
    """A country's currency, how its banks print it, and the tax on a bank's foreign fee."""

    currency: str
    unit: str
    cashback_point: str  # what one stored point of cashback is
    marks: str
    fee_tax_bp: int  # national law, so no card page needs to state it


MONEY: Final[Mapping[Country, Money]] = {
    "IN": Money("INR", "rupee", "rupee", r"₹|\brs\b|\bre\b|\binr\b|\brupees?\b|\bpais[ea]\b", 1800),
    "AE": Money(
        "AED", "dirham", "fils", r"\baed\b|\bdhs?\b|\bdirhams?\b|\bfils\b|\u20c3|\ueadf", 500
    ),
    "US": Money(
        "USD", "dollar", "cent", r"(?<![a-z])\$|\bus\$|\busd\b|\bdollars?\b|\bcents?\b|¢", 0
    ),
}


def other_money(raw: Any, country: Country) -> str | None:
    """The currency a printed amount is in, when it is not this country's."""
    if not isinstance(raw, str):
        return None
    text = re.sub(r"(?<=[a-z.])(?=\d)", " ", raw.casefold())  # "rs.500" and "aed1"
    for name, money in MONEY.items():
        if name != country and re.search(money.marks, text):
            return money.currency
    return None


def in_country(table: str, row: Mapping[str, Any], country: Country) -> dict[str, Any]:
    """A reader's row with the country's own currency and tax, which code sets and not a reader."""
    money, fixed = MONEY[country], dict(row)
    if table == "cards":
        fixed |= {
            "country": country,
            "fee_currency": money.currency,
            "forex_markup_tax_bp": money.fee_tax_bp,
            "base_earn": {**(row.get("base_earn") or {}), "currency": money.currency},
        }
    elif table == "reward_rules":
        fixed["earn"] = {**(row.get("earn") or {}), "currency": money.currency}
    elif table in ("point_valuations", "offers"):
        fixed["currency"] = money.currency
    return fixed
