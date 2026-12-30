"""Secure storage and SDK OAuth expiry handling for the hosted OpenBnB server."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import urlsplit

import httpx2
from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

from gateway.travel.adapters.gondola.oauth import (
    KeychainClientInfoStore,
    KeychainTokenStore,
    OAuthTokens,
    TokenStore,
)

ENDPOINT = "https://mcp.openbnb.ai/mcp"
REDIRECT_URI = "http://127.0.0.1:8735/openbnb-oauth-callback"


async def validate_oauth_request(request: httpx2.Request) -> None:
    """Refuse any SDK discovery, token or refresh request outside the approved host."""
    url = urlsplit(str(request.url))
    if url.scheme != "https" or url.netloc != "mcp.openbnb.ai":
        raise ValueError("OpenBnB OAuth request rejected by endpoint policy")


class OpenBnBTokenStore(KeychainTokenStore):
    SERVICE_NAME = "tripwise-openbnb-mcp"

    def __init__(self) -> None:
        super().__init__("openbnb-oauth-local")


class OpenBnBClientInfoStore(KeychainClientInfoStore):
    SERVICE_NAME = "tripwise-openbnb-mcp-client-info"

    def __init__(self) -> None:
        super().__init__("openbnb-oauth-local")


class ClientStore(Protocol):
    def load(self) -> str | None: ...
    def save(self, value: str) -> None: ...


class HostedOAuthStorage:
    def __init__(self, token_store: TokenStore, client_store: ClientStore) -> None:
        self.token_store = token_store
        self.client_store = client_store
        self.loaded_expiry: datetime | None = None

    async def get_tokens(self) -> OAuthToken | None:
        saved = self.token_store.load()
        if saved is None:
            return None
        self.loaded_expiry = saved.expires_at
        return OAuthToken(
            access_token=saved.access_token,
            refresh_token=saved.refresh_token,
            scope=saved.scope or None,
        )

    async def set_tokens(self, tokens: OAuthToken) -> None:
        if tokens.scope:
            raise ValueError("Unexpected OAuth scope; token was not stored")
        expiry = datetime.now(UTC) + timedelta(seconds=tokens.expires_in or 0)
        self.token_store.save(
            OAuthTokens(
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                scope="",
                expires_at=expiry,
            )
        )

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        saved = self.client_store.load()
        return OAuthClientInformationFull.model_validate_json(saved) if saved else None

    async def set_client_info(self, info: OAuthClientInformationFull) -> None:
        self.client_store.save(info.model_dump_json())


class HostedOAuthProvider(OAuthClientProvider):
    """Restore the absolute expiry missing from the SDK's storage protocol."""

    @classmethod
    def create(cls, storage: HostedOAuthStorage, **kwargs: object) -> HostedOAuthProvider:
        metadata = OAuthClientMetadata(
            redirect_uris=[REDIRECT_URI],
            scope=None,
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
            client_name="TripWise local",
        )
        return cls(server_url=ENDPOINT, client_metadata=metadata, storage=storage, **kwargs)  # type: ignore[arg-type]

    async def _initialize(self) -> None:
        await super()._initialize()
        storage = self.context.storage
        if isinstance(storage, HostedOAuthStorage) and storage.loaded_expiry is not None:
            self.context.token_expiry_time = storage.loaded_expiry.timestamp()
