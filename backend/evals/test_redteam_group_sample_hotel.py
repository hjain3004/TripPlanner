"""A group must not see a single-room sample price without a clear limitation."""
from datetime import date
from pathlib import Path

import pytest

from agents.estimator import estimate_costed_trip
from agents.gateway_estimator import estimate_costed_trip_via_gateway
from evals.test_travel_gateway_parity import _itinerary, _kb, _spec


@pytest.mark.parametrize("estimator", [estimate_costed_trip, estimate_costed_trip_via_gateway])
def test_group_sample_hotel_warns_about_one_room(estimator: object, tmp_path: Path) -> None:
    spec = _spec().model_copy(update={"travelers": 10})
    result = estimator(spec, _itinerary(), _kb(tmp_path), booking_date=date(2026, 7, 25))  # type: ignore[operator]
    assert any(
        "one room" in note.lower() and "higher" in note.lower() for note in result.assumptions
    )


def test_confirmed_group_and_infant_get_limitations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from agents.gateway_estimator import estimate_confirmed_inventory
    from evals.test_group_prices import NOW, _snapshot
    from evals.test_group_prices import _itinerary as group_itinerary
    from evals.test_group_prices import _spec as group_spec
    from gateway.travel.contracts import TravelerMix

    party = TravelerMix(adults=3, infants=1)
    kb, snapshot = _snapshot(monkeypatch, tmp_path, party, 1, [1])
    result = estimate_confirmed_inventory(
        group_spec(travelers=4), group_itinerary(), kb, snapshot, booking_date=NOW.date()
    )
    assert any("one room" in note.lower() for note in result.summary.limitations)
    assert any("infant" in note.lower() for note in result.summary.limitations)
