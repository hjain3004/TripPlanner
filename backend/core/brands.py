"""Airlines and hotel groups that a card's extra points can be tied to.

A co-branded card pays its best rate only with its own partner ("7 BluChips per ₹100 on
IndiGo"). A rule names the partner here, and a payment counts only when the plan knows it is
with that partner. An unknown or missing name never earns the bonus.
"""

from __future__ import annotations

from typing import Final

# Partner id -> every way an airline is written on a flight: its name(s) and its code.
AIRLINES: Final[dict[str, tuple[str, ...]]] = {
    "aer_lingus": ("aer lingus", "ei"),
    "air_france": ("air france", "af"),
    "air_india": ("air india", "ai"),
    "air_india_express": ("air india express", "ix"),
    "alaska_airlines": ("alaska airlines", "alaska", "as"),
    "allegiant": ("allegiant air", "allegiant", "g4"),
    "american_airlines": ("american airlines", "american", "aa"),
    "british_airways": ("british airways", "ba"),
    "delta": ("delta air lines", "delta airlines", "delta", "dl"),
    "emirates": ("emirates", "emirates airline", "ek"),
    "etihad": ("etihad airways", "etihad", "ey"),
    "flydubai": ("flydubai", "fly dubai", "fz"),
    "hawaiian_airlines": ("hawaiian airlines", "hawaiian", "ha"),
    "iberia": ("iberia", "ib"),
    "indigo": ("indigo", "indigo airlines", "6e"),
    "jetblue": ("jetblue airways", "jetblue", "b6"),
    "klm": ("klm royal dutch airlines", "klm", "kl"),
    "lufthansa": ("lufthansa", "lh"),
    "norwegian": ("norwegian air shuttle", "norwegian", "dy"),
    "qatar_airways": ("qatar airways", "qr"),
    "scoot": ("scoot", "tr"),
    "singapore_airlines": ("singapore airlines", "sq"),
    "southwest": ("southwest airlines", "southwest", "wn"),
    "united": ("united airlines", "united", "ua"),
}

# Partner id -> the words a bank uses for the group. Which hotel belongs to which group is
# decided by ``core.loyalty.hotel_brands``; these ids are its chain ids.
HOTEL_GROUPS: Final[dict[str, tuple[str, ...]]] = {
    "accor_all": ("accor",),
    "choice_privileges": ("choice hotels", "choice privileges"),
    "club_itc": ("itc hotels", "itc hotel", "club itc"),
    "gha_discovery": ("gha discovery",),
    "hilton_honors": ("hilton",),
    "ihg_one_rewards": ("ihg",),
    "marriott_bonvoy": ("marriott",),
    "radisson_rewards": ("radisson",),
    "shangri_la_circle": ("shangri la",),
    "taj_innercircle": ("taj", "ihcl"),
    "world_of_hyatt": ("hyatt",),
    "wyndham_rewards": ("wyndham",),
}

BRAND_IDS: Final = frozenset(AIRLINES) | frozenset(HOTEL_GROUPS)

_AIRLINE_BY_NAME: Final = {name: brand for brand, names in AIRLINES.items() for name in names}


def _words(text: str) -> str:
    from core.loyalty.hotel_brands import normalize_property_name

    return normalize_property_name(text)


def line_brand(merchant: str | None, category: str) -> str | None:
    """The partner a flight or hotel payment is made to, or None when it is not a known one."""
    if merchant is None:
        return None
    if category == "flights":
        return _AIRLINE_BY_NAME.get(_words(merchant))
    if category == "hotels":
        from core.loyalty.hotel_brands import match_hotel_brand

        match = match_hotel_brand(merchant)
        return match.chain_id if match is not None else None
    return None


def names_brand(text: str, brand: str) -> bool:
    """Does the bank's own wording name this partner? Codes such as "AI" are too short to count."""
    padded = f" {_words(text)} "
    names = AIRLINES.get(brand) or HOTEL_GROUPS[brand]
    return any(f" {name} " in padded for name in names if len(name) > 2)


def brand_label(brand: str) -> str:
    """The partner's name for a sentence shown to the traveler."""
    return _LABELS.get(brand) or brand.replace("_", " ").title()


_LABELS: Final = {
    "accor_all": "Accor",
    "choice_privileges": "Choice Hotels",
    "club_itc": "ITC Hotels",
    "gha_discovery": "GHA Discovery hotels",
    "hilton_honors": "Hilton",
    "ihg_one_rewards": "IHG",
    "indigo": "IndiGo",
    "jetblue": "JetBlue",
    "klm": "KLM",
    "flydubai": "flydubai",
    "marriott_bonvoy": "Marriott Bonvoy",
    "radisson_rewards": "Radisson",
    "shangri_la_circle": "Shangri-La",
    "taj_innercircle": "Taj",
    "world_of_hyatt": "Hyatt",
    "wyndham_rewards": "Wyndham",
}
