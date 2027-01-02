"""What people can do with their own account: take their data, change password, leave.

Each route needs the session cookie and the CSRF token. Changing the password and deleting
the account also need the current password, so an unattended signed-in browser is not enough.
Wrong passwords here count towards the same lockout as wrong passwords at sign-in.
"""

from __future__ import annotations

import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from accounts.models import User, UserExport
from accounts.passwords import check_new_password
from accounts.store import AccountStore
from agents.llm_budget import forget_user_spend, spend_ledger_path
from api.access import limited
from api.auth import (
    clear_session_cookies,
    current_user,
    get_store,
    now_utc,
    require_csrf,
    set_session_cookies,
)
from api.clerk_auth import require_fresh_proof, uses_clerk
from api.job_manager import job_manager
from api.limits import RATE_LIMIT_RESPONSES
from api.saved_trips import AuthErrorResponse
from core.strict import WholeNumbers

router = APIRouter(
    prefix="/account", tags=["account"], dependencies=[Depends(limited("credentials"))]
)

MIN_PASSWORD = 12
MAX_PASSWORD = 256


class PasswordErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Literal["PASSWORD_INCORRECT"]
    message: str


class AccountForbiddenResponse(BaseModel):
    """403: a typed wrong-password answer, or the plain CSRF failure."""

    detail: PasswordErrorBody | str


_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": AuthErrorResponse},
    403: {"model": AccountForbiddenResponse},
    **RATE_LIMIT_RESPONSES,
}


class ChangePasswordIn(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    new_password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)

    @field_validator("new_password")
    @classmethod
    def _typeable_password(cls, value: str) -> str:
        return check_new_password(value)


class DeleteAccountIn(WholeNumbers):
    """The account's password, or, when Clerk signs people in, nothing: a fresh Clerk token in
    ``Authorization: Bearer ...`` proves it is them instead."""

    model_config = ConfigDict(extra="forbid")

    password: str | None = Field(default=None, min_length=1, max_length=MAX_PASSWORD)


def _check_password(store: AccountStore, user: User, password: str) -> None:
    if store.authenticate(user.email, password, now=now_utc()) is None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "PASSWORD_INCORRECT",
                "message": "That password is not correct, or too many attempts were made. "
                "After 10 wrong attempts, wait 15 minutes.",
            },
        )


def forget_spend(user_id: str) -> None:
    forget_user_spend(spend_ledger_path(os.environ), user_id)


@router.post("/export", response_model=UserExport, responses=_RESPONSES)
def export_account(
    request: Request,
    response: Response,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> UserExport:
    """Everything stored about the signed-in person, as one JSON file."""
    require_csrf(request)
    now = now_utc()
    response.headers["Content-Disposition"] = (
        f'attachment; filename="cardinerary-data-{now.date().isoformat()}.json"'
    )
    return store.export_user(user.id, now=now)


@router.post("/password", status_code=204, responses=_RESPONSES)
def change_password(
    body: ChangePasswordIn,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> Response:
    """Set a new password. Every session ends; this browser gets a fresh one."""
    require_csrf(request)
    if uses_clerk():
        raise HTTPException(status_code=404, detail="Change your password in your Clerk account")
    _check_password(store, user, body.current_password)
    now = now_utc()
    store.set_password(user.id, body.new_password, now=now)
    session, token = store.create_session(user.id, now=now)
    response = Response(status_code=204)
    set_session_cookies(response, token, session.expires_at)
    return response


@router.post("/delete", status_code=204, responses=_RESPONSES)
def delete_account(
    body: DeleteAccountIn,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    store: Annotated[AccountStore, Depends(get_store)],
) -> Response:
    """Erase the account and everything it owns. There is no undo.

    A plan still being computed stops at its next stage and its result is discarded.
    """
    require_csrf(request)
    if uses_clerk():
        require_fresh_proof(request, user.id, now=now_utc())
    else:
        _check_password(store, user, body.password or "")
    store.delete_user(user.id)
    # After the rows are gone: from here on no new job can be recorded for this person.
    job_manager.forget_user(user.id)
    forget_spend(user.id)
    response = Response(status_code=204)
    clear_session_cookies(response)
    return response
