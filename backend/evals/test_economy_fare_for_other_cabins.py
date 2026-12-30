"""A trip in premium economy or business is priced with an economy flight, and says so."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agents.gateway_estimator import GatewayEstimateResult, estimate_confirmed_inventory
from api.confirmed_planning import build_travel_service
from core.db import KnowledgeBase
from evals.test_gateway_pipeline_wiring import _fixture_factories, _itinerary, _seeded_kb, _spec
from gateway.travel.contracts import Cabin, FlightSearchRequest, HotelSearchRequest, TravelerMix

NOW = datetime(2026, 12, 1, tzinfo=UTC)
LIVE = (
    "TRIPWISE_GATEWAY_LIVE_ENABLED",
    "TRIPWISE_KIWI_LIVE_ENABLED",
    "TRIPWISE_TRIVAGO_LIVE_ENABLED",
)
SAMPLE = "sample_travel_adapter"


def _plan(
    kb: KnowledgeBase, tmp_path: Path, cabin: Cabin, *, kiwi: str = "economy", travelers: int = 1
) -> GatewayEstimateResult:
    spec, itinerary = _spec(travelers=travelers), _itinerary()
    service = build_travel_service(
        kb,
        plan_id=f"plan-{cabin}",
        now=lambda: NOW,
        gateway_factories=_fixture_factories(tmp_path, kiwi_cabin=kiwi),
        gateway_budget_db_path=tmp_path / "budget.sqlite",
    )
    party = TravelerMix(adults=travelers)
    snapshot = asyncio.run(
        service.search(
            FlightSearchRequest(
                origin="DEL",
                destination="SIN",
                depart_date=spec.start_date,
                return_date=spec.end_date,
                travelers=party,
                cabin=cabin,
                currency="INR",
            ),
            HotelSearchRequest(
                city="Singapore",
                check_in=spec.start_date,
                check_out=spec.end_date,
                travelers=party,
                rooms=1,
                area_ids=[itinerary.hotel_area_id],
                style="balanced",
                currency="INR",
            ),
        )
    )
    return estimate_confirmed_inventory(spec, itinerary, kb, snapshot, booking_date=NOW.date())


@pytest.mark.parametrize(
    ("cabin", "note"),
    [
        (
            "premium",
            "The flight is priced in economy, because our sample prices have no premium economy "
            "fare for this route. A premium economy seat usually costs more.",
        ),
        (
            "business",
            "The flight is priced in economy, because our sample prices have no business fare "
            "for this route. A business seat usually costs more.",
        ),
    ],
)
@pytest.mark.parametrize("travelers", [1, 2])
def test_other_cabins_cost_the_same_as_economy_and_say_so(
    tmp_path: Path, cabin: Cabin, note: str, travelers: int
) -> None:
    kb = _seeded_kb(tmp_path)
    economy = _plan(kb, tmp_path, "economy", travelers=travelers)
    other = _plan(kb, tmp_path, cabin, travelers=travelers)

    def money(result: GatewayEstimateResult) -> list[int]:
        return [line.amount_minor for line in result.estimate.costed_trip.lines]

    assert money(other) == money(economy)
    assert other.estimate.assumptions.count(note) == 1
    assert other.summary.flight is not None
    assert note in other.summary.flight.limitations
    assert other.estimate.costed_trip.lines[0].label.endswith("round-trip flight in economy")
    assert not any("priced in economy" in text for text in economy.estimate.assumptions)
    assert economy.estimate.costed_trip.lines[0].label.endswith("round-trip flight")


def test_a_found_price_in_the_chosen_cabin_wins(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in LIVE:
        monkeypatch.setenv(name, "1")
    plan = _plan(_seeded_kb(tmp_path), tmp_path, "business", kiwi="business")
    assert plan.summary.flight is not None and plan.summary.flight.provider_id == "kiwi"
    assert not any("priced in economy" in text for text in plan.estimate.assumptions)
    assert "economy" not in plan.estimate.costed_trip.lines[0].label


def test_the_note_stays_when_only_the_hotel_was_found_live(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in LIVE:
        monkeypatch.setenv(name, "1")
    plan = _plan(_seeded_kb(tmp_path), tmp_path, "business", kiwi="economy")
    assert plan.summary.flight is not None and plan.summary.flight.provider_id == SAMPLE
    assert plan.summary.hotel is not None and plan.summary.hotel.provider_id != SAMPLE
    assert sum("priced in economy" in text for text in plan.estimate.assumptions) == 1
