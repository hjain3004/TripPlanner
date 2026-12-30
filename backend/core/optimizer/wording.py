"""Plain words and amounts for text a traveler reads. Display only, never used in arithmetic."""

from __future__ import annotations

from core.currency import minor_units_per_major
from core.models import Card, Channel, RedemptionPath

_WHERE = {
    Channel.DIRECT_AIRLINE: "on the airline's own website",
    Channel.DIRECT_HOTEL: "directly with the hotel",
    Channel.DIRECT_CAR_RENTAL: "directly with the rental company",
    Channel.OTA_GENERIC: "on a travel booking site",
    Channel.BANK_PORTAL: "on the card issuer's travel portal",
    Channel.POS_ABROAD: "at your destination",
    Channel.POS_DOMESTIC: "in person",
}
_REDEMPTION = {
    RedemptionPath.CASHBACK: "cashback",
    RedemptionPath.PORTAL_FLIGHTS: "flights on the card issuer's portal",
    RedemptionPath.PORTAL_HOTELS: "hotels on the card issuer's portal",
    RedemptionPath.TRANSFER_AIRLINE: "transfer to an airline program",
    RedemptionPath.TRANSFER_HOTEL: "transfer to a hotel program",
    RedemptionPath.VOUCHER: "vouchers",
}


def where(channel: Channel) -> str:
    return _WHERE[channel]


def card_name(card: Card) -> str:
    """The issuer and the product, for example "HDFC Infinia Metal"."""
    if card.name.casefold().startswith(card.issuer.casefold()):
        return card.name
    return f"{card.issuer} {card.name}"


def redemption(path: RedemptionPath) -> str:
    return _REDEMPTION[path]


def group_indian(digits: str) -> str:
    """"210211" -> "2,10,211"."""
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*groups, tail])


def rupees(minor: int) -> str:
    """Whole rupees with the paise dropped, with Indian digit grouping."""
    return f"{'-' if minor < 0 else ''}₹{group_indian(str(abs(minor) // 100))}"


def whole_amount(minor: int, currency: str) -> str:
    """Whole units with the small change dropped: ₹2,10,211 or AED 5,827."""
    if currency == "INR":
        return rupees(minor)
    whole = abs(minor) // minor_units_per_major(currency)
    return f"{'-' if minor < 0 else ''}{currency} {whole:,}"


def format_amount(minor: int, currency: str, *, drop_inr_paise: bool = False) -> str:
    """Format minor units in the given currency for traveler-facing prose."""
    if currency == "INR" and (drop_inr_paise or minor % 100 == 0):
        return rupees(minor)
    per_major = minor_units_per_major(currency)
    whole, part = divmod(abs(minor), per_major)
    decimals = f".{part:0{len(str(per_major)) - 1}d}" if per_major > 1 else ""
    sign = "-" if minor < 0 else ""
    return f"{sign}{currency} {whole:,}{decimals}"
