"""What `make dev-live` says about each source before the app starts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from gateway.travel.adapters.gondola.oauth import OAuthTokens
from scripts.live_sources import READY, OpenBnBSignIn, source_states

NOW = datetime(2027, 1, 1, tzinfo=UTC)
ALL_ON = {
    f"TRIPWISE_{name}": "1"
    for name in (
        "KIWI_LIVE_ENABLED", "TRIVAGO_LIVE_ENABLED", "SEATS_AERO_LIVE_ENABLED",
        "GONDOLA_LIVE_ENABLED", "OPENBNB_ENABLED", "OPEN_METEO_ENABLED",
        "TRIPADVISOR_LIVE_ENABLED",
    )
}


class Keychain:
    def __init__(self, saved: OAuthTokens | None = None) -> None:
        self.saved = saved

    def load(self) -> OAuthTokens | None:
        return self.saved


def states(env: dict[str, str], saved: OAuthTokens | None = None) -> dict[str, str]:
    result = source_states(env, gondola=Keychain(saved), openbnb=Keychain(saved), now=NOW)
    return {name.split(" ")[0]: state for name, state in result.items()}


def test_keyless_sources_are_ready_and_the_others_say_what_they_need() -> None:
    found = states(ALL_ON)
    assert {found[name] for name in ("Kiwi", "Trivago", "Seats.aero")} == {READY}
    assert "sign-in" in found["Gondola"]
    assert "TRIPWISE_OPENBNB_USER_IDS" in found["OpenBnB"]
    assert "installed" in found["Open-Meteo"]
    assert "TRIPWISE_TRIPADVISOR_API_KEY" in found["Tripadvisor"]


def test_a_sign_in_makes_a_source_ready_and_no_secret_is_shown() -> None:
    saved = OAuthTokens(
        access_token="secret-token", refresh_token=None, scope="mcp:read",
        expires_at=NOW + timedelta(hours=1),
    )
    env = {**ALL_ON, "TRIPWISE_OPENBNB_USER_IDS": "a", "TRIPWISE_TRIPADVISOR_API_KEY": "secret-key"}
    found = states(env, saved)
    assert found["Gondola"] == found["OpenBnB"] == found["Tripadvisor"] == READY
    assert "secret" not in str(found)


def test_the_openbnb_sign_in_is_looked_up_where_the_app_saves_it() -> None:
    from gateway.travel.adapters.openbnb.hosted_oauth import OpenBnBTokenStore

    app, script = OpenBnBTokenStore(), OpenBnBSignIn()
    assert (app.SERVICE_NAME, app._username) == (script.SERVICE_NAME, script._username)


def test_an_old_sign_in_only_counts_where_the_app_renews_it() -> None:
    old = OAuthTokens(
        access_token="a", refresh_token="b", scope="mcp:read", expires_at=NOW - timedelta(days=1)
    )
    found = states({**ALL_ON, "TRIPWISE_OPENBNB_USER_IDS": "a"}, old)
    assert "run out" in found["Gondola"]
    assert found["OpenBnB"] == READY


def test_a_kill_switch_turns_a_source_off() -> None:
    assert states({**ALL_ON, "TRIPWISE_KIWI_KILL_SWITCH": "1"})["Kiwi"] == "off"
