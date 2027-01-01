"""One-shot live verification for Tripadvisor Terra agentic search (Request #1).

Refuses to run unless ``TRIPWISE_TRIPADVISOR_LIVE_ENABLED=1``, ``TRIPWISE_TRIPADVISOR_API_KEY``
is set, and ``TRIPWISE_TRIPADVISOR_KILL_SWITCH`` is off.

Looks up one catalog place (``sg-gardens-by-the-bay``) with ``limit=3``. Prints ONLY:
- HTTP status code
- Elapsed time in milliseconds
- Number of results
- Recursive field names and JSON value types (zero values printed!)
- Boolean indicating whether a result matched coordinates (<= 300 m) and name
- Shared ledger counts before and after

Never prints names, ratings, URLs, review text, headers, or the API key.
"""

from __future__ import annotations

import math
import re
import sys
import time
import unicodedata
from typing import Any

from gateway.places.adapters.tripadvisor.recommendations_transport import (
    RecommendationGeo,
    RecommendationSearchArea,
    RecommendationSearchRequest,
    TripadvisorRecommendationsTransport,
    open_shared_tripadvisor_ledger,
    tripadvisor_live_enabled,
)
from gateway.places.registry import PlaceGatewayError
from gateway.tripadvisor_http import HttpxTripadvisorClient

# Catalog POI: sg-gardens-by-the-bay (backend/core/seeds/pois.yaml)
POI_NAME = "Gardens by the Bay"
POI_LAT = 1.2816
POI_LON = 103.8636
RADIUS_METERS = 300.0
LIMIT = 3


def _normalize_name(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_ish = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = ascii_ish.lower()
    return re.sub(r"[^a-z0-9]+", " ", lowered).strip()


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _describe_shape(value: Any, *, depth: int = 0, max_depth: int = 6) -> Any:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if depth >= max_depth:
        return type(value).__name__
    if isinstance(value, list):
        if not value:
            return []
        return [_describe_shape(value[0], depth=depth + 1, max_depth=max_depth)]
    if isinstance(value, dict):
        return {
            str(k): _describe_shape(v, depth=depth + 1, max_depth=max_depth)
            for k, v in sorted(value.items())
        }
    return type(value).__name__


def _matches_target(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    loc = item.get("location")
    if not isinstance(loc, dict):
        return False
    coords = loc.get("coordinates")
    if not isinstance(coords, dict):
        return False
    lat = coords.get("latitude")
    lon = coords.get("longitude")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    if _haversine_meters(POI_LAT, POI_LON, float(lat), float(lon)) > RADIUS_METERS:
        return False
    target = _normalize_name(POI_NAME)
    names = loc.get("names")
    if not isinstance(names, list):
        return False
    for entry in names:
        if isinstance(entry, dict) and isinstance(entry.get("value"), str):
            cand = _normalize_name(entry["value"])
            if cand and (cand == target or target in cand or cand in target):
                return True
    return False


def main() -> int:
    if not tripadvisor_live_enabled():
        print(
            "Refused: set TRIPWISE_TRIPADVISOR_LIVE_ENABLED=1 and TRIPWISE_TRIPADVISOR_API_KEY "
            "(with kill switch off)."
        )
        return 2

    ledger = open_shared_tripadvisor_ledger()
    before = ledger.get_status()
    transport = TripadvisorRecommendationsTransport(
        ledger=ledger, http_client=HttpxTripadvisorClient()
    )
    request = RecommendationSearchRequest(
        query=POI_NAME,
        geo=RecommendationGeo(
            search_area=RecommendationSearchArea(
                centroid_latitude=POI_LAT,
                centroid_longitude=POI_LON,
                search_radius_meters=RADIUS_METERS,
            )
        ),
        limit=LIMIT,
    )

    started = time.monotonic()
    try:
        status, payload = transport.search_raw(request)
    except PlaceGatewayError as err:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        after = ledger.get_status()
        print(f"error_code: {err.code}")
        print(f"error_message: {err.message}")
        title, detail = transport.last_error_summary
        if title:
            print(f"error_title: {title}")
        if detail:
            print(f"error_detail: {detail}")
        print(f"elapsed_ms: {elapsed_ms}")
        print(f"ledger_before: {before}")
        print(f"ledger_after: {after}")
        return 1

    elapsed_ms = int((time.monotonic() - started) * 1000)
    after = ledger.get_status()
    results = payload.get("search_results")
    result_list = results if isinstance(results, list) else []
    any_match = any(_matches_target(item) for item in result_list)
    first_item_shape = _describe_shape(result_list[0]) if result_list else None
    top_shape = _describe_shape(payload)

    print(f"status_code: {status}")
    print(f"elapsed_ms: {elapsed_ms}")
    print(f"result_count: {len(result_list)}")
    print(f"matched_catalog_place: {any_match}")
    print(f"top_level_types: {top_shape}")
    print(f"first_result_types: {first_item_shape}")
    print(f"ledger_before: {before}")
    print(f"ledger_after: {after}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
