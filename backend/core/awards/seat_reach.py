"""Which award seats a traveler's own points can reach, from stored transfer rates only.

Display help, not transfer advice: nothing here changes the budget or the transfer plan. A pair
without a stored rate gives no row, so an unknown rate is never read as "impossible" or guessed.
Transfer bonuses and yearly limits are not applied.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from core.loyalty.program_aliases import AVIOS_BRIDGE_EDGES, resolve_program_id
from core.models import Provenance, TransferEdge
from core.transfer.arithmetic import minimum_source_units

# Seats.aero's own word for a program that would be ambiguous as a general alias.
_SEAT_SOURCE_IDS = {"singapore": "krisflyer"}


class SeatPointRoute(BaseModel):
    """One balance or card whose points could pay for a seat. All amounts are whole points."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source_id: str
    source_name: str
    # In the source's own points, for the whole party.
    points_needed: int = Field(gt=0)
    # Both unknown when the traveler gave no balance.
    balance: int | None = Field(default=None, ge=0)
    enough: bool | None = None
    # Points the traveler already has in the seat's own program, taken off the need.
    already_there: int = Field(default=0, ge=0)
    via_name: str | None = None
    rate_last_day: date | None = None
    # One mark per transfer; empty when the points are already in the program.
    provenance: list[Provenance] = Field(default_factory=list)


def seat_program_id(provider_program_id: str) -> str:
    """The app's id for a program, or the provider's own word when it is not a known one."""
    word = provider_program_id.strip().lower()
    return _SEAT_SOURCE_IDS.get(word) or resolve_program_id(word) or word


def _ways(source: str, target: str, edges: Sequence[TransferEdge]) -> list[list[TransferEdge]]:
    """Direct transfers, or when there is none, transfers with one stop."""
    first = [edge for edge in edges if edge.from_id == source]
    direct = [[edge] for edge in first if edge.to_id == target]
    return direct or [
        [edge, onward]
        for edge in first
        for onward in edges
        if edge.to_id not in (source, target)
        and onward.from_id == edge.to_id
        and onward.to_id == target
    ]


def _needed(points: int, way: list[TransferEdge]) -> int:
    for edge in reversed(way):
        points = minimum_source_units(points, edge)
    return points


def seat_point_routes(
    program_id: str,
    points_total: int,
    *,
    card_ids: Iterable[str],
    balances: Mapping[str, int],
    edges: Iterable[TransferEdge],
    names: Mapping[str, str],
) -> list[SeatPointRoute]:
    """Every balance or held card with a stored way to ``program_id``, enough ones first."""
    target = seat_program_id(program_id)
    held: dict[str, int | None] = {(resolve_program_id(c) or c): None for c in card_ids}
    for key, amount in balances.items():
        source = resolve_program_id(key) or key
        held[source] = (held.get(source) or 0) + amount
    known = {edge.id: edge for edge in (*edges, *AVIOS_BRIDGE_EDGES)}
    rates = sorted(known.values(), key=lambda edge: edge.id)

    there = held.pop(target, None) or 0
    routes: list[SeatPointRoute] = []
    if there >= points_total:
        routes.append(
            SeatPointRoute(
                source_id=target,
                source_name=names.get(target, target),
                points_needed=points_total,
                balance=there,
                enough=True,
            )
        )
        return routes
    for source, balance in held.items():
        ways = _ways(source, target, rates)
        if not ways:
            continue
        way = min(ways, key=lambda w: (_needed(points_total - there, w), [e.id for e in w]))
        needed = _needed(points_total - there, way)
        last_days = [day for edge in way if (day := getattr(edge, "last_day", None)) is not None]
        routes.append(
            SeatPointRoute(
                source_id=source,
                source_name=names.get(source, source),
                points_needed=needed,
                balance=balance,
                enough=None if balance is None else balance >= needed,
                already_there=there,
                via_name=names.get(way[0].to_id, way[0].to_id) if len(way) == 2 else None,
                rate_last_day=min(last_days, default=None),
                provenance=[edge.provenance for edge in way],
            )
        )
    if there and not routes:
        routes.append(
            SeatPointRoute(
                source_id=target,
                source_name=names.get(target, target),
                points_needed=points_total,
                balance=there,
                enough=False,
            )
        )
    order = {True: 0, False: 1, None: 2}
    return sorted(routes, key=lambda r: (order[r.enough], len(r.provenance), r.source_id))
