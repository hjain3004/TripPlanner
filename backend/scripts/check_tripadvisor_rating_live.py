"""First live run for standard Tripadvisor Terra endpoints (at most 2 lookups).

Runs the 4-step flow for catalog POI ``sg-gardens-by-the-bay``:
1. ``GET /api/catalog/locations/search?version=1`` (``size=1``)
2. Cache numeric Location ID only (or 30-day ``no_match``)
3. ``POST /api/allowlist?version=1`` (``operation_type="APPEND"`` ONLY)
4. ``GET /api/locations/{id}?version=1``

Prints ONLY status codes, elapsed ms, redacted error title/detail (max 200 chars), field names
and JSON types, match yes/no, presence booleans for rating/count/valid URL, numeric Location ID,
and ledger counts before/after. Prints NO names, ratings, review counts, URLs, or review text.
"""

from __future__ import annotations

import sys
import time
from typing import Any

from gateway.places.adapters.tripadvisor.location_id_store import (
    open_shared_tripadvisor_id_store,
    validate_location_id,
)
from gateway.places.adapters.tripadvisor.locations_transport import (
    TripadvisorLocationsTransport,
    extract_location_rating_fields,
    select_matching_catalog_item,
)
from gateway.places.adapters.tripadvisor.recommendations_transport import (
    open_shared_tripadvisor_ledger,
    tripadvisor_live_enabled,
)
from gateway.places.registry import PlaceGatewayError
from gateway.tripadvisor_http import HttpxTripadvisorClient

PLACE_ID = "sg-gardens-by-the-bay"
PLACE_NAME = "Gardens by the Bay"
CITY = "Singapore"
COUNTRY_CODE = "SG"
LAT = 1.2816
LON = 103.8636


def _describe_shape(value: Any, *, depth: int = 0, max_depth: int = 5) -> Any:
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


def _print_err(step: str, err: PlaceGatewayError, summary: tuple[str | None, str | None]) -> None:
    print(f"{step}.error_code: {err.code}")
    print(f"{step}.error_message: {err.message}")
    if summary[0]:
        print(f"{step}.error_title: {summary[0]}")
    if summary[1]:
        print(f"{step}.error_detail: {summary[1]}")


def main() -> int:
    if not tripadvisor_live_enabled():
        print("Refused: enable flag, API key, and kill switch off are all required.")
        return 2

    ledger = open_shared_tripadvisor_ledger()
    id_store = open_shared_tripadvisor_id_store()
    before = ledger.get_status()
    print(f"ledger_before: {before}")

    transport = TripadvisorLocationsTransport(
        ledger=ledger,
        id_store=id_store,
        http_client=HttpxTripadvisorClient(),
    )

    # Step 1: Catalog search (at most 1 lookup)
    cached = id_store.get(PLACE_ID)
    loc_id: int | None = None
    if cached is not None:
        print(f"cache_hit: {cached.status}")
        if cached.status == "no_match":
            print(f"ledger_after: {ledger.get_status()}")
            return 0
        loc_id = cached.location_id
    else:
        t0 = time.monotonic()
        try:
            cat_status, cat_payload = transport.catalog_search(
                query=PLACE_NAME, geo_name=CITY, country_code=COUNTRY_CODE
            )
        except PlaceGatewayError as err:
            _print_err("catalog", err, transport.last_error_summary)
            print(f"catalog.elapsed_ms: {int((time.monotonic() - t0) * 1000)}")
            print(f"ledger_after: {ledger.get_status()}")
            return 1
        cat_ms = int((time.monotonic() - t0) * 1000)
        raw_items = cat_payload.get("data")
        items = raw_items if isinstance(raw_items, list) else []
        print(f"catalog.status_code: {cat_status}")
        print(f"catalog.elapsed_ms: {cat_ms}")
        print(f"catalog.result_count: {len(items)}")
        print(f"catalog.top_types: {_describe_shape(cat_payload)}")
        if items:
            print(f"catalog.first_item_types: {_describe_shape(items[0])}")

        matched = select_matching_catalog_item(
            items, target_name=PLACE_NAME, target_lat=LAT, target_lon=LON
        )
        print(f"catalog.matched: {matched is not None}")
        if matched is None:
            id_store.put_no_match(PLACE_ID)
            print(f"ledger_after: {ledger.get_status()}")
            return 0
        try:
            loc_id = validate_location_id(matched.get("id"))
        except ValueError:
            id_store.put_no_match(PLACE_ID)
            print("catalog.valid_location_id: False")
            print(f"ledger_after: {ledger.get_status()}")
            return 0

        id_store.put_match(PLACE_ID, loc_id)
        print(f"cached_location_id: {loc_id}")

        # Step 3: Allowlist APPEND (0 lookups)
        t1 = time.monotonic()
        try:
            allow_status, allow_payload = transport.allowlist_append(loc_id)
            print(f"allowlist.status_code: {allow_status}")
            print(f"allowlist.elapsed_ms: {int((time.monotonic() - t1) * 1000)}")
            print(f"allowlist.top_types: {_describe_shape(allow_payload)}")
        except PlaceGatewayError as err:
            _print_err("allowlist", err, transport.last_error_summary)
            print(f"allowlist.elapsed_ms: {int((time.monotonic() - t1) * 1000)}")
            if err.code not in ("permission_denied", "no_results"):
                print(f"ledger_after: {ledger.get_status()}")
                return 1

    if loc_id is None:
        print(f"ledger_after: {ledger.get_status()}")
        return 0

    # Step 4: Location details (1 lookup)
    t2 = time.monotonic()
    try:
        det_status, det_payload = transport.get_location_details(loc_id)
    except PlaceGatewayError as err:
        _print_err("details", err, transport.last_error_summary)
        print(f"details.elapsed_ms: {int((time.monotonic() - t2) * 1000)}")
        print(f"ledger_after: {ledger.get_status()}")
        return 1
    det_ms = int((time.monotonic() - t2) * 1000)
    rating, count, ta_url = extract_location_rating_fields(det_payload)
    print(f"details.status_code: {det_status}")
    print(f"details.elapsed_ms: {det_ms}")
    print(f"details.top_types: {_describe_shape(det_payload)}")
    print(f"details.has_rating: {rating is not None}")
    print(f"details.has_review_count: {count is not None}")
    print(f"details.has_valid_tripadvisor_url: {ta_url is not None}")

    after = ledger.get_status()
    print(f"ledger_after: {after}")
    print(f"lookups_used: {after['consumed'] - before['consumed']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
