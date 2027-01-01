"""A trip is as long as the traveler wants; only a one-year ceiling keeps dates sane."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from agents.request_parser import parse_trip_request
from core.db import KnowledgeBase, load_kb
from core.models import UserWallet
from core.trip_models import MAX_TRIP_NIGHTS, TripSpec, trip_length_problem
from planning.answers import TripEssentialsPayload

TODAY = date(2027, 1, 1)


@pytest.fixture(scope="module")
def kb() -> KnowledgeBase:
    return load_kb()


def _spec(nights: int) -> TripSpec:
    start = date(2027, 3, 1)
    return TripSpec(
        home_country="IN",
        origin_city="BLR",
        destination_city="G1857910",
        start_date=start,
        end_date=start + timedelta(days=nights),
        travelers=1,
        style="balanced",
        wallet=UserWallet(card_ids=[]),
    )


@pytest.mark.parametrize("nights", [1, 2, 8, 14, 30, 90, MAX_TRIP_NIGHTS])
def test_any_sensible_length_is_a_trip(nights: int) -> None:
    assert trip_length_problem(nights) is None
    assert _spec(nights).nights == nights


@pytest.mark.parametrize("nights", [0, -1, MAX_TRIP_NIGHTS + 1])
def test_only_impossible_lengths_are_refused(nights: int) -> None:
    assert trip_length_problem(nights) is not None
    with pytest.raises(ValueError):
        _spec(nights)


@pytest.mark.parametrize("text", ["1 Mar 2027 to 2 Mar 2027", "1 Mar 2027 to 31 Mar 2027"])
def test_a_written_trip_of_any_length_is_read(kb: KnowledgeBase, text: str) -> None:
    parsed = parse_trip_request(f"Bangalore to Kyoto, {text}", kb, today=TODAY)
    assert parsed.spec is not None, parsed.unresolved


def test_a_three_week_trip_is_read_from_its_length(kb: KnowledgeBase) -> None:
    parsed = parse_trip_request("Bangalore to Kyoto from 1 Mar 2027 for 21 nights", kb, today=TODAY)
    assert parsed.spec is not None, parsed.unresolved
    assert parsed.spec.nights == 21


def test_conversation_answers_take_a_long_trip() -> None:
    answer = TripEssentialsPayload.model_validate(
        {
            "origin": "BLR",
            "destination": "G1857910",
            "start_date": "2027-03-01",
            "end_date": "2027-04-15",
            "travelers": 2,
        }
    )
    assert (answer.end_date - answer.start_date).days == 45


def test_the_day_plan_reply_grows_with_the_trip() -> None:
    from agents.planner import planner_output_tokens

    assert planner_output_tokens("planner", 7) <= 8_400
    assert planner_output_tokens("planner", 30) > planner_output_tokens("planner", 7)
    assert planner_output_tokens("planner_repair", MAX_TRIP_NIGHTS) == 64_000
