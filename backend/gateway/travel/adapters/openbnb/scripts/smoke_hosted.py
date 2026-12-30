"""Operator smoke script for hosted OpenBnB MCP (--check, --balance, explicit --search).

Never prints tokens or secrets. ``--check`` and ``--balance`` invoke only free tools
(``tools/list`` and ``account_balance``). ``--search`` invokes one paid ``airbnb_search``
and must only be run explicitly by an operator within the authorized smoke budget.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from gateway.travel.adapters.openbnb.hosted_oauth import (
    ENDPOINT,
    HostedOAuthProvider,
    HostedOAuthStorage,
    OpenBnBClientInfoStore,
    OpenBnBTokenStore,
    validate_oauth_request,
)


def _format_balance(result: Any) -> str:
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict) and "balanceUsd" in structured:
        return f"USD {structured['balanceUsd']}"
    if isinstance(structured, dict):
        safe = {k: v for k, v in structured.items() if "url" not in k.lower()}
        return json.dumps(safe, sort_keys=True)
    texts = [
        getattr(block, "text", "")
        for block in getattr(result, "content", ())
        if getattr(block, "text", "")
    ]
    return " ".join(texts).strip() or "(empty)"


async def _run_session(action: str, args: argparse.Namespace) -> None:
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    tokens = OpenBnBTokenStore()
    if tokens.load() is None:
        raise RuntimeError("No OpenBnB token stored in OS keychain; run bootstrap_oauth first.")

    storage = HostedOAuthStorage(tokens, OpenBnBClientInfoStore())
    provider = HostedOAuthProvider.create(storage)
    async with httpx2.AsyncClient(
        auth=provider,
        timeout=50,
        follow_redirects=False,
        event_hooks={"request": [validate_oauth_request]},
    ) as client:
        async with streamable_http_client(ENDPOINT, http_client=client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                if action == "check":
                    listed = await session.list_tools()
                    names = sorted(tool.name for tool in listed.tools)
                    print(f"tools: {', '.join(names)}")
                    search_tool = next((t for t in listed.tools if t.name == "airbnb_search"), None)
                    if search_tool is not None:
                        props = sorted(
                            (search_tool.input_schema or {}).get("properties", {}).keys()
                        )
                        print(f"airbnb_search properties: {', '.join(props)}")
                    bal = await session.call_tool("account_balance", {})
                    print(f"balance: {_format_balance(bal)}")
                elif action == "balance":
                    bal = await session.call_tool("account_balance", {})
                    print(f"balance: {_format_balance(bal)}")
                elif action == "search":
                    location, checkin, checkout = args.search
                    search_args: dict[str, Any] = {
                        "location": location,
                        "checkin": checkin,
                        "checkout": checkout,
                        "adults": args.adults,
                        "roomTypes": ["Entire home/apt"],
                    }
                    response = await session.call_tool("airbnb_search", search_args)
                    if response.is_error:
                        raise RuntimeError("airbnb_search returned an error")
                    payload = response.structured_content
                    if not isinstance(payload, dict):
                        raise RuntimeError("airbnb_search returned no structured content")
                    rows = payload.get("searchResults")
                    count = len(rows) if isinstance(rows, list) else 0
                    if args.save:
                        out = Path(args.save)
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_text(json.dumps(payload, indent=2))
                        print(f"saved_count: {count} -> {out}")
                    else:
                        print(f"listings_count: {count}")
                    bal = await session.call_tool("account_balance", {})
                    print(f"balance: {_format_balance(bal)}")


def main() -> None:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description="Hosted OpenBnB MCP operator smoke tool.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Free discovery + balance check (0c).")
    group.add_argument("--balance", action="store_true", help="Free balance check only (0c).")
    group.add_argument(
        "--search",
        nargs=3,
        metavar=("LOCATION", "CHECKIN", "CHECKOUT"),
        help="Run ONE paid airbnb_search (2c).",
    )
    parser.add_argument("--adults", type=int, default=2)
    parser.add_argument("--save", type=str, default=None)
    args = parser.parse_args()
    action = "check" if args.check else ("balance" if args.balance else "search")
    try:
        asyncio.run(_run_session(action, args))
    except Exception as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 403 or "403" in str(exc):
            print("HTTP 403 from hosted OpenBnB server.")
            raise SystemExit(2) from None
        print(f"Hosted OpenBnB smoke failed ({type(exc).__name__}).")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
