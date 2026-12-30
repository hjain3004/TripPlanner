"""Offline checks for hosted OAuth; no keychain or network."""

import asyncio
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from mcp.shared.auth import OAuthToken

from gateway.travel.adapters.gondola.oauth import InMemoryTokenStore, OAuthTokens
from gateway.travel.adapters.openbnb.hosted_oauth import HostedOAuthProvider, HostedOAuthStorage
from gateway.travel.adapters.openbnb.scripts.bootstrap_oauth import (
    CALLBACK_PATH,
    _CallbackResult,
    _make_handler,
    validate_authorization_url,
)


class ClientStore:
    def load(self):
        return '{"client_id":"test-client"}'

    def save(self, value):
        pass


def test_saved_expiry_is_restored_into_sdk_context():
    store = InMemoryTokenStore()
    store.save(
        OAuthTokens(
            access_token="secret",
            refresh_token="refresh",
            scope="",
            expires_at=datetime.now(UTC) - timedelta(seconds=10),
        )
    )
    provider = HostedOAuthProvider.create(HostedOAuthStorage(store, ClientStore()))
    asyncio.run(provider._initialize())
    assert not provider.context.is_token_valid()
    assert provider.context.can_refresh_token()
    assert "secret" not in repr(store.load())


def test_rotated_tokens_persist_with_expiry():
    store = InMemoryTokenStore()
    storage = HostedOAuthStorage(store, ClientStore())
    asyncio.run(
        storage.set_tokens(OAuthToken(access_token="new", refresh_token="rotated", expires_in=120))
    )
    assert store.load().refresh_token == "rotated"
    assert store.load().expires_at > datetime.now(UTC)


def test_unexpected_scope_is_refused():
    storage = HostedOAuthStorage(InMemoryTokenStore(), ClientStore())
    with pytest.raises(ValueError):
        asyncio.run(storage.set_tokens(OAuthToken(access_token="secret", scope="write")))
    with pytest.raises(ValueError):
        validate_authorization_url("https://example.test/auth?scope=write")


def test_callback_decodes_issuer_and_rejects_duplicate_parameters():
    def request(query):
        result = _CallbackResult()
        handler_type = _make_handler(result)
        handler = handler_type.__new__(handler_type)
        handler.path = f"{CALLBACK_PATH}?{query}"
        handler.wfile = BytesIO()
        statuses = []
        handler.send_response = statuses.append
        handler.send_header = lambda *args: None
        handler.end_headers = lambda: None
        handler_type.do_GET(handler)
        return result, statuses[0]

    result, status = request("code=c&state=s&iss=https%3A%2F%2Fissuer.example")
    assert status == 200 and result.iss == "https://issuer.example" and result.state == "s"
    result, status = request("code=a&code=b&state=s")
    assert status == 400 and result.code is None


def test_credential_requests_reject_unapproved_hosts_before_dispatch():
    import httpx2

    from gateway.travel.adapters.openbnb.hosted_oauth import validate_oauth_request

    asyncio.run(validate_oauth_request(httpx2.Request("POST", "https://mcp.openbnb.ai/token")))
    for url in (
        "https://evil.example/token",
        "http://mcp.openbnb.ai/token",
        "https://mcp.openbnb.ai:444/token",
    ):
        with pytest.raises(ValueError):
            asyncio.run(validate_oauth_request(httpx2.Request("POST", url)))
