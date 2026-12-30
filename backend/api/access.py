"""Which routes need sign-in, and what a signed-out visitor may use.

=================================  =====================================================
/account/*, /planning/*, /auth/me  sign-in always (``current_user``)
GET /planning/options              open: places, cards and programs, nothing personal
POST /plan, /plan/recompute,       sign-in, unless TRIPWISE_ANONYMOUS_PLANNING is 'on'
  /plan/refresh-prose,             (default: on in development, off in production)
  /places/search, /advisor/*,
  /opt/*
GET /plan/{job_id}                 a signed-in person's job answers only to them; a
                                   signed-out visitor's job answers to its random id
/auth/register, login, logout,     open
  /health*
=================================  =====================================================

A signed-out visitor is only ever given the no-cost planner, whatever is configured.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, ValidationError

from accounts.models import User
from accounts.store import AccountStore
from agents.claude_client import AnthropicMessagesClient
from agents.llm import HostedFreeTier, LLMClient, RefusalLLMClient
from agents.llm_factory import build_no_cost_client
from api.auth import SESSION_COOKIE, get_store, now_utc, require_csrf
from api.limits import (
    PLANNING_LIMIT_RESPONSES,
    RATE_LIMIT_RESPONSES,
    enforce_rate,
    limit_error,
)
from api.runtime_config import is_production

MAX_TEXT = 8_000
TOO_LARGE = {"code": "REQUEST_TOO_LARGE", "message": "This request has too many or too long parts."}


class SignInRequiredBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class SignInRequiredResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail: SignInRequiredBody


OPEN_ROUTE_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": SignInRequiredResponse},
    **RATE_LIMIT_RESPONSES,
}
SOLVER_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": SignInRequiredResponse},
    **PLANNING_LIMIT_RESPONSES,
}


def anonymous_planning_allowed() -> bool:
    raw = os.getenv("TRIPWISE_ANONYMOUS_PLANNING", "").strip().lower()
    return raw == "on" if raw else not is_production()


def sign_in_required(message: str = "Sign in to use this.") -> HTTPException:
    return HTTPException(
        status_code=401, detail={"code": "SIGN_IN_REQUIRED", "message": message}
    )


def unprocessable(exc: ValueError | OverflowError) -> Exception:
    """A 422 for a refused calculation, without a model's name or the values sent."""
    if isinstance(exc, ValidationError):
        return RequestValidationError(exc.errors(include_input=False, include_url=False))
    return HTTPException(status_code=422, detail=str(exc))


def optional_user(
    request: Request, store: Annotated[AccountStore, Depends(get_store)]
) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    session = store.session_for_token(token, now=now_utc()) if token else None
    user = store.get_user(session.user_id) if session else None
    return user if user is not None and user.status == "active" else None


def _check_shape(value: object, max_items: int) -> None:
    """Refuse bodies whose lists or texts are far beyond any real trip or wallet.

    The kernel models carry no upper bounds (they are frozen), and the work done on them
    grows faster than their size.
    """
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            too_large = len(current) > MAX_TEXT
        elif isinstance(current, (list, dict)):
            too_large = len(current) > max_items
            pending.extend(current.values() if isinstance(current, dict) else current)
        else:
            continue
        if too_large:
            raise HTTPException(status_code=413, detail=TOO_LARGE)


def open_route(policy: str | None, *, max_items: int = 200) -> Callable[..., Any]:
    """Dependency for a route signed-out visitors may use when the setting allows it."""

    async def dependency(
        request: Request, user: Annotated[User | None, Depends(optional_user)]
    ) -> User | None:
        if policy is not None:
            enforce_rate(request, policy, user_id=user.id if user else None)
        if user is None and not anonymous_planning_allowed():
            raise sign_in_required()
        if user is not None:  # the session cookie changes what the route may read and spend
            require_csrf(request)
        try:
            _check_shape(json.loads(await request.body() or b"null"), max_items)
        except (ValueError, RecursionError) as exc:
            raise HTTPException(status_code=400, detail="The body is not valid JSON.") from exc
        return user

    return dependency


SOLVER_WAIT_S = 10.0
_solver = threading.Semaphore(1)  # one exact solve can hold a CPU for ten seconds


async def solver_turn() -> AsyncIterator[None]:
    """Run exact solves one at a time; wait briefly for a turn, then say busy."""
    deadline = time.monotonic() + SOLVER_WAIT_S
    while not _solver.acquire(blocking=False):
        if time.monotonic() >= deadline:
            raise limit_error(
                503, "PLANNING_BUSY", "Other calculations are running. Try again shortly.", 5
            )
        await asyncio.sleep(0.05)
    try:
        yield
    finally:
        _solver.release()


def limited(policy: str) -> Callable[..., None]:
    """Rate limit for a route that already requires sign-in."""

    def dependency(
        request: Request, user: Annotated[User | None, Depends(optional_user)]
    ) -> None:
        enforce_rate(request, policy, user_id=user.id if user else None)

    return dependency


def signed_out_llm(llm: LLMClient) -> LLMClient:
    """The model client a signed-out visitor gets: never one that can cost money.

    A hosted free-tier endpoint stays usable in development. In production nothing here can
    prove the endpoint is free, so it is replaced as well.
    """
    if not isinstance(llm, (AnthropicMessagesClient, RefusalLLMClient)) and not (
        is_production() and isinstance(llm, HostedFreeTier)
    ):
        return llm
    return build_no_cost_client()
