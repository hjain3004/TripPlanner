"""Sign-in through Clerk (owner's choice, 2027-01-01).

Clerk runs the sign-in and sign-up screens in the browser: email checks, password resets,
two-step sign-in and bot checks are Clerk's. This backend never calls Clerk. It checks the
session token Clerk gives the browser against Clerk's public key (no network), then starts its
own session exactly as a password sign-in did, so every other route is unchanged.

Settings (all required when TRIPWISE_AUTH_PROVIDER is "clerk"):

* TRIPWISE_CLERK_PUBLISHABLE_KEY - pk_live_..., shown to the browser.
* TRIPWISE_CLERK_JWT_KEY - the instance's JWT public key (PEM) from Clerk's API keys page.
* TRIPWISE_CLERK_ISSUER - the Frontend API URL, such as https://clerk.cardinerary.app.
* TRIPWISE_CLERK_AUTHORIZED_PARTIES - the site's origins, comma-separated.

The session token must carry the person's verified address. In Clerk's dashboard, under
Sessions, customize the session token with:
``{"email": "{{user.primary_email_address}}", "email_verified": "{{user.email_verified}}"}``
"""

from __future__ import annotations

import base64
import hashlib
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import HTTPException, Request

PROVIDER_ENV = "TRIPWISE_AUTH_PROVIDER"
PUBLISHABLE_KEY_ENV = "TRIPWISE_CLERK_PUBLISHABLE_KEY"
JWT_KEY_ENV = "TRIPWISE_CLERK_JWT_KEY"
ISSUER_ENV = "TRIPWISE_CLERK_ISSUER"
PARTIES_ENV = "TRIPWISE_CLERK_AUTHORIZED_PARTIES"
CLOCK_SKEW_S = 5
# Deleting an account needs a token minted this recently: a fresh proof that the person is here.
FRESH_PROOF = timedelta(minutes=10)


def auth_provider(env: Mapping[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    return "clerk" if source.get(PROVIDER_ENV, "").strip().lower() == "clerk" else "local"


def uses_clerk() -> bool:
    return auth_provider() == "clerk"


@dataclass(frozen=True)
class ClerkSettings:
    publishable_key: str
    jwt_key: str
    issuer: str
    authorized_parties: frozenset[str]


def _pem(raw: str) -> str:
    # Parameter Store keeps one line; a PEM pasted with literal \n is accepted as well.
    return raw.strip().replace("\\n", "\n")


def settings_problems(env: Mapping[str, str]) -> list[tuple[str, str]]:
    """What is missing or malformed, as (variable, problem); never the values themselves."""
    problems: list[tuple[str, str]] = []
    key = env.get(PUBLISHABLE_KEY_ENV, "").strip()
    if not key.startswith(("pk_live_", "pk_test_")) or frontend_api_host(key) is None:
        problems.append((PUBLISHABLE_KEY_ENV, "must be a Clerk publishable key (pk_live_...)"))
    pem = _pem(env.get(JWT_KEY_ENV, ""))
    try:
        load_pem_public_key(pem.encode())
    except (ValueError, TypeError):
        problems.append((JWT_KEY_ENV, "must be the instance's PEM public key"))
    issuer = env.get(ISSUER_ENV, "").strip()
    if not issuer.startswith("https://") or issuer.endswith("/"):
        problems.append((ISSUER_ENV, "must be the Frontend API URL: https://, no trailing /"))
    elif frontend_api_host(key) not in (None, issuer.removeprefix("https://")):
        # A key from one instance and an issuer from another would refuse every sign-in.
        problems.append((ISSUER_ENV, "must be the Frontend API the publishable key names"))
    parties = [p.strip() for p in env.get(PARTIES_ENV, "").split(",") if p.strip()]
    if not parties or any(not p.startswith(("https://", "http://localhost")) for p in parties):
        problems.append((PARTIES_ENV, "must list the site's https:// origins"))
    return problems


def load_settings() -> ClerkSettings:
    env = os.environ
    return ClerkSettings(
        publishable_key=env.get(PUBLISHABLE_KEY_ENV, "").strip(),
        jwt_key=_pem(env.get(JWT_KEY_ENV, "")),
        issuer=env.get(ISSUER_ENV, "").strip(),
        authorized_parties=frozenset(
            p.strip() for p in env.get(PARTIES_ENV, "").split(",") if p.strip()
        ),
    )


def frontend_api_host(publishable_key: str) -> str | None:
    """Clerk's Frontend API host, which a publishable key encodes (base64 of "<host>$")."""
    encoded = publishable_key.split("_", 2)[-1]
    try:
        decoded = base64.b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    host = decoded.removesuffix("$")
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789.-")
    if not decoded.endswith("$") or not host or not set(host) <= allowed:
        return None
    return host


@dataclass(frozen=True)
class ClerkIdentity:
    subject: str
    email: str
    issued_at: datetime


class ClerkTokenError(Exception):
    """The token is missing, forged, expired, for another site, or lacks a verified email."""


def verify_token(token: str, settings: ClerkSettings, *, now: datetime) -> ClerkIdentity:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_key,
            algorithms=["RS256"],  # never the token's own choice of algorithm
            issuer=settings.issuer,
            leeway=CLOCK_SKEW_S,
            options={"require": ["exp", "iat", "nbf", "sub", "iss"], "verify_aud": False},
        )
    except jwt.PyJWTError as exc:
        raise ClerkTokenError(type(exc).__name__) from exc
    issued = datetime.fromtimestamp(int(claims["iat"]), UTC)
    if issued > now + timedelta(seconds=CLOCK_SKEW_S):
        raise ClerkTokenError("issued in the future")
    azp = claims.get("azp")
    if not isinstance(azp, str) or azp not in settings.authorized_parties:
        raise ClerkTokenError("not issued for this site")
    email = claims.get("email")
    verified = claims.get("email_verified")  # not set up in Clerk counts as unverified
    if not isinstance(email, str) or "@" not in email:
        raise ClerkTokenError("no email in the session token")
    if verified not in (True, "true"):
        raise ClerkTokenError("email not verified")
    subject = claims["sub"]
    if not isinstance(subject, str) or not subject:
        raise ClerkTokenError("no subject")
    return ClerkIdentity(subject=subject, email=email.strip().lower(), issued_at=issued)


def local_user_id(subject: str) -> str:
    """One account per Clerk user, whatever email it later shows. 32 hex, like other ids."""
    return hashlib.sha256(f"clerk:{subject}".encode()).hexdigest()[:32]


def bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Sign in again")
    return token.strip()


def identity_from_request(request: Request, *, now: datetime) -> ClerkIdentity:
    try:
        return verify_token(bearer_token(request), load_settings(), now=now)
    except ClerkTokenError:
        # One answer whatever was wrong: the reason is for the log, not the caller.
        raise HTTPException(status_code=401, detail="Sign in again") from None


def require_fresh_proof(request: Request, user_id: str, *, now: datetime) -> None:
    """For deleting an account: a token for this very person, minted in the last ten minutes."""
    identity = identity_from_request(request, now=now)
    if local_user_id(identity.subject) != user_id or now - identity.issued_at > FRESH_PROOF:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "PROOF_REQUIRED",
                "message": "Confirm it's you again, then delete the account.",
            },
        )
