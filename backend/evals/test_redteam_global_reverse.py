"""Award claim analysis uses the global route and chart catalog."""
from datetime import date

from fastapi.testclient import TestClient

from agents.concierge import ConciergeIntent, execute_concierge_intent, load_advisor_kb_context
from api.main import app
from core.awards.roadmap import reverse_engineer_award_claim


def test_reverse_claim_covers_global_routes() -> None:
    result = reverse_engineer_award_claim("IST", "JFK", "TK", "business", claimed_miles=65000)
    assert result.claim_plausible
    assert any(item.program_id == "turkish-miles-and-smiles" for item in result.matched_mechanisms)


def test_reverse_claim_accepts_context_through_api() -> None:
    with TestClient(app) as client:
        result = client.post("/advisor/reverse-engineer", json={
            "origin": "IST", "destination": "JFK", "operating_carrier_iata": "TK",
            "cabin": "business", "claimed_miles": 65000, "booking_date": "2026-12-27",
            "program_statuses": {}, "passenger_ages": [30],
        })
    assert result.status_code == 200, result.text
    assert date.fromisoformat("2026-12-27")


def test_carrier_claim_distinguishes_matching_partner_programs() -> None:
    result = reverse_engineer_award_claim(
        "JFK", "DEL", "QR", "business", claimed_miles=70000,
        booking_date=date(2026, 12, 27),
    )
    assert result.claim_plausible
    assert all(item.program_id != "qatar-avios" for item in result.matched_mechanisms)
    assert any("booking program" in note.lower() for note in result.hidden_catches)


def test_explicit_booking_program_does_not_borrow_a_partners_price() -> None:
    result = reverse_engineer_award_claim(
        "JFK", "DEL", "QR", "business", claimed_miles=70000,
        booking_date=date(2026, 12, 27), booking_program_id="qatar-avios",
    )
    assert not result.claim_plausible
    assert not result.matched_mechanisms
    with TestClient(app) as client:
        response = client.post("/advisor/reverse-engineer", json={
            "origin": "JFK", "destination": "DEL", "operating_carrier_iata": "QR",
            "cabin": "business", "claimed_miles": 70000,
            "booking_date": "2026-12-27", "booking_program_id": "qatar-avios",
        })
    assert response.status_code == 200
    assert not response.json()["explanation"]["claim_plausible"]


def test_a_partner_match_names_the_other_programs_price() -> None:
    result = reverse_engineer_award_claim(
        "JFK", "DEL", "QR", "business", claimed_miles=70000,
        booking_date=date(2026, 12, 27),
    )
    assert "American Airlines AAdvantage" in result.best_explanation
    assert "Qatar Airways Privilege Club (Avios) lists 85,000" in result.best_explanation


def test_advisor_question_plans_with_the_full_chart_list() -> None:
    artifact, _ = execute_concierge_intent(
        ConciergeIntent(
            intent_kind="award_roadmap", origin="BOM", destination="SIN", cabin="economy",
            cash_fare_minor=400000, currency="USD",
        ),
        kb_ctx=load_advisor_kb_context(), today=date(2026, 12, 27),
    )
    assert artifact["booking_program_id"] == "turkish-miles-and-smiles"
    assert artifact["miles_required"] == 10000
    # Nobody named an airline, and a chart price does not show that one flies this route.
    assert any("not checked that TK flies BOM to SIN" in risk
               for risk in artifact["risks_and_gotchas"])
