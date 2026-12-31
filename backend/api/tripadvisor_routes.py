"""Signed-in, on-demand Tripadvisor rating lookup for a single catalog/itinerary place.

Uses the standard Terra endpoints (catalog search -> ID cache -> allowlist APPEND -> details).
Never stores Tripadvisor content, never sends it to an AI model, never affects budget or order,
and always responds with ``Cache-Control: no-store``.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from accounts.models import User
from agents.request_parser import DESTINATION_NAMES
from agents.retrieval import default_catalog_root
from api.access import SignInRequiredResponse
from api.auth import current_user, require_csrf
from api.limits import RATE_LIMIT_RESPONSES, enforce_rate
from api.wallet import get_kb
from core.db import KnowledgeBase
from core.strict import WholeNumbers
from gateway.catalog.activate import active_catalog_path
from gateway.catalog.regions import Region, get_region
from gateway.places.adapters.snapshot import SnapshotPlaceAdapter
from gateway.places.adapters.tripadvisor.location_id_store import open_shared_tripadvisor_id_store
from gateway.places.adapters.tripadvisor.locations_transport import (
    TripadvisorLocationsTransport,
    normalize_place_name,
)
from gateway.places.adapters.tripadvisor.recommendations_transport import (
    open_shared_tripadvisor_ledger,
    tripadvisor_live_enabled,
)
from gateway.places.registry import PlaceGatewayError
from gateway.tripadvisor_http import HttpxTripadvisorClient

router = APIRouter(prefix="/places", tags=["places"])

UnavailableReason = Literal[
    "switched off",
    "limit reached",
    "busy",
    "not reachable",
]


class TripadvisorRatingRequest(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    destination: str = Field(min_length=1, max_length=100)
    place_id: str = Field(min_length=1, max_length=200)


class TripadvisorRatingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: float | None = None
    review_count: int | None = None
    tripadvisor_url: str


class TripadvisorRatingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["found", "not_found", "unavailable"]
    reason: UnavailableReason | None = None
    read_at: AwareDatetime
    result: TripadvisorRatingResult | None = None


_in_flight_lock = threading.Lock()
_in_flight: set[tuple[str, str, str]] = set()


def get_tripadvisor_transport() -> TripadvisorLocationsTransport | None:
    """Build the live transport only when all three switches allow it."""
    if not tripadvisor_live_enabled():
        return None
    ledger = open_shared_tripadvisor_ledger()
    id_store = open_shared_tripadvisor_id_store()
    return TripadvisorLocationsTransport(
        ledger=ledger,
        id_store=id_store,
        http_client=HttpxTripadvisorClient(),
    )


def _resolve_region(destination: str) -> tuple[Region | None, str]:
    raw = destination.strip()
    region = get_region(raw.upper())
    if region is not None:
        return region, region.city_name
    low = raw.casefold()
    for code, name in DESTINATION_NAMES.items():
        if name.casefold() == low:
            found = get_region(code)
            if found is not None:
                return found, found.city_name
            return None, name
    return None, raw


def _lookup_catalog_place(
    kb: KnowledgeBase, destination: str, place_id: str
) -> tuple[str, str, str, float | None, float | None, bool] | None:
    """Return ``(name, city, country_code, lat, lon, unique_in_city)`` from our KB or catalog."""
    region, city_name = _resolve_region(destination)
    country_code = region.country_code if region is not None else ""

    seen: dict[str, tuple[str, float | None, float | None]] = {}
    for poi in kb.pois(city_name):
        seen[poi.id] = (poi.name, poi.lat, poi.lon)

    if region is not None:
        try:
            catalog_path = active_catalog_path(default_catalog_root(), catalog_id=region.catalog_id)
            if catalog_path and catalog_path.exists():
                for candidate in SnapshotPlaceAdapter(catalog_path)._load():
                    if candidate.place_id in seen:
                        continue
                    lat: float | None = None
                    lon: float | None = None
                    name = candidate.place_id
                    for claim in candidate.claims:
                        if claim.field == "name" and isinstance(claim.value, str) and claim.value:
                            name = claim.value
                        elif claim.field == "coordinates" and isinstance(claim.value, dict):
                            raw_lat = claim.value.get("lat")
                            raw_lon = claim.value.get("lon")
                            if (
                                isinstance(raw_lat, (int, float))
                                and not isinstance(raw_lat, bool)
                                and isinstance(raw_lon, (int, float))
                                and not isinstance(raw_lon, bool)
                            ):
                                lat = float(raw_lat)
                                lon = float(raw_lon)
                    seen[candidate.place_id] = (name, lat, lon)
        except Exception:
            pass

    target = seen.get(place_id)
    if target is None:
        return None
    target_name, target_lat, target_lon = target
    norm_target = normalize_place_name(
        target_name, city=city_name, country_code=country_code
    )
    matching_count = sum(
        1
        for other_name, _o_lat, _o_lon in seen.values()
        if norm_target
        and normalize_place_name(other_name, city=city_name, country_code=country_code)
        == norm_target
    )
    return (target_name, city_name, country_code, target_lat, target_lon, matching_count == 1)


def _reason_for_error(code: str) -> UnavailableReason:
    if code in ("permission_denied", "authentication_failed"):
        return "switched off"
    if code in ("budget_exhausted", "rate_limited"):
        return "limit reached"
    return "not reachable"


@router.post(
    "/tripadvisor",
    response_model=TripadvisorRatingResponse,
    responses={
        401: {"model": SignInRequiredResponse},
        404: {"description": "Place not found in the local catalog"},
        **RATE_LIMIT_RESPONSES,
    },
)
def lookup_tripadvisor_rating(
    payload: TripadvisorRatingRequest,
    request: Request,
    response: Response,
    user: Annotated[User, Depends(current_user)],
    kb: Annotated[KnowledgeBase, Depends(get_kb)],
    transport: Annotated[TripadvisorLocationsTransport | None, Depends(get_tripadvisor_transport)],
) -> TripadvisorRatingResponse:
    require_csrf(request)
    enforce_rate(request, "tripadvisor", user_id=user.id)
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)

    place = _lookup_catalog_place(kb, payload.destination, payload.place_id)
    if place is None:
        raise HTTPException(status_code=404, detail="Place not found in our catalog.")

    if transport is None:
        return TripadvisorRatingResponse(
            status="unavailable",
            reason="switched off",
            read_at=now,
        )

    place_name, city_name, country_code, lat, lon, name_is_unique = place
    if lat is None or lon is None:
        return TripadvisorRatingResponse(status="not_found", read_at=now)

    flight_key = (user.id, payload.destination.strip().upper(), payload.place_id)
    with _in_flight_lock:
        if flight_key in _in_flight:
            return TripadvisorRatingResponse(
                status="unavailable",
                reason="busy",
                read_at=now,
            )
        _in_flight.add(flight_key)

    try:
        outcome = transport.lookup_place_rating(
            place_id=payload.place_id,
            place_name=place_name,
            city=city_name,
            country_code=country_code,
            lat=lat,
            lon=lon,
            name_is_unique_in_city=name_is_unique,
        )
    except PlaceGatewayError as err:
        if err.code == "no_results":
            return TripadvisorRatingResponse(status="not_found", read_at=datetime.now(UTC))
        return TripadvisorRatingResponse(
            status="unavailable",
            reason=_reason_for_error(err.code),
            read_at=datetime.now(UTC),
        )
    finally:
        with _in_flight_lock:
            _in_flight.discard(flight_key)

    if outcome.status != "found" or outcome.tripadvisor_url is None:
        return TripadvisorRatingResponse(status="not_found", read_at=datetime.now(UTC))

    return TripadvisorRatingResponse(
        status="found",
        read_at=datetime.now(UTC),
        result=TripadvisorRatingResult(
            rating=outcome.rating,
            review_count=outcome.review_count,
            tripadvisor_url=outcome.tripadvisor_url,
        ),
    )
