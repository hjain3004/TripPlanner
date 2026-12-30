"""Human-supervised OpenBnB OAuth bootstrap; never invokes a paid tool."""

from __future__ import annotations

import asyncio
import logging
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlparse

from mcp.shared.auth import AuthorizationCodeResult

from gateway.travel.adapters.openbnb.hosted_oauth import (
    ENDPOINT,
    HostedOAuthProvider,
    HostedOAuthStorage,
    OpenBnBClientInfoStore,
    OpenBnBTokenStore,
    validate_oauth_request,
)

CALLBACK_PATH = "/openbnb-oauth-callback"


class _CallbackResult:
    def __init__(self) -> None:
        self.code: str | None = None
        self.state: str | None = None
        self.iss: str | None = None
        self.error: str | None = None
        self.event = threading.Event()


def _make_handler(result: _CallbackResult) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != CALLBACK_PATH:
                self.send_response(404)
                self.end_headers()
                return
            values: dict[str, str] = {}
            for key, value in parse_qsl(parsed.query, keep_blank_values=True):
                if key in {"code", "state", "iss", "error"}:
                    if key in values:
                        result.error = "ambiguous callback"
                        result.event.set()
                        self.send_response(400)
                        self.end_headers()
                        return
                    values[key] = value
            result.code = values.get("code")
            result.state = values.get("state")
            result.iss = values.get("iss")
            result.error = values.get("error")
            result.event.set()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Authorization received. You may close this tab.")

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    return Handler


def validate_authorization_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "mcp.openbnb.ai":
        raise ValueError("OpenBnB authorization endpoint is not allowlisted")
    scopes = [value for key, value in parse_qsl(parsed.query) if key == "scope"]
    if any(scopes) or len(scopes) > 1:
        raise ValueError("Unexpected OAuth scope requested")


async def bootstrap() -> None:
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    result = _CallbackResult()
    server = HTTPServer(("127.0.0.1", 8735), _make_handler(result))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def redirect(url: str) -> None:
        validate_authorization_url(url)
        print("Opening OpenBnB sign-in in your browser.")
        if not webbrowser.open(url):
            raise RuntimeError("Browser could not be opened")

    async def callback() -> AuthorizationCodeResult:
        if not await asyncio.to_thread(result.event.wait, 300):
            raise TimeoutError("Authorization timed out")
        if result.error or not result.code:
            raise RuntimeError("Authorization was not completed")
        return AuthorizationCodeResult(code=result.code, state=result.state, iss=result.iss)

    storage = HostedOAuthStorage(OpenBnBTokenStore(), OpenBnBClientInfoStore())
    provider = HostedOAuthProvider.create(
        storage, redirect_handler=redirect, callback_handler=callback
    )
    try:
        async with httpx2.AsyncClient(
            auth=provider,
            timeout=30,
            follow_redirects=False,
            event_hooks={"request": [validate_oauth_request]},
        ) as client:
            async with streamable_http_client(ENDPOINT, http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    await session.list_tools()
        if storage.token_store.load() is None:
            raise RuntimeError("No credential was stored")
    finally:
        server.shutdown()
        server.server_close()


def main() -> None:
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(bootstrap())
    except Exception:
        print("OpenBnB authorization did not complete; no provider search was made.")
        raise SystemExit(1) from None
    print("OpenBnB credentials stored in the OS keychain.")


if __name__ == "__main__":
    main()
