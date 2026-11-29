"""End-to-end tests for /advisor API routes, Concierge, CLI, and groundedness gate."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents.concierge import (
    ConciergeIntent,
    ConciergeSummaryOutput,
    load_advisor_kb_context,
    verify_numeric_groundedness,
)
from agents.llm import LLMCallError, ScriptedLLMClient
from api.advisor import get_advisor_date, get_advisor_kb_ctx, get_advisor_llm
from api.main import app
from core.db import load_kb, seed_database
from scripts.ask_tripwise import main as cli_main

REAL_CARD_BANK_SQLITE = Path(
    "/Users/himanshu_jain/.codex/visualizations/2026/10/08/"
    "01a119dc-36d9-7b63-9de3-45c7852c1a3d/card-data-bank-2026-11-25/"
    "structured_cards_bank.sqlite3"
)


def _create_synthetic_card_bank_sqlite(db_path: Path) -> None:
    """Create a synthetic SQLite DB mirroring structured_cards_bank schema."""
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE transfer_partners (
                edge_id TEXT PRIMARY KEY,
                from_program_id TEXT,
                to_partner_name TEXT,
                partner_type TEXT,
                ratio_raw TEXT,
                transfer_time_raw TEXT,
                source_url TEXT,
                source_name TEXT
            );
            CREATE TABLE transfer_partner_observations (
                observation_id TEXT PRIMARY KEY,
                source_program TEXT,
                card_scope TEXT,
                partner_program TEXT,
                ratio_raw TEXT,
                source_url TEXT,
                notes TEXT,
                observation_kind TEXT
            );
            CREATE TABLE transfer_bonuses (
                bonus_id TEXT PRIMARY KEY,
                from_program_name TEXT,
                bonus_details_raw TEXT,
                start_date_raw TEXT,
                end_date_raw TEXT,
                source_url TEXT
            );
            """
        )
        conn.execute(
            "INSERT INTO transfer_partners VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "edge-chase-vs",
                "Chase UR",
                "Virgin Atlantic Flying Club",
                "airline",
                "1:1",
                "Instant",
                "https://example.invalid/chase-vs",
                "Synthetic",
            ),
        )
        conn.execute(
            "INSERT INTO transfer_bonuses VALUES (?, ?, ?, ?, ?, ?)",
            (
                "bonus-chase-vs-20",
                "Chase UR",
                "20% transfer bonus from Chase UR to Virgin Atlantic",
                "2026-11-01",
                "2026-12-31",
                "https://example.invalid/bonus",
            ),
        )
        conn.execute(
            "INSERT INTO transfer_partner_observations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "obs-infinia-finnair",
                "HDFC",
                "Infinia",
                "Finnair Plus (Avios)",
                "1:1",
                "https://example.invalid/infinia-ay",
                "Synthetic 1:1 edge",
                "base_ratio",
            ),
        )
        conn.execute(
            "INSERT INTO transfer_partner_observations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "obs-infinia-ba-direct",
                "HDFC",
                "Infinia",
                "British Airways Club",
                "2:1",
                "https://example.invalid/infinia-ba",
                "Degraded 2:1 direct edge",
                "partner_specific_table",
            ),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def isolated_kb_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    seed_db = tmp_path / "tripwise_seed.sqlite"
    seed_database(db_path=seed_db)
    base_kb = load_kb(seed_db)

    card_bank_db = tmp_path / "synthetic_card_bank.sqlite3"
    _create_synthetic_card_bank_sqlite(card_bank_db)

    monkeypatch.setenv("TRIPWISE_CARD_BANK_PATH", str(card_bank_db))
    monkeypatch.setattr("agents.concierge.DB_PATH", seed_db)
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: load_advisor_kb_context(
        base_kb, card_bank_path=card_bank_db
    )
    app.dependency_overrides[get_advisor_date] = lambda: date(2026, 11, 28)
    yield card_bank_db
    app.dependency_overrides.clear()


def test_opt_in_card_bank_overlay_and_graceful_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_db = tmp_path / "seed.sqlite"
    seed_database(db_path=seed_db)
    base_kb = load_kb(seed_db)

    monkeypatch.delenv("TRIPWISE_CARD_BANK_PATH", raising=False)
    fallback_ctx = load_advisor_kb_context(base_kb)
    assert fallback_ctx.card_bank_active is False

    missing_ctx = load_advisor_kb_context(
        base_kb, card_bank_path=tmp_path / "does_not_exist.sqlite"
    )
    assert missing_ctx.card_bank_active is False

    synth_db = tmp_path / "synth.sqlite"
    _create_synthetic_card_bank_sqlite(synth_db)
    active_ctx = load_advisor_kb_context(base_kb, card_bank_path=synth_db)
    assert active_ctx.card_bank_active is True
    assert active_ctx.edges_added >= 2
    assert active_ctx.bonuses_added >= 1


def test_real_card_bank_when_available_or_graceful_fallback(
    tmp_path: Path,
) -> None:
    """Exercise local structured_cards_bank when present; verify fallback when absent."""
    seed_db = tmp_path / "seed.sqlite"
    seed_database(db_path=seed_db)
    base_kb = load_kb(seed_db)

    if not REAL_CARD_BANK_SQLITE.is_file():
        ctx = load_advisor_kb_context(base_kb, card_bank_path=REAL_CARD_BANK_SQLITE)
        assert ctx.card_bank_active is False
        return

    ctx = load_advisor_kb_context(base_kb, card_bank_path=REAL_CARD_BANK_SQLITE)
    assert ctx.card_bank_active is True
    assert ctx.edges_added > 500
    assert ctx.bonuses_added >= 1


def test_post_wallet_audit_scenario_3_bridge_and_warnings(isolated_kb_env: Path) -> None:
    client = TestClient(app)
    resp = client.post(
        "/advisor/wallet-audit",
        json={
            "held_cards": [
                {
                    "card_id": "hdfc-infinia",
                    "points_balance": 100_000,
                    "card_hurdle_micro": 1_000_000,
                }
            ],
            "home_currency": "INR",
            "fx_to_home_micro": {"EUR": 90_000_000},
            "has_confirmed_redemption": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["card_bank_active"] is True
    audit = body["audit"]
    assert audit["hold_flexible_points_recommended"] is True
    assert "DO NOT SPECULATIVELY TRANSFER" in audit["speculative_transfer_warning"]
    assert any(
        arb["intermediate_program_id"] == "finnair-avios"
        and arb["target_program_id"] == "ba-avios"
        for arb in audit["bridge_arbitrages"]
    )


def test_post_hotel_arbitrage_scenarios_6_and_7(isolated_kb_env: Path) -> None:
    client = TestClient(app)

    # Scenario 6: Luxury Hyatt 5-night stay with resort fee waiver + FHR option
    lux_resp = client.post(
        "/advisor/hotel-arbitrage",
        json={
            "kind": "luxury_stay",
            "program_id": "world-of-hyatt",
            "nightly_cash_rates_minor": [50_000] * 4,
            "nightly_points": [25_000] * 4,
            "resort_fee_per_night_minor": 5_000,
            "currency": "USD",
            "hotel_point_value_micro_major": 18_000,
            "luxury_program_options": [
                {
                    "program_name": "Amex FHR",
                    "gross_cash_minor": 200_000,
                    "resort_fee_total_minor": 20_000,
                    "property_credit_minor": 10_000,
                    "breakfast_value_total_minor": 32_000,
                    "annual_card_statement_credit_minor": 20_000,
                }
            ],
        },
    )
    assert lux_resp.status_code == 200
    lux_body = lux_resp.json()
    assert lux_body["kind"] == "luxury_stay"
    pts_opt = next(o for o in lux_body["luxury_stay"]["options"] if o["option_kind"] == "points")
    assert pts_opt["resort_fees_waived"] is True
    assert pts_opt["resort_fees_paid_minor"] == 0

    # Scenario 7: Infinia SmartBuy 4-night cap split vs Direct Accor
    split_resp = client.post(
        "/advisor/hotel-arbitrage",
        json={
            "kind": "cap_split",
            "nightly_rates_minor": [2_500_000, 2_500_000, 2_500_000, 2_500_000],
            "currency": "INR",
            "portal_accelerated_earn": {
                "points": 50,
                "per_amount_minor": 15_000,
                "currency": "INR",
            },
            "portal_base_earn": {
                "points": 5,
                "per_amount_minor": 15_000,
                "currency": "INR",
            },
            "portal_bonus_cap_points": 15_000,
            "portal_card_point_value_micro_major": 1_000_000,
            "hotel_chain_points_per_eur_or_usd_block": 25,
            "hotel_chain_block_fx_currency_minor": 1_000,
            "fx_pegged_to_home_micro": 90_000_000,
            "hotel_point_value_micro_home": 1_800_000,
        },
    )
    assert split_resp.status_code == 200
    split_body = split_resp.json()
    assert split_body["kind"] == "cap_split"
    assert split_body["cap_split"]["recommendation"] == "SPLIT_STAY"
    assert split_body["cap_split"]["split_beats_single_portal_minor"] > 0


def test_post_award_roadmap_scenarios_1_and_2(isolated_kb_env: Path) -> None:
    client = TestClient(app)

    # Scenario 1: 5k Chase points + automatic 20% bonus from synthetic card bank
    s1 = client.post(
        "/advisor/award-roadmap",
        json={
            "origin": "USA",
            "destination": "EUROPE",
            "cabin": "economy",
            "travel_date": "2027-03-15",
            "cash_fare_minor": 65_000,
            "currency": "USD",
            "wallet_source_balances": {"chase-ur": 5_000},
            "source_program_id": "chase-ur",
        },
    )
    assert s1.status_code == 200
    b1 = s1.json()
    assert b1["card_bank_active"] is True
    assert b1["active_bonus_source"] is not None
    assert b1["roadmap"]["booking_program_id"] == "virgin-atlantic"
    assert b1["roadmap"]["recommended_funding_mode"] == "TRANSFER_EXISTING"
    assert b1["roadmap"]["source_points_needed"] == 5_000
    assert b1["roadmap"]["steps"][0]["detail"].startswith("VERIFY (blocking):")

    # Scenario 2: DEL->LHR 37.5k Virgin & DEL->HAN 24k Flying Blue on VN
    s2_lhr = client.post(
        "/advisor/award-roadmap",
        json={
            "origin": "DEL",
            "destination": "LHR",
            "cabin": "business",
            "travel_date": "2027-02-01",
            "cash_fare_minor": 30_000_000,
            "currency": "INR",
            "operating_carrier": "VS",
            "booking_program_id": "virgin-atlantic",
            "miles_required": 37_500,
            "taxes_yq_minor": 3_200_000,
            "user_home_country": "IN",
        },
    )
    assert s2_lhr.status_code == 200
    assert s2_lhr.json()["roadmap"]["steps"][0]["detail"].startswith("VERIFY (blocking):")

    s2_han = client.post(
        "/advisor/award-roadmap",
        json={
            "origin": "DEL",
            "destination": "HAN",
            "cabin": "business",
            "travel_date": "2027-01-12",
            "cash_fare_minor": 8_500_000,
            "currency": "INR",
            "operating_carrier": "VN",
            "booking_program_id": "flying-blue",
            "miles_required": 24_000,
            "taxes_yq_minor": 450_000,
            "user_home_country": "IN",
        },
    )
    assert s2_han.status_code == 200
    assert any(
        step["step_number"] == 5 and "VN" in step["detail"]
        for step in s2_han.json()["roadmap"]["steps"]
    )


def test_post_reverse_engineer_scenarios_4_and_5(isolated_kb_env: Path) -> None:
    client = TestClient(app)

    s4 = client.post(
        "/advisor/reverse-engineer",
        json={
            "origin": "LAX",
            "destination": "CDG",
            "operating_carrier_iata": "AF",
            "cabin": "business",
            "claimed_miles": 60_000,
        },
    )
    assert s4.status_code == 200
    expl4 = s4.json()["explanation"]
    assert expl4["claim_plausible"] is True
    assert any(m["program_id"] == "jal-mileage-bank" for m in expl4["matched_mechanisms"])
    assert any("etihad-guest" in c for c in expl4["hidden_catches"])

    s5_cash = client.post(
        "/advisor/reverse-engineer",
        json={
            "origin": "JFK",
            "destination": "DOH",
            "operating_carrier_iata": "QR",
            "cabin": "business",
            "claimed_cash_total_minor": 97_500,
        },
    )
    assert s5_cash.status_code == 200
    expl5 = s5_cash.json()["explanation"]
    assert expl5["claim_plausible"] is True
    assert any("finnair-avios -> ba-avios -> qatar-avios" in m["funding_path"]
               for m in expl5["matched_mechanisms"])

    s5_miles = client.post(
        "/advisor/reverse-engineer",
        json={
            "origin": "LAX",
            "destination": "DOH",
            "operating_carrier_iata": "QR",
            "cabin": "business",
            "claimed_miles": 83_000,
        },
    )
    assert s5_miles.status_code == 200
    assert any(
        m["program_id"] == "jetblue-trueblue"
        for m in s5_miles.json()["explanation"]["matched_mechanisms"]
    )


def test_concierge_ask_deterministic_and_groundedness_rejection(
    isolated_kb_env: Path,
) -> None:
    client = TestClient(app)

    # 1. Deterministic offline Concierge (use_llm=False) on Scenario 1
    offline_resp = client.post(
        "/advisor/ask",
        json={
            "question": "flying from usa to europe in 5000 chase or amex points",
            "wallet_cards": ["chase-ur", "amex-mr-us"],
            "points_balances": {"chase-ur": 5_000},
            "use_llm": False,
        },
    )
    assert offline_resp.status_code == 200
    b_off = offline_resp.json()
    assert b_off["intent_kind"] == "award_roadmap"
    assert b_off["card_bank_active"] is True
    assert b_off["groundedness_ok"] is True
    assert "VERIFY (blocking):" in b_off["summary_markdown"]
    assert b_off["computed_result"]["recommended_funding_mode"] == "TRANSFER_EXISTING"

    # 2. Groundedness gate rejects hallucinated number from faulty ScriptedLLMClient
    hallucinating_llm = ScriptedLLMClient(
        {
            "concierge_parse": [
                ConciergeIntent(
                    intent_kind="reverse_engineer",
                    origin="LAX",
                    destination="CDG",
                    operating_carrier="AF",
                    cabin="business",
                    claimed_miles=60_000,
                )
            ],
            "concierge_explain": [
                ConciergeSummaryOutput(
                    headline="LAX to CDG Deal",
                    summary_markdown=(
                        "This award magically saves $999,999 and needs only 12,345 miles."
                    ),
                )
            ],
        }
    )
    app.dependency_overrides[get_advisor_llm] = lambda: hallucinating_llm

    hallucinated_resp = client.post(
        "/advisor/ask",
        json={
            "question": "how did someone book LAX to CDG Air France business for 60000 miles",
            "use_llm": True,
        },
    )
    assert hallucinated_resp.status_code == 200
    hb = hallucinated_resp.json()
    assert hb["intent_kind"] == "reverse_engineer"
    assert hb["groundedness_ok"] is False
    assert "999,999" not in hb["summary_markdown"]
    assert "12,345" not in hb["summary_markdown"]
    assert "60,000" in hb["summary_markdown"]
    assert "concierge:groundedness_gate_failed_deterministic_fallback" in hb["provenance_warnings"]

    # 3. Direct unit check of verify_numeric_groundedness + LLM failure fail-soft
    assert verify_numeric_groundedness("Total is 60,000 miles.", {"miles": 60_000}) is True
    assert verify_numeric_groundedness("Total is $999,999.", {"miles": 60_000}) is False

    failing_llm = ScriptedLLMClient({"concierge_parse": [LLMCallError("timeout")]})
    app.dependency_overrides[get_advisor_llm] = lambda: failing_llm
    fallback_resp = client.post(
        "/advisor/ask",
        json={"question": "DEL to LHR business 37500 virgin atlantic Feb 1 2027", "use_llm": True},
    )
    assert fallback_resp.status_code == 200
    assert fallback_resp.json()["intent_kind"] == "award_roadmap"
    assert "VERIFY (blocking):" in fallback_resp.json()["summary_markdown"]


def test_cli_ask_tripwise_runs_end_to_end(
    isolated_kb_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = cli_main(
        [
            "--card-bank",
            str(isolated_kb_env),
            "--date",
            "2026-11-28",
            "flying from usa to europe in 5000 chase or amex points",
        ]
    )
    assert rc == 0
    captured = capsys.readouterr().out
    assert "Intent:         award_roadmap" in captured
    assert "Card Data Bank: ACTIVE" in captured
    assert "VERIFY (blocking):" in captured
