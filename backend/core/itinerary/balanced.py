"""Day planner used when no AI model is connected.

Same inputs and safety checks as the other composers. Compared with ``GreedyComposer`` it
spreads a short list of places over the whole trip instead of filling the first days, keeps a
place that is closed today for a later day, puts one meal stop at lunch time, starts each day
with a sight that fits the interests, and then prefers other kinds of place nearby. Pure and
deterministic: the same inputs always give the same plan.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, timedelta

from core.itinerary.compose import (
    DAILY_TRAVEL_BUDGET_MIN,
    ComposerResult,
    build_final_schedule,
    check_poi_hours,
    day_travel_minutes,
)
from core.itinerary.contracts import ItineraryConstraints, RouteMatrix
from core.models import POI
from core.travel_taxonomy import TravelCategory, canonical_overlap, canonical_travel_category
from core.trip_models import DraftItinerary, ItineraryDay, ItineraryItem, RetrievalContext, TripSpec

STOPS_PER_DAY = {"relaxed": 2, "moderate": 3, "packed": 4}
_START: dict[str, str | None] = {
    "first": "09:30", "lunch": "12:30", "dinner": "19:00", "sight": None,
}  # fmt: skip


def _categories(poi: POI) -> frozenset[TravelCategory]:
    return frozenset(canonical_travel_category(tag) for tag in poi.tags)


def _hotel_area(spec: TripSpec, retrieval: RetrievalContext) -> str:
    if not retrieval.areas:
        return "unknown"
    places = Counter(poi.area for poi in retrieval.pois)
    return min(
        retrieval.areas,
        key=lambda area: (
            -canonical_overlap(area.good_for_tags, spec.interests),
            -area.centrality_score,
            -places[area.id],
            area.id,
        ),
    ).id


def _is_dining(poi: POI) -> bool:
    return TravelCategory.DINING in _categories(poi)


def _distinct(pois: list[POI]) -> list[POI]:
    """The list without a second entry of the same name."""
    seen: set[str] = set()
    out: list[POI] = []
    for poi in pois:
        name = "".join(char for char in poi.name.casefold() if char.isalnum())
        if name not in seen:
            seen.add(name)
            out.append(poi)
    return out


def _slots(count: int, wants_food: bool) -> list[str]:
    """What each stop of a day is for. One stop: a sight. Two or more: one is lunch."""
    if count <= 1:
        return ["sight"] * count
    sights = count - 1
    if wants_food and count >= 3:
        return ["sight"] * (sights - 1) + ["lunch", "dinner"]
    morning = max(1, sights // 2)
    return ["sight"] * morning + ["lunch"] + ["sight"] * (sights - morning)


class BalancedComposer:
    name: str = "balanced"

    def compose(
        self,
        spec: TripSpec,
        retrieval: RetrievalContext,
        matrix: RouteMatrix | None = None,
        constraints: ItineraryConstraints | None = None,
    ) -> ComposerResult:
        travel_budget = (
            constraints.max_daily_travel_min if constraints else DAILY_TRAVEL_BUDGET_MIN[spec.pace]
        )
        dates = [spec.start_date + timedelta(days=offset) for offset in range(spec.nights)]
        days = self.plan_days(spec, retrieval.pois, dates, travel_budget=travel_budget)
        draft = DraftItinerary(
            hotel_area_id=_hotel_area(spec, retrieval),
            days=days,
            notes=["Arranged by fixed rules from the listed places; no AI model was used."],
            itinerary_quality="fallback",
        )
        return build_final_schedule(draft, spec, retrieval)

    def plan_days(
        self,
        spec: TripSpec,
        places: list[POI],
        dates: list[date],
        *,
        travel_budget: int | None = None,
        max_stops: int | None = None,
    ) -> list[ItineraryDay]:
        """Arrange ``places`` (best first) over ``dates``: a whole trip or some of its days."""
        budget = DAILY_TRAVEL_BUDGET_MIN[spec.pace] if travel_budget is None else travel_budget
        most = STOPS_PER_DAY[spec.pace] if max_stops is None else max_stops
        remaining = _distinct(places)
        wants_food = any(
            canonical_travel_category(value) is TravelCategory.DINING for value in spec.interests
        )
        days: list[ItineraryDay] = []
        for index, visit_date in enumerate(dates):
            quota = min(most, math.ceil(len(remaining) / (len(dates) - index)))
            chosen: list[POI] = []
            hints: list[str | None] = []
            for slot in _slots(quota, wants_food):
                pick = self._pick(slot, chosen, remaining, spec, visit_date, budget)
                if pick is None:
                    continue
                remaining.remove(pick)
                chosen.append(pick)
                hints.append(_START[slot if chosen[:-1] or slot != "sight" else "first"])
            days.append(ItineraryDay(date=visit_date, items=timed_items(chosen, hints)))
        return days

    @staticmethod
    def _pick(
        slot: str,
        chosen: list[POI],
        remaining: list[POI],
        spec: TripSpec,
        visit_date: date,
        travel_budget: int,
    ) -> POI | None:
        """The best open place for this slot: right kind, then interests, then rank and distance."""
        seen = {category for poi in chosen for category in _categories(poi)}
        wants_dining = slot != "sight"
        options = []
        for rank, poi in enumerate(remaining):
            travel = day_travel_minutes([*chosen, poi]) if chosen else 0
            if check_poi_hours(poi, visit_date) == "closed" or travel > travel_budget:
                continue
            off_interest = canonical_overlap(poi.tags, spec.interests) == 0
            repeated = not wants_dining and bool(seen & _categories(poi))
            # The day's first sight follows the interests; later ones bring variety first.
            preference = (repeated, off_interest) if chosen else (off_interest, repeated)
            options.append(
                (_is_dining(poi) != wants_dining, *preference, 2 * rank + travel, rank)
            )
        return remaining[min(options)[-1]] if options else None


def timed_items(pois: list[POI], hints: list[str | None]) -> list[ItineraryItem]:
    """Items with a start hint wherever the day so far leaves room for it."""
    items: list[ItineraryItem] = []
    clock = 0
    for index, (poi, hint) in enumerate(zip(pois, hints, strict=True)):
        if index:
            clock += day_travel_minutes([pois[index - 1], poi])
        start = int(hint[:2]) * 60 + int(hint[3:]) if hint else 0
        if hint and start >= clock:
            items.append(ItineraryItem(poi_id=poi.id, start_hint=hint))
            clock = start
        else:
            items.append(ItineraryItem(poi_id=poi.id))
        clock += poi.typical_duration_min
    return items
