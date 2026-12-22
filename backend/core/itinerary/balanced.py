"""Day planner used when no AI model is connected.

Same inputs and safety checks as the other composers. Compared with ``GreedyComposer`` it
spreads a short list of places over the whole trip instead of filling the first days, keeps a
place that is closed today for a later day, mixes categories within a day, and picks nearby
places together. Pure and deterministic: the same inputs always give the same plan.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import timedelta

from core.itinerary.compose import (
    DAILY_TRAVEL_BUDGET_MIN,
    PACE_ITEMS,
    ComposerResult,
    build_final_schedule,
    check_poi_hours,
    day_travel_minutes,
)
from core.itinerary.contracts import ItineraryConstraints, RouteMatrix
from core.models import POI
from core.travel_taxonomy import TravelCategory, canonical_overlap, canonical_travel_category
from core.trip_models import DraftItinerary, ItineraryDay, ItineraryItem, RetrievalContext, TripSpec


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
        per_day = PACE_ITEMS[spec.pace]
        remaining = list(retrieval.pois)  # already ranked by interest and trust
        days: list[ItineraryDay] = []

        for offset in range(spec.nights):
            visit_date = spec.start_date + timedelta(days=offset)
            quota = min(per_day, math.ceil(len(remaining) / (spec.nights - offset)))
            chosen: list[POI] = []
            while len(chosen) < quota:
                seen = {category for poi in chosen for category in _categories(poi)}
                options = [
                    (
                        -canonical_overlap(poi.tags, spec.interests),
                        bool(seen & _categories(poi)),
                        day_travel_minutes([*chosen, poi]) if chosen else 0,
                        rank,
                    )
                    for rank, poi in enumerate(remaining)
                    if check_poi_hours(poi, visit_date) != "closed"
                    and day_travel_minutes([*chosen, poi]) <= travel_budget
                ]
                if not options:
                    break
                chosen.append(remaining.pop(min(options)[-1]))
            days.append(
                ItineraryDay(
                    date=visit_date, items=[ItineraryItem(poi_id=poi.id) for poi in chosen]
                )
            )

        draft = DraftItinerary(
            hotel_area_id=_hotel_area(spec, retrieval),
            days=days,
            notes=["Arranged by fixed rules from the listed places; no AI model was used."],
            itinerary_quality="fallback",
        )
        return build_final_schedule(draft, spec, retrieval)
