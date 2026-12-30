"""Red-team phase 4: words a traveler reads must agree with each other and with the price."""

from __future__ import annotations

from pathlib import Path

import pytest

from agents.gateway_estimator import flight_price_note
from api.main import app
from evals.test_cp2_api import _client, _csrf
from planning.policy import party_mismatch


def test_sample_flight_note_agrees_with_the_round_trip_label() -> None:
    note = flight_price_note(provider_id="sample_flights", trip_type="one_way")
    assert note is not None
    assert "one-way" not in note
    assert "round trip" in note
    assert "each traveler" in note


def test_a_real_one_way_price_still_says_so() -> None:
    note = flight_price_note(provider_id="gondola", trip_type="one_way")
    assert note is not None
    assert "one way" in note
    assert flight_price_note(provider_id="gondola", trip_type="round_trip") is None


@pytest.mark.parametrize(("people", "said"), [(3, "3 people"), (1, "1 person")])
def test_party_mismatch_is_said_in_the_travelers_words(people: int, said: str) -> None:
    message = party_mismatch(travelers=2, people=people)
    assert "2 travelers" in message
    assert said in message
    assert "_" not in message


def test_the_answers_route_names_a_party_mismatch(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    try:
        headers = _csrf(client)
        session = client.post("/planning/sessions", headers=headers).json()
        address = f"/planning/sessions/{session['id']}/answers"
        first = client.post(
            address,
            headers=headers,
            json={
                "question_id": "trip_essentials",
                "expected_version": 0,
                "client_event_id": "trip",
                "payload": {
                    "origin": "DEL",
                    "destination": "SIN",
                    "start_date": "2027-11-01",
                    "end_date": "2027-11-05",
                    "travelers": 2,
                },
            },
        ).json()
        response = client.post(
            address,
            headers=headers,
            json={
                "question_id": "purpose_and_party",
                "expected_version": first["version"],
                "client_event_id": "party",
                "payload": {"purpose": "leisure", "adults": 3, "children_ages": []},
            },
        )
        assert response.status_code == 422
        problem = response.json()["detail"]
        assert problem["code"] == "PARTY_MISMATCH"
        assert problem["message"] == party_mismatch(travelers=2, people=3)
    finally:
        app.dependency_overrides.clear()
