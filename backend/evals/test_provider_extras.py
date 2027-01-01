"""The extra searches of the switched-off price sources, against saved answers only."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agents.confirmed_trip import hotel_area_center
from api.runtime_config import flagged_live_providers, validate_runtime_config
from core.db import KnowledgeBase
from evals.test_gateway_pipeline_wiring import _seeded_kb
from gateway.travel.adapters.seats_aero.adapter import SeatsAeroAdapter
from gateway.travel.adapters.seats_aero.normalize import (
    AwardLayover,
    normalize_seats_aero_layovers,
)
from gateway.travel.adapters.trivago.adapter import TrivagoAdapter
from gateway.travel.contracts import AwardSearchRequest, HotelSearchRequest, TravelerMix
from gateway.travel.errors import TravelGatewayError
from gateway.travel.mcp_readonly import McpCallBudget, RawMcpToolResponse

NOW = datetime(2026, 11, 27, 9, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "gateway/travel/adapters"
REF = "3JoLQ3ObwbZMOAQvaMQoRkKadXo"
AWARD = AwardSearchRequest(
    origin="DEL",
    destination="SIN",
    depart_date=date(2026, 12, 28),
    travelers=TravelerMix(adults=1),
    cabin="economy",
)
STAY = HotelSearchRequest(
    city="Singapore",
    check_in=date(2026, 12, 27),
    check_out=date(2026, 12, 30),
    travelers=TravelerMix(adults=1),
    rooms=1,
    style="balanced",
    currency="INR",
)


class _Replies:
    """Gives saved answers in order and remembers what was asked."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> RawMcpToolResponse:
        self.calls.append((tool_name, arguments))
        return RawMcpToolResponse(
            provider_id="saved", tool_name=tool_name, text_blocks=[self.answers.pop(0)]
        )


def _saved(path: str) -> str:
    return str(json.loads((FIXTURES / path).read_text())["content"][0]["text"])


def _row(day: str, miles: int = 35_000, **over: Any) -> dict[str, Any]:
    return {
        "flight_ref": f"ref-{day}-{miles}",
        "origin": "DEL",
        "destination": "SIN",
        "cabin": "economy",
        "departs_at": f"{day} 10:00",
        "stops": 0,
        "miles_price": miles,
        "mileage_program": "united",
        "operating_carriers": ["AI"],
        "taxes": "$22.46 USD",
        "minutes_old": 60,
        "remaining_seats": 2,
        **over,
    }


def _awards(replies: _Replies, *, live: bool = True) -> SeatsAeroAdapter:
    return SeatsAeroAdapter(
        transport=replies,
        budget=McpCallBudget(provider_id="seats_aero"),
        plan_id="p",
        now=lambda: NOW,
        live_enabled=live,
    )


def _hotels(replies: _Replies, *, live: bool = True, placed: bool = True) -> TrivagoAdapter:
    return TrivagoAdapter(
        transport=replies,
        budget=McpCallBudget(provider_id="trivago"),
        plan_id="p",
        now=lambda: NOW,
        live_enabled=live,
        area_center={"marina_bay": (1.2834, 103.8607)}.get if placed else None,
    )


# --- flexible award days ------------------------------------------------------------- #


def test_the_calendar_covers_a_range_in_one_search_and_stops_at_sixty_days() -> None:
    rows = [_row("2027-01-20"), _row("2026-12-28", 40_000), _row("2027-02-20")]
    replies = _Replies("\n".join(json.dumps(row) for row in rows))
    found = asyncio.run(
        _awards(replies).search_award_calendar(
            AWARD, first_date=date(2026, 11, 1), last_date=date(2027, 3, 1)
        )
    )
    assert [q.depart_date for q in found] == [date(2026, 12, 28), date(2027, 1, 20)]
    assert all(q.evidence.needs_verification for q in found)
    ((tool, args),) = replies.calls
    assert tool == "get_flights"
    assert args["start_date"] == "2026-11-27"
    assert args["end_date"] == (NOW.date() + timedelta(days=60)).isoformat()
    assert args["max_results"] == 50


def test_a_calendar_wholly_out_of_reach_asks_nothing() -> None:
    replies = _Replies()
    found = asyncio.run(
        _awards(replies).search_award_calendar(
            AWARD, first_date=date(2027, 4, 1), last_date=date(2027, 4, 9)
        )
    )
    assert found == [] and replies.calls == []


# --- long waits between flights -------------------------------------------------------- #


def _details(*segments: tuple[str, str, str, str], ref: str = REF) -> str:
    keys = ("origin", "destination", "departs_at", "arrives_at")
    return json.dumps(
        {
            "flight": {"flight_ref": ref},
            "segments": [dict(zip(keys, s, strict=True)) for s in segments],
        }
    )


def _layovers(text: str) -> list[AwardLayover]:
    raw = RawMcpToolResponse(
        provider_id="seats_aero", tool_name="get_flight_details", text_blocks=[text]
    )
    return normalize_seats_aero_layovers(raw, REF)


def test_the_real_saved_answer_gives_its_wait() -> None:
    (wait,) = _layovers(_saved("seats_aero/fixtures/get_flight_details_live.json"))
    assert (wait.airport, wait.minutes, wait.is_long) == ("BOM", 145, False)


@pytest.mark.parametrize(("leaves", "long"), [("13:00", False), ("13:01", True)])
def test_a_wait_is_long_past_three_hours(leaves: str, long: bool) -> None:
    (wait,) = _layovers(
        _details(
            ("DEL", "BOM", "2026-12-28 08:00", "2026-12-28 10:00"),
            ("BOM", "SIN", f"2026-12-28 {leaves}", "2026-12-28 21:00"),
        )
    )
    assert wait.is_long is long


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        _details(("DEL", "SIN", "2026-12-28 08:00", "2026-12-28 16:00"), ref="another"),
        _details(),
        _details(
            ("DEL", "BOM", "2026-12-28 08:00", "2026-12-28 10:00"),
            ("MAA", "SIN", "2026-12-28 13:00", "2026-12-28 21:00"),
        ),
        _details(
            ("DEL", "BOM", "2026-12-28 08:00", "2026-12-28 10:00"),
            ("BOM", "SIN", "2026-12-28 09:00", "2026-12-28 21:00"),
        ),
    ],
)
def test_a_broken_answer_is_refused(text: str) -> None:
    with pytest.raises(TravelGatewayError):
        _layovers(text)


# --- hotels near the planned area ------------------------------------------------------ #

NEAR = STAY.model_copy(update={"area_ids": ["marina_bay"]})
NOTHING = json.dumps({"output": "[]"})
SOMETHING = _saved("trivago/fixtures/search_hotels_singapore_live.json").replace("rc-1-2", "rc-1-1")


def test_an_empty_city_search_looks_around_the_planned_area_once() -> None:
    replies = _Replies(NOTHING, SOMETHING)
    assert asyncio.run(_hotels(replies).search_hotels(NEAR))
    (first, city), (second, near) = replies.calls
    assert (first, second) == (
        "trivago-accommodation-search",
        "trivago-accommodation-radius-search",
    )
    assert "query" not in near
    assert (near["latitude"], near["longitude"]) == (1.2834, 103.8607)
    # Everything else about the stay is asked the same way.
    assert {k: v for k, v in near.items() if k not in {"latitude", "longitude"}} == {
        k: v for k, v in city.items() if k != "query"
    }


def test_the_area_is_not_searched_when_it_is_unknown_or_not_needed() -> None:
    nowhere = STAY.model_copy(update={"area_ids": ["nowhere"]})
    for request, answer, placed in (
        (STAY, NOTHING, True),
        (nowhere, NOTHING, True),
        (NEAR, NOTHING, False),
        (NEAR, SOMETHING, True),
    ):
        replies = _Replies(answer)
        asyncio.run(_hotels(replies, placed=placed).search_hotels(request))
        assert len(replies.calls) == 1


# --- off by default --------------------------------------------------------------------- #


def test_every_new_search_stays_shut_while_its_switch_is_off() -> None:
    replies = _Replies()
    quote_search = _awards(replies, live=False).search_award_calendar(
        AWARD, first_date=AWARD.depart_date, last_date=AWARD.depart_date
    )
    for search in (quote_search, _hotels(replies, live=False).search_hotels(NEAR)):
        with pytest.raises(TravelGatewayError):
            asyncio.run(search)
    assert replies.calls == []


@pytest.mark.parametrize("name", ["KIWI", "TRIVAGO", "SEATS_AERO", "TRIPADVISOR"])
def test_the_kill_switch_turns_each_live_source_off(name: str) -> None:
    provider = name.lower()
    assert flagged_live_providers({}) == []
    enable = f"TRIPWISE_{name}_LIVE_ENABLED"
    assert flagged_live_providers({enable: "1"}) == [provider]
    assert flagged_live_providers({enable: "1", f"TRIPWISE_{name}_KILL_SWITCH": "1"}) == []


@pytest.mark.parametrize("name", ["KIWI", "TRIVAGO", "SEATS_AERO"])
def test_the_public_site_may_use_live_flights_hotels_and_award_seats(name: str) -> None:
    enable = f"TRIPWISE_{name}_LIVE_ENABLED"
    without_gateway = validate_runtime_config({"TRIPWISE_ENV": "production", enable: "1"})
    variables = {issue.variable for issue in without_gateway}
    assert enable not in variables and "TRIPWISE_GATEWAY_LIVE_ENABLED" in variables
    with_gateway = validate_runtime_config(
        {"TRIPWISE_ENV": "production", enable: "1", "TRIPWISE_GATEWAY_LIVE_ENABLED": "1"}
    )
    assert {enable, "TRIPWISE_GATEWAY_LIVE_ENABLED"}.isdisjoint(
        {issue.variable for issue in with_gateway}
    )


def test_the_public_site_refuses_an_unreviewed_live_source() -> None:
    enable = "TRIPWISE_TRIPADVISOR_LIVE_ENABLED"
    issues = validate_runtime_config({"TRIPWISE_ENV": "production", enable: "1"})
    assert enable in {issue.variable for issue in issues}


def test_the_planned_area_gives_the_middle_of_its_places(tmp_path: Path) -> None:
    kb: KnowledgeBase = _seeded_kb(tmp_path)
    assert hotel_area_center(kb, "marina_bay") == pytest.approx((1.28, 103.86), abs=0.03)
    assert hotel_area_center(kb, "nowhere") is None
