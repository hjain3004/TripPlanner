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
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode, urlparse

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
    TripadvisorHttpClient,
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
UNIQUE_EXACT_MATCH_RADIUS_METERS = 2000.0

_COUNTRY_NAMES_BY_CODE: dict[str, tuple[str, ...]] = {
    "SG": ("singapore",),
    "IN": ("india",),
    "AE": ("united arab emirates", "uae"),
    "US": ("united states", "united states of america", "usa"),
    "JP": ("japan",),
    "FR": ("france",),
    "GB": ("united kingdom", "uk"),
    "TH": ("thailand",),
    "IT": ("italy",),
    "ES": ("spain",),
    "DE": ("germany",),
    "VN": ("vietnam",),
    "ID": ("indonesia",),
    "MY": ("malaysia",),
    "AU": ("australia",),
    "CH": ("switzerland",),
}

# Shared across transport instances so concurrent requests for the same uncached place
# perform exactly one catalog search even when each request creates its own transport.
_SHARED_PLACE_LOCKS_GUARD = threading.Lock()
_SHARED_PLACE_LOCKS: dict[tuple[str, str], threading.Lock] = {}


def _shared_lock_for_place(db_path: str, place_id: str) -> threading.Lock:
    key = (str(Path(db_path).resolve()), place_id)
    with _SHARED_PLACE_LOCKS_GUARD:
        lock = _SHARED_PLACE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _SHARED_PLACE_LOCKS[key] = lock
        return lock


def _base_normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped.lower()).strip()


def normalize_place_name(
    text: str,
    *,
    city: str | None = None,
    country_code: str | None = None,
    country_name: str | None = None,
) -> str:
    """Normalize a place name for strict equality matching.

    Ignores case, accents, punctuation, a leading ``the``, and optional city/country names.
    """
    base = _base_normalize(text)
    if not base:
        return ""
    cleaned = re.sub(r"^the\s+", "", base).strip()
    strip_phrases: list[str] = []
    if city:
        norm_city = _base_normalize(city)
        if norm_city:
            strip_phrases.append(norm_city)
    if country_name:
        norm_country = _base_normalize(country_name)
        if norm_country:
            strip_phrases.append(norm_country)
    if country_code:
        strip_phrases.extend(_COUNTRY_NAMES_BY_CODE.get(country_code.strip().upper(), ()))
    # Longest phrases first so multi-word country names strip cleanly before shorter parts.
    without_geo = cleaned
    for phrase in sorted(set(strip_phrases), key=len, reverse=True):
        without_geo = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", " ", without_geo)
    without_geo = re.sub(r"\s+", " ", without_geo).strip()
    without_geo = re.sub(r"^the\s+", "", without_geo).strip()
    return without_geo if without_geo else cleaned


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


def _extract_country_code(item: Mapping[str, Any]) -> str | None:
    addresses = item.get("addresses")
    if not isinstance(addresses, list):
        return None
    for entry in addresses:
        if isinstance(entry, Mapping):
            raw = entry.get("country_code")
            if isinstance(raw, str) and raw.strip():
                return raw.strip().upper()
    return None


def _match_score(
    item: Mapping[str, Any],
    *,
    target_name: str,
    target_lat: float,
    target_lon: float,
    target_city: str | None = None,
    target_country_code: str | None = None,
    name_is_unique_in_city: bool = False,
    max_distance_m: float = MATCH_RADIUS_METERS,
) -> float | None:
    """Return distance in meters on strict match, else ``None``.

    Rules:
    - Country code, if given by the result, must match ``target_country_code``.
    - Names must be strictly equal after ignoring case, accents, punctuation, a leading ``the``,
      and the city/country name. No substring matching.
    - Distance must be <= 300 m, or <= 2 km when ``name_is_unique_in_city`` is True.
    """
    if target_country_code and target_country_code.strip():
        result_cc = _extract_country_code(item)
        if result_cc is not None and result_cc != target_country_code.strip().upper():
            return None
    coords = _extract_coords(item)
    if coords is None:
        return None
    allowed_distance = (
        UNIQUE_EXACT_MATCH_RADIUS_METERS if name_is_unique_in_city else max_distance_m
    )
    distance = haversine_meters(target_lat, target_lon, coords[0], coords[1])
    if distance > allowed_distance:
        return None
    norm_target = normalize_place_name(
        target_name, city=target_city, country_code=target_country_code
    )
    if not norm_target:
        return None
    for raw_name in _extract_names(item):
        norm_cand = normalize_place_name(
            raw_name, city=target_city, country_code=target_country_code
        )
        if norm_cand and norm_cand == norm_target:
            return distance
    return None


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
    target_city: str | None = None,
    target_country_code: str | None = None,
    name_is_unique_in_city: bool = False,
    max_distance_m: float = MATCH_RADIUS_METERS,
) -> dict[str, Any] | None:
    """Select the single best matching catalog item (unwrapped), or ``None`` if absent or tied."""
    scored: list[tuple[float, dict[str, Any]]] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        unwrapped = _unwrap_catalog_item(entry)
        distance = _match_score(
            unwrapped,
            target_name=target_name,
            target_lat=target_lat,
            target_lon=target_lon,
            target_city=target_city,
            target_country_code=target_country_code,
            name_is_unique_in_city=name_is_unique_in_city,
            max_distance_m=max_distance_m,
        )
        if distance is not None:
            scored.append((distance, dict(unwrapped)))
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
        http_client: TripadvisorHttpClient | None = None,
        id_store: TripadvisorLocationIdStore | None = None,
        api_key: str | None = None,
        live_enabled: bool | None = None,
        kill_switch: bool | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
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
        self._http_client = http_client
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
        self.last_error_summary: tuple[str | None, str | None] = (None, None)

    def _run_allowlist_append(self, place_id: str, location_id: int) -> None:
        assert self._id_store is not None
        try:
            self.allowlist_append(location_id)
        except PlaceGatewayError as err:
            # Account may not use an allowlist: record done and carry on on 403/404.
            if err.code in ("permission_denied", "no_results"):
                self._id_store.mark_allowlist_done(place_id, location_id)
                return
            raise
        self._id_store.mark_allowlist_done(place_id, location_id)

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

    def _assert_allowed_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
            raise ValueError("Tripadvisor URL must be HTTPS on terra.tripadvisor.com")
        path = parsed.path
        if path in (CATALOG_SEARCH_PATH, ALLOWLIST_PATH):
            return
        if path.startswith(LOCATION_DETAILS_PREFIX):
            suffix = path[len(LOCATION_DETAILS_PREFIX) :]
            if suffix.isascii() and suffix.isdigit() and int(suffix) > 0:
                return
        raise ValueError(f"Tripadvisor path is not on the fixed allowlist: {path}")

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
        if self._http_client is None:
            raise PlaceGatewayError(
                "provider_unavailable", "Tripadvisor HTTP client is not configured."
            )
        self.last_error_summary = (None, None)
        query_str = f"?{urlencode(params)}" if params else ""
        full_url = f"{TERRA_BASE_URL}{path}{query_str}"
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

        try:
            status, raw_bytes = self._http_client.request(
                method,
                full_url,
                headers=headers,
                json_body=json_body,
                timeout_seconds=self._timeout_seconds,
            )
        except TimeoutError as exc:
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "timeout", _scrub(f"Tripadvisor request timed out: {exc}", self._api_key)
            ) from None
        except ConnectionError as exc:
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "provider_unavailable",
                _scrub(f"Tripadvisor request failed: {exc}", self._api_key),
            ) from None
        except Exception as exc:
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response",
                _scrub(str(exc), self._api_key),
            ) from None

        if 300 <= status < 400:
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response",
                f"Tripadvisor returned unexpected redirect status {status}.",
            )

        if status >= 400:
            self.last_error_summary = self._capture_error_summary(raw_bytes)
            if call_id is not None:
                self._safe_release(call_id)
            raise _error_for_status(status)

        if status not in (200, 201, 204):
            if call_id is not None:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response",
                f"Tripadvisor returned unexpected status {status}.",
            )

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
        name_is_unique_in_city: bool = False,
    ) -> PlaceRatingLookupResult:
        """Run the 4-step rating lookup, caching only the numeric Location ID (or 30-day miss)."""
        if self._id_store is None:
            raise ValueError("lookup_place_rating requires an id_store")

        self._check_switches()
        catalog_called = False
        allowlist_called = False
        location_id: int | None = None
        need_allowlist = False

        cached = self._id_store.get(place_id)
        if cached is not None:
            if cached.status == "no_match":
                return PlaceRatingLookupResult(status="not_found")
            location_id = cached.location_id
            need_allowlist = not cached.allowlist_done
        else:
            lock = _shared_lock_for_place(self._id_store.db_path, place_id)
            with lock:
                # Re-check after acquiring the shared lock so concurrent requests search once.
                cached = self._id_store.get(place_id)
                if cached is not None:
                    if cached.status == "no_match":
                        return PlaceRatingLookupResult(status="not_found")
                    location_id = cached.location_id
                    need_allowlist = not cached.allowlist_done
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
                        target_city=city,
                        target_country_code=country_code,
                        name_is_unique_in_city=name_is_unique_in_city,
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
                    self._id_store.put_match(place_id, location_id, allowlist_done=False)
                    need_allowlist = True

        if location_id is None:
            return PlaceRatingLookupResult(
                status="not_found",
                catalog_called=catalog_called,
                allowlist_called=allowlist_called,
            )

        if need_allowlist:
            allowlist_called = True
            self._run_allowlist_append(place_id, location_id)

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
