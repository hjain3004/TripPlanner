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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from gateway.catalog.manifest import NotSuggested, Town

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
    r"funeral|trading|pictures|board|rentals?|supplies|solutions|fitness|dance|private\w*|pvt|consult\w+|chemicals?|tattoos?|condo\w*|apartments?|residen\w+|station|metro|m[ée]tro)\b",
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
# Crossing a bridge is not worth a museum's bonus, so bridges are left out of the score.
_FULL_VISITS = _SPECIFIC_SIGHTS - {"bridge"}
_FOOD_HALL = re.compile(
    r"\b(?<!fast )(food (centre|center|court|hall|market)|hawker)\b", re.IGNORECASE
)
_FOR_CHILDREN = frozenset(
    {"zoo", "aquarium", "amusement_park", "science_museum", "childrens_museum"}
)
_ART = frozenset({"art_museum", "art_gallery"})
_CHAIN_BRANCHES = 4
_AREA_MENTIONS = 15
# Below this a zoo or gallery is more likely a pet shop or a frame shop.
_MIN_TAGGED = 1050
# Above any score the signals can reach.
_LANDMARK = 5000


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
        return len(self.points) >= _AREA_MENTIONS and self.spread_km > 0.35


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


def _mostly_something_else(
    rows: Iterable[dict[str, Any]], categories: dict[str, str]
) -> frozenset[str]:
    """Names shared mainly by places nobody visits: one bank branch filed as a museum."""
    everywhere: Counter[str] = Counter()
    visitable: Counter[str] = Counter()
    for row in rows:
        name = normalize_name(str((row.get("names") or {}).get("primary") or ""))
        everywhere[name] += 1
        visitable[name] += f"overture:{row['id']}" in categories
    return frozenset(
        name for name, total in everywhere.items() if total >= 3 and visitable[name] * 2 < total
    )


def _candidates(
    rows: list[dict[str, Any]],
    categories: dict[str, str],
    city_words: frozenset[str],
    neighbour_words: frozenset[str],
    not_suggested: Sequence[NotSuggested],
) -> list[_Candidate]:
    result = []
    wrong_ids = {entry.id for entry in not_suggested if entry.id}
    wrong_names = [f" {normalize_name(entry.name)} " for entry in not_suggested if entry.name]
    elsewhere = _mostly_something_else(rows, categories)
    for row in rows:
        place_id = f"overture:{row['id']}"
        category = categories.get(place_id)
        geometry = row.get("geometry")
        name = str((row.get("names") or {}).get("primary") or "")
        if category is None or not isinstance(geometry, dict) or _NOT_A_SIGHT.search(name):
            continue
        if normalize_name(name) in elsewhere:
            continue
        if row["id"] in wrong_ids or any(w in f" {normalize_name(name)} " for w in wrong_names):
            continue
        if neighbour_words.intersection(normalize_name(name).split()):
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


def _area_label(candidate: _Candidate, city_words: frozenset[str]) -> str:
    """ "Hell's Kitchen (Manhattan), NYC" -> "Hell's Kitchen"."""
    text = re.split(r"[,(|/]|\s[-–]\s", candidate.name)[0].strip(" -–.")
    words = [w for w in text.split() if normalize_name(w) not in city_words]
    label = " ".join(_trim(words, frozenset({"the", "The", "de", "of", "in"})))
    return label if normalize_name(label) == candidate.core else candidate.core.title()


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
    rows: list[dict[str, Any]],
    categories: dict[str, str],
    city_words: frozenset[str],
    neighbour_words: frozenset[str] = frozenset(),
    not_suggested: Sequence[NotSuggested] = (),
    landmarks: Sequence[str] = (),
    towns: Sequence[Town] = (),
) -> dict[str, PlaceSignals]:
    """Signals for each categorized place id. Deterministic for the same rows."""
    unknown = [id_ for id_ in landmarks if f"overture:{id_}" not in categories]
    if unknown:
        raise ValueError(f"landmarks that are not places in this extract: {', '.join(unknown)}")
    index = _NameIndex(rows)
    candidates = _candidates(rows, categories, city_words, neighbour_words, not_suggested)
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
        # A neighbourhood tells a visitor where to be, not what to see there. Its name is on every
        # second shop, but unlike a famous building it has few entries of its own.
        is_area = c.copies < 10 and len(index.mentions(c.short).points) >= _AREA_MENTIONS
        score -= (6.0 if is_area else 2.25) if generic else 0.0
        score -= 0.0 if _readable(c.name) else 3.0
        score -= 2.75 if "place_of_worship" in c.path else 0.0
        score -= 1.5 if c.path[-1:] == ["art_gallery"] else 0.0
        score += 1.75 if _FULL_VISITS.intersection(c.path) else 0.0
        signals[c.place_id] = PlaceSignals(prominence=max(1, round(score * 100)))

    places_to_eat = [c for c in candidates if c.category in dining]

    def brand(name: str) -> str:
        """ "Pizza Hut | Al Ghurair" and "Pizza Hut - Deira" are two branches of one chain."""
        return normalize_name(re.split(r"\s[|@–-]\s|\|", name)[0])

    branches = Counter(brand(c.name) for c in places_to_eat)
    listed: set[str] = set()
    for c in sorted(places_to_eat, key=lambda c: (-c.confidence, c.place_id)):
        name = brand(c.name)
        if branches[name] >= _CHAIN_BRANCHES or name in listed or "fast_food_restaurant" in c.path:
            continue
        listed.add(name)
        # Hawker stalls and food-hall counters carry the name of the hall they are in.
        hall = c.category == "food_court" or bool(_FOOD_HALL.search(c.name))
        score = 1.25 * _mention_score(c, c.core, index, 0.0) if hall else 0.0
        score += 0.5 * _log(hotels_near(c.point)) + 5.5 * c.confidence
        score += 0.5 * max(0, c.datasets - 2)
        score += 1.0 if hall else 0.0
        score -= 0.0 if _readable(c.name) else 3.0
        signals[c.place_id] = PlaceSignals(prominence=max(1, round(score * 100)))

    for rank, id_ in enumerate(landmarks):
        signals[f"overture:{id_}"] = PlaceSignals(prominence=_LANDMARK - rank)

    for row in rows:
        path = set(row.get("taxonomy") or [])
        tags = (("kids",) if path & _FOR_CHILDREN else ()) + (("art",) if path & _ART else ())
        found_signals = signals.get(f"overture:{row['id']}")
        if tags and found_signals and found_signals.prominence >= _MIN_TAGGED:
            found_signals.tags = tags

    areas: dict[str, Point] = {}
    labels: dict[str, Counter[str]] = defaultdict(Counter)
    for c in candidates:
        if c.path[-1:] != ["historic_site"] or len(c.core) < 4 or c.core in _GENERIC_WORDS:
            continue
        found = index.mentions(c.core)
        if len(found.points) >= _AREA_MENTIONS and not c.core.isdigit():
            inside = sum(_km(found.centre, p) < 1.5 for p in found.points.values())
            if inside >= 0.6 * len(found.points):
                areas[c.core] = found.centre
                labels[c.core][_area_label(c, city_words)] += 1
    for row in rows:
        place_id = f"overture:{row['id']}"
        geometry = row.get("geometry")
        if place_id not in categories or not isinstance(geometry, dict):
            continue
        point = (geometry["lat"], geometry["lon"])
        near = [(_km(point, (t.lat, t.lon)), t.name, t.radius_km) for t in towns]
        reached = min(((km, name) for km, name, reach in near if km <= reach), default=None)
        if reached:
            signals.setdefault(place_id, PlaceSignals()).area = reached[1]
            continue
        if not areas:
            continue
        distance, name = min((_km(point, centre), name) for name, centre in areas.items())
        if distance <= 1.5:
            signals.setdefault(place_id, PlaceSignals()).area = min(
                labels[name], key=lambda label: (-labels[name][label], label)
            )
    return signals
