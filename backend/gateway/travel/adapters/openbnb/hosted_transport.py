"""Hosted OpenBnB MCP boundary, enabled only by explicit callers."""

from __future__ import annotations

import asyncio
import copy
import json
import re
from collections.abc import Mapping
from datetime import date
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from gateway.travel.adapters.gondola.oauth import TokenStore
from gateway.travel.adapters.openbnb.contracts import MAX_PAYLOAD_BYTES
from gateway.travel.adapters.openbnb.fixture_transport import OpenBnBToolResult
from gateway.travel.adapters.openbnb.hosted_oauth import (
    ENDPOINT,
    HostedOAuthProvider,
    HostedOAuthStorage,
    OpenBnBClientInfoStore,
    validate_oauth_request,
)
from gateway.travel.adapters.openbnb.links import parse_search_url, validated_listing_url
from gateway.travel.adapters.openbnb.price import classify_price_label, exact_hosted_itemized_total
from gateway.travel.adapters.openbnb.tool_policy import SEARCH_TOOL, validate_tool_arguments
from gateway.travel.errors import TravelGatewayError

_DOLLAR_USD = re.compile(r"\$([0-9][0-9,.]*)\s+USD\b")
_ORIGINAL = re.compile(r"^(USD [0-9][0-9,.]* total), originally USD [0-9][0-9,.]*$", re.I)


def _usd_labels(text: str) -> str:
    return _DOLLAR_USD.sub(r"USD \1", text)


def map_hosted_search_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Adapt observed hosted shapes without inferring absent facts."""
    result = copy.deepcopy(dict(payload))
    rows = result.get("searchResults")
    if not isinstance(rows, list):
        return result
    params = parse_search_url(result.get("searchUrl")) or {}
    try:
        nights = (
            date.fromisoformat(params["checkout"]) - date.fromisoformat(params["checkin"])
        ).days
    except (KeyError, ValueError):
        nights = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        row.pop("tripwise_exact_itemized_total", None)
        url, listing_id = row.get("url"), row.get("id")
        if isinstance(url, str) and isinstance(listing_id, str):
            try:
                parts = urlsplit(url)
                clean_url = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
                if validated_listing_url(clean_url, listing_id) is not None and not parts.fragment:
                    row["url"] = clean_url
            except ValueError:
                pass
        content = row.get("structuredContent")
        if isinstance(content, dict) and isinstance(content.get("primaryLine"), str):
            content["primaryLine"] = {"body": content["primaryLine"]}
        price = row.get("structuredDisplayPrice")
        if not isinstance(price, dict):
            continue
        for key in ("primaryLine", "secondaryLine"):
            line = price.get(key)
            if isinstance(line, dict) and isinstance(line.get("accessibilityLabel"), str):
                label = _usd_labels(line["accessibilityLabel"])
                original = _ORIGINAL.fullmatch(label)
                line["accessibilityLabel"] = original.group(1) if original else label
        explanation = price.get("explanationData")
        if isinstance(explanation, dict) and isinstance(explanation.get("priceDetails"), str):
            details = _usd_labels(explanation["priceDetails"])
            explanation["priceDetails"] = {"items": details}
            primary = price.get("primaryLine")
            if 1 <= nights <= 28 and isinstance(primary, dict):
                primary_label = primary.get("accessibilityLabel")
                exact = (
                    exact_hosted_itemized_total(primary_label, details, nights=nights)
                    if isinstance(primary_label, str)
                    else None
                )
                displayed = (
                    classify_price_label(primary_label, nights=nights)
                    if isinstance(primary_label, str)
                    else None
                )
                if exact is not None and displayed is not None and displayed.money != exact:
                    primary["accessibilityLabel"] = (
                        f"USD {exact.minor // 100}.{exact.minor % 100:02d} total"
                    )
                    row["tripwise_exact_itemized_total"] = True
    return result


class HostedOpenBnBTransport:
    def __init__(self, token_store: TokenStore, *, endpoint: str = ENDPOINT) -> None:
        if endpoint != ENDPOINT:
            raise TravelGatewayError("permission_denied", "OpenBnB endpoint is not allowlisted")
        self._token_store = token_store

    async def call_tool(self, tool_name: str, arguments: Mapping[str, Any]) -> OpenBnBToolResult:
        if tool_name != SEARCH_TOOL:
            raise TravelGatewayError("permission_denied", "OpenBnB tool is not allowed")
        args = validate_tool_arguments(tool_name, arguments)
        args.pop("propertyType", None)
        args["roomTypes"] = ["Entire home/apt"]
        if self._token_store.load() is None:
            raise TravelGatewayError("provider_unavailable", "OpenBnB authorization is unavailable")
        import httpx2
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        storage = HostedOAuthStorage(self._token_store, OpenBnBClientInfoStore())
        provider = HostedOAuthProvider.create(storage)
        try:
            async with asyncio.timeout(60):
                async with httpx2.AsyncClient(
                    auth=provider,
                    timeout=50,
                    follow_redirects=False,
                    event_hooks={"request": [validate_oauth_request]},
                ) as client:
                    async with streamable_http_client(ENDPOINT, http_client=client) as (
                        read,
                        write,
                    ):
                        async with ClientSession(read, write) as session:
                            await session.initialize()
                            response = await session.call_tool(tool_name, args)
            if response.is_error:
                raise TravelGatewayError("provider_unavailable", "OpenBnB search failed")
            payload = response.structured_content
            if not isinstance(payload, dict):
                raise TravelGatewayError(
                    "invalid_response", "OpenBnB response has no structured result"
                )
            if len(json.dumps(payload).encode()) > MAX_PAYLOAD_BYTES:
                raise TravelGatewayError("invalid_response", "OpenBnB response exceeds size bound")
            return OpenBnBToolResult(
                payload=map_hosted_search_payload(payload), origin="openbnb_hosted_live"
            )
        except TravelGatewayError:
            raise
        except TimeoutError:
            raise TravelGatewayError("timeout", "OpenBnB search timed out") from None
        except Exception:
            raise TravelGatewayError("provider_unavailable", "OpenBnB search unavailable") from None
