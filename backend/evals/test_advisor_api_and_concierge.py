"""End-to-end tests for /advisor API routes, Concierge, CLI, and groundedness gate."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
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
from api.advisor import (
    get_advisor_date,
    get_advisor_kb_ctx,
    get_advisor_llm,
    get_deal_benchmark_factories,
)
from api.limits import POLICIES, limiter
from api.main import app
from core.db import load_kb, seed_database
from evals import a4_support
from gateway.travel.contracts import (
    AwardQuote,
    AwardSearchRequest,
    EvidenceMeta,
    FlightQuote,
    FlightSearchRequest,
    FlightSegment,
    TravelerMix,
)
from gateway.travel.live_orchestrator import GatewayProviderFactories
from gateway.travel.mcp_readonly import McpCallBudget, live_search_owner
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
            "INSERT INTO transfer_partners VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "edge-amex-vs",
                "Amex MR",
                "Virgin Atlantic Flying Club",
                "airline",
                "1:1",
                "Instant",
                "https://example.invalid/amex-vs",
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
    # Only a points sale could explain this price, and we have no current sale from a real page.
    assert expl5["claim_plausible"] is False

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
            "question": "flying from usa to europe in 5000 chase or amex points, or $650 cash",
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
    # No cash fare was given, so the answer asks for it instead of comparing with a guess.
    assert fallback_resp.json()["computed_result"]["missing_details"] == ["cash_fare"]
    assert "Prices are never guessed" in fallback_resp.json()["summary_markdown"]


def test_cli_ask_tripwise_runs_end_to_end(
    isolated_kb_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = cli_main(
        [
            "--card-bank",
            str(isolated_kb_env),
            "--date",
            "2026-11-28",
            "flying from usa to europe in 5000 chase or amex points, or $650 cash",
        ]
    )
    assert rc == 0
    captured = capsys.readouterr().out
    assert "Intent:         award_roadmap" in captured
    assert "Card Data Bank: ACTIVE" in captured
    assert "VERIFY (blocking):" in captured


def test_post_advisor_deals_core_scenarios_and_verification_links(
    isolated_kb_env: Path,
) -> None:
    client = TestClient(app)

    # 1. USA -> EUROPE with 5k Chase UR budget + synthetic 20% transfer bonus -> 6k Virgin Saver
    usa_eu = client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "USA",
            "destination_or_region": "EUROPE",
            "cabin": "economy",
            "travel_date": "2027-04-15",
            "wallet_balances": {"chase-ur": 5_000},
            "baseline_valuations_micro": {"chase-ur": 15_000},
            "home_currency": "USD",
            "cash_benchmark_minor": 70_000,
            "max_source_points_budget": 5_000,
            "include_buy_points": False,
        },
    )
    assert usa_eu.status_code == 200
    u_body = usa_eu.json()
    assert u_body["card_bank_active"] is True
    assert u_body["live_benchmarks_used"] is False
    top_u = u_body["deal_result"]["deals"][0]
    assert top_u["program_id"] == "virgin-atlantic"
    assert top_u["funding_mode"] == "DIRECT_TRANSFER"
    assert top_u["source_points_used"] == {"chase-ur": 5_000}
    assert top_u["active_bonus_bp"] == 2_000
    assert top_u["verification_url"].startswith("https://www.virginatlantic.com/")
    assert top_u["steps"][0].startswith("VERIFY (blocking):")

    # 2. INDIA -> EUROPE with HDFC Infinia -> 1:1 Finnair Avios -> Qatar/BA Avios bridge
    in_eu = client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "INDIA",
            "destination_or_region": "EUROPE",
            "cabin": "business",
            "travel_date": "2027-05-10",
            "wallet_balances": {"hdfc-infinia": 100_000},
            "home_currency": "USD",
            "include_buy_points": False,
        },
    )
    assert in_eu.status_code == 200
    in_deals = in_eu.json()["deal_result"]["deals"]
    bridges = [d for d in in_deals if d["funding_mode"] == "TWO_HOP_BRIDGE"]
    assert bridges
    assert bridges[0]["funding_path"][0] == "hdfc-infinia"
    assert bridges[0]["funding_path"][1] == "finnair-avios"
    assert bridges[0]["verification_url"].startswith("https://")
    assert bridges[0]["steps"][0].startswith("VERIFY (blocking):")

    # 3. An empty wallet gets no "buy points" deal: no points sale we have comes from a real page
    qsuites = client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "DOH",
            "cabin": "business",
            "travel_date": "2027-06-01",
            "wallet_balances": {},
            "cash_benchmark_minor": 450_000,
            "home_currency": "USD",
            "include_buy_points": True,
        },
    )
    assert qsuites.status_code == 200
    assert qsuites.json()["deal_result"]["deals"] == []

    # 4. Multi-currency pooling: split 3k Chase + 3k Amex -> 6k Virgin Atlantic (past bonus date)
    pooled = client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "LHR",
            "cabin": "economy",
            "travel_date": "2027-04-15",
            "booking_date": "2027-02-01",
            "wallet_balances": {"chase-ur": 3_000, "amex-mr-us": 3_000},
            "baseline_valuations_micro": {"amex-mr-us": 12_000},
            "home_currency": "USD",
            "include_buy_points": False,
        },
    )
    assert pooled.status_code == 200
    p_deals = [
        d for d in pooled.json()["deal_result"]["deals"] if d["funding_mode"] == "POOLED_TRANSFER"
    ]
    assert p_deals
    assert p_deals[0]["source_points_used"] == {"amex-mr-us": 3_000, "chase-ur": 3_000}


def test_post_advisor_deals_live_benchmarks_fail_soft_and_enabled(
    isolated_kb_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = a4_support.signed_in_client(isolated_kb_env.parent)

    # A. Offline fail-soft when use_live_benchmarks=True and TRIPWISE_GATEWAY_LIVE_ENABLED is off
    monkeypatch.delenv("TRIPWISE_GATEWAY_LIVE_ENABLED", raising=False)
    off_resp = client.post(
        "/advisor/deals",
        headers=a4_support.csrf(client),
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "LHR",
            "cabin": "business",
            "travel_date": "2027-01-10",
            "wallet_balances": {"chase-ur": 80_000},
            "use_live_benchmarks": True,
        },
    )
    assert off_resp.status_code == 200
    off_body = off_resp.json()
    assert off_body["live_benchmarks_used"] is False
    assert (
        "live_benchmarks:gateway_live_disabled_using_offline_benchmarks"
        in off_body["provenance_warnings"]
    )

    # B. When TRIPWISE_GATEWAY_LIVE_ENABLED=1 + mock adapters,
    #    populates Kiwi cash benchmark + <=60d Seats.aero quote.
    class _FakeKiwiAdapter:
        provider_id = "kiwi"

        async def search_flights(self, request: FlightSearchRequest) -> list[FlightQuote]:
            dep = datetime(2027, 1, 10, 10, 0, tzinfo=UTC)
            arr = datetime(2027, 1, 10, 22, 0, tzinfo=UTC)
            return [
                FlightQuote(
                    id="kiwi-jfk-lhr-biz",
                    segments=[
                        FlightSegment(
                            origin=request.origin,
                            destination=request.destination,
                            departure_at=dep,
                            arrival_at=arr,
                            marketing_airline="VS",
                            flight_number="VS4",
                            cabin="business",
                            duration_min=420,
                        )
                    ],
                    trip_type="one_way",
                    travelers=TravelerMix(adults=1),
                    total_minor=295_000,
                    currency="USD",
                    evidence=EvidenceMeta(
                        provider_id="kiwi",
                        source_url="https://example.invalid/kiwi",
                        retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
                        status="live",
                        terms_version="synthetic-test",
                        completeness="complete",
                        needs_verification=True,
                    ),
                )
            ]

    class _FakeSeatsAdapter:
        provider_id = "seats_aero"

        async def search_awards(self, request: AwardSearchRequest) -> list[AwardQuote]:
            return [
                AwardQuote(
                    id="sa-jfk-lhr",
                    program_id="virgin-atlantic",
                    origin=request.origin,
                    destination=request.destination,
                    depart_date=request.depart_date,
                    cabin=request.cabin,
                    travelers=TravelerMix(adults=1),
                    seats_available=2,
                    miles_total=29_000,
                    fees_minor=12_000,
                    fees_currency="USD",
                    evidence=EvidenceMeta(
                        provider_id="seats_aero",
                        source_url="https://example.invalid/seats-aero",
                        retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
                        status="cached",
                        terms_version="synthetic-test",
                        completeness="complete",
                        needs_verification=True,
                    ),
                )
            ]

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_SEATS_AERO_LIVE_ENABLED", "1")
    app.dependency_overrides[get_deal_benchmark_factories] = lambda: GatewayProviderFactories(
        kiwi=lambda *_args: _FakeKiwiAdapter(),  # type: ignore[return-value, arg-type]
        seats_aero=lambda *_args: _FakeSeatsAdapter(),  # type: ignore[return-value, arg-type]
    )

    within_60d = client.post(
        "/advisor/deals",
        headers=a4_support.csrf(client),
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "LHR",
            "cabin": "business",
            "travel_date": "2027-01-10",
            "wallet_balances": {"chase-ur": 80_000},
            "use_live_benchmarks": True,
        },
    )
    assert within_60d.status_code == 200
    w_body = within_60d.json()
    assert w_body["live_benchmarks_used"] is True
    assert w_body["deal_result"]["deals"][0]["cash_benchmark_minor"] == 295_000
    assert "live_award_observation:virgin-atlantic:29000_miles" in w_body["provenance_warnings"]

    # >60d horizon gracefully skips Seats.aero without error
    beyond_60d = client.post(
        "/advisor/deals",
        headers=a4_support.csrf(client),
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "LHR",
            "cabin": "business",
            "travel_date": "2027-08-01",
            "wallet_balances": {"chase-ur": 80_000},
            "use_live_benchmarks": True,
        },
    )
    assert beyond_60d.status_code == 200
    b_body = beyond_60d.json()
    assert b_body["live_benchmarks_used"] is True
    assert "live_benchmark_diag:outside_60d_anonymous_horizon" in b_body["provenance_warnings"]


def test_post_advisor_deals_live_benchmarks_requires_sign_in(
    isolated_kb_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    class _ShouldNotRunKiwi:
        provider_id = "kiwi"

        async def search_flights(self, request: FlightSearchRequest) -> list[FlightQuote]:
            nonlocal called
            called = True
            raise AssertionError("live provider should not run for a signed-out caller")

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    app.dependency_overrides[get_deal_benchmark_factories] = lambda: GatewayProviderFactories(
        kiwi=lambda *_args: _ShouldNotRunKiwi(),  # type: ignore[return-value, arg-type]
    )

    client = TestClient(app)
    resp = client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "LHR",
            "cabin": "business",
            "travel_date": "2027-01-10",
            "wallet_balances": {"chase-ur": 80_000},
            "use_live_benchmarks": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert called is False
    assert body["live_benchmarks_used"] is False
    assert "live_benchmarks:sign_in_required" in body["provenance_warnings"]


def test_post_advisor_deals_live_benchmarks_counts_against_user_quota(
    isolated_kb_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed_owners: list[str | None] = []
    budget_db = isolated_kb_env.parent / "mcp_budget.sqlite"
    budget = McpCallBudget(db_path=budget_db, provider_id="kiwi", calls_per_plan=2)

    class _QuotaKiwi:
        provider_id = "kiwi"

        async def search_flights(self, request: FlightSearchRequest) -> list[FlightQuote]:
            observed_owners.append(live_search_owner.get())
            if not budget.reserve_call(f"deals-{request.depart_date.isoformat()}"):
                return []
            dep = datetime(2027, 1, 10, 10, 0, tzinfo=UTC)
            arr = datetime(2027, 1, 10, 22, 0, tzinfo=UTC)
            return [
                FlightQuote(
                    id="kiwi-jfk-lhr-quota",
                    segments=[
                        FlightSegment(
                            origin=request.origin,
                            destination=request.destination,
                            departure_at=dep,
                            arrival_at=arr,
                            marketing_airline="VS",
                            flight_number="VS4",
                            cabin="business",
                            duration_min=420,
                        )
                    ],
                    trip_type="one_way",
                    travelers=TravelerMix(adults=1),
                    total_minor=295_000,
                    currency="USD",
                    evidence=EvidenceMeta(
                        provider_id="kiwi",
                        source_url="https://example.invalid/kiwi",
                        retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
                        status="live",
                        terms_version="synthetic-test",
                        completeness="complete",
                        needs_verification=True,
                    ),
                )
            ]

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_LIVE_SEARCHES_PER_PERSON_PER_DAY", "1")
    app.dependency_overrides[get_deal_benchmark_factories] = lambda: GatewayProviderFactories(
        kiwi=lambda *_args: _QuotaKiwi(),  # type: ignore[return-value, arg-type]
    )

    alice, store = a4_support.signed_in_client(isolated_kb_env.parent, "alice@example.com")
    bob = a4_support.second_client("bob@example.com")
    alice_user = store.get_user_by_email("alice@example.com")
    bob_user = store.get_user_by_email("bob@example.com")
    assert alice_user is not None and bob_user is not None

    payload = {
        "origin_or_region": "JFK",
        "destination_or_region": "LHR",
        "cabin": "business",
        "travel_date": "2027-08-01",
        "wallet_balances": {"chase-ur": 80_000},
        "use_live_benchmarks": True,
    }

    r1 = alice.post("/advisor/deals", headers=a4_support.csrf(alice), json=payload)
    assert r1.status_code == 200
    assert r1.json()["live_benchmarks_used"] is True
    assert live_search_owner.get() is None

    r2 = alice.post(
        "/advisor/deals",
        headers=a4_support.csrf(alice),
        json={**payload, "travel_date": "2027-08-02"},
    )
    assert r2.status_code == 200
    assert r2.json()["live_benchmarks_used"] is False

    r3 = bob.post(
        "/advisor/deals",
        headers=a4_support.csrf(bob),
        json={**payload, "travel_date": "2027-08-03"},
    )
    assert r3.status_code == 200
    assert r3.json()["live_benchmarks_used"] is True

    assert observed_owners == [
        f"user:{alice_user.id}",
        f"user:{alice_user.id}",
        f"user:{bob_user.id}",
    ]
    assert live_search_owner.get() is None


def test_post_advisor_deals_separates_per_plan_keys_by_user(
    isolated_kb_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    budget_db = isolated_kb_env.parent / "per_plan_budget.sqlite"
    budget = McpCallBudget(db_path=budget_db, provider_id="kiwi", calls_per_plan=1)
    seen_plan_ids: list[str] = []

    def _make_kiwi(plan_id: str, *_args: object) -> object:
        class _PerPlanKiwi:
            provider_id = "kiwi"

            async def search_flights(self, request: FlightSearchRequest) -> list[FlightQuote]:
                seen_plan_ids.append(plan_id)
                if not budget.reserve_call(plan_id):
                    return []
                dep = datetime(2027, 8, 1, 10, 0, tzinfo=UTC)
                arr = datetime(2027, 8, 1, 22, 0, tzinfo=UTC)
                return [
                    FlightQuote(
                        id=f"kiwi-{plan_id}",
                        segments=[
                            FlightSegment(
                                origin=request.origin,
                                destination=request.destination,
                                departure_at=dep,
                                arrival_at=arr,
                                marketing_airline="VS",
                                flight_number="VS4",
                                cabin="business",
                                duration_min=420,
                            )
                        ],
                        trip_type="one_way",
                        travelers=TravelerMix(adults=1),
                        total_minor=295_000,
                        currency="USD",
                        evidence=EvidenceMeta(
                            provider_id="kiwi",
                            source_url="https://example.invalid/kiwi",
                            retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
                            status="live",
                            terms_version="synthetic-test",
                            completeness="complete",
                            needs_verification=True,
                        ),
                    )
                ]

        return _PerPlanKiwi()

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_LIVE_SEARCHES_PER_PERSON_PER_DAY", "9")
    app.dependency_overrides[get_deal_benchmark_factories] = lambda: GatewayProviderFactories(
        kiwi=_make_kiwi,  # type: ignore[arg-type]
    )

    alice, store = a4_support.signed_in_client(isolated_kb_env.parent, "alice2@example.com")
    bob = a4_support.second_client("bob2@example.com")
    alice_user = store.get_user_by_email("alice2@example.com")
    bob_user = store.get_user_by_email("bob2@example.com")
    assert alice_user is not None and bob_user is not None

    payload = {
        "origin_or_region": "JFK",
        "destination_or_region": "LHR",
        "cabin": "business",
        "travel_date": "2027-08-01",
        "wallet_balances": {"chase-ur": 80_000},
        "use_live_benchmarks": True,
    }

    r1 = alice.post("/advisor/deals", headers=a4_support.csrf(alice), json=payload)
    r2 = alice.post("/advisor/deals", headers=a4_support.csrf(alice), json=payload)
    r3 = bob.post("/advisor/deals", headers=a4_support.csrf(bob), json=payload)

    assert r1.status_code == 200 and r1.json()["live_benchmarks_used"] is True
    assert r2.status_code == 200 and r2.json()["live_benchmarks_used"] is False
    assert r3.status_code == 200 and r3.json()["live_benchmarks_used"] is True
    assert len(seen_plan_ids) == 3
    assert seen_plan_ids[0] == seen_plan_ids[1]
    assert seen_plan_ids[2] != seen_plan_ids[0]
    assert alice_user.id not in seen_plan_ids[0]
    assert bob_user.id not in seen_plan_ids[2]


def test_advisor_deals_rate_limit_is_stricter_than_compute(
    isolated_kb_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRIPWISE_RATE_LIMITS", "on")
    limiter.reset()
    try:
        deals_policy = POLICIES["advisor_deals"]
        compute_policy = POLICIES["compute"]
        assert deals_policy.window_s == compute_policy.window_s
        assert deals_policy.per_caller < compute_policy.per_caller
        assert deals_policy.per_address < compute_policy.per_address

        client = TestClient(app)
        payload = {
            "origin_or_region": "JFK",
            "destination_or_region": "LHR",
            "cabin": "business",
            "travel_date": "2027-08-01",
            "wallet_balances": {"chase-ur": 80_000},
            "use_live_benchmarks": False,
        }
        statuses = [
            client.post("/advisor/deals", json=payload).status_code
            for _ in range(deals_policy.per_caller + 1)
        ]
        assert statuses[:-1] == [200] * deals_policy.per_caller
        assert statuses[-1] == 429
    finally:
        limiter.reset()


def test_post_advisor_ask_find_deals_natural_language(isolated_kb_env: Path) -> None:
    client = TestClient(app)

    r1 = client.post(
        "/advisor/ask",
        json={
            "question": (
                "I have 80k Chase and 100k HDFC Infinia — "
                "find me the best business class flight from India or US to Europe"
            ),
            "use_llm": False,
        },
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["intent_kind"] == "find_deals"
    assert b1["groundedness_ok"] is True
    assert b1["computed_result"]["deals"]
    assert "https://" in b1["summary_markdown"]
    assert "VERIFY (blocking):" in b1["summary_markdown"]

    r2 = client.post(
        "/advisor/ask",
        json={
            "question": "cheapest way to fly USA to Japan in business class with my points",
            "points_balances": {"chase-ur": 90_000},
            "use_llm": False,
        },
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["intent_kind"] == "find_deals"
    assert b2["groundedness_ok"] is True
    assert b2["computed_result"]["origin_input"] == "USA"
    assert b2["computed_result"]["destination_input"] == "JAPAN"
    # This small test bank connects Chase to no program that flies there, and that is what it says.
    assert b2["computed_result"]["deals"] == []
    assert "No eligible deals" in b2["summary_markdown"]
