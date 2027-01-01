"""What a visitor can choose before planning (public, read-only).

The quick form needs names, not codes: where trips can start and go, which card products
exist and which points programs the planner understands. Everything is read from the same
sources the planner validates against, so the form cannot offer something planning refuses.
The destinations here are only suggestions: ``/planning/places`` finds any place on earth.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from accounts.cards import CardProductOut, list_card_products
from agents.places import CITY_OF_AIRPORT, home_country_of, place_name, search_places
from agents.refinements import refinements_per_trip
from agents.request_parser import MAX_NIGHTS, MIN_NIGHTS
from api.wallet import get_kb
from core.db import KnowledgeBase
from gateway.catalog.regions import get_region, listed_regions
from gateway.catalog.world import country_name
from gateway.places.adapters.tripadvisor.recommendations_transport import tripadvisor_live_enabled
from gateway.travel.registry import live_prices_enabled

router = APIRouter(prefix="/planning", tags=["planning"])

MAX_TRAVELERS = 20


class PlaceOption(BaseModel):
    """A city a trip can start from or go to. ``airports`` are other codes that mean it."""

    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    country_code: str | None
    country_name: str | None
    state_name: str | None
    airports: list[str]
    available: bool
    prices_available: bool
    can_start: bool


class PlacesOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    places: list[PlaceOption]


class PointsProgramOption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    program_id: str
    display_name: str
    needs_verification: bool


class PlanOptionsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origins: list[PlaceOption]
    destinations: list[PlaceOption]
    cards: list[CardProductOut]
    points_programs: list[PointsProgramOption]
    min_nights: int
    max_nights: int
    max_travelers: int
    # Changes one planned trip may have; each edit, new date or new hotel uses one.
    refinements_per_trip: int
    tripadvisor_available: bool = False


# Suggested first, because we have pictures of them: Tokyo, Hong Kong and San Francisco.
# Only ideas: any place on earth can be typed.
_IDEAS = ("G1850147", "G1819729", "G5391959")


def _place(code: str) -> PlaceOption | None:
    region = get_region(code)
    if region is None:
        return None
    return PlaceOption(
        code=code,
        name=place_name(code),
        country_code=region.country_code,
        country_name=region.country_name or country_name(region.country_code),
        state_name=region.state_name,
        airports=sorted(alias for alias, target in CITY_OF_AIRPORT.items() if target == code),
        available=True,
        prices_available=live_prices_enabled(),
        can_start=home_country_of(code) is not None,
    )


def _points_programs(kb: KnowledgeBase) -> list[PointsProgramOption]:
    """Loyalty programs plus the points currencies that transfer into them."""
    options = {
        program.id: PointsProgramOption(
            program_id=program.id,
            display_name=program.name,
            needs_verification=program.provenance.needs_verification,
        )
        for program in kb.programs()
    }
    for edge in kb.transfer_edges():
        options.setdefault(
            edge.from_id,
            PointsProgramOption(
                program_id=edge.from_id,
                display_name=edge.from_id.replace("-", " ").title(),
                needs_verification=edge.provenance.needs_verification,
            ),
        )
    return sorted(options.values(), key=lambda option: option.display_name)


@router.get("/options", response_model=PlanOptionsOut)
def plan_options(kb: Annotated[KnowledgeBase, Depends(get_kb)]) -> PlanOptionsOut:
    regions = listed_regions()
    starts = [_place(code) for code in ("DEL", "BOM", "DXB") if code == "DEL" or code in regions]
    return PlanOptionsOut(
        origins=[place for place in starts if place is not None],
        destinations=[place for code in (*_IDEAS, *regions) if (place := _place(code)) is not None],
        cards=[card for card in list_card_products(kb) if card.is_eligible],
        points_programs=_points_programs(kb),
        min_nights=MIN_NIGHTS,
        max_nights=MAX_NIGHTS,
        max_travelers=MAX_TRAVELERS,
        refinements_per_trip=refinements_per_trip(),
        tripadvisor_available=tripadvisor_live_enabled(),
    )


@router.get("/places", response_model=PlacesOut)
def find_places(
    q: Annotated[str | None, Query(min_length=2, max_length=80)] = None,
    code: Annotated[list[str] | None, Query(max_length=20)] = None,
    start: bool = False,
) -> PlacesOut:
    """Places on earth: by name as somebody types (``q``), or by the codes of a saved trip.

    ``start`` keeps only where a trip can begin.
    """
    if code is not None:
        return PlacesOut(places=[place for known in code if (place := _place(known)) is not None])
    if q is None:
        return PlacesOut(places=[])
    codes = [
        found
        for found in search_places(q, limit=20 if start else 8)
        if not start or home_country_of(found) is not None
    ]
    return PlacesOut(places=[place for known in codes[:8] if (place := _place(known)) is not None])
