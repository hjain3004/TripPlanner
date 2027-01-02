from __future__ import annotations

import heapq
import math
import re
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import NamedTuple

from agents.models import (
    PlaceProviderDiagnostic,
    PlaceSearchRequest,
    PlaceSearchResponse,
    PlaceSearchResult,
)
from core.db import KnowledgeBase
from core.models import POI
from core.travel_taxonomy import (
    TravelCategory,
    canonical_travel_category,
    category_matches_filter,
    provider_categories_for_filter,
)
from core.trip_models import POIEvidence
from gateway.catalog.activate import active_catalog_path
from gateway.catalog.regions import Region, get_region
from gateway.places.adapters.snapshot import (
    CACHE_MAX_ENTRIES,
    SnapshotPlaceAdapter,
    snapshot_cache_key,
)
from gateway.places.contracts import (
    PlaceCandidate,
)
from gateway.places.contracts import (
    PlaceSearchRequest as GatewayPlaceSearchRequest,
)
from gateway.places.protocol import PlaceProviderAdapter
from gateway.places.registry import PlaceGatewayError


def _adapter_provider_id(provider_adapter: PlaceProviderAdapter) -> str:
    raw_provider_id = getattr(provider_adapter, "provider_id", None)
    if isinstance(raw_provider_id, str) and raw_provider_id:
        return raw_provider_id
    return provider_adapter.__class__.__name__


def _map_candidate_to_poi_and_evidence(
    c: PlaceCandidate, city: str, region: Region | None = None
) -> tuple[POI, POIEvidence]:
    from agents.retrieval import _map_candidate_to_poi

    poi = _map_candidate_to_poi(c, city, region)
    status = c.status

    claim_needs_ver = any(cl.needs_verification for cl in c.claims)
    needs_ver = (
        (status in ("verify_required", "cached", "estimated"))
        or claim_needs_ver
        or poi.provenance.needs_verification
    )
    poi.provenance.needs_verification = needs_ver

    lic = next((cl.licence_id for cl in c.claims if cl.licence_id), None)
    attr = next(
        (cl.attribution_requirements for cl in c.claims if cl.attribution_requirements),
        None,
    )

    ev = POIEvidence(
        poi_id=c.place_id,
        status=status,
        last_verified=poi.provenance.last_verified,
        licence_id=lic,
        attribution=attr,
        needs_verification=needs_ver,
    )
    return poi, ev


def _normalized_query_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def _query_category_hint(query: str) -> TravelCategory | None:
    tokens = set(_normalized_query_text(query).split())
    if tokens.intersection({"restaurant", "cafe", "coffee", "food", "dining"}):
        return TravelCategory.DINING
    if tokens.intersection({"park", "garden", "gardens"}):
        return TravelCategory.NATURE
    if tokens.intersection({"museum", "gallery", "galleries"}):
        return TravelCategory.CULTURE
    if tokens.intersection({"palace", "tower", "monument", "temple", "landmark"}):
        return TravelCategory.LANDMARK
    return None


def _distance_km(region: Region | None, poi: POI) -> float:
    if region is None or poi.lat is None or poi.lon is None:
        return float("inf")
    radius_km = 6371.0
    lat1 = math.radians(region.centroid_lat)
    lon1 = math.radians(region.centroid_lon)
    lat2 = math.radians(poi.lat)
    lon2 = math.radians(poi.lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return radius_km * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))


class _Searchable(NamedTuple):
    """What matching and ranking need to know about one place, worked out once."""

    place_id: str
    text: str  # name, tags and description, one per line, ready for matching
    tags: tuple[str, ...]
    categories: frozenset[TravelCategory]
    name_norm: str
    source_penalty: int
    distance_km: float
    prominence: int
    source: PlaceCandidate | tuple[POI, POIEvidence]


def _from_poi(
    poi: POI,
    evidence: POIEvidence,
    region: Region | None,
    *,
    prominence: int = 0,
    source: PlaceCandidate | None = None,
) -> _Searchable:
    return _Searchable(
        place_id=poi.id,
        text="\n".join((poi.name, *poi.tags, poi.description)).casefold(),
        tags=tuple(sys.intern(tag) for tag in poi.tags),
        categories=frozenset(canonical_travel_category(tag) for tag in poi.tags),
        name_norm=_normalized_query_text(poi.name),
        source_penalty=0 if poi.provenance.source_type == "manual_curation" else 1,
        distance_km=_distance_km(region, poi),
        prominence=prominence,
        source=source or (poi, evidence),
    )


def _searchable(
    c: PlaceCandidate, city: str, region: Region | None, *, prominence: int
) -> _Searchable:
    poi, evidence = _map_candidate_to_poi_and_evidence(c, city, region)
    return _from_poi(poi, evidence, region, prominence=prominence, source=c)


def _result_parts(item: _Searchable, city: str, region: Region | None) -> tuple[POI, POIEvidence]:
    if isinstance(item.source, PlaceCandidate):
        return _map_candidate_to_poi_and_evidence(item.source, city, region)
    return item.source


_prepared: OrderedDict[tuple[object, ...], tuple[_Searchable, ...]] = OrderedDict()
_preparing = threading.Lock()


def _searchable_catalog(adapter: SnapshotPlaceAdapter, region: Region) -> tuple[_Searchable, ...]:
    """The catalog's places ready to search, kept for as many catalogs as the loader keeps."""
    key = (*snapshot_cache_key(adapter.catalog_path), region.catalog_id)
    with _preparing:  # the first search of a city prepares it; the others wait for that one
        if key not in _prepared:
            places = {
                c.place_id: _searchable(c, region.city_name, region, prominence=c.prominence or 0)
                for c in reversed(adapter._load())
            }
            _prepared[key] = tuple(places.values())
            while len(_prepared) > CACHE_MAX_ENTRIES:
                _prepared.popitem(last=False)
        _prepared.move_to_end(key)
        return _prepared[key]


def search_catalog_places(
    request: PlaceSearchRequest,
    kb: KnowledgeBase,
    catalogs_root: Path = Path("catalogs"),
    provider_adapter: PlaceProviderAdapter | None = None,
) -> PlaceSearchResponse:
    """Deterministically searches local active place catalogs and seeded knowledge base."""
    dest_iata = request.destination.strip().upper()
    region = get_region(dest_iata)
    city_name = region.city_name if region else dest_iata

    items: list[_Searchable] = []

    # 1. Load active snapshot catalog if present
    if region is not None:
        try:
            from agents.retrieval import default_catalog_root, places_for

            resolved_catalogs_root = (
                catalogs_root if catalogs_root.exists() else default_catalog_root()
            )
            catalog_path = (
                places_for(region)
                if region.on_request
                else active_catalog_path(resolved_catalogs_root, catalog_id=region.catalog_id)
            )
            if catalog_path and catalog_path.exists():
                items = list(_searchable_catalog(SnapshotPlaceAdapter(catalog_path), region))
        except Exception:
            items = []
    seen_ids = {item.place_id for item in items}

    diagnostics: list[PlaceProviderDiagnostic] = []

    # 2. Optionally supplement with extra provider adapter if supplied (e.g. Tripadvisor)
    if provider_adapter is not None:
        provider_id = _adapter_provider_id(provider_adapter)
        try:
            gw_req = GatewayPlaceSearchRequest(
                query=request.query,
                destination_area_id=city_name,
                max_results=request.limit,
                category_filters=sorted(provider_categories_for_filter(request.category)),
            )
            extra_candidates, partial = provider_adapter.search_places(gw_req)
            if partial is not None:
                diagnostics.append(
                    PlaceProviderDiagnostic(
                        provider_id=provider_id,
                        code=partial.stop_reason,
                        message=f"Provider returned partial results: {partial.stop_reason}",
                        fallback_used=True,
                        stop_reason=partial.stop_reason,
                    )
                )
            for c in extra_candidates:
                if c.place_id not in seen_ids:
                    items.append(_searchable(c, city_name, region, prominence=0))
                    seen_ids.add(c.place_id)
        except PlaceGatewayError as e:
            # Typed gateway failure: record safe diagnostic and fall back cleanly
            diagnostics.append(
                PlaceProviderDiagnostic(
                    provider_id=provider_id,
                    code=e.code,
                    message=e.message,
                    fallback_used=True,
                    stop_reason=e.code,
                )
            )
        except Exception:
            # Unexpected error: record safe diagnostic without leaking stack traces or secrets
            diagnostics.append(
                PlaceProviderDiagnostic(
                    provider_id=provider_id,
                    code="internal_error",
                    message="Provider search encountered an unexpected internal error",
                    fallback_used=True,
                    stop_reason="internal_error",
                )
            )

    # 3. Load seeded KB POIs
    for p in kb.pois(city_name):
        if p.id not in seen_ids:
            ev = POIEvidence(
                poi_id=p.id,
                status="live",
                last_verified=p.provenance.last_verified,
                needs_verification=p.provenance.needs_verification,
                licence_id="proprietary",
                attribution="Cardinerary Curated",
            )
            items.append(_from_poi(p, ev, region))
            seen_ids.add(p.id)

    # 4. Filter by category and query
    if request.category:
        wanted = request.category
        items = [i for i in items if any(category_matches_filter(t, wanted) for t in i.tags)]
    q = request.query.strip().casefold()
    if q:
        items = [i for i in items if q in i.text]

    # 5. Deterministic sorting
    q_norm = _normalized_query_text(q)
    hint = _query_category_hint(q)

    def _sort_key(item: _Searchable) -> tuple[int, int, int, int, int, float, str, str]:
        category_penalty = 0 if hint is None or hint in item.categories else 1
        plausible_bucket = 0 if not q_norm or item.distance_km <= 6.0 else 1
        if q_norm and item.name_norm == q_norm:
            name_score = 0
        elif q_norm and item.name_norm.startswith(q_norm):
            name_score = 1
        elif q_norm and q_norm in item.name_norm:
            name_score = 2
        else:
            name_score = 3
        return (
            category_penalty,
            item.source_penalty,
            plausible_bucket,
            name_score,
            -item.prominence,
            item.distance_km,
            item.name_norm,
            item.place_id,
        )

    sliced = [
        _result_parts(i, city_name, region)
        for i in heapq.nsmallest(request.limit, items, key=_sort_key)
    ]

    from agents.retrieval import area_display_name

    results = [
        PlaceSearchResult(
            poi_id=poi.id,
            name=poi.name,
            category=poi.tags[0] if poi.tags else "other",
            area=area_display_name(poi.area),
            lat=poi.lat,
            lon=poi.lon,
            price_minor=poi.price_minor,
            currency=poi.currency,
            evidence=ev,
        )
        for poi, ev in sliced
    ]

    return PlaceSearchResponse(results=results, diagnostics=diagnostics)
