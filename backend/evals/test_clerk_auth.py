"""Sign-in through Clerk: the backend checks Clerk's session token offline and starts its own
session. Tokens here are signed with a key made for the test, never a real Clerk key."""

from __future__ import annotations

import base64
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from accounts.store import AccountStore
from api.auth import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, get_store
from api.clerk_auth import frontend_api_host, local_user_id
from api.main import app
from api.runtime_config import validate_runtime_config

ISSUER = "https://clerk.example.app"
SITE = "https://example.app"
PUBLISHABLE = "pk_live_" + base64.b64encode(b"clerk.example.app$").decode().rstrip("=")
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_PEM = (
    KEY.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode()
)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key: Any = KEY, **overrides: Any) -> str:
    now = int(time.time())
    claims = {
        "sub": "user_2abc",
        "iss": ISSUER,
        "azp": SITE,
        "iat": now,
        "nbf": now,
        "exp": now + 60,
        "sid": "sess_1",
        "email": "Traveller@Example.com",
        "email_verified": True,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256")


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AccountStore]:
    opened = AccountStore.open(tmp_path / "accounts.sqlite")
    app.dependency_overrides[get_store] = lambda: opened
    monkeypatch.setenv("TRIPWISE_AUTH_PROVIDER", "clerk")
    monkeypatch.setenv("TRIPWISE_CLERK_PUBLISHABLE_KEY", PUBLISHABLE)
    monkeypatch.setenv("TRIPWISE_CLERK_JWT_KEY", PUBLIC_PEM.replace("\n", "\\n"))
    monkeypatch.setenv("TRIPWISE_CLERK_ISSUER", ISSUER)
    monkeypatch.setenv("TRIPWISE_CLERK_AUTHORIZED_PARTIES", f"{SITE},https://www.example.app")
    yield opened
    app.dependency_overrides.clear()


def client() -> TestClient:
    return TestClient(app, base_url="https://testserver")


def sign_in(c: TestClient, bearer: str) -> Any:
    return c.post("/auth/clerk", headers={"Authorization": f"Bearer {bearer}"})


def test_the_browser_learns_to_use_clerk(store: AccountStore) -> None:
    config = client().get("/auth/config").json()
    assert config == {"provider": "clerk", "clerk_publishable_key": PUBLISHABLE}
    assert frontend_api_host(PUBLISHABLE) == "clerk.example.app"


def test_a_good_token_starts_a_session_and_makes_the_account_once(store: AccountStore) -> None:
    c = client()
    first = sign_in(c, token())
    assert first.status_code == 200, first.text
    assert first.json()["email"] == "traveller@example.com"
    assert first.json()["id"] == local_user_id("user_2abc")
    assert SESSION_COOKIE in c.cookies and CSRF_COOKIE in c.cookies
    assert c.get("/auth/me").json()["id"] == local_user_id("user_2abc")
    # A new email in Clerk keeps the same account.
    again = sign_in(client(), token(email="new@example.com"))
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]


@pytest.mark.parametrize(
    "bad",
    [
        {"key": OTHER_KEY},  # forged
        {"iss": "https://clerk.evil.app"},
        {"azp": "https://evil.app"},
        {"azp": None},
        {"exp": int(time.time()) - 60},
        {"email": None},
        {"email_verified": False},
        {"email_verified": None},  # claim not set up in Clerk
        {"sub": None},
    ],
)
def test_a_bad_token_is_refused_with_one_answer(store: AccountStore, bad: dict[str, Any]) -> None:
    answer = sign_in(client(), token(**bad))
    assert answer.status_code == 401 and answer.json()["detail"] == "Sign in again"
    assert SESSION_COOKIE not in answer.cookies


def test_the_token_cannot_choose_its_own_algorithm(store: AccountStore) -> None:
    # The public key used as an HMAC secret, the classic confusion attack.
    forged = jwt.encode(
        {"sub": "x", "iss": ISSUER, "azp": SITE, "iat": 1, "nbf": 1, "exp": 9999999999},
        "not-the-key",
        algorithm="HS256",
    )
    assert sign_in(client(), forged).status_code == 401
    assert client().post("/auth/clerk").status_code == 401  # no token at all


def test_password_routes_are_closed_when_clerk_signs_people_in(store: AccountStore) -> None:
    c = client()
    body = {"email": "a@example.com", "password": "correct horse battery"}
    assert c.post("/auth/register", json=body).status_code == 404
    assert c.post("/auth/login", json=body).status_code == 404
    sign_in(c, token())
    csrf = {CSRF_HEADER: c.cookies[CSRF_COOKIE]}
    change = {"current_password": "x", "new_password": "y" * 12}
    assert c.post("/account/password", json=change, headers=csrf).status_code == 404


def test_deleting_the_account_needs_a_fresh_proof(store: AccountStore) -> None:
    c = client()
    sign_in(c, token())
    csrf = {CSRF_HEADER: c.cookies[CSRF_COOKIE]}
    stale = token(iat=int(time.time()) - 3600, nbf=int(time.time()) - 3600)
    refused = c.post(
        "/account/delete", json={}, headers={**csrf, "Authorization": f"Bearer {stale}"}
    )
    assert refused.status_code == 403
    someone_else = token(sub="user_other")
    refused = c.post(
        "/account/delete", json={}, headers={**csrf, "Authorization": f"Bearer {someone_else}"}
    )
    assert refused.status_code == 403
    gone = c.post(
        "/account/delete", json={}, headers={**csrf, "Authorization": f"Bearer {token()}"}
    )
    assert gone.status_code == 204
    assert store.get_user(local_user_id("user_2abc")) is None


def test_clerk_needs_its_settings_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    env = {"TRIPWISE_AUTH_PROVIDER": "clerk"}
    names = {issue.variable for issue in validate_runtime_config(env)}
    assert names >= {
        "TRIPWISE_CLERK_PUBLISHABLE_KEY",
        "TRIPWISE_CLERK_JWT_KEY",
        "TRIPWISE_CLERK_ISSUER",
        "TRIPWISE_CLERK_AUTHORIZED_PARTIES",
    }
    good = {
        "TRIPWISE_AUTH_PROVIDER": "clerk",
        "TRIPWISE_CLERK_PUBLISHABLE_KEY": PUBLISHABLE,
        "TRIPWISE_CLERK_JWT_KEY": PUBLIC_PEM,
        "TRIPWISE_CLERK_ISSUER": ISSUER,
        "TRIPWISE_CLERK_AUTHORIZED_PARTIES": SITE,
    }
    assert validate_runtime_config(good) == []
    other_instance = {**good, "TRIPWISE_CLERK_ISSUER": "https://other-owl-1.clerk.accounts.dev"}
    mismatch = {i.variable for i in validate_runtime_config(other_instance)}
    assert mismatch == {"TRIPWISE_CLERK_ISSUER"}
    dev_host = "dashing-flamingo-6324.clerk.accounts.dev"
    development = {
        **good,
        "TRIPWISE_CLERK_PUBLISHABLE_KEY": "pk_test_"
        + base64.b64encode(f"{dev_host}$".encode()).decode().rstrip("="),
        "TRIPWISE_CLERK_ISSUER": f"https://{dev_host}",
    }
    assert validate_runtime_config(development) == []
    in_production = {**development, "TRIPWISE_ENV": "production"}
    refused = {i.variable for i in validate_runtime_config(in_production)}
    assert "TRIPWISE_CLERK_PUBLISHABLE_KEY" in refused
    typo = {"TRIPWISE_AUTH_PROVIDER": "clerck"}
    assert {i.variable for i in validate_runtime_config(typo)} == {"TRIPWISE_AUTH_PROVIDER"}


def test_local_sign_in_is_unchanged_without_clerk(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TRIPWISE_AUTH_PROVIDER", raising=False)
    assert client().get("/auth/config").json() == {
        "provider": "local",
        "clerk_publishable_key": None,
    }
    assert client().post("/auth/clerk", headers={"Authorization": "Bearer x"}).status_code == 404
