"""REST transport for Tripadvisor Terra Agentic Search.

Fixed endpoint: ``POST https://terra.tripadvisor.com/api/recommendations/search?version=1``

Safety rules:
- Host and path are fixed constants; HTTPS only; redirects disabled.
- API key is sent only in the ``X-API-Key`` header and redacted from every error.
- Streamed response ceiling of 512 KB, 20 s timeout, zero automatic retries.
- Enabled only when ``TRIPWISE_TRIPADVISOR_LIVE_ENABLED`` is truthy,
  ``TRIPWISE_TRIPADVISOR_API_KEY`` is non-empty, and ``TRIPWISE_TRIPADVISOR_KILL_SWITCH``
  is not truthy.
- Every live call uses a persistent on-disk ``TripadvisorEntityLedger(is_billable=True)``
  reserving 1 lookup before dispatch:
  - 200 valid JSON object -> reconcile 1
  - 4xx / 5xx -> release 0 (not billed per Tripadvisor usage docs)
  - timeout / network error / redirect / oversized / broken JSON -> settle ambiguous 1
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from gateway.places.adapters.tripadvisor.budget import (
    TripadvisorBudgetExhaustedError,
    TripadvisorEntityLedger,
)
from gateway.places.registry import PlaceGatewayError, redact_secret

RECOMMENDATIONS_SEARCH_URL = "https://terra.tripadvisor.com/api/recommendations/search?version=1"
ALLOWED_HOST = "terra.tripadvisor.com"
ALLOWED_PATH = "/api/recommendations/search"
MAX_RESPONSE_BYTES = 512 * 1024  # 512 KB
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_LEDGER_FILENAME = "tripadvisor-entities.sqlite"
_TRUTHY = frozenset({"1", "true", "yes", "on"})

TopLevelCategory = Literal["Accommodation", "Experience", "Attraction", "Eat & Drink"]
ResponsePreference = Literal["quality", "speed"]


def _is_truthy(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in _TRUTHY


def tripadvisor_live_enabled(env: Mapping[str, str] | None = None) -> bool:
    """True only when enable flag is on, key is non-empty, and kill switch is off."""
    source = os.environ if env is None else env
    return (
        _is_truthy(source, "TRIPWISE_TRIPADVISOR_LIVE_ENABLED")
        and bool(source.get("TRIPWISE_TRIPADVISOR_API_KEY", "").strip())
        and not _is_truthy(source, "TRIPWISE_TRIPADVISOR_KILL_SWITCH")
    )


def default_tripadvisor_ledger_path(env: Mapping[str, str] | None = None) -> Path:
    """Shared on-disk ledger path across checkouts on this computer."""
    source = os.environ if env is None else env
    data_dir = source.get("TRIPWISE_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / DEFAULT_LEDGER_FILENAME
    return Path.home() / ".tripwise" / DEFAULT_LEDGER_FILENAME


def open_shared_tripadvisor_ledger(
    env: Mapping[str, str] | None = None,
) -> TripadvisorEntityLedger:
    """Open (creating its parent folder if needed) the shared billable Tripadvisor ledger."""
    path = default_tripadvisor_ledger_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    return TripadvisorEntityLedger(db_path=path, is_billable=True)


# --- Strict request models (unknown fields cause HTTP 400 from Terra) ---


class RecommendationSearchArea(BaseModel):
    model_config = ConfigDict(extra="forbid")

    centroid_latitude: float = Field(ge=-90.0, le=90.0)
    centroid_longitude: float = Field(ge=-180.0, le=180.0)
    search_radius_meters: float = Field(gt=0.0)


class RecommendationGeo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    search_area: RecommendationSearchArea | None = None
    id: int | None = None
    name: str | None = None


class RecommendationSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    geo: RecommendationGeo
    top_level_categories: list[TopLevelCategory] | None = None
    limit: int | None = Field(default=5, ge=1, le=50)
    exclude_location_ids: list[int] | None = None
    response_preference: ResponsePreference | None = None


# --- Permissive response models (unknown fields ignored; missing stays None) ---


class RecommendationName(BaseModel):
    model_config = ConfigDict(extra="ignore")

    language: str | None = None
    primary: bool | None = None
    value: str | None = None


class RecommendationCoordinates(BaseModel):
    model_config = ConfigDict(extra="ignore")

    latitude: float | None = None
    longitude: float | None = None


class RecommendationOverallRating(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rating: float | None = None
    count: int | None = None
    icon_url: str | None = None


class RecommendationTravelerRatings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    overall: RecommendationOverallRating | None = None


class RecommendationTripadvisorUrls(BaseModel):
    model_config = ConfigDict(extra="ignore")

    main: str | None = None
    photos: str | None = None
    questions_answers: str | None = None


class RecommendationUrls(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tripadvisor: RecommendationTripadvisorUrls | str | None = None


class RecommendationLocation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | str | None = None
    names: list[RecommendationName] | None = None
    coordinates: RecommendationCoordinates | None = None
    traveler_ratings: RecommendationTravelerRatings | None = None
    urls: RecommendationUrls | None = None


class RecommendationExperience(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | str | None = None
    title: str | None = None
    name: str | None = None
    urls: dict[str, Any] | None = None


class RecommendationReviewSource(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | str | None = None
    snippet: str | None = None


class RecommendationSearchResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str | None = None
    location: RecommendationLocation | None = None
    experience: RecommendationExperience | None = None
    review_sources: list[RecommendationReviewSource] | None = None


class RecommendationSearchResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    search_results: list[RecommendationSearchResult] = Field(default_factory=list)


def _scrub(text: str, key: str) -> str:
    scrubbed = redact_secret(text)
    if key and len(key) >= 4:
        scrubbed = scrubbed.replace(key, "[REDACTED_API_KEY]")
    return scrubbed


def _error_for_status(status: int) -> PlaceGatewayError:
    if status == 400:
        return PlaceGatewayError("invalid_response", "Tripadvisor rejected the search request.")
    if status == 401:
        return PlaceGatewayError("authentication_failed", "Tripadvisor API key was rejected.")
    if status == 403:
        return PlaceGatewayError(
            "permission_denied",
            "Tripadvisor API key is not allowed to use recommendations search.",
        )
    if status == 404:
        return PlaceGatewayError("no_results", "Tripadvisor reported no matching resource.")
    if status == 429:
        return PlaceGatewayError("rate_limited", "Tripadvisor rate limit reached.")
    if status >= 500:
        return PlaceGatewayError(
            "provider_unavailable", f"Tripadvisor returned server error {status}."
        )
    return PlaceGatewayError(
        "invalid_response", f"Tripadvisor returned unexpected status {status}."
    )


def _assert_fixed_url(url: str) -> None:
    parsed = httpx.URL(url)
    if parsed.scheme != "https" or parsed.host != ALLOWED_HOST or parsed.path != ALLOWED_PATH:
        raise ValueError("Tripadvisor recommendations URL must match the fixed HTTPS endpoint")


class TripadvisorRecommendationsTransport:
    """Bounded, single-shot REST client for Tripadvisor Terra recommendations search."""

    def __init__(
        self,
        *,
        ledger: TripadvisorEntityLedger,
        api_key: str | None = None,
        live_enabled: bool | None = None,
        kill_switch: bool | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        if not isinstance(ledger, TripadvisorEntityLedger):
            raise ValueError("TripadvisorRecommendationsTransport requires TripadvisorEntityLedger")
        if not ledger.is_billable or ledger.is_in_memory or ledger.db_path == ":memory:":
            raise ValueError(
                "TripadvisorRecommendationsTransport requires a persistent on-disk "
                "ledger with is_billable=True"
            )
        _assert_fixed_url(RECOMMENDATIONS_SEARCH_URL)

        source = os.environ if env is None else env
        self._ledger = ledger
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
        self.last_error_summary: tuple[str | None, str | None] = (None, None)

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

    def _capture_error_summary(self, raw_bytes: bytes) -> tuple[str | None, str | None]:
        """Extract redacted, 200-char-capped (title, detail) for check scripts only."""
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

    def _dispatch_json(self, request: RecommendationSearchRequest) -> tuple[int, dict[str, Any]]:
        self._check_switches()
        self.last_error_summary = (None, None)
        payload = request.model_dump(exclude_none=True)
        call_id = f"rec_{uuid.uuid4().hex[:16]}"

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
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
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
                "POST",
                RECOMMENDATIONS_SEARCH_URL,
                headers=headers,
                json=payload,
                follow_redirects=False,
                timeout=timeout,
            ) as response:
                status = response.status_code

                if 300 <= status < 400:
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
                    self._safe_release(call_id)
                    settled = True
                    raise _error_for_status(status)

                if status != 200:
                    self._safe_settle_ambiguous(call_id)
                    settled = True
                    raise PlaceGatewayError(
                        "invalid_response",
                        f"Tripadvisor returned unexpected status {status}.",
                    )

                raw_bytes = self._read_bounded_body(response)
        except PlaceGatewayError as err:
            if not settled:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(err.code, _scrub(err.message, self._api_key)) from None
        except httpx.TimeoutException as exc:
            if not settled:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "timeout", _scrub(f"Tripadvisor request timed out: {exc}", self._api_key)
            ) from None
        except httpx.RequestError as exc:
            if not settled:
                self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "provider_unavailable",
                _scrub(f"Tripadvisor request failed: {type(exc).__name__}", self._api_key),
            ) from None
        finally:
            if owns_client:
                client.close()

        try:
            decoded = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response", "Tripadvisor returned unreadable JSON."
            ) from None

        if not isinstance(decoded, dict):
            self._safe_settle_ambiguous(call_id)
            raise PlaceGatewayError(
                "invalid_response", "Tripadvisor response was not a JSON object."
            )

        self._safe_reconcile(call_id, actual_entities=1)
        return status, decoded

    def search_raw(self, request: RecommendationSearchRequest) -> tuple[int, dict[str, Any]]:
        """Execute one lookup and return ``(status_code, parsed_json_object)``."""
        return self._dispatch_json(request)

    def search(self, request: RecommendationSearchRequest) -> RecommendationSearchResponse:
        """Execute one lookup and validate it into ``RecommendationSearchResponse``."""
        _status, decoded = self._dispatch_json(request)
        try:
            return RecommendationSearchResponse.model_validate(decoded)
        except ValidationError:
            raise PlaceGatewayError(
                "invalid_response", "Tripadvisor response did not match the expected shape."
            ) from None
