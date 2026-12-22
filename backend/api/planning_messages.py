"""What a traveler reads when planning stops.

The pipeline keeps the raw cause (provider replies, field names, exceptions) for its trace and
the server log. Everything published on a job goes through here instead, so a message is always
specific, says what to do next, and never carries internals.
"""

from __future__ import annotations

from agents.pipeline import DESTINATION_DATA_MISSING

_BY_CODE: dict[str, str] = {
    "LLM_NOT_CONFIGURED": (
        "Trip planning is not configured on this site yet, so no plan was made. "
        "Please contact the site owner."
    ),
    "LLM_BUDGET_EXHAUSTED": (
        "The AI planning allowance is used up for now, so no plan was made. Try again tomorrow."
    ),
    "LLM_SIGN_IN_REQUIRED": "Sign in to plan this trip. Your request was not planned.",
    "LLM_UNAVAILABLE": (
        "The AI planning service is not available right now, so no plan was made. "
        "Try again in a few minutes."
    ),
    "PIPELINE_ERROR": (
        "The AI planning service did not give a usable answer, so no plan was made. "
        "Try again in a few minutes."
    ),
}
INTERNAL_ERROR_MESSAGE = (
    "Planning stopped because of a problem on our side, so no plan was made. Try again; if it "
    "happens again, tell the site owner."
)
CONFIRMED_ERROR_MESSAGE = "Confirmed planning failed; retry confirmation or review the saved brief."
UNREADABLE_REQUEST = (
    "We could not read your request. State where you leave from, where you are going, and the "
    "start and end dates, for example: Delhi to Singapore, 10 Feb 2027 to 15 Feb 2027."
)
CONFIRMED_MISMATCH = (
    "The AI reading of your trip did not match the facts you confirmed, so no plan was made. "
    "Confirm the brief again to retry."
)


def job_error_message(code: str, detail: str | None) -> str:
    """The published message for a failed plan. ``detail`` is used only when we wrote it."""
    if code == DESTINATION_DATA_MISSING and detail:
        return detail
    return _BY_CODE.get(code, INTERNAL_ERROR_MESSAGE)


def clarification_messages(unresolved: list[str]) -> list[str]:
    """The published questions, with failures of the model's reading put in plain words."""
    shown: list[str] = []
    for item in unresolved:
        if item.startswith("intake failed:"):
            item = UNREADABLE_REQUEST
        elif "do not match intake" in item:
            item = CONFIRMED_MISMATCH
        if item not in shown:
            shown.append(item)
    return shown
