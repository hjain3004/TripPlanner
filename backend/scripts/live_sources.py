"""Say which live sources a trip can use on this computer, and what each one still needs.

    python -m scripts.live_sources

It reads settings and asks the keychain whether a sign-in is there. It makes no request to any
source, and never prints a key or a token.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from api.runtime_config import flagged_live_providers
from gateway.travel.adapters.gondola.oauth import KeychainTokenStore, OAuthTokens
from gateway.travel.registry import gateway_live_enabled_from_env

READY = "ready"


class OpenBnBSignIn(KeychainTokenStore):
    """Only looks: the OpenBnB package itself may be imported by nothing but trip planning."""

    SERVICE_NAME = "tripwise-openbnb-mcp"

    def __init__(self) -> None:
        super().__init__("openbnb-oauth-local")


class Store(Protocol):
    def load(self) -> OAuthTokens | None: ...


def _sign_in(store: Store, now: datetime, command: str, *, renews: bool) -> str:
    try:
        saved = store.load()
    except Exception:
        return "cannot read its sign-in from the keychain"
    if saved is None:
        return f"needs your sign-in: {command}"
    if saved.expires_at <= now and not (renews and saved.refresh_token):
        return f"its sign-in has run out: {command}"
    return READY


def source_states(
    env: Mapping[str, str], *, gondola: Store, openbnb: Store, now: datetime
) -> dict[str, str]:
    on = set(flagged_live_providers(env))
    states = {
        "Kiwi (flight prices)": READY if "kiwi" in on else "off",
        "Trivago (hotel prices)": READY if "trivago" in on else "off",
        "Seats.aero (award seats)": READY if "seats_aero" in on else "off",
    }
    oauth = "cd backend && .venv/bin/python -m gateway.travel.adapters.{}.scripts.bootstrap_oauth"
    states["Gondola (hotel prices)"] = (
        _sign_in(gondola, now, oauth.format("gondola"), renews=False) if "gondola" in on else "off"
    )
    if "openbnb" not in on:
        states["OpenBnB (homes, paid per search)"] = "off"
    elif not env.get("TRIPWISE_OPENBNB_USER_IDS", "").strip():
        states["OpenBnB (homes, paid per search)"] = (
            "needs TRIPWISE_OPENBNB_USER_IDS: the accounts allowed to spend your balance"
        )
    else:
        states["OpenBnB (homes, paid per search)"] = _sign_in(
            openbnb, now, oauth.format("openbnb"), renews=True
        )
    root = env.get("TRIPWISE_OPEN_METEO_INSTALL_ROOT", "").strip()
    states["Open-Meteo (weather)"] = (
        "off"
        if "open_meteo" not in on
        else READY
        if root and Path(root).is_dir()
        else "needs its server installed: see docs/DEPLOYMENT.md"
    )
    if "tripadvisor" not in on:
        states["Tripadvisor (places)"] = "off"
    elif not env.get("TRIPWISE_TRIPADVISOR_API_KEY", "").strip():
        states["Tripadvisor (places)"] = "needs TRIPWISE_TRIPADVISOR_API_KEY"
    else:
        states["Tripadvisor (places)"] = READY
    return states


def main() -> int:
    states = source_states(
        os.environ, gondola=KeychainTokenStore(), openbnb=OpenBnBSignIn(), now=datetime.now(UTC)
    )
    if not gateway_live_enabled_from_env():
        print("Live sources are off, so trips have no prices.")
    for name, state in states.items():
        print(f"  {name}: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
