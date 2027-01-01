"""A travel window and a length: the trip leaves on the day with the lowest live fare found."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from agents.request_parser import parse_trip_request, read_date_window
from core.db import KnowledgeBase, load_kb
from gateway.travel.contracts import (
    EvidenceMeta,
    FlightQuote,
    FlightSearchRequest,
    FlightSegment,
    TravelerMix,
)
from gateway.travel.date_search import candidate_departures, cheapest_departure
from gateway.travel.errors import TravelGatewayError
from gateway.travel.live_orchestrator import GatewayProviderFactories

TODAY = date(2027, 1, 1)
NOW = datetime(2027, 1, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def kb() -> KnowledgeBase:
    return load_kb()


@pytest.mark.parametrize(
    ("text", "window"),
    [
        ("a week in March", (date(2027, 3, 1), date(2027, 3, 31), 7)),
        ("10 nights in April 2027", (date(2027, 4, 1), date(2027, 4, 30), 10)),
        ("two weeks during May", (date(2027, 5, 1), date(2027, 5, 31), 14)),
        ("5 nights between 1 and 20 March 2027", (date(2027, 3, 1), date(2027, 3, 20), 5)),
    ],
)
def test_a_window_and_a_length_are_read(text: str, window: tuple[date, date, int]) -> None:
    assert read_date_window(text, TODAY) == window


@pytest.mark.parametrize(
    "text",
    ["in March", "10 to 17 March 2027", "I may go for a week", "from 3 March 2027 for 5 nights"],
)
def test_exact_days_or_no_length_are_not_a_window(text: str) -> None:
    assert read_date_window(text, TODAY) is None


def test_a_written_trip_with_a_window_is_read(kb: KnowledgeBase) -> None:
    parsed = parse_trip_request("Bangalore to Kyoto, a week in March", kb, today=TODAY)
    assert parsed.spec is not None, parsed.unresolved
    assert parsed.spec.date_window_end == date(2027, 3, 31)
    assert parsed.spec.nights == 7
    assert any("lowest flight price" in note for note in parsed.assumptions)


def test_days_to_price_are_spread_across_the_window() -> None:
    assert candidate_departures(date(2027, 3, 1), date(2027, 3, 24), 3) == [
        date(2027, 3, 1),
        date(2027, 3, 13),
        date(2027, 3, 24),
    ]
    assert candidate_departures(date(2027, 3, 1), date(2027, 3, 1), 3) == [date(2027, 3, 1)]


def _fare(day: date, minor: int) -> FlightQuote:
    at = datetime(day.year, day.month, day.day, 10, 0, tzinfo=UTC)
    return FlightQuote(
        id=f"kiwi-{day.isoformat()}",
        segments=[
            FlightSegment(
                origin="BLR",
                destination="KIX",
                departure_at=at,
                arrival_at=at.replace(hour=22),
                marketing_airline="SQ",
                flight_number="SQ1",
                cabin="economy",
                duration_min=720,
            )
        ],
        trip_type="round_trip",
        travelers=TravelerMix(adults=1),
        total_minor=minor,
        currency="INR",
        evidence=EvidenceMeta(
            provider_id="kiwi",
            source_url="https://example.invalid/kiwi",
            retrieved_at=NOW,
            status="live",
            terms_version="test",
            completeness="complete",
            needs_verification=True,
        ),
    )


class _Kiwi:
    provider_id = "kiwi"

    def __init__(self, prices: dict[date, int], limit_after: int | None = None) -> None:
        self.prices, self.limit_after, self.asked = prices, limit_after, []  # type: ignore[var-annotated]

    async def search_flights(self, request: FlightSearchRequest) -> list[FlightQuote]:
        if self.limit_after is not None and len(self.asked) >= self.limit_after:
            raise TravelGatewayError("budget_exhausted", "daily limit")
        self.asked.append(request.depart_date)
        price = self.prices.get(request.depart_date)
        return [] if price is None else [_fare(request.depart_date, price)]


def _request() -> FlightSearchRequest:
    return FlightSearchRequest(
        origin="BLR",
        destination="G1857910",
        depart_date=date(2027, 3, 1),
        return_date=date(2027, 3, 8),
        travelers=TravelerMix(adults=1),
        cabin="economy",
        currency="INR",
    )


def _choose(kiwi: _Kiwi, monkeypatch: pytest.MonkeyPatch) -> object:
    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    return cheapest_departure(
        _request(),
        latest_end=date(2027, 3, 31),
        nights=7,
        country="IN",
        plan_id="window-test",
        now=lambda: NOW,
        factories=GatewayProviderFactories(kiwi=lambda *_args: kiwi),  # type: ignore[arg-type,return-value]
    )


def test_the_cheapest_day_found_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    kiwi = _Kiwi({date(2027, 3, 1): 52_000_00, date(2027, 3, 13): 41_000_00})
    choice = _choose(kiwi, monkeypatch)
    assert kiwi.asked == [date(2027, 3, 1), date(2027, 3, 13), date(2027, 3, 24)]
    assert choice.depart == date(2027, 3, 13)  # type: ignore[attr-defined]
    assert choice.fare.total_minor == 41_000_00  # type: ignore[attr-defined]


def test_the_daily_limit_stops_the_search_and_nothing_is_made_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kiwi = _Kiwi({}, limit_after=0)
    choice = _choose(kiwi, monkeypatch)
    assert choice.depart == date(2027, 3, 1) and choice.fare is None  # type: ignore[attr-defined]
    assert "first day" in choice.note  # type: ignore[attr-defined]


def test_a_model_reading_keeps_the_window_not_its_own_guess(kb: KnowledgeBase) -> None:
    from agents.intake import run_intake
    from agents.llm import ScriptedLLMClient

    guess = {
        "home_country": "IN",
        "origin_city": "BLR",
        "destination_city": "G1857910",
        "start_date": "2027-03-05",
        "end_date": "2027-03-08",
        "travelers": 1,
        "style": "balanced",
        "wallet": {"card_ids": []},
        "unresolved": ["missing exact travel dates"],
    }
    result = run_intake(
        "Bangalore to Kyoto, a week in March",
        kb,
        ScriptedLLMClient({"intake": [guess]}),
        today=TODAY,
    )
    assert result.trip_spec is not None, result.unresolved
    spec = result.trip_spec
    assert (spec.start_date, spec.end_date, spec.date_window_end) == (
        date(2027, 3, 1),
        date(2027, 3, 8),
        date(2027, 3, 31),
    )
    assert any("lowest flight price" in note for note in result.assumptions)
