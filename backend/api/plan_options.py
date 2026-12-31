"""What a visitor can choose before planning (public, read-only).

The quick form needs names, not codes: where trips can start and go, which card products
exist and which points programs the planner understands. Everything is read from the same
sources the planner validates against, so the form cannot offer something planning refuses.
A destination whose place data is not installed is listed as unavailable, not hidden.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from accounts.cards import CardProductOut, list_card_products
from agents.intake import IATA_ALIASES
from agents.request_parser import DESTINATION_NAMES, MAX_NIGHTS, MIN_NIGHTS, ORIGIN_NAMES
from agents.retrieval import destinations_with_places
from api.wallet import get_kb
from core.db import KnowledgeBase
from gateway.catalog.regions import get_region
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
    airports: list[str]
    available: bool
    prices_available: bool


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
    tripadvisor_available: bool = False


def _place(code: str, name: str, *, available: bool, prices_available: bool) -> PlaceOption:
    region = get_region(code)
    return PlaceOption(
        code=code,
        name=name,
        country_code=region.country_code if region else "IN" if code in ORIGIN_NAMES else None,
        airports=sorted(alias for alias, target in IATA_ALIASES.items() if target == code),
        available=available,
        prices_available=prices_available,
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
    fillable = set(destinations_with_places(kb))
    live = live_prices_enabled()
    destinations = []
    for code, name in DESTINATION_NAMES.items():
        region = get_region(code)
        destinations.append(
            _place(
                code,
                name,
                available=region is not None and region.label in fillable,
                prices_available=live
                or bool(kb.has_sample_prices() and region and region.budget_supported),
            )
        )
    return PlanOptionsOut(
        origins=[
            _place(
                code,
                name,
                available=True,
                prices_available=live or kb.has_sample_flights_from(code),
            )
            for code, name in ORIGIN_NAMES.items()
        ],
        destinations=destinations,
        cards=[card for card in list_card_products(kb) if card.is_eligible],
        points_programs=_points_programs(kb),
        min_nights=MIN_NIGHTS,
        max_nights=MAX_NIGHTS,
        max_travelers=MAX_TRAVELERS,
        tripadvisor_available=tripadvisor_live_enabled(),
    )
