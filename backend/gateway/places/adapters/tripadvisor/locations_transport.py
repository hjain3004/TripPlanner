"""Standard Tripadvisor Terra REST transport for the "Tripadvisor rating" button.

Uses only these three fixed HTTPS paths on ``terra.tripadvisor.com``:
1. ``GET  /api/catalog/locations/search?version=1`` (billed per result returned; ``size=1``)
2. ``POST /api/allowlist?version=1``                (not billed; ``operation_type="APPEND"`` ONLY)
3. ``GET  /api/locations/{id}?version=1``           (billed 1 lookup)

Safety rules:
- Fixed host and fixed allowlist of those three paths; HTTPS only; no redirects; no retries.
- Streamed response limit of 512 KB, 20 s timeout.
- Key sent only in ``X-API-Key`` header and redacted from every error.
- Every switch (enable flag, key present, kill switch off) checked before every call.
- Location IDs validated as positive whole numbers before entering any URL path.
- ``ALLOWLIST`` body is fixed to ``operation_type="APPEND"`` — OVERWRITE/DELETE cannot be sent.
- Persistent on-disk ``TripadvisorEntityLedger(is_billable=True)`` reserves 1 before each billed
  call; ``sqlite3.OperationalError`` during settlement returns a typed error and leaves the lookup
  reserved so counts stay conservative.
- Only ``https://`` links on ``tripadvisor.com`` or a subdomain of it are accepted.
- Per-``place_id`` locking ensures concurrent presses for the same uncached place send one catalog
  search, not two.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
import unicodedata
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from gateway.places.adapters.tripadvisor.budget import (
    TripadvisorBudgetExhaustedError,
    TripadvisorEntityLedger,
)
from gateway.places.adapters.tripadvisor.location_id_store import (
    TripadvisorLocationIdStore,
    validate_location_id,
)
from gateway.places.adapters.tripadvisor.recommendations_transport import (
    ALLOWED_HOST,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RESPONSE_BYTES,
    _error_for_status,
    _is_truthy,
    _scrub,
)
from gateway.places.registry import PlaceGatewayError

TERRA_BASE_URL = f"https://{ALLOWED_HOST}"
CATALOG_SEARCH_PATH = "/api/catalog/locations/search"
ALLOWLIST_PATH = "/api/allowlist"
LOCATION_DETAILS_PREFIX = "/api/locations/"
MATCH_RADIUS_METERS = 300.0


def normalize_place_name(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped.lower()).strip()


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_m = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2.0 * earth_radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def is_valid_tripadvisor_url(raw: object) -> bool:
    """True only for ``https://`` URLs whose host is ``tripadvisor.com`` or a subdomain of it."""
    if not isinstance(raw, str):
        return False
    url = raw.strip()
    if not url or any(ch.isspace() or ch == "\\" for ch in url):
        return False
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    return host == "tripadvisor.com" or host.endswith(".tripadvisor.com")


def _extract_names(item: Mapping[str, Any]) -> list[str]:
    names = item.get("names")
    out: list[str] = []
    if isinstance(names, list):
        for entry in names:
            if isinstance(entry, dict) and isinstance(entry.get("value"), str):
                out.append(entry["value"])
    elif isinstance(names, dict):
        for key in ("name", "localized_name"):
            val = names.get(key)
            if isinstance(val, str):
                out.append(val)
    return out


def _extract_coords(item: Mapping[str, Any]) -> tuple[float, float] | None:
    coords = item.get("coordinates")
    if not isinstance(coords, dict):
        return None
    lat = coords.get("latitude")
    lon = coords.get("longitude")
    if (
        isinstance(lat, bool)
        or isinstance(lon, bool)
        or not isinstance(lat, (int, float))
        or not isinstance(lon, (int, float))
    ):
        return None
    return (float(lat), float(lon))


def _match_score(
    item: Mapping[str, Any],
    *,
    target_name: str,
    target_lat: float,
    target_lon: float,
    max_distance_m: float = MATCH_RADIUS_METERS,
) -> tuple[int, float] | None:
    """Return ``(name_rank, distance_m)`` if within 300 m and name matches, else ``None``.

    ``name_rank``: 0 = exact normalized match, 1 = substring match. Lower is better.
    """
    coords = _extract_coords(item)
    if coords is None:
        return None
    distance = haversine_meters(target_lat, target_lon, coords[0], coords[1])
    if distance > max_distance_m:
        return None
    norm_target = normalize_place_name(target_name)
    if not norm_target:
        return None
    best_rank: int | None = None
    for raw_name in _extract_names(item):
        norm_cand = normalize_place_name(raw_name)
        if not norm_cand:
            continue
        if norm_cand == norm_target:
            best_rank = 0
            break
        if norm_target in norm_cand or norm_cand in norm_target:
            best_rank = 1 if best_rank is None else min(best_rank, 1)
    if best_rank is None:
        return None
    return (best_rank, distance)


def _unwrap_catalog_item(entry: Mapping[str, Any]) -> Mapping[str, Any]:
    nested = entry.get("location")
    if isinstance(nested, Mapping):
        return nested
    return entry


def select_matching_catalog_item(
    items: list[Any],
    *,
    target_name: str,
    target_lat: float,
    target_lon: float,
    max_distance_m: float = MATCH_RADIUS_METERS,
) -> dict[str, Any] | None:
    """Select the single best matching catalog item (unwrapped), or ``None`` if absent or tied."""
    scored: list[tuple[tuple[int, float], dict[str, Any]]] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        unwrapped = _unwrap_catalog_item(entry)
        score = _match_score(
            unwrapped,
            target_name=target_name,
            target_lat=target_lat,
            target_lon=target_lon,
            max_distance_m=max_distance_m,
        )
        if score is not None:
            scored.append((score, dict(unwrapped)))
    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0])
    if len(scored) >= 2 and scored[0][0] == scored[1][0]:
        return None  # two equal matches -> not_found
    return scored[0][1]


def extract_location_rating_fields(
    payload: Mapping[str, Any],
) -> tuple[float | None, int | None, str | None]:
    """Extract ``(rating, review_count, valid_tripadvisor_url)`` without inventing missing zeros."""
    rating: float | None = None
    count: int | None = None
    traveler_ratings = payload.get("traveler_ratings")
    if isinstance(traveler_ratings, dict):
        overall = traveler_ratings.get("overall")
        if isinstance(overall, dict):
            raw_rating = overall.get("rating")
            raw_count = overall.get("count")
            if isinstance(raw_rating, (int, float)) and not isinstance(raw_rating, bool):
                rating = float(raw_rating)
            if isinstance(raw_count, int) and not isinstance(raw_count, bool):
                count = raw_count

    ta_url: str | None = None
    urls = payload.get("urls")
    if isinstance(urls, dict):
        ta_block = urls.get("tripadvisor")
        if isinstance(ta_block, dict):
            candidate = ta_block.get("main")
            if is_valid_tripadvisor_url(candidate):
                ta_url = str(candidate).strip()
        elif isinstance(ta_block, str) and is_valid_tripadvisor_url(ta_block):
            ta_url = ta_block.strip()

    return (rating, count, ta_url)


@dataclass(frozen=True)
class PlaceRatingLookupResult:
    status: Literal["found", "not_found"]
    rating: float | None = None
    review_count: int | None = None
    tripadvisor_url: str | None = None
    location_id: int | None = None
    catalog_called: bool = False
    allowlist_called: bool = False
    details_called: bool = False


class TripadvisorLocationsTransport:
    """Bounded REST transport for Tripadvisor catalog search, allowlist APPEND, and details."""

    def __init__(
        self,
        *,
        ledger: TripadvisorEntityLedger,
        id_store: TripadvisorLocationIdStore | None = None,
        api_key: str | None = None,
        live_enabled: bool | None = None,
        kill_switch: bool | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        if not isinstance(ledger, TripadvisorEntityLedger):
            raise ValueError("TripadvisorLocationsTransport requires TripadvisorEntityLedger")
        if not ledger.is_billable or ledger.is_in_memory or ledger.db_path == ":memory:":
            raise ValueError(
                "TripadvisorLocationsTransport requires a persistent on-disk "
                "ledger with is_billable=True"
            )
        source = os.environ if env is None else env
        self._ledger = ledger
        self._id_store = id_store
        self._api_key = (
            api_key
            if api_key is not None
            else source.get("TRIPWISE_TRIPADVISOR_API_KEY", "").strip()
        )
        self._live_enabled = (
            live_enabled
            if live_enabled is not None
            else _is_truthy(source, "TRIPWISE_TRIPADVISOR_LIVE_ENABLED")
        )
        self._kill_switch = (
            kill_switch
            if kill_switch is not None
            else _is_truthy(source, "TRIPWISE_TRIPADVISOR_KILL_SWITCH")
        )
        self._timeout_seconds = timeout_seconds
        self._client = client
        self._place_locks_guard = threading.Lock()
        self._place_locks: dict[str, threading.Lock] = {}
        self.last_error_summary: tuple[str | None, str | None] = (None, None)

    def _lock_for_place(self, place_id: str) -> threading.Lock:
        with self._place_locks_guard:
            lock = self._place_locks.get(place_id)
            if lock is None:
                lock = threading.Lock()
                self._place_locks[place_id] = lock
            return lock

    def _check_switches(self) -> None:
        if self._kill_switch:
            raise PlaceGatewayError(
                "permission_denied", "Tripadvisor live search is stopped by the kill switch."
            )
        if not self._live_enabled:
            raise PlaceGatewayError(
                "permission_denied", "Tripadvisor live search is switched off."
            )
        if not self._api_key:
            raise PlaceGatewayError(
                "authentication_failed", "TRIPWISE_TRIPADVISOR_API_KEY is not set."
            )

    def _assert_allowed_url(self, url: httpx.URL) -> None:
        if url.scheme != "https" or url.host != ALLOWED_HOST:
            raise ValueError("Tripadvisor URL must be HTTPS on terra.tripadvisor.com")
        path = url.path
        if path in (CATALOG_SEARCH_PATH, ALLOWLIST_PATH):
            return
        if path.startswith(LOCATION_DETAILS_PREFIX):
            suffix = path[len(LOCATION_DETAILS_PREFIX) :]
            if suffix.isascii() and suffix.isdigit() and int(suffix) > 0:
                return
        raise ValueError(f"Tripadvisor path is not on the fixed allowlist: {path}")

    def _read_bounded_body(self, response: httpx.Response) -> bytes:
        chunks: list[bytes] = []
        total = 0
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                raise PlaceGatewayError(
                    "invalid_response",
                    f"Tripadvisor response exceeded {MAX_RESPONSE_BYTES} bytes.",
                )
            chunks.append(chunk)
        return b"".join(chunks)

    def _capture_error_summary(self, raw_bytes: bytes) -> tuple[str | None, str | None]:
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return (None, None)
        if not isinstance(parsed, dict):
            return (None, None)
        raw_title = parsed.get("title")
        raw_detail = (
            parsed.get("detail") if parsed.get("detail") is not None else parsed.get("message")
        )
        title = _scrub(str(raw_title), self._api_key)[:200] if isinstance(raw_title, str) else None
        detail = (
            _scrub(str(raw_detail), self._api_key)[:200] if isinstance(raw_detail, str) else None
        )
        return (title, detail)

    def _safe_settle_ambiguous(self, call_id: str) -> None:
        try:
            self._ledger.settle_ambiguous_failure(call_id)
        except sqlite3.OperationalError:
            pass

    def _safe_release(self, call_id: str) -> None:
        try:
            self._ledger.release(call_id)
        except sqlite3.OperationalError:
            pass

    def _safe_reconcile(self, call_id: str, actual_entities: int) -> None:
        try:
            self._ledger.reconcile(call_id=call_id, actual_entities=actual_entities)
        except TripadvisorBudgetExhaustedError:
            raise PlaceGatewayError(
                "budget_exhausted", "Tripadvisor lifetime lookup limit reached."
            ) from None
        except sqlite3.OperationalError:
            raise PlaceGatewayError(
                "provider_unavailable", "Tripadvisor lookup ledger is busy."
            ) from None

    def _dispatch(
        self,
        method: Literal["GET", "POST"],
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        billable: bool,
    ) -> tuple[int, dict[str, Any], str | None]:
        """Send one bounded request. Returns ``(status, json_obj, call_id_if_reserved)``."""
        self._check_switches()
        self.last_error_summary = (None, None)
        full_url = httpx.URL(f"{TERRA_BASE_URL}{path}", params=params)
        self._assert_allowed_url(full_url)

        call_id: str | None = None
        if billable:
            call_id = f"loc_{uuid.uuid4().hex[:16]}"
            try:
                reserved = self._ledger.reserve(1, call_id=call_id)
            except sqlite3.OperationalError:
                raise PlaceGatewayError(
                    "provider_unavailable", "Tripadvisor lookup ledger is busy."
                ) from None
            if not reserved:
                raise PlaceGatewayError(
                    "budget_exhausted", "Tripadvisor lifetime lookup limit reached."
                )

        headers = {
            "X-API-Key": self._api_key,
            "Accept": "application/json",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"

        timeout = httpx.Timeout(self._timeout_seconds)
        owns_client = self._client is None
        client = (
            self._client
            if self._client is not None
            else httpx.Client(follow_redirects=False, timeout=timeout)
        )

        settled = False
        try:
            with client.stream(
                method,
                full_url,
                headers=headers,
                json=json_body,
                follow_redirects=False,
                timeout=timeout,
            ) as response:
                status = response.status_code

                if 300 <= status < 400:
                    if call_id is not None:
                        self._safe_settle_ambiguous(call_id)
                    settled = True
                    raise PlaceGatewayError(
                        "invalid_response",
                        f"Tripadvisor returned unexpected redirect status {status}.",
                    )

                if status >= 400:
                    try:
                        err_body = self._read_bounded_body(response)
                    except PlaceGatewayError:
                        err_body = b""
                    self.last_error_summary = self._capture_error_summary(err_body)
                    if call_id is not None:
                        self._safe_release(call_id)
                    settled = True
                    raise _error_for_status(status)

                if status not in (200, 201, 204):
                    if call_id is not None:
                        self._safe_settle_ambiguous(call_id)
                    settled = True
                    raise PlaceGatewayError(
                        "invalid_response",
                        f"Tripadvisor returned unexpected status {status}.",
                    )

                raw_bytes = b"" if status == 204 else self._read_bounded_body(response)
        except PlaceGatewayError as err:
            if not settled and call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(err.code, _scrub(err.message, self._api_key)) from None
        except httpx.TimeoutException as exc:
            if not settled and call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "timeout", _scrub(f"Tripadvisor request timed out: {exc}", self._api_key)
            ) from None
        except httpx.RequestError as exc:
            if not settled and call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "provider_unavailable",
                _scrub(f"Tripadvisor request failed: {type(exc).__name__}", self._api_key),
            ) from None
        finally:
            if owns_client:
                client.close()

        if status == 204 or not raw_bytes:
            return status, {}, call_id

        try:
            decoded = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response", "Tripadvisor returned unreadable JSON."
            ) from None

        if not isinstance(decoded, dict):
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response", "Tripadvisor response was not a JSON object."
            )

        return status, decoded, call_id

    def catalog_search(
        self,
        *,
        query: str,
        geo_name: str | None = None,
        country_code: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Call ``GET /api/catalog/locations/search?version=1`` with ``size=1``."""
        params: dict[str, str] = {
            "version": "1",
            "query": query.strip(),
            "size": "1",
        }
        if geo_name and geo_name.strip():
            params["geo_name"] = geo_name.strip()
        if country_code and country_code.strip():
            params["country_code"] = country_code.strip().upper()

        status, decoded, call_id = self._dispatch(
            "GET", CATALOG_SEARCH_PATH, params=params, billable=True
        )
        raw_data = decoded.get("data")
        actual = 1 if isinstance(raw_data, list) and len(raw_data) > 0 else 0
        if call_id is not None:
            if actual == 0:
                self._safe_release(call_id)
            else:
                self._safe_reconcile(call_id, actual_entities=1)
        return status, decoded

    def allowlist_append(self, location_id: int | str) -> tuple[int, dict[str, Any]]:
        """Call ``POST /api/allowlist?version=1`` strictly with ``operation_type="APPEND"``."""
        validated = validate_location_id(location_id)
        body: dict[str, Any] = {
            "operation_type": "APPEND",
            "allowlist": [validated],
        }
        status, decoded, _call_id = self._dispatch(
            "POST",
            ALLOWLIST_PATH,
            params={"version": "1"},
            json_body=body,
            billable=False,
        )
        return status, decoded

    def get_location_details(self, location_id: int | str) -> tuple[int, dict[str, Any]]:
        """Call ``GET /api/locations/{id}?version=1`` (billed 1 lookup)."""
        validated = validate_location_id(location_id)
        path = f"{LOCATION_DETAILS_PREFIX}{validated}"
        status, decoded, call_id = self._dispatch(
            "GET", path, params={"version": "1"}, billable=True
        )
        if call_id is not None:
            self._safe_reconcile(call_id, actual_entities=1)
        return status, decoded

    def lookup_place_rating(
        self,
        *,
        place_id: str,
        place_name: str,
        city: str,
        country_code: str,
        lat: float,
        lon: float,
    ) -> PlaceRatingLookupResult:
        """Run the 4-step rating lookup, caching only the numeric Location ID (or 30-day miss)."""
        if self._id_store is None:
            raise ValueError("lookup_place_rating requires an id_store")

        self._check_switches()
        catalog_called = False
        allowlist_called = False
        location_id: int | None = None

        cached = self._id_store.get(place_id)
        if cached is not None:
            if cached.status == "no_match":
                return PlaceRatingLookupResult(status="not_found")
            location_id = cached.location_id
        else:
            lock = self._lock_for_place(place_id)
            with lock:
                # Re-check after acquiring the lock so two concurrent callers search only once.
                cached = self._id_store.get(place_id)
                if cached is not None:
                    if cached.status == "no_match":
                        return PlaceRatingLookupResult(status="not_found")
                    location_id = cached.location_id
                else:
                    catalog_called = True
                    _cat_status, cat_payload = self.catalog_search(
                        query=place_name,
                        geo_name=city,
                        country_code=country_code,
                    )
                    raw_items = cat_payload.get("data")
                    items = raw_items if isinstance(raw_items, list) else []
                    matched = select_matching_catalog_item(
                        items,
                        target_name=place_name,
                        target_lat=lat,
                        target_lon=lon,
                    )
                    if matched is None:
                        self._id_store.put_no_match(place_id)
                        return PlaceRatingLookupResult(
                            status="not_found", catalog_called=True
                        )
                    try:
                        location_id = validate_location_id(matched.get("id"))
                    except ValueError:
                        self._id_store.put_no_match(place_id)
                        return PlaceRatingLookupResult(
                            status="not_found", catalog_called=True
                        )
                    self._id_store.put_match(place_id, location_id)

                    allowlist_called = True
                    try:
                        self.allowlist_append(location_id)
                    except PlaceGatewayError as err:
                        # Account may not use an allowlist: carry on to details on 403/404.
                        if err.code not in ("permission_denied", "no_results"):
                            raise

        if location_id is None:
            return PlaceRatingLookupResult(
                status="not_found",
                catalog_called=catalog_called,
                allowlist_called=allowlist_called,
            )

        try:
            _det_status, det_payload = self.get_location_details(location_id)
        except PlaceGatewayError as err:
            if err.code == "no_results":
                return PlaceRatingLookupResult(
                    status="not_found",
                    location_id=location_id,
                    catalog_called=catalog_called,
                    allowlist_called=allowlist_called,
                    details_called=True,
                )
            raise

        rating, count, ta_url = extract_location_rating_fields(det_payload)
        if ta_url is None:
            return PlaceRatingLookupResult(
                status="not_found",
                location_id=location_id,
                catalog_called=catalog_called,
                allowlist_called=allowlist_called,
                details_called=True,
            )

        return PlaceRatingLookupResult(
            status="found",
            rating=rating,
            review_count=count,
            tripadvisor_url=ta_url,
            location_id=location_id,
            catalog_called=catalog_called,
            allowlist_called=allowlist_called,
            details_called=True,
        )
