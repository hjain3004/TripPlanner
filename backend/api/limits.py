"""Request limits for the single-process API: rates, body size and planning capacity.

Everything here is in memory on purpose. The API runs as exactly one worker (SQLite plus
planning threads, see docker-entrypoint.sh), so one process sees every request and no
shared store is needed. A restart clears the counters.

The rate limiter allows a burst of ``limit`` requests and refills evenly over ``window_s``.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.job_manager import PlanningCapacityError, job_manager
from api.runtime_config import is_production

LimitErrorCode = Literal["RATE_LIMITED", "PLANNING_BUSY", "PLANNING_IN_PROGRESS"]
MAX_BODY_BYTES = 1024 * 1024  # the bundled nginx allows the same
MAX_CREDENTIAL_BODY_BYTES = 16 * 1024
_CREDENTIAL_PATHS = ("/auth/", "/account/password", "/account/delete")
_MAX_TRACKED_KEYS = 20_000
BUSY_RETRY_S = 15


class LimitErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: LimitErrorCode
    message: str


class LimitErrorResponse(BaseModel):
    """Too many requests, or no free planning slot. ``Retry-After`` says how long to wait."""

    model_config = ConfigDict(extra="forbid")

    detail: LimitErrorBody


RATE_LIMIT_RESPONSES: dict[int | str, dict[str, Any]] = {429: {"model": LimitErrorResponse}}
PLANNING_LIMIT_RESPONSES: dict[int | str, dict[str, Any]] = {
    429: {"model": LimitErrorResponse},
    503: {"model": LimitErrorResponse},
}


def limit_error(
    status_code: int, code: LimitErrorCode, message: str, retry_after_s: float
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
        headers={"Retry-After": str(max(1, math.ceil(retry_after_s)))},
    )


# --------------------------------------------------------------------------- #
# Who is calling                                                                #
# --------------------------------------------------------------------------- #


def client_address(request: Request) -> str:
    """The caller's address, for limits only (never for identity).

    ``X-Forwarded-For`` is read only when TRIPWISE_BEHIND_PROXY says the bundled nginx is the
    only way in, and then only its last entry, which is the one that nginx wrote. Anything a
    client puts in front of it is ignored. IPv6 callers are grouped by /64, since one person
    normally controls a whole /64.
    """
    peer = request.client.host if request.client else "unknown"
    if os.getenv("TRIPWISE_BEHIND_PROXY", "").strip() == "1":
        forwarded = request.headers.getlist("x-forwarded-for")
        if forwarded:
            candidate = forwarded[-1].rsplit(",", 1)[-1].strip()
            try:
                ipaddress.ip_address(candidate)
                peer = candidate
            except ValueError:
                pass
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


# --------------------------------------------------------------------------- #
# Rates                                                                         #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Policy:
    """``per_caller`` applies to an account, or to an address when nobody is signed in.
    ``per_address`` also applies to signed-in callers and is higher: people share addresses."""

    per_caller: int
    per_address: int
    window_s: int


POLICIES: dict[str, Policy] = {
    "register": Policy(10, 10, 3600),
    "login": Policy(10, 30, 900),
    "credentials": Policy(10, 30, 900),  # export, password change, account deletion
    "planning": Policy(10, 30, 3600),
    "model": Policy(40, 120, 3600),
    "places": Policy(60, 180, 60),
    "tripadvisor": Policy(10, 30, 86400),
    "compute": Policy(60, 180, 60),
    "sessions": Policy(30, 90, 3600),
    "all": Policy(600, 600, 60),
}


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        # key -> the moment its allowance is full again
        self._full_at: dict[str, float] = {}

    def check(self, limits: list[tuple[str, int, int]]) -> float | None:
        """Take one from every ``(key, limit, window_s)``, or from none.

        ``None`` when allowed, otherwise the seconds until the request would be.
        """
        with self._lock:
            now = self._clock()
            wait = 0.0
            for key, limit, window in limits:
                full_at = max(self._full_at.get(key, now), now)
                wait = max(wait, full_at + window / limit - now - window)
            if wait > 1e-6:
                return wait
            for key, limit, window in limits:
                self._full_at[key] = max(self._full_at.pop(key, now), now) + window / limit
            if len(self._full_at) > _MAX_TRACKED_KEYS:
                self._trim(now)
        return None

    def _trim(self, now: float) -> None:
        self._full_at = {key: at for key, at in self._full_at.items() if at > now}
        # Still too many live keys: forget the longest-unused. They get a fresh allowance.
        for key in list(self._full_at)[: max(0, len(self._full_at) - _MAX_TRACKED_KEYS // 2)]:
            del self._full_at[key]

    def reset(self) -> None:
        with self._lock:
            self._full_at.clear()


limiter = RateLimiter()


def rate_limits_enabled() -> bool:
    """On in production (where 'off' is refused at startup); off in development unless 'on'."""
    raw = os.getenv("TRIPWISE_RATE_LIMITS", "").strip().lower()
    return True if is_production() else raw == "on"


def enforce_rate(
    request: Request, policy_name: str, *, user_id: str | None = None, subject: str | None = None
) -> None:
    """Count this request, or answer 429. ``subject`` narrows the caller key (login email)."""
    if not rate_limits_enabled():
        return
    policy = POLICIES[policy_name]
    address = client_address(request)
    caller = f"user:{user_id}" if user_id else f"address:{address}"
    if subject is not None:
        # Hashed so an email address is not kept in memory for longer than the request.
        caller += ":" + hashlib.sha256(subject.strip().lower().encode()).hexdigest()
    checks = [(f"{policy_name}|{caller}", policy.per_caller, policy.window_s)]
    if user_id is not None or subject is not None:
        checks.append((f"{policy_name}|address:{address}", policy.per_address, policy.window_s))
    wait = limiter.check(checks)
    if wait is not None:
        raise limit_error(
            429, "RATE_LIMITED", "Too many requests. Please wait and try again.", wait
        )


# --------------------------------------------------------------------------- #
# Planning capacity                                                             #
# --------------------------------------------------------------------------- #


@contextmanager
def planning_slot(request: Request, job_id: str, *, user_id: str | None) -> Iterator[None]:
    """Hold a planning slot while a job is started; the worker gives it back when it ends.

    Enter this before writing anything, so a "busy" answer leaves no half-started job. If the
    body raises, no worker took over and the slot is returned here.
    """
    owner = f"user:{user_id}" if user_id else f"address:{client_address(request)}"
    try:
        job_manager.reserve_slot(job_id, owner)
    except PlanningCapacityError as exc:
        if exc.scope == "owner":
            raise limit_error(
                429,
                "PLANNING_IN_PROGRESS",
                "You already have a plan in progress. Wait for it to finish, then try again.",
                BUSY_RETRY_S,
            ) from exc
        raise limit_error(
            503,
            "PLANNING_BUSY",
            "Other trips are being planned right now. Nothing was started; try again shortly.",
            BUSY_RETRY_S,
        ) from exc
    try:
        enforce_rate(request, "planning", user_id=user_id)
        yield
    except BaseException:
        job_manager.release_slot(job_id)
        raise


# --------------------------------------------------------------------------- #
# ASGI middleware                                                               #
# --------------------------------------------------------------------------- #

_RESPONSE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class RequestGuardMiddleware:
    """Overall rate per address, a body size limit that does not trust Content-Length, and
    headers that keep personal answers out of caches."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in _RESPONSE_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        path: str = scope["path"]
        if not path.startswith("/health") and scope["method"] != "OPTIONS":
            try:
                enforce_rate(Request(scope), "all")
            except HTTPException as exc:
                await _send_json(send_with_headers, exc.status_code, exc.detail, exc.headers)
                return

        limit = (
            MAX_CREDENTIAL_BODY_BYTES if path.startswith(_CREDENTIAL_PATHS) else MAX_BODY_BYTES
        )
        body = b""
        more = scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}
        read_body = more
        if more:
            declared = dict(scope["headers"]).get(b"content-length", b"")
            too_large = declared.isdigit() and int(declared) > limit
            while more and not too_large:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body += message.get("body", b"")
                more = message.get("more_body", False)
                too_large = len(body) > limit
            if too_large:
                detail = {
                    "code": "REQUEST_TOO_LARGE",
                    "message": f"This request is larger than the {limit // 1024} KB limit.",
                }
                await _send_json(send_with_headers, 413, detail, {"Connection": "close"})
                return

        async def replay() -> Message:
            nonlocal read_body
            if read_body:
                read_body = False
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send_with_headers)


async def _send_json(
    send: Send, status: int, detail: object, headers: Any = None
) -> None:
    body = json.dumps({"detail": detail}).encode()
    raw = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    raw += [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    await send({"type": "http.response.start", "status": status, "headers": raw})
    await send({"type": "http.response.body", "body": body})
