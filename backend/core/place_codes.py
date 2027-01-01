"""The code a trip stores for a place: an airport or city code, or a map id for anywhere else.

``KIX`` is an IATA code. ``G2449067`` is a GeoNames id (Timbuktu). ``Q4648`` is a Wikidata id,
for an island, region or park that no list of towns holds (Bali).
"""

from __future__ import annotations

import re

_PLACE_CODE = re.compile(r"[A-Z]{3}|[GQ]\d{1,12}")


def is_airport_code(code: str) -> bool:
    return len(code) == 3 and code.isascii() and code.isalpha() and code.isupper()


def normalize_place_code(value: str) -> str:
    normalized = value.strip().upper()
    if _PLACE_CODE.fullmatch(normalized) is None:
        raise ValueError("must be a 3-letter IATA code or a map place id")
    return normalized
