"""Tests for core.awards (Scenarios 1, 2, 4, 5) and architectural invariants."""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

from core.awards import (
    DEFAULT_BUY_POINTS_OFFERS,
    DEFAULT_OPERATIONAL_RULES,
    REFERENCE_AIRPORTS,
    REFERENCE_PARTNER_CHARTS,
    BuyPointsOffer,
    build_award_booking_roadmap,
    evaluate_buy_points_path,
    great_circle_distance_miles,
    lookup_partner_award_band,
    reverse_engineer_award_claim,
)
from core.models import Provenance

AWARDS_DIR = Path(__file__).resolve().parents[1] / "core" / "awards"


def _unverified_prov() -> Provenance:
    return Provenance(
        source_url="https://example.invalid/award-test",
        source_type="manual_curation",
        last_verified=date(2026, 1, 1),
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.5,
    )


def test_scenario_1_usa_to_europe_5k_source_points_sweet_spot() -> None:
    """5,000 bank points + 20% bonus covers 6,000 Virgin Saver East Coast -> LHR."""
    roadmap = build_award_booking_roadmap(
        origin="USA",
        destination="EUROPE",
        cabin="economy",
        travel_date=date(2027, 3, 15),
        booking_date=date(2026, 11, 15),
        cash_fare_minor=65_000,
        currency="USD",
        wallet_source_balances={"chase-ur": 5_000},
        source_program_id="chase-ur",
        transfer_bonus_bp=2_000,
    )

    assert roadmap.booking_program_id == "virgin-atlantic"
    assert roadmap.origin in {"JFK", "BOS", "IAD"}
    assert roadmap.destination == "LHR"
    assert roadmap.miles_required == 6_000
    assert roadmap.recommended_funding_mode == "TRANSFER_EXISTING"
    assert roadmap.source_points_needed == 5_000
    assert roadmap.active_bonus_bp == 2_000
    assert roadmap.steps[0].step_number == 1
    assert roadmap.steps[0].blocking is True
    assert roadmap.steps[0].detail.startswith("VERIFY (blocking):")
    assert roadmap.provenance_warnings


def test_outbound_vs_return_uk_apd_asymmetry() -> None:
    """Ex-LHR departures trigger UK Air Passenger Duty gotchas."""
    outbound = build_award_booking_roadmap(
        origin="JFK",
        destination="LHR",
        cabin="business",
        travel_date=date(2027, 4, 1),
        booking_date=date(2026, 11, 15),
        cash_fare_minor=350_000,
        currency="USD",
        booking_program_id="virgin-atlantic",
        miles_required=47_500,
        taxes_yq_minor=15_000,
    )
    inbound = build_award_booking_roadmap(
        origin="LHR",
        destination="JFK",
        cabin="business",
        travel_date=date(2027, 4, 10),
        booking_date=date(2026, 11, 15),
        cash_fare_minor=350_000,
        currency="USD",
        booking_program_id="virgin-atlantic",
        miles_required=47_500,
        taxes_yq_minor=95_000,
    )

    assert not any("UK Air Passenger Duty" in g for g in outbound.risks_and_gotchas)
    assert any("UK Air Passenger Duty" in g for g in inbound.risks_and_gotchas)


def test_scenario_2_del_lhr_and_del_han_pasted_targets() -> None:
    """Explicit pasted targets on DEL->LHR (VS) and DEL->HAN (AF/FB on VN)."""
    del_lhr = build_award_booking_roadmap(
        origin="DEL",
        destination="LHR",
        cabin="business",
        travel_date=date(2027, 2, 1),
        booking_date=date(2026, 11, 15),
        cash_fare_minor=30_000_000,
        currency="INR",
        operating_carrier="VS",
        booking_program_id="virgin-atlantic",
        miles_required=37_500,
        taxes_yq_minor=3_200_000,
        wallet_source_balances={"axis-edge": 40_000},
        source_program_id="axis-edge",
        user_home_country="IN",
    )
    assert del_lhr.origin == "DEL"
    assert del_lhr.destination == "LHR"
    assert del_lhr.travel_date == date(2027, 2, 1)
    assert del_lhr.miles_required == 37_500
    assert del_lhr.steps[0].blocking is True
    assert del_lhr.steps[0].detail.startswith("VERIFY (blocking):")
    assert any("IN" in g or "48h" in g for g in del_lhr.risks_and_gotchas)

    del_han = build_award_booking_roadmap(
        origin="DEL",
        destination="HAN",
        cabin="business",
        travel_date=date(2027, 1, 12),
        booking_date=date(2026, 11, 15),
        cash_fare_minor=8_500_000,
        currency="INR",
        operating_carrier="VN",
        booking_program_id="flying-blue",
        miles_required=24_000,
        taxes_yq_minor=450_000,
        wallet_source_balances={"amex-mr-in": 48_000},
        source_program_id="amex-mr-in",
        transfer_ratio_from=2,
        transfer_ratio_to=1,
        user_home_country="IN",
    )
    assert del_han.origin == "DEL"
    assert del_han.destination == "HAN"
    assert del_han.miles_required == 24_000
    assert del_han.source_points_needed == 48_000
    assert any(
        step.step_number == 5 and "VN" in step.detail for step in del_han.steps
    )


def test_scenario_4_reverse_engineer_lax_cdg_60k_jal_vs_flying_blue() -> None:
    """LAX->CDG AF J @ 60k matches JAL 4,001-6,000 mi band with YQ arbitrage & 60d lock."""
    distance = great_circle_distance_miles("LAX", "CDG")
    assert 5_500 <= distance <= 5_800
    jal_band = lookup_partner_award_band(
        REFERENCE_PARTNER_CHARTS["jal-mileage-bank"], distance, "business"
    )
    assert jal_band is not None
    assert jal_band.miles_one_way == 60_000

    explanation = reverse_engineer_award_claim(
        "LAX",
        "CDG",
        "AF",
        "business",
        claimed_miles=60_000,
    )
    assert explanation.claim_plausible is True
    assert explanation.route_distance_miles == distance
    program_ids = [m.program_id for m in explanation.matched_mechanisms]
    assert "jal-mileage-bank" in program_ids
    assert explanation.yq_arbitrage_note is not None
    assert "flying-blue" in explanation.yq_arbitrage_note
    assert any("etihad-guest" in catch for catch in explanation.hidden_catches)
    assert any("60" in catch for catch in explanation.hidden_catches)

    # Also confirm 60-day new-account lock triggers inside roadmap builder.
    locked = build_award_booking_roadmap(
        origin="LAX",
        destination="CDG",
        cabin="business",
        travel_date=date(2027, 5, 1),
        booking_date=date(2026, 11, 15),
        cash_fare_minor=450_000,
        currency="USD",
        operating_carrier="AF",
        booking_program_id="jal-mileage-bank",
        miles_required=60_000,
        taxes_yq_minor=5_000,
        program_account_age_days=15,
    )
    assert any("60-day" in g for g in locked.risks_and_gotchas)


def test_scenario_5_jfk_doh_buy_finnair_bridge_and_lax_doh_jetblue() -> None:
    """JFK->DOH $975 claim matches Finnair Avios 50%-off -> QR 1:1 bridge; LAX->DOH @ 83k B6."""
    jfk_doh = reverse_engineer_award_claim(
        "JFK",
        "DOH",
        "QR",
        "business",
        claimed_cash_total_minor=97_500,
        currency="USD",
        buy_offers=DEFAULT_BUY_POINTS_OFFERS,
    )
    assert jfk_doh.claim_plausible is True
    finnair_matches = [
        m for m in jfk_doh.matched_mechanisms if "finnair-avios" in m.funding_path
    ]
    assert finnair_matches
    assert finnair_matches[0].program_id == "qatar-avios"
    assert "finnair-avios -> ba-avios -> qatar-avios" in finnair_matches[0].funding_path
    assert finnair_matches[0].estimated_cash_total_minor == 96_500

    # Verify standalone buy-points arithmetic: 70,000 * $24.00/1k * 50% = $840 + $125 = $965.
    qr_eval = evaluate_buy_points_path(
        target_program_id="qatar-avios",
        points_needed=70_000,
        taxes_yq_minor=12_500,
        cash_fare_minor=550_000,
        currency="USD",
        offers=DEFAULT_BUY_POINTS_OFFERS,
        fx_rates={},
    )
    assert qr_eval.feasible is True
    assert qr_eval.purchase_program_id == "finnair-avios"
    assert qr_eval.points_purchase_cost_minor == 84_000
    assert qr_eval.total_cash_outlay_minor == 96_500
    assert qr_eval.net_savings_vs_cash_minor == 453_500

    # Enforce annual purchase cap cleanly.
    capped_offer = BuyPointsOffer(
        program_id="finnair-avios",
        base_price_per_1000_minor=2_400,
        currency="USD",
        discount_bp=5_000,
        annual_purchase_cap_points=50_000,
        min_purchase_points=1_000,
        increment_points=1_000,
        bridge_to_program_ids=["ba-avios", "qatar-avios"],
        provenance=_unverified_prov(),
    )
    capped_eval = evaluate_buy_points_path(
        target_program_id="qatar-avios",
        points_needed=70_000,
        taxes_yq_minor=12_500,
        cash_fare_minor=550_000,
        currency="USD",
        offers=[capped_offer],
        fx_rates={},
    )
    assert capped_eval.feasible is False
    assert capped_eval.disqualification_reason is not None

    lax_doh = reverse_engineer_award_claim(
        "LAX",
        "DOH",
        "QR",
        "business",
        claimed_miles=83_000,
    )
    assert lax_doh.claim_plausible is True
    assert any(m.program_id == "jetblue-trueblue" for m in lax_doh.matched_mechanisms)


def test_provenance_and_architecture_purity_invariants() -> None:
    """All default rules carry UNVERIFIED provenance; core.awards has zero forbidden imports."""
    assert len(REFERENCE_AIRPORTS) >= 30
    for chart in REFERENCE_PARTNER_CHARTS.values():
        assert chart.provenance.verified_by == "UNVERIFIED"
        assert chart.provenance.needs_verification is True
    for rule in DEFAULT_OPERATIONAL_RULES.values():
        assert rule.provenance.verified_by == "UNVERIFIED"
        assert rule.provenance.needs_verification is True
    for offer in DEFAULT_BUY_POINTS_OFFERS:
        assert offer.provenance.verified_by == "UNVERIFIED"
        assert offer.provenance.needs_verification is True

    forbidden_roots = {"gateway", "agents", "api", "httpx", "requests", "urllib", "openai"}
    no_float_files = {"contracts.py", "buy_points.py", "roadmap.py"}

    for py_file in sorted(AWARDS_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_roots
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert node.module.split(".")[0] not in forbidden_roots
            elif (
                py_file.name in no_float_files
                and isinstance(node, ast.Constant)
                and isinstance(node.value, float)
            ):
                raise AssertionError(
                    f"Unexpected float literal {node.value!r} in {py_file.name}"
                )
