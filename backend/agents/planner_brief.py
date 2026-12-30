"""What the planner model is told, and the key that says two trips were told the same thing.

The brief holds only what choosing places needs: city, length, weekday of arrival, party size
band, pace, style, budget band, interests, dietary needs and the ranked places. The wallet, points,
exact budget, starting city, calendar dates and the traveler's own words never enter it. The reuse
key is a hash of the exact text sent, so equal keys mean the model was asked the same question.

Nothing here calls a model, the network or the clock.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agents.models import RetrievalContext, TripSpec
from agents.request_parser import known_diet
from agents.retrieval import resolve_destination_city, table_cell
from core.itinerary.balanced import STOPS_PER_DAY
from core.itinerary.compose import DAILY_TRAVEL_BUDGET_MIN, check_poi_hours
from core.models import POI
from core.travel_taxonomy import (
    TravelCategory,
    canonical_travel_category,
    normalize_taxonomy_token,
)

PROMPT_VERSION = "planner.v1"
PLACES_SENT = 35

# Per person per night, in minor units: "tight" below the first, "medium" below the second.
# Only a hint to the model; code does the real comparison.
_BUDGET_LIMITS = {"INR": (1_500_000, 4_000_000), "AED": (60_000, 160_000)}

Slot = Literal["morning", "midday", "afternoon", "evening"]


class PlannedStop(BaseModel):
    model_config = ConfigDict(extra="forbid")
    place: str = Field(max_length=12, description="A place id from the list, such as P3")
    slot: Slot


class PlannedDay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: int = Field(description="The day of the trip, starting at 1")
    stops: list[PlannedStop] = Field(description="In the order they are visited")


class DayPlan(BaseModel):
    """The planner's whole reply: ids and parts of the day, no prose, dates or amounts."""

    model_config = ConfigDict(extra="forbid")
    hotel_area: str = Field(max_length=12, description="An area id from the list, such as A1")
    days: list[PlannedDay]


@dataclass(frozen=True)
class PlannerBrief:
    system: str
    user_prompt: str
    place_ids: dict[str, str]  # the short id the model sees -> the real one
    area_ids: dict[str, str]
    interests: list[str]
    unmatched_interests: list[str]  # in the traveler's words; never sent to the model

    def reuse_key(self, model: str, effort: str) -> str:
        asked = [
            PROMPT_VERSION,
            model,
            effort,
            self.system,
            self.user_prompt,
            list(self.place_ids.items()),
            list(self.area_ids.items()),
        ]
        return hashlib.sha256(json.dumps(asked).encode()).hexdigest()


@lru_cache(maxsize=1)
def system_prompt() -> str:
    path = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"
    return path.read_text(encoding="utf-8").strip()


def _party_band(travelers: int) -> str:
    if travelers <= 2:
        return str(travelers)
    return "3 or 4" if travelers <= 4 else "5 or more"


def _budget_band(spec: TripSpec) -> str:
    if spec.budget_minor is None:
        return "not stated"
    limits = _BUDGET_LIMITS.get(spec.budget_currency)
    if limits is None:
        return "stated in another currency"
    each_night = spec.budget_minor // (spec.travelers * max(spec.nights, 1))
    if each_night < limits[0]:
        return "tight"
    return "medium" if each_night < limits[1] else "generous"


def _split_interests(spec: TripSpec, places: list[POI]) -> tuple[list[str], list[str]]:
    """(words from our own vocabulary or place tags, the rest). Only the first group is sent."""
    tags = {normalize_taxonomy_token(tag) for poi in places for tag in poi.tags}
    known: set[str] = set()
    unmatched: list[str] = []
    for value in spec.interests:
        token = normalize_taxonomy_token(value)
        if token in tags or canonical_travel_category(token) is not TravelCategory.OTHER:
            known.add(token)
        elif value not in unmatched:
            unmatched.append(value)
    return sorted(known), unmatched


def _positions(places: list[POI]) -> Callable[[POI], str]:
    """Where a place is, in km east and north of the middle of the list. Area names alone are
    too coarse: a catalog puts many places in "Elsewhere in London"."""
    points = [(p.lat, p.lon) for p in places if p.lat is not None and p.lon is not None]
    if not points:
        return lambda poi: "unknown"
    middle_lat = median(lat for lat, _ in points)
    middle_lon = median(lon for _, lon in points)
    km_per_degree_east = 111.32 * math.cos(math.radians(middle_lat))

    def position(poi: POI) -> str:
        if poi.lat is None or poi.lon is None:
            return "unknown"
        east = (poi.lon - middle_lon) * km_per_degree_east
        north = (poi.lat - middle_lat) * 110.57
        return f"{east:+.1f}, {north:+.1f}"

    return position


def _place_row(short_id: str, poi: POI, area: str, position: str, spec: TripSpec) -> str:
    closed: list[str] = []
    hours: dict[str, list[str]] = {}
    for number in range(1, spec.nights + 1):
        visit = spec.start_date + timedelta(days=number - 1)
        state = check_poi_hours(poi, visit)
        if state == "closed":
            closed.append(f"day {number}")
        elif state == "open":
            times = " and ".join(poi.open_hours.regular_hours[visit.weekday()])
            hours.setdefault(times, []).append(f"day {number}")
    if len(hours) > 1:
        shown = "; ".join(f"{times} on {', '.join(days)}" for times, days in hours.items())
    else:
        shown = next(iter(hours), "unknown")
    price = f"{poi.price_minor} {poi.currency}" if poi.price_minor else "unknown"
    return " | ".join(
        [
            short_id,
            table_cell(poi.name),
            area,
            position,
            table_cell(", ".join(sorted(poi.tags))),
            f"{poi.typical_duration_min} min",
            ", ".join(closed) or "-",
            shown,
            price,
            "unchecked" if poi.provenance.needs_verification else "checked",
        ]
    )


def build_planner_brief(spec: TripSpec, retrieval: RetrievalContext) -> PlannerBrief:
    places = retrieval.pois[:PLACES_SENT]
    used_areas = {poi.area for poi in places}
    areas = [area for area in retrieval.areas if area.id in used_areas] or retrieval.areas
    area_short = {area.id: f"A{number}" for number, area in enumerate(areas, start=1)}
    interests, unmatched = _split_interests(spec, places)
    dietary = sorted({diet for value in spec.dietary if (diet := known_diet(value))})

    place_ids = {f"P{number}": poi.id for number, poi in enumerate(places, start=1)}
    position = _positions(places)
    place_rows = [
        _place_row(short, poi, area_short.get(poi.area, "-"), position(poi), spec)
        for short, poi in zip(place_ids, places, strict=True)
    ]
    area_rows = [
        f"{area_short[area.id]} | {table_cell(area.name)} | "
        f"{table_cell(', '.join(sorted(area.good_for_tags)))}"
        for area in areas
    ]
    facts = [
        f"city: {resolve_destination_city(spec.destination_city)}",
        f"length: {spec.nights} days to plan; day 1 is a {spec.start_date:%A}",
        f"travellers: {_party_band(spec.travelers)}",
        f"pace: {spec.pace}, at most {STOPS_PER_DAY[spec.pace]} places a day",
        f"travel: at most {DAILY_TRAVEL_BUDGET_MIN[spec.pace]} minutes a day between places",
        f"style: {spec.style}",
        f"budget: {_budget_band(spec)}",
        f"interests: {', '.join(interests) or 'none stated'}",
        f"dietary needs: {', '.join(dietary) or 'none stated'}",
    ]
    user_prompt = "\n".join(
        [
            "<places>",
            "id | name | area | km east, km north | tags | typical visit | closed on | hours | "
            "entry price in hundredths of the currency | facts",
            *place_rows,
            "</places>",
            "<areas>",
            "id | name | good for",
            *area_rows,
            "</areas>",
            "<trip_facts>",
            *facts,
            "</trip_facts>",
            "Plan the days of this trip.",
        ]
    )
    return PlannerBrief(
        system=system_prompt(),
        user_prompt=user_prompt,
        place_ids=place_ids,
        area_ids={short: area_id for area_id, short in area_short.items()},
        interests=interests,
        unmatched_interests=unmatched,
    )
