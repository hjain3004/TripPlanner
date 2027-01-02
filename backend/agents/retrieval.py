from __future__ import annotations

import logging
import math
import string
from collections import Counter, deque
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from agents.models import RetrievalContext, TripSpec
from core.db import KnowledgeBase
from core.itinerary.compose import haversine_km
from core.models import POI, Area, Provenance
from core.travel_taxonomy import (
    TravelCategory,
    canonical_overlap,
    canonical_travel_category,
    normalize_taxonomy_token,
)
from gateway.catalog.prominence import normalize_name
from gateway.catalog.regions import Region
from gateway.places.contracts import PlaceCandidate
from gateway.untrusted import remove_instructions

logger = logging.getLogger(__name__)

CITY_BY_IATA = {"SIN": "Singapore"}


def default_catalog_root() -> Path:
    root = Path("catalogs")
    if root.exists():
        return root
    return Path(__file__).resolve().parent.parent / "catalogs"


_GEO_CELL = "geo-cell:"
_MAX_PER_AREA = 3
_TYPICAL_VISIT_MIN = {
    "attraction": 60,
    "museum": 120,
    "park": 90,
    "restaurant": 75,
    "food_court": 60,
    "cafe": 45,
}


def destinations_with_places(kb: KnowledgeBase) -> list[str]:
    """Prepared cities whose place list is on this computer. Any other place is fetched."""
    from gateway.catalog.activate import active_catalog_summary
    from gateway.catalog.regions import listed_regions

    root = default_catalog_root()
    return [
        region.label
        for region in listed_regions().values()
        if kb.pois(region.city_name)
        or active_catalog_summary(root, catalog_id=region.catalog_id) is not None
    ]


def saved_places(region: Region) -> Path | None:
    """The place list on this computer for a region, without asking anybody for it."""
    from gateway.catalog.activate import active_catalog_path
    from gateway.live_places import places_root

    root = places_root() if region.on_request else default_catalog_root()
    try:
        return active_catalog_path(root, catalog_id=region.catalog_id)
    except FileNotFoundError:
        return None


def places_for(region: Region) -> Path | None:
    """The place list for a region, fetched now if this is the first trip there."""
    from gateway.live_places import PlacesUnavailable, ensure_places

    saved = saved_places(region)
    if saved is not None:
        return saved
    try:
        return ensure_places(region)
    except PlacesUnavailable as exc:
        logger.warning("no places for %s: %s", region.catalog_id, exc)
        return None


def geo_cell_area_id(
    region: Region, lat: float | None, lon: float | None, area_name: str | None = None
) -> str:
    """`geo-cell:lon:covent_garden` when the catalog names the neighbourhood, else a grid cell."""
    if area_name:
        slug = "_".join(area_name.casefold().split())
        return f"{_GEO_CELL}{region.iata.casefold()}:{slug}"
    if lat is None or lon is None:
        return "Unknown"
    lat_cell = math.floor(lat * 10.0) / 10.0
    lon_cell = math.floor(lon * 10.0) / 10.0
    return f"geo-cell:{region.iata.casefold()}:{lat_cell:.1f}:{lon_cell:.1f}"


def area_display_name(area_id: str) -> str:
    """The name to show a traveler for any area id, seeded or from a catalog."""
    if not area_id.startswith(_GEO_CELL):
        return area_id.replace("_", " ").title()
    iata, _, cell = area_id.removeprefix(_GEO_CELL).partition(":")
    if ":" in cell:
        return f"Elsewhere in {resolve_destination_city(iata.upper())}"
    return string.capwords(cell.replace("_", " "))


def resolve_destination_city(destination_iata: str) -> str:
    from gateway.catalog.regions import get_region

    region = get_region(destination_iata)
    if region:
        return region.city_name
    return CITY_BY_IATA.get(destination_iata, destination_iata)


def _map_candidate_to_poi(c: PlaceCandidate, city: str, region: Region | None = None) -> POI:
    name = next((cl.value for cl in c.claims if cl.field == "name"), "Unknown")
    cat = next((cl.value for cl in c.claims if cl.field == "category"), "other")
    coords = next((cl.value for cl in c.claims if cl.field == "coordinates"), None)

    lat = coords["lat"] if isinstance(coords, dict) and "lat" in coords else None
    lon = coords["lon"] if isinstance(coords, dict) and "lon" in coords else None

    desc = next((cl.value for cl in c.claims if cl.field == "description"), "")

    hours_str = next((cl.value for cl in c.claims if cl.field == "opening_hours"), None)
    # Unknown hours never become open. A venue whose hours cannot be parsed is verify_required
    needs_verification_override = False
    regular_hours = {}
    if hours_str == "24/7":
        regular_hours = {i: ["00:00-23:59"] for i in range(7)}
    elif hours_str:
        needs_verification_override = True
    else:
        needs_verification_override = True

    from datetime import datetime

    from core.models import Provenance, TimezoneAwareHours

    claim_dt = next((cl.last_verified for cl in c.claims if cl.last_verified), None)
    if isinstance(claim_dt, datetime):
        last_ver_date = claim_dt.date()
    elif isinstance(claim_dt, date):
        last_ver_date = claim_dt
    else:
        last_ver_date = date(2026, 8, 17)

    src_url = next((cl.source_url for cl in c.claims if cl.source_url), "")
    verified_by = next((cl.verified_by for cl in c.claims if cl.verified_by), "UNVERIFIED")
    claim_needs_ver = any(cl.needs_verification for cl in c.claims)
    needs_ver = (
        (c.status in ("verify_required", "cached", "estimated"))
        or needs_verification_override
        or claim_needs_ver
    )

    area = geo_cell_area_id(region, lat, lon, c.area_name) if region else "Unknown"

    poi = POI(
        id=c.place_id,
        city=city,
        name=str(name),
        tags=[str(cat), *c.tags],
        typical_duration_min=_TYPICAL_VISIT_MIN.get(str(cat), 90),
        price_minor=0,
        currency=region.currency if region else "INR",
        lat=lat,
        lon=lon,
        area=area,
        open_hours=TimezoneAwareHours(
            timezone=region.timezone if region else "UTC",
            regular_hours=regular_hours,
            closed_dates=[],
        ),
        booking_channel="pos_abroad",
        description=str(desc),
        provenance=Provenance(
            source_url=src_url,
            source_type="manual_curation" if c.status == "live" else "crawl_draft",
            last_verified=last_ver_date,
            verified_by=verified_by,
            needs_verification=needs_ver,
            confidence=0.85 if c.status == "live" else 0.5,
        ),
    )
    return poi


def _geo_cell_area(area_id: str, city: str, tags: list[str], places: int) -> Area:
    return Area(
        id=area_id,
        city=city,
        name=area_display_name(area_id),
        good_for_tags=sorted(set(tags)),
        # More of the suggested places here means less travel from a hotel here.
        centrality_score=0.4
        if ":" in area_id.removeprefix(_GEO_CELL).partition(":")[2]
        else 0.5
        + min(places, 9) * 0.05,
        provenance=Provenance(
            source_url=None,
            source_type="crawl_draft",
            last_verified=date(2026, 8, 18),
            verified_by="deterministic_geo_cell",
            needs_verification=True,
            confidence=0.4,
            notes="Named after how nearby places describe themselves; not an official boundary.",
        ),
    )


def get_catalog_poi(poi_id: str, destination_iata: str) -> POI | None:

    from gateway.catalog.regions import get_region

    region = get_region(destination_iata)
    if region is None:
        return None
    try:
        catalog = saved_places(region)
        if catalog and catalog.exists():
            from gateway.places.adapters.snapshot import SnapshotPlaceAdapter

            adapter = SnapshotPlaceAdapter(catalog)
            for c in adapter._load():
                if c.place_id == poi_id:
                    return _map_candidate_to_poi(c, region.city_name, region)
    except FileNotFoundError:
        pass
    return None


def table_cell(text: str) -> str:
    """Outside text as one cell of a prompt table: it cannot start a column or a row."""
    return remove_instructions(text).replace("|", "/")


def _poi_row(poi: POI) -> str:
    tags = ",".join(sorted(poi.tags))
    status = "verify_required" if poi.provenance.needs_verification else "live"
    trust_status = (
        f"status:{status}|"
        f"verified:{poi.provenance.verified_by}|"
        f"needs_verification:{poi.provenance.needs_verification}|"
        f"last_verified:{poi.provenance.last_verified.isoformat()}|"
        f"confidence:{poi.provenance.confidence}"
    )
    return (
        f"{poi.id} | {table_cell(poi.name)} | {table_cell(poi.area)} | {table_cell(tags)} | "
        f"{poi.price_minor} {poi.currency} minor | {poi.typical_duration_min} min | "
        f"{poi.open_hours} | {trust_status}"
    )


def _area_row(area: Area) -> str:
    tags = ",".join(sorted(area.good_for_tags))
    return f"{area.id} | {area.name} | {tags} | centrality {area.centrality_score}"


def _claim_value(c: PlaceCandidate, field: str) -> Any:
    return next((claim.value for claim in c.claims if claim.field == field), None)


def _point(c: PlaceCandidate) -> tuple[float, float] | None:
    value = _claim_value(c, "coordinates")
    if not isinstance(value, dict):
        return None
    lat, lon = value.get("lat"), value.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return None
    return float(lat), float(lon)


def _shortlist(
    candidates: list[PlaceCandidate], interests: list[str], limit: int, region: Region | None
) -> list[PlaceCandidate]:
    """The best-known places of each category, spread over the city, best first.

    `limit` per category is enough for any mix `_mix` can ask for.
    """
    from gateway.catalog.quality import SUPPORTED_CATEGORIES

    ranked = [c for c in candidates if c.prominence]
    if not ranked:  # a catalog built without prominence: nearest to the centre, as before
        origin = (region.centroid_lat, region.centroid_lon) if region else (0.0, 0.0)

        def distance(c: PlaceCandidate) -> float:
            point = _point(c)
            if point is None:
                return float("inf")
            return (point[0] - origin[0]) ** 2 + (point[1] - origin[1]) ** 2

        ranked = sorted(candidates, key=lambda c: (distance(c), c.place_id))
    else:
        ranked.sort(key=lambda c: (-(c.prominence or 0), c.place_id))

    # Places tagged with a named interest (art, kids) get their own allowance, so that the city's
    # best-known museums cannot crowd out its best-known art museums.
    named = {normalize_taxonomy_token(value) for value in interests}
    chosen: list[PlaceCandidate] = []
    per_category: Counter[tuple[str, bool]] = Counter()
    per_area: Counter[tuple[str, bool, str]] = Counter()
    for c in ranked:
        category = str(_claim_value(c, "category"))
        group = (category, bool(named.intersection(c.tags)))
        if category not in SUPPORTED_CATEGORIES or per_category[group] >= limit:
            continue
        if c.area_name and per_area[(*group, c.area_name)] >= _MAX_PER_AREA:
            continue
        per_category[group] += 1
        per_area[(*group, c.area_name or "")] += 1
        chosen.append(c)
    return chosen


def _is_seeded(c: PlaceCandidate, seeds: list[POI]) -> bool:
    """The catalog's entry for a place we already describe ourselves."""
    name, point = normalize_name(str(_claim_value(c, "name") or "")), _point(c)
    for seed in seeds:
        if seed.lat is None or seed.lon is None or point is None:
            continue
        if haversine_km(seed.lat, seed.lon, *point) < 1.0:
            words = set(normalize_name(seed.name).split())
            if words <= set(name.split()) or set(name.split()) <= words:
                return True
    return False


def _mix(pois: list[POI], interests: list[str]) -> list[POI]:
    """Order places (each group already best first) so that the list opens with the strongest.

    Every second place matches the traveler's interests, taking turns between them; the others are
    the best of the remaining categories. Without interests the categories simply take turns.
    """
    sights = [TravelCategory.LANDMARK, TravelCategory.CULTURE, TravelCategory.NATURE]
    wanted: list[deque[POI]] = []
    left = list(pois)
    for interest in dict.fromkeys(interests):
        matching = [poi for poi in left if canonical_overlap(poi.tags, [interest])]
        if matching:
            wanted.append(deque(matching))
            left = [poi for poi in left if poi not in matching]
    others: list[deque[POI]] = []
    for category in [*sights, TravelCategory.DINING]:
        group = [p for p in left if category in {canonical_travel_category(t) for t in p.tags}]
        others.append(deque(group))
        left = [poi for poi in left if poi not in group]
    others.append(deque(left))

    def take(groups: list[deque[POI]]) -> Iterator[POI]:
        while any(groups):
            for group in groups:
                if group:
                    yield group.popleft()

    first, second = take(wanted), take(others)
    result: list[POI] = []
    while len(result) < len(pois):
        for source in (first, second):
            poi = next(source, None)
            if poi is not None:
                result.append(poi)
    return result


def retrieve_candidates(
    spec: TripSpec, kb: KnowledgeBase, limit: int = 40, catalog: Path | None = None
) -> RetrievalContext:
    from gateway.catalog.regions import get_region

    region = get_region(spec.destination_city)

    if catalog is None and region is not None:
        catalog = places_for(region)

    city = resolve_destination_city(spec.destination_city)
    pois = kb.pois(city)

    poi_provenance = []

    if catalog and catalog.exists():
        from core.trip_models import POIEvidence
        from gateway.places.adapters.snapshot import (
            _RANKED_CACHE,
            SnapshotPlaceAdapter,
            snapshot_cache_key,
        )

        adapter = SnapshotPlaceAdapter(catalog)
        rank_key = (snapshot_cache_key(catalog), tuple(spec.interests), limit)
        cached = _RANKED_CACHE.get(rank_key)
        if cached is None:
            cached = tuple(_shortlist(adapter._load(), spec.interests, limit, region))
            _RANKED_CACHE[rank_key] = cached
            while len(_RANKED_CACHE) > 8:
                _RANKED_CACHE.popitem(last=False)
        _RANKED_CACHE.move_to_end(rank_key)
        candidates = [c for c in cached if not _is_seeded(c, kb.pois(city))]

        for c in candidates:
            poi = _map_candidate_to_poi(c, city, region)
            pois.append(poi)

            status = c.status
            candidate_needs_verification = status in (
                "verify_required",
                "cached",
                "estimated",
            )
            if candidate_needs_verification:
                poi.provenance.needs_verification = True

            lic = next((cl.licence_id for cl in c.claims if cl.licence_id), None)
            attr = next(
                (cl.attribution_requirements for cl in c.claims if cl.attribution_requirements),
                None,
            )

            ev = POIEvidence(
                poi_id=c.place_id,
                status=status,
                last_verified=date(2026, 1, 1),
                licence_id=lic,
                attribution=attr,
                needs_verification=candidate_needs_verification,
            )
            poi_provenance.append(ev)

    # Also create provenance for seeded POIs
    from core.trip_models import POIEvidence

    for p in kb.pois(city):
        poi_provenance.append(
            POIEvidence(
                poi_id=p.id,
                status="live",
                last_verified=p.provenance.last_verified,
                needs_verification=p.provenance.needs_verification,
                licence_id="proprietary",
                attribution="Cardinerary Curated",
            )
        )

    sorted_pois = _mix(pois, spec.interests)[:limit]

    areas = sorted(kb.areas(city), key=lambda area: area.id)
    if not areas and sorted_pois:
        by_area: dict[str, list[str]] = {}
        for poi in sorted_pois:
            if poi.area == "Unknown":
                continue
            by_area.setdefault(poi.area, []).extend(poi.tags)
        places = Counter(poi.area for poi in sorted_pois)
        areas = [
            _geo_cell_area(area_id, city, tags, places[area_id])
            for area_id, tags in sorted(by_area.items())
        ]
    return RetrievalContext(
        pois=sorted_pois,
        areas=areas,
        poi_rows=[_poi_row(poi) for poi in sorted_pois],
        area_rows=[_area_row(area) for area in areas],
        poi_provenance=poi_provenance,
    )
