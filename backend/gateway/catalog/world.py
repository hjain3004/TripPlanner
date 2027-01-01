"""Every town on earth and the known islands, regions and parks, as a ``Region`` to go to.

Local data only, no network. Towns come from GeoNames (CC BY 4.0), airports with scheduled flights
from OurAirports (public domain). The islands, regions and parks, and how well known each place is
(in how many languages Wikipedia describes it), come from Wikidata (CC0). Rebuild the lists with
``scripts/build_world_places.py``.
"""

from __future__ import annotations

import gzip
import math
import re
import sqlite3
import threading
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from core.place_codes import is_airport_code
from gateway.catalog.regions import Region, prepared_cities_excluded, prepared_regions

_DATA = Path(__file__).parent / "world_data"
_NEAR_KM = 100.0
_REACHABLE_KM = 1_200.0
_LARGE_KM = 130.0
_REGION_COLUMNS = "id, name, lat, lon, country, across, several"
_LOCK = threading.Lock()
# Delhi was a starting city before the whole world was added, and saved trips call it DEL.
_OTHER_CODES = {1273294: "DEL", 1261481: "DEL"}


@dataclass(frozen=True)
class Airport:
    code: str
    lat: float
    lon: float
    country: str
    size: str  # L, M or S
    city: str


def fold(text: str) -> str:
    """Spelling without accents, case or punctuation: "São Tomé" and "sao tome" are the same."""
    plain = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    ).casefold()
    return " ".join(re.sub(r"[^\w]+", " ", plain).split())


# Words that say what a place is, not what it is called: "Serengeti National Park" is "Serengeti".
_KIND_WORDS = frozenset(
    "island islands isle isles archipelago national park nature reserve state province region"
    " county district municipality governorate prefecture department territory valley coast"
    " peninsula atoll the of city regency union autonomous community metropolitan mount mt lake"
    " mountains range historical historic sanctuary".split()
)


_DIRECTIONS = frozenset(
    "new old north south east west northern southern eastern western central upper lower great"
    " grand big little".split()
)


def core_name(text: str) -> str:
    words = fold(text).split()
    core = " ".join(word for word in words if word not in _KIND_WORDS)
    return " ".join(words) if core in _DIRECTIONS else core


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a = (
        math.sin(math.radians(lat2 - lat1) / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 12_742 * math.asin(math.sqrt(a))


def _rows(name: str) -> list[list[str]]:
    with gzip.open(_DATA / name, "rt", encoding="utf-8") as handle:
        return [line.rstrip("\n").split("\t") for line in handle]


@lru_cache(maxsize=1)
def _countries() -> dict[str, tuple[str, str]]:
    """Country code to (name, currency)."""
    return {code: (name, currency) for code, name, _capital, currency in _rows("countries.tsv.gz")}


@lru_cache(maxsize=1)
def _airports() -> dict[str, Airport]:
    return {
        code: Airport(code, float(lat), float(lon), country, size, city)
        for code, lat, lon, country, size, city, _name in _rows("airports.tsv.gz")
    }


@lru_cache(maxsize=1)
def _places() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute(
        "CREATE TABLE place (id INTEGER PRIMARY KEY, name TEXT, lat REAL, lon REAL,"
        " country TEXT, people INTEGER, timezone TEXT, state TEXT, fame INTEGER)"
    )
    # `weight` orders places of one name: how well known each is, then how large.
    db.execute("CREATE TABLE called (word TEXT, id INTEGER, weight INTEGER, main INTEGER)")
    db.execute(
        "CREATE TABLE region (id INTEGER PRIMARY KEY, name TEXT, core TEXT, lat REAL, lon REAL,"
        " country TEXT, fame INTEGER, across REAL, several INTEGER)"
    )
    called: list[tuple[str, int, int, int]] = []

    def rows() -> list[tuple[object, ...]]:
        kept: list[tuple[object, ...]] = []
        for row in _rows("places.tsv.gz"):
            key, name, plain, lat, lon, country, people, timezone, others, state, known = row
            number, size, fame = int(key), int(people), int(known)
            kept.append(
                (number, name, float(lat), float(lon), country, size, timezone, state, fame)
            )
            weight = (fame + 1) * 1_000 + min(size // 20_000, 999)
            own = {fold(name), fold(plain)} - {""}
            called.extend((word, number, weight, 1) for word in own)
            if others:
                called.extend(
                    (word, number, weight // 4, 0)
                    for word in {fold(other) for other in others.split("|")} - own - {""}
                )
        return kept

    db.executemany("INSERT INTO place VALUES (?,?,?,?,?,?,?,?,?)", rows())
    db.executemany("INSERT INTO called VALUES (?,?,?,?)", called)
    db.executemany(
        "INSERT INTO region VALUES (?,?,?,?,?,?,?,?,?)",
        (
            (
                int(key[1:]), name, core_name(name), float(lat), float(lon), country, int(fame),
                float(across or 0), bool(several),
            )
            for key, name, lat, lon, country, fame, across, several in _rows("regions.tsv.gz")
        ),
    )  # fmt: skip
    db.execute("CREATE INDEX by_word ON called(word)")
    db.execute("CREATE INDEX by_core ON region(core)")
    db.execute("CREATE INDEX by_position ON place(lat)")
    return db


def _query(sql: str, values: tuple[object, ...]) -> list[tuple[object, ...]]:
    with _LOCK:
        return _places().execute(sql, values).fetchall()


def country_name(code: str) -> str:
    return _countries().get(code, (code, ""))[0]


def country_named(text: str) -> str | None:
    wanted = fold(text)
    also = {"usa": "US", "america": "US", "uk": "GB", "england": "GB", "scotland": "GB",
            "uae": "AE", "emirates": "AE", "holland": "NL", "turkey": "TR"}  # fmt: skip
    if wanted in also:
        return also[wanted]
    return next((code for code, (name, _) in _countries().items() if fold(name) == wanted), None)


def _prepared_code(name: str, lat: float, lon: float) -> str | None:
    """The short code of a city that had one before the whole world was added.

    Saved trips use those codes, so the same city must not get a second one.
    """
    for code, region in prepared_regions().items():
        if fold(region.city_name) in (fold(name), fold(f"{name} City")) and (
            distance_km(lat, lon, region.centroid_lat, region.centroid_lon) < 30
        ):
            return code
    return None


def _airports_by_distance(lat: float, lon: float, within: float) -> list[tuple[float, Airport]]:
    return sorted(
        (
            (far, airport)
            for airport in _airports().values()
            if abs(airport.lat - lat) < within / 110
            and (far := distance_km(lat, lon, airport.lat, airport.lon)) <= within
        ),
        key=lambda pair: pair[0],
    )


def airports_near(lat: float, lon: float) -> list[str]:
    """Airports that serve a place, main ones first; the nearest one if none is close."""
    near = [a for _, a in _airports_by_distance(lat, lon, _NEAR_KM)]
    proper = [a for a in near if a.size != "S"] or near
    if proper:
        return [a.code for a in sorted(proper, key=lambda a: "LMS".index(a.size))[:5]]
    return [a.code for _, a in _airports_by_distance(lat, lon, _REACHABLE_KM)[:1]]


def farther_airports(lat: float, lon: float, country: str, besides: list[str]) -> list[str]:
    """Large airports to try when the nearest ones have no flights, same country first."""
    large = [
        pair
        for pair in _airports_by_distance(lat, lon, _REACHABLE_KM)
        if pair[1].size == "L" and pair[1].code not in besides
    ]
    large.sort(key=lambda pair: (pair[1].country != country, pair[0]))
    return [airport.code for _, airport in large[:2]]


def airport_distance_km(region: Region, airport: str) -> int | None:
    known = _airports().get(airport)
    if known is None:
        return None
    return round(distance_km(region.centroid_lat, region.centroid_lon, known.lat, known.lon))


def airport_exists(code: str) -> bool:
    return code in _airports()


def airport_city(code: str) -> str:
    known = _airports().get(code)
    return known.city or code if known else code


def nearest_timezone(lat: float, lon: float) -> str:
    rows = _query(
        "SELECT timezone FROM place WHERE lat BETWEEN ? AND ?"
        " ORDER BY (lat-?)*(lat-?)+(lon-?)*(lon-?) LIMIT 1",
        (lat - 5, lat + 5, lat, lat, lon, lon),
    )
    return str(rows[0][0]) if rows else "UTC"


def make_region(
    code: str, name: str, country: str, lat: float, lon: float, timezone: str, people: int = 0,
    radius_m: int | None = None, across_km: float = 0.0, whole_region: bool = False,
) -> Region:  # fmt: skip
    return Region(
        iata=code,
        city_name=name,
        country_code=country,
        country_name=country_name(country),
        timezone=timezone,
        catalog_id=f"world-{code.casefold()}",
        centroid_lat=lat,
        centroid_lon=lon,
        currency=_countries().get(country, ("", "USD"))[1] or "USD",
        budget_supported=False,
        own_code=not is_airport_code(code),
        on_request=True,
        population=people,
        across_km=across_km,
        whole_region=whole_region,
        radius_m=radius_m or (10_000 if people > 300_000 else 8_000),
    )


def _town(number: int) -> tuple[str, float, float, str, int, str, str] | None:
    rows = _query(
        "SELECT name, lat, lon, country, people, timezone, state FROM place WHERE id=?", (number,)
    )
    if not rows:
        return None
    name, lat, lon, country, people, timezone, state = (str(value) for value in rows[0])
    return name, float(lat), float(lon), country, int(people), timezone, state


def town_region(number: int) -> Region | None:
    town = _town(number)
    if town is None:
        return None
    name, lat, lon, country, people, timezone, state = town
    prepared = _prepared_code(name, lat, lon)
    if prepared:
        return None if prepared_cities_excluded() else prepared_regions()[prepared]
    region = make_region(f"G{number}", name, country, lat, lon, timezone, people)
    return region.model_copy(update={"state_name": state or None})


def _known_region(row: tuple[object, ...]) -> Region:
    number, name, lat, lon, country, across, several = (str(value) for value in row)
    wide = float(across)
    return make_region(
        f"Q{number}", name, country, float(lat), float(lon),
        nearest_timezone(float(lat), float(lon)),
        across_km=wide,
        whole_region=wide > _LARGE_KM or (not wide and several == "1"),
        radius_m=int(max(10_000, min(40_000, wide * 600))),
    )  # fmt: skip


def known_region(number: int) -> Region | None:
    """An island, region or park by its Wikidata number."""
    rows = _query(f"SELECT {_REGION_COLUMNS} FROM region WHERE id=?", (number,))
    return _known_region(rows[0]) if rows else None


def regions_called(text: str, *, limit: int = 3) -> list[tuple[Region, int]]:
    """(place, languages that describe it) for islands, regions and parks of this name."""
    name, _, after = text.partition(",")
    country = country_named(after.rsplit(",", 1)[-1]) if after.strip() else None
    core = core_name(name)
    if not core:
        return []
    rows = _query(
        f"SELECT {_REGION_COLUMNS}, fame FROM region WHERE core=?"
        + (" AND country=?" if country else "")
        + " ORDER BY fame DESC LIMIT ?",
        (core, *((country,) if country else ()), limit * 2),
    )
    found: list[tuple[Region, int]] = []
    for row in rows:
        region = _known_region(row[:-1])
        # The island of Bali and the province of Bali are one place to a traveler.
        if not any(
            distance_km(region.centroid_lat, region.centroid_lon, r.centroid_lat, r.centroid_lon)
            < 60
            for r, _ in found
        ):
            found.append((region, int(str(row[-1]))))
    return found[:limit]


def code_of_town(number: int) -> str | None:
    town = _town(number)
    if town is None:
        return None
    prepared = _prepared_code(town[0], town[1], town[2])
    if prepared:
        return None if prepared_cities_excluded() else prepared
    return _OTHER_CODES.get(number, f"G{number}")


def town_of_airport(code: str) -> int | None:
    """The town an airport code means: the one it is named for, else the largest close by."""
    airport = _airports().get(code)
    if airport is None:
        return None
    nearby = [
        (distance_km(airport.lat, airport.lon, float(str(lat)), float(str(lon))), row)
        for row in _query(
            "SELECT id, name, people, lat, lon FROM place WHERE lat BETWEEN ? AND ?"
            " AND country=? AND people>0",
            (airport.lat - 1, airport.lat + 1, airport.country),
        )
        for lat, lon in [row[3:5]]
    ]
    close = [(far, row) for far, row in nearby if far <= 80]
    named = [row for _, row in close if fold(str(row[1])) == fold(airport.city)]
    pool = named or [row for far, row in close if far <= 40] or [row for _, row in close]
    return int(str(max(pool, key=lambda row: int(str(row[2])))[0])) if pool else None


def find_places(text: str, limit: int = 8) -> list[str]:
    """Codes of the places a name can mean, likeliest first. "Cordoba, Spain" picks a country."""
    name, _, after = text.partition(",")
    word = fold(name)
    if len(word) < 2:
        return []
    found: dict[str, None] = {}
    if is_airport_code(name.strip()):  # typed in capitals, so a code is meant
        number = town_of_airport(name.strip())
        if number is not None and (code := code_of_town(number)):
            found[code] = None
    country = country_named(after.rsplit(",", 1)[-1]) if after.strip() else None
    if after.strip() and country is None and len(after.strip()) == 2:
        country = after.strip().upper()
    only = " AND p.country=?" if country else ""
    extra: tuple[object, ...] = (country,) if country else ()
    rows = _query(
        "SELECT c.id FROM called c JOIN place p ON p.id=c.id"
        f" WHERE c.word>=? AND c.word<? AND (c.main=1 OR c.word=?){only} GROUP BY c.id"
        # "Kyo" is a village in the Comoros, but whoever types it is on the way to Kyoto.
        " ORDER BY MAX(c.weight * CASE WHEN c.word=? THEN 3 ELSE 1 END) DESC LIMIT ?",
        (word, word + "\uffff", word, *extra, word, limit * 2),
    )
    if len(rows) < limit and len(word) > 3:
        rows += _query(
            "SELECT c.id FROM called c JOIN place p ON p.id=c.id"
            f" WHERE c.word>? AND c.word<? AND c.main=0{only} GROUP BY c.id"
            " ORDER BY MAX(c.weight) DESC LIMIT ?",
            (word, word + "\uffff", *extra, limit),
        )
    for (found_id,) in rows:
        code = code_of_town(int(str(found_id)))
        if code:
            found.setdefault(code, None)
    return list(found)[:limit]


def town_called(text: str, *, main_name_only: bool = False) -> tuple[str, int] | None:
    """(code, languages that describe it) of the best known town with exactly this name."""
    name, _, after = text.partition(",")
    country = country_named(after.rsplit(",", 1)[-1]) if after.strip() else None
    rows = _query(
        # A name from another language counts for less: "Bali" is also an old name of Bari.
        "SELECT c.id, c.weight / 1000 FROM called c JOIN place p ON p.id=c.id WHERE c.word=?"
        + (" AND p.country=?" if country else "")
        + (" AND c.main=1" if main_name_only else "")
        + " ORDER BY c.weight DESC LIMIT 3",
        (fold(name), *((country,) if country else ())),
    )
    for number, fame in rows:
        code = code_of_town(int(str(number)))
        if code:
            return code, int(str(fame))
    return None


def known_towns(
    *, country: str | None = None, around: Region | None = None, limit: int = 8
) -> list[str]:
    """Towns to offer when somebody names a whole country or a region too large for one trip."""
    if around is not None:
        reach = around.across_km / 2 or 300.0
        rows = [
            (number,)
            for number, lat, lon in _query(
                "SELECT id, lat, lon FROM place WHERE country=? AND lat BETWEEN ? AND ?"
                " ORDER BY fame DESC, people DESC",
                (
                    around.country_code,
                    around.centroid_lat - reach / 110,
                    around.centroid_lat + reach / 110,
                ),
            )
            if distance_km(
                around.centroid_lat, around.centroid_lon, float(str(lat)), float(str(lon))
            )
            <= reach
        ][: limit * 2]
    else:
        rows = [
            (number,)
            for (number,) in _query(
                "SELECT id FROM place WHERE country=? ORDER BY fame DESC, people DESC LIMIT ?",
                (country, limit * 2),
            )
        ]
    codes = dict.fromkeys(code for (number,) in rows if (code := code_of_town(int(str(number)))))
    return list(codes)[:limit]


def excluded_name(text: str) -> bool:
    """Whether this names a prepared city while those are left out of testing."""
    if not prepared_cities_excluded():
        return False
    wanted = fold(text.partition(",")[0])
    return wanted in {fold(region.city_name) for region in prepared_regions().values()}
