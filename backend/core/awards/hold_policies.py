"""What each airline program says about holding award seats and stopping on the way.

These rows were read on the programs' own pages and nobody has approved them. Anything a page
did not say is ``unknown``, never a guess, and every row asks the traveler to check.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.awards.contracts import CabinClass
from core.models import Provenance

_CHECKED_ON = date(2026, 12, 28)

# Seat classes that Star Alliance airlines commonly file partner award seats in.
STAR_ALLIANCE_SAVER_CODES: dict[CabinClass, str] = {"economy": "X", "business": "I", "first": "O"}
STAR_ALLIANCE_CARRIERS: frozenset[str] = frozenset(
    {
        "A3", "AC", "AI", "AV", "BR", "CA", "CM", "ET", "LH", "LO", "LX", "MS", "NH", "NZ",
        "OS", "OU", "OZ", "SA", "SN", "SQ", "TG", "TK", "TP", "UA", "ZH",
    }
)  # fmt: skip


class AwardHoldPolicy(BaseModel):
    """One program's hold and stopover rules, as last read."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    hold: Literal["available", "not_offered", "unknown"]
    hold_hours: int | None = Field(default=None, gt=0)
    hold_note: str = Field(min_length=1)
    # None means the page did not say.
    stopovers_one_way: int | None = Field(default=None, ge=0)
    stopovers_round_trip: int | None = Field(default=None, ge=0)
    max_stopover_days: int | None = Field(default=None, gt=0)
    stopover_extra_points: int | None = Field(default=None, ge=0)
    stopover_note: str = Field(min_length=1)
    needs_verification: Literal[True] = True
    provenance: Provenance


def _unverified(source_url: str, confidence: float) -> Provenance:
    return Provenance(
        source_url=source_url,
        source_type="official_page",
        last_verified=_CHECKED_ON,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=confidence,
        notes="Hold and stopover rules read by an agent; waiting for a person to approve them.",
    )


_HOLD_UNKNOWN = (
    "The program's pages do not say whether award seats can be held. Ask before you move points."
)

AWARD_HOLD_POLICIES: dict[str, AwardHoldPolicy] = {
    policy.program_id: policy
    for policy in (
        AwardHoldPolicy(
            program_id="aeroplan",
            hold="not_offered",
            hold_note="Reward bookings must be ticketed at once, so seats cannot be held.",
            stopovers_one_way=1,
            stopovers_round_trip=2,
            max_stopover_days=45,
            stopover_extra_points=5_000,
            stopover_note=(
                "One stopover in each direction, for extra points. Not in Canada or the US."
            ),
            provenance=_unverified(
                "https://www.aircanada.com/us/en/aco/home/aeroplan/legal/"
                "aeroplan-flight-reward-policy.html",
                0.7,
            ),
        ),
        AwardHoldPolicy(
            program_id="krisflyer",
            hold="unknown",
            hold_note=_HOLD_UNKNOWN,
            stopovers_one_way=0,
            stopovers_round_trip=1,
            max_stopover_days=30,
            stopover_note=(
                "One free stopover on a round-trip Saver award on Singapore Airlines. "
                "None on one-way Saver awards or partner airline awards."
            ),
            provenance=_unverified(
                "https://www.singaporeair.com/en_UK/au/ppsclub-krisflyer/termsconditions-kf/", 0.7
            ),
        ),
        AwardHoldPolicy(
            program_id="aa-aadvantage",
            hold="available",
            hold_hours=24,
            hold_note=(
                "Award bookings made 7 to 331 days before departure can be held for 1 day. "
                "Closer trips must be bought at once, and some partner airlines allow less time."
            ),
            stopover_note="The program's pages do not say whether a stopover is allowed.",
            provenance=_unverified(
                "https://www.aa.com/web/i18n/aadvantage-program/answers-support/"
                "aadvantage-faq.html",
                0.7,
            ),
        ),
        AwardHoldPolicy(
            program_id="flying-blue",
            hold="unknown",
            hold_note=_HOLD_UNKNOWN,
            stopovers_one_way=1,
            stopover_note=(
                "A free stopover of 24 hours or more can be placed between two flights on "
                "Air France, KLM or a partner airline."
            ),
            provenance=_unverified("https://www.flyingblue.com/en/news/stopover", 0.6),
        ),
        AwardHoldPolicy(
            program_id="alaska-mileage-plan",
            hold="unknown",
            hold_note=_HOLD_UNKNOWN,
            stopovers_one_way=1,
            stopovers_round_trip=2,
            max_stopover_days=14,
            stopover_note="One stopover in each direction on eligible international trips.",
            provenance=_unverified(
                "https://www.alaskaair.com/atmosrewards/content/use-points/award-charts", 0.7
            ),
        ),
        AwardHoldPolicy(
            program_id="turkish-miles-and-smiles",
            hold="unknown",
            hold_note=(
                "Turkish Airlines sells price holds, but its pages do not say they cover award "
                "seats. Ask before you move points."
            ),
            stopovers_one_way=0,
            stopovers_round_trip=1,
            stopover_note=(
                "One stopover on a round-trip award on Turkish Airlines' own flights. The general "
                "terms rule it out for awards booked online."
            ),
            provenance=_unverified(
                "https://www.turkishairlines.com/en-us/miles-and-smiles/redeem-miles/"
                "redeem-miles-on-flights/award-travel-terms-conditions/",
                0.5,
            ),
        ),
        AwardHoldPolicy(
            program_id="ana-mileage-club",
            hold="not_offered",
            hold_note="Partner award seats have no waiting list and are booked only when open.",
            stopovers_one_way=0,
            stopovers_round_trip=1,
            stopover_note=(
                "One stopover besides the destination on a round-trip partner award. "
                "None on one-way awards."
            ),
            provenance=_unverified(
                "https://www.ana.co.jp/en/us/amc/partner-flight-awards/", 0.6
            ),
        ),
    )
}


def award_hold_policy(program_id: str) -> AwardHoldPolicy | None:
    return AWARD_HOLD_POLICIES.get(program_id)


def hold_advice(program_id: str) -> str:
    """Whether seats can be held while points arrive."""
    policy = award_hold_policy(program_id)
    return policy.hold_note if policy is not None else _HOLD_UNKNOWN


def stopover_advice(program_id: str) -> str | None:
    policy = award_hold_policy(program_id)
    if policy is None:
        return None
    extra = (
        f" It adds {policy.stopover_extra_points:,} points."
        if policy.stopover_extra_points
        else ""
    )
    days = policy.max_stopover_days
    limit = f" The longest stay is {days} days." if days else ""
    return f"{policy.stopover_note}{extra}{limit} Confirm this with the program."


def saver_code_advice(carrier: str, cabin: CabinClass) -> str | None:
    """What to ask an agent for by letter. Only Star Alliance airlines share these letters."""
    code = STAR_ALLIANCE_SAVER_CODES.get(cabin)
    if code is None or carrier.strip().upper() not in STAR_ALLIANCE_CARRIERS:
        return None
    return (
        f"If you phone, ask whether a seat is open in class {code}. Star Alliance airlines usually "
        "put partner award seats in X (economy), I (business) or O (first). "
        "Confirm the letter with the agent."
    )
