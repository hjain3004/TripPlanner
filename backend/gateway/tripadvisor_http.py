"""Bounded httpx client implementing Tripadvisor's HTTP protocol outside ``gateway/places/``.

Keeping ``httpx`` here preserves the AST boundary proving ``gateway/places/`` never imports
network clients directly.
"""

from __future__ import annotations

from typing import Any, Literal

import httpx

from gateway.places.adapters.tripadvisor.recommendations_transport import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RESPONSE_BYTES,
)


class ResponseTooLargeError(Exception):
    """Raised when a streamed HTTP response body exceeds ``max_bytes``."""


class HttpxTripadvisorClient:
    """Single-shot, redirect-disabled, byte-bounded ``httpx`` sender for Tripadvisor Terra."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        max_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        self._client = client
        self._max_bytes = max_bytes

    def request(
        self,
        method: Literal["GET", "POST"],
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any] | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> tuple[int, bytes]:
        timeout = httpx.Timeout(timeout_seconds)
        owns_client = self._client is None
        client = (
            self._client
            if self._client is not None
            else httpx.Client(follow_redirects=False, timeout=timeout)
        )
        try:
            with client.stream(
                method,
                url,
                headers=headers,
                json=json_body,
                follow_redirects=False,
                timeout=timeout,
            ) as response:
                status = response.status_code
                if 300 <= status < 400 or status == 204:
                    return status, b""
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > self._max_bytes:
                        raise ResponseTooLargeError(
                            f"Tripadvisor response exceeded {self._max_bytes} bytes."
                        )
                    chunks.append(chunk)
                return status, b"".join(chunks)
        except httpx.TimeoutException as exc:
            raise TimeoutError(str(exc)) from None
        except httpx.RequestError as exc:
            raise ConnectionError(type(exc).__name__) from None
        finally:
            if owns_client:
                client.close()
