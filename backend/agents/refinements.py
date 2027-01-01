"""How many times one trip can be changed after it is planned.

Every change that rebuilds the plan counts: an edit to the days, new dates or places, another
hotel or flight, a different card or goal. Asking why something was chosen does not count.
The number is one setting, ``TRIPWISE_REFINEMENTS_PER_TRIP`` (5 unless set).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

REFINEMENTS_ENV = "TRIPWISE_REFINEMENTS_PER_TRIP"
DEFAULT_REFINEMENTS_PER_TRIP = 5

# Post-plan actions that rebuild the plan, so each one uses a change.
PLAN_CHANGING_ACTIONS = frozenset(
    {
        "deterministic_edit",
        "scoped_itinerary_replan",
        "provider_invalidating_change",
        "wallet_or_objective_change",
        "hotel_selection",
        "flight_selection",
    }
)


class RefinementLimitReached(ValueError):
    """The trip has used every change it is allowed."""

    def __init__(self, allowed: int) -> None:
        super().__init__(
            f"This trip has used all {allowed} of its changes. Start a new plan to change it again."
        )
        self.allowed = allowed


def refinements_per_trip(env: Mapping[str, str] | None = None) -> int:
    """The number of changes one trip may have; a bad or missing setting means the default."""
    raw = (os.environ if env is None else env).get(REFINEMENTS_ENV, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_REFINEMENTS_PER_TRIP
    return value if value >= 0 else DEFAULT_REFINEMENTS_PER_TRIP


def check_refinement_allowed(used: int, env: Mapping[str, str] | None = None) -> None:
    """Refuse one more change when the trip has used them all."""
    allowed = refinements_per_trip(env)
    if used >= allowed:
        raise RefinementLimitReached(allowed)
