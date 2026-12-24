"""How many card points a hotel-program amount takes, and what a balance becomes."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from core.awards.buy_points import BASIS_POINTS
from core.awards.deal_finder import _apply_min_transfer
from core.awards.roadmap import _min_source_for_miles


class PointsTransferOption(BaseModel):
    """One card currency's answer. Amounts are ``None`` when they were not asked or known."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_program_id: str
    source_name: str
    route_found: bool
    ratio_from: int | None = None
    ratio_to: int | None = None
    bonus_bp: int = Field(default=0, ge=0)
    source_points_needed: int | None = None
    source_points_available: int | None = None
    shortfall: int | None = None
    source_points_moved: int | None = None
    points_received: int | None = None
    note: str | None = None


class PointsTransferAnswer(BaseModel):
    """Answer to a points-transfer question, one option per card currency."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_program_id: str
    target_name: str
    target_points: int | None = None
    options: Sequence[PointsTransferOption] = ()
    several_nights: bool = False
    hotel_price_missing: bool = False


def evaluate_points_transfer(
    *,
    source_program_id: str,
    source_name: str,
    ratio_from: int,
    ratio_to: int,
    increment: int,
    min_transfer: int,
    bonus_bp: int = 0,
    target_points: int | None = None,
    available_points: int | None = None,
    note: str | None = None,
) -> PointsTransferOption:
    """Apply one transfer rate, respecting its minimum and step size."""
    needed: int | None = None
    if target_points is not None:
        needed = _apply_min_transfer(
            _min_source_for_miles(
                target_points,
                ratio_from=ratio_from,
                ratio_to=ratio_to,
                bonus_bp=bonus_bp,
                increment=increment,
            ),
            min_transfer=min_transfer,
            increment=increment,
        )
    moved: int | None = None
    received: int | None = None
    if available_points is not None:
        moved = available_points // increment * increment
        if moved < min_transfer:
            moved = 0
        received = moved * ratio_to * (BASIS_POINTS + bonus_bp) // ratio_from // BASIS_POINTS
    return PointsTransferOption(
        source_program_id=source_program_id,
        source_name=source_name,
        route_found=True,
        ratio_from=ratio_from,
        ratio_to=ratio_to,
        bonus_bp=bonus_bp,
        source_points_needed=needed,
        source_points_available=available_points,
        shortfall=(
            max(0, needed - available_points)
            if needed is not None and available_points is not None
            else None
        ),
        source_points_moved=moved,
        points_received=received,
        note=note,
    )
