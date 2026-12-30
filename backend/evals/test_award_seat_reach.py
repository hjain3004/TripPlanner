"""Which award seats a wallet's points can reach. Invented programs, rates and balances."""

from __future__ import annotations

from datetime import date
from typing import Any

from core.awards.seat_reach import SeatPointRoute, seat_point_routes
from core.loyalty.contracts import ReferenceTransferEdge
from core.models import Provenance, TransferEdge

MARK = Provenance(
    source_url="https://bank.example/partners",
    source_type="official_page",
    last_verified=date(2026, 12, 1),
    verified_by="UNVERIFIED",
    needs_verification=True,
    confidence=0.7,
)


def _edge(source: str, target: str, ratio: tuple[int, int] = (1, 1), **over: Any) -> Any:
    row = {
        "id": f"{source}>{target}",
        "from_id": source,
        "to_id": target,
        "ratio_from": ratio[0],
        "ratio_to": ratio[1],
        "min_transfer": 1000,
        "increment": 500,
        "transfer_time_hours_typical": 0,
        "transfer_time_hours_max": 0,
        "provenance": MARK,
    }
    return ReferenceTransferEdge.model_validate(row | over)


NAMES = {"card-a": "Card A Points", "hub": "Hub Miles", "air": "Air Miles"}


def _routes(
    need: int, balances: dict[str, int], edges: list[TransferEdge], cards: tuple[str, ...] = ()
) -> list[SeatPointRoute]:
    return seat_point_routes(
        "air", need, card_ids=cards, balances=balances, edges=edges, names=NAMES
    )


def test_the_points_needed_follow_the_rate_and_round_up_to_a_whole_step() -> None:
    (route,) = _routes(29_040, {"card-a": 60_000}, [_edge("card-a", "air", (2, 1))])
    # 29,040 x 2 = 58,080, and the bank moves points in steps of 500.
    assert (route.points_needed, route.balance, route.enough) == (58_500, 60_000, True)
    assert route.source_name == "Card A Points" and route.via_name is None
    assert route.provenance == [MARK]


def test_too_few_points_are_said_to_be_too_few() -> None:
    (route,) = _routes(29_040, {"card-a": 58_499}, [_edge("card-a", "air", (2, 1))])
    assert route.enough is False


def test_a_held_card_without_a_balance_gives_the_need_but_no_verdict() -> None:
    (route,) = _routes(10_000, {}, [_edge("card-a", "air")], cards=("card-a", "card-b"))
    assert (route.source_id, route.points_needed) == ("card-a", 10_000)
    assert route.balance is None and route.enough is None


def test_an_unknown_rate_gives_nothing() -> None:
    assert _routes(10_000, {"card-b": 900_000}, [_edge("card-a", "air")]) == []
    assert _routes(10_000, {"card-a": 900_000}, []) == []


def test_points_already_in_the_program_need_no_transfer() -> None:
    routes = _routes(10_000, {"air": 12_000, "card-a": 90_000}, [_edge("card-a", "air")])
    assert [(r.source_id, r.points_needed, r.enough) for r in routes] == [("air", 10_000, True)]
    assert routes[0].provenance == []


def test_a_part_balance_in_the_program_is_topped_up() -> None:
    (route,) = _routes(10_000, {"air": 4_000, "card-a": 6_000}, [_edge("card-a", "air")])
    assert (route.source_id, route.points_needed, route.already_there) == ("card-a", 6_000, 4_000)
    assert route.enough is True


def test_a_part_balance_with_no_way_to_top_it_up_is_still_shown() -> None:
    (route,) = _routes(10_000, {"air": 4_000}, [])
    assert (route.source_id, route.balance, route.enough) == ("air", 4_000, False)


def test_a_stop_in_another_program_is_named_and_used_only_when_there_is_no_direct_way() -> None:
    hop = [_edge("card-a", "hub"), _edge("hub", "air")]
    (route,) = _routes(10_000, {"card-a": 20_000}, hop)
    assert route.via_name == "Hub Miles" and len(route.provenance) == 2
    (direct,) = _routes(10_000, {"card-a": 20_000}, [*hop, _edge("card-a", "air", (2, 1))])
    assert direct.via_name is None and direct.points_needed == 20_000


def test_enough_comes_first_and_the_end_of_a_rate_is_carried() -> None:
    edges = [_edge("card-a", "air", last_day=date(2026, 12, 31)), _edge("card-b", "air")]
    routes = _routes(10_000, {"card-b": 1, "card-a": 50_000}, edges)
    assert [r.source_id for r in routes] == ["card-a", "card-b"]
    assert routes[0].rate_last_day == date(2026, 12, 31) and routes[1].rate_last_day is None
