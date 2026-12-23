"""How well known a place is, and what its neighbourhood is called, worked out from the extract.

Overture has no popularity field, no Wikipedia link for places and no neighbourhood names. It does
hold every named business, station and hotel in the city, and those give both away:

* places near a famous sight name themselves after it ("Parking Tour Eiffel", "Batobus Louvre"),
  while copies of the sight pinned in the wrong street have no such neighbours;
* people create many duplicate entries for a sight they check in to, few for an ordinary one;
* hotels gather where visitors go;
* Overture's own confidence that the place exists.

The score is a plain weighted sum of those counts. No place name is written into this file: the
word lists hold only generic nouns. Weights were chosen by comparing the first 30 and 80 sights of
all six cities with what a guidebook lists. The result only orders suggestions; it is not a rating
and is never shown as one.
"""

from __future__ import annotations

import math
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

Point = tuple[float, float]

_LINK_WORDS = frozenset("the le la les l of in at de du des d a and near and et".split())
_GENERIC_WORDS = frozenset(
    "museum musee park parc temple church eglise garden gardens jardin beach mosque masjid mandir "
    "art gallery galerie city centre center tower bridge pont palace palais monument memorial "
    "landmark building house statue castle chateau royal national public community club road "
    "street square place heritage historic site saint st plaza restaurant cafe bar food court home "
    "maison special playground club studio shri shree sri shiv ram sai".split()
)
# Entries that sit in a sightseeing category by mistake.
_NOT_A_SIGHT = re.compile(
    r"\b(luggage|storage|parking|car ?park|atm|bank|camp|school|clinic|hospital|college|"
    r"universit\w+|office|agency|tours?|travels?|pte|ltd|llc|limited|studios?|shop|store|"
    r"wedding|events?|academy|association|society|club|playland|signboard|fax|crematorium|"
    r"funeral|condo\w*|apartments?|residen\w+|station|metro|m[ée]tro)\b",
    re.IGNORECASE,
)
_SPECIFIC_SIGHTS = frozenset(
    {
        "zoo",
        "aquarium",
        "wildlife_sanctuary",
        "amusement_park",
        "observatory",
        "national_park",
        "botanical_garden",
        "museum",
        "palace",
        "castle",
        "monument",
        "bridge",
    }
)
_FOR_CHILDREN = frozenset(
    {"zoo", "aquarium", "amusement_park", "science_museum", "childrens_museum"}
)
_ART = frozenset({"art_museum", "art_gallery"})
_CHAIN_BRANCHES = 4


@dataclass
class PlaceSignals:
    prominence: int = 0  # 0 = not good enough to suggest; still searchable
    area: str | None = None
    tags: tuple[str, ...] = ()


@dataclass
class _Candidate:
    place_id: str
    name: str
    category: str
    path: list[str]
    confidence: float
    datasets: int
    point: Point
    core: str
    short: str
    copies: int = 1
    copies_here: int = 1


@dataclass
class _Mentions:
    points: dict[str, Point] = field(default_factory=dict)  # normalized name -> where
    spread_km: float = 0.0
    centre: Point = (0.0, 0.0)

    @property
    def is_area(self) -> bool:
        """Used by many places over a wider patch: a neighbourhood, not a single sight."""
        return len(self.points) >= 15 and self.spread_km > 0.35


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"['’`]s?\b", " ", text)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def _trim(words: list[str], drop: frozenset[str]) -> list[str]:
    while words and words[0] in drop:
        words = words[1:]
    while words and words[-1] in drop:
        words = words[:-1]
    return words


def _readable(name: str) -> bool:
    """Has letters an English-reading visitor can read."""
    return bool(re.search(r"[a-z]{3}", normalize_name(name)))


def _km(a: Point, b: Point) -> float:
    north = (a[0] - b[0]) * 111.2
    east = (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0]))
    return math.hypot(north, east)


def _cell(point: Point) -> tuple[int, int]:
    return math.floor(point[0] * 100), math.floor(point[1] * 100)


class _NameIndex:
    """Finds every named place whose name contains a phrase."""

    def __init__(self, rows: Iterable[dict[str, Any]]) -> None:
        self.names: list[str] = []
        self.points: list[Point] = []
        self._by_word: dict[str, list[int]] = defaultdict(list)
        self._found: dict[str, _Mentions] = {}
        for row in rows:
            name = normalize_name(str((row.get("names") or {}).get("primary") or ""))
            geometry = row.get("geometry")
            if not name or not isinstance(geometry, dict):
                continue
            for word in set(name.split()):
                self._by_word[word].append(len(self.names))
            self.names.append(f" {name} ")
            self.points.append((geometry["lat"], geometry["lon"]))

    def with_word(self, *words: str) -> list[Point]:
        return [self.points[i] for word in words for i in self._by_word.get(word, ())]

    def mentions(self, phrase: str) -> _Mentions:
        if phrase not in self._found:
            rarest = min(phrase.split(), key=lambda w: len(self._by_word.get(w, ())))
            wanted, found = f" {phrase} ", _Mentions()
            for i in self._by_word.get(rarest, ()):
                if wanted in self.names[i]:
                    found.points.setdefault(self.names[i], self.points[i])
            if len(found.points) >= 3:
                points = list(found.points.values())
                centre = (
                    statistics.median(p[0] for p in points),
                    statistics.median(p[1] for p in points),
                )
                found.centre = centre
                found.spread_km = statistics.median(_km(centre, p) for p in points)
            self._found[phrase] = found
        return self._found[phrase]


def _candidates(
    rows: Iterable[dict[str, Any]], categories: dict[str, str], city_words: frozenset[str]
) -> list[_Candidate]:
    result = []
    for row in rows:
        place_id = f"overture:{row['id']}"
        category = categories.get(place_id)
        geometry = row.get("geometry")
        name = str((row.get("names") or {}).get("primary") or "")
        if category is None or not isinstance(geometry, dict) or _NOT_A_SIGHT.search(name):
            continue
        words = [w for w in normalize_name(name).split() if w not in city_words]
        words = _trim(words, _LINK_WORDS)
        if not words or (len(words) == 1 and words[0] in _GENERIC_WORDS):
            continue
        core = " ".join(words)
        result.append(
            _Candidate(
                place_id=place_id,
                name=name,
                category=category,
                path=[str(step) for step in row.get("taxonomy") or []],
                confidence=float(row.get("confidence", 0.0)),
                datasets=len(row.get("sources") or []),
                point=(geometry["lat"], geometry["lon"]),
                core=core,
                short=" ".join(_trim(words, _GENERIC_WORDS | _LINK_WORDS)) or core,
            )
        )
    return result


def _one_per_sight(candidates: list[_Candidate]) -> list[_Candidate]:
    """Collapse entries for the same sight to the best one near where most of them agree."""
    groups: dict[str, list[_Candidate]] = defaultdict(list)
    for candidate in candidates:
        groups[candidate.short].append(candidate)
    kept = []
    for group in groups.values():
        rest = group
        while rest:
            centre = max(
                rest,
                key=lambda c: (
                    sum(_km(c.point, other.point) < 1.5 for other in rest),
                    c.confidence,
                    c.place_id,
                ),
            )
            here = [c for c in rest if _km(centre.point, c.point) < 1.5]
            best = max(
                here,
                key=lambda c: (
                    c.confidence >= 0.85,
                    bool(_SPECIFIC_SIGHTS.intersection(c.path)),
                    _readable(c.name) and not re.search(r"[.,!?]", c.name),
                    -len(c.name),
                    c.place_id,
                ),
            )
            best.copies_here = len(here)
            # Scattered copies only add to a sight when a fair share of them agree on the place.
            if rest is group and len(here) * 3 >= min(len(group), 9):
                best.copies = len(group)
            kept.append(best)
            rest = [c for c in rest if c not in here]
    return kept


def _log(count: int) -> float:
    return math.log2(1 + max(count, 0))


def _mention_score(candidate: _Candidate, phrase: str, index: _NameIndex, area: float) -> float:
    found = index.mentions(phrase)
    own = f" {normalize_name(candidate.name)} "
    nearby = sum(
        name != own and _km(point, candidate.point) < 1.0 for name, point in found.points.items()
    )
    # A word used all over the city ("Paradise") says nothing about the place next door.
    local = min(1.0, nearby / max(len(found.points), 1) / 0.3)
    return _log(nearby) * local * (area if found.is_area else 1.0)


def score_places(
    rows: list[dict[str, Any]], categories: dict[str, str], city_words: frozenset[str]
) -> dict[str, PlaceSignals]:
    """Signals for each categorized place id. Deterministic for the same rows."""
    index = _NameIndex(rows)
    candidates = _candidates(rows, categories, city_words)
    hotels = Counter(_cell(p) for p in index.with_word("hotel", "hotels", "hostel"))

    def hotels_near(point: Point) -> int:
        lat, lon = _cell(point)
        return sum(hotels[(lat + i, lon + j)] for i in (-1, 0, 1) for j in (-1, 0, 1))

    signals: dict[str, PlaceSignals] = {}
    dining = {"restaurant", "cafe", "food_court"}
    sights = _one_per_sight([c for c in candidates if c.category not in dining])
    for c in sights:
        generic = c.path[-1:] == ["historic_site"]
        score = max(
            1.25 * _mention_score(c, c.core, index, 0.35),
            0.5 * _mention_score(c, c.short, index, 0.0) if c.short != c.core else 0.0,
        )
        score += 1.25 * _log(c.copies - 1) + 0.5 * _log(c.copies_here - 1)
        score += 0.5 * _log(hotels_near(c.point)) + 5.5 * c.confidence
        # A neighbourhood tells a visitor where to be, not what to see there.
        is_area = index.mentions(c.core).is_area
        score -= (5.0 if is_area else 2.25) if generic else 0.0
        score -= 0.0 if _readable(c.name) else 3.0
        score -= 2.75 if "place_of_worship" in c.path else 0.0
        score -= 1.5 if c.path[-1:] == ["art_gallery"] else 0.0
        score += 1.75 if _SPECIFIC_SIGHTS.intersection(c.path) else 0.0
        signals[c.place_id] = PlaceSignals(prominence=max(1, round(score * 100)))

    places_to_eat = [c for c in candidates if c.category in dining]
    branches = Counter(c.core for c in places_to_eat)
    for c in places_to_eat:
        if branches[c.core] >= _CHAIN_BRANCHES or "fast_food_restaurant" in c.path:
            continue
        # Hawker stalls and food-hall counters carry the name of the hall they are in.
        hall = c.category == "food_court"
        score = 1.25 * _mention_score(c, c.core, index, 0.0) if hall else 0.0
        score += 0.5 * _log(hotels_near(c.point)) + 5.5 * c.confidence
        score += 0.5 * max(0, c.datasets - 2)
        score += 1.75 if hall else 0.0
        score -= 0.0 if _readable(c.name) else 3.0
        signals[c.place_id] = PlaceSignals(prominence=max(1, round(score * 100)))

    for row in rows:
        path = set(row.get("taxonomy") or [])
        tags = (("kids",) if path & _FOR_CHILDREN else ()) + (("art",) if path & _ART else ())
        if tags and (place_id := f"overture:{row['id']}") in signals:
            signals[place_id].tags = tags

    areas: dict[str, Point] = {}
    for c in candidates:
        if c.path[-1:] != ["historic_site"] or len(c.core) < 4 or c.core in _GENERIC_WORDS:
            continue
        found = index.mentions(c.core)
        if len(found.points) >= 15 and not c.core.isdigit():
            inside = sum(_km(found.centre, p) < 1.5 for p in found.points.values())
            if inside >= 0.6 * len(found.points):
                areas[c.core] = found.centre
    for row in rows:
        place_id = f"overture:{row['id']}"
        geometry = row.get("geometry")
        if place_id not in categories or not isinstance(geometry, dict) or not areas:
            continue
        point = (geometry["lat"], geometry["lon"])
        distance, name = min((_km(point, centre), name) for name, centre in areas.items())
        if distance <= 1.5:
            signals.setdefault(place_id, PlaceSignals()).area = name.title()
    return signals
