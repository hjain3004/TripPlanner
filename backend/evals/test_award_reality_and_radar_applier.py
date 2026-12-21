"""Tests for Nov 2026 award reality profiles, family-of-4 math, dead routes, & card-radar CLI."""

from __future__ import annotations

import ast
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from agents.concierge import load_advisor_kb_context
from agents.config import load_agent_config
from api.advisor import get_advisor_date, get_advisor_kb_ctx
from api.main import app
from core.awards import (
    AWARD_REALITY_PROFILES,
    DealFinderRequest,
    build_award_booking_roadmap,
    check_deprecated_or_blocked_path,
    find_best_point_deals,
)
from core.db import KnowledgeBase, load_kb, seed_database
from core.models import LoyaltyProgram, Provenance, TransferEdge
from scripts.review_card_radar import main as radar_cli_main
from scripts.review_card_radar import review_proposals

AWARDS_DIR = Path(__file__).resolve().parents[1] / "core" / "awards"

EXPECTED_16_PROGRAMS = {
    "qatar-avios",
    "ana-mileage-club",
    "jal-mileage-bank",
    "krisflyer",
    "flying-blue",
    "virgin-atlantic",
    "ba-avios",
    "finnair-avios",
    "cathay-asia-miles",
    "aeroplan",
    "miles-and-more",
    "emirates-skywards",
    "turkish-miles-and-smiles",
    "etihad-guest",
    "aa-aadvantage",
    "alaska-mileage-plan",
}


def _prov(notes: str = "test fixture") -> Provenance:
    return Provenance(
        source_url="https://example.invalid/reality-test",
        source_type="manual_curation",
        last_verified=date(2026, 11, 28),
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.8,
        notes=notes,
    )


def _kb_with_edges(tmp_path: Path, edges: list[TransferEdge], progs: list[str]) -> KnowledgeBase:
    seed_db = tmp_path / "seed.sqlite3"
    seed_database(db_path=seed_db)
    base_kb = load_kb(seed_db)
    prov = _prov()
    extra_progs = [
        LoyaltyProgram(id=pid, kind="airline", name=pid, provenance=prov) for pid in progs
    ]
    return KnowledgeBase.from_models(
        cards=list(base_kb.cards()),
        reward_rules=[],
        offers=[],
        point_valuations=[],
        fx_rates=list(base_kb._fx.values()),
        loyalty_programs=list(base_kb.programs()) + extra_progs,
        transfer_edges=list(base_kb._transfer_edges) + edges,
        transfer_bonuses=list(base_kb._transfer_bonuses),
    )


def test_all_16_reality_profiles_unverified_and_ast_pure() -> None:
    assert set(AWARD_REALITY_PROFILES) == EXPECTED_16_PROGRAMS
    for pid, prof in AWARD_REALITY_PROFILES.items():
        assert prof.program_id == pid
        assert prof.provenance.verified_by == "UNVERIFIED"
        assert prof.provenance.needs_verification is True
        assert prof.provenance.last_verified == date(2026, 11, 28)

    assert AWARD_REALITY_PROFILES["flying-blue"].child_discount_bp == 2_500
    assert AWARD_REALITY_PROFILES["flying-blue"].family_of_4_business_feasible is True
    assert AWARD_REALITY_PROFILES["ba-avios"].family_of_4_business_feasible is True
    assert AWARD_REALITY_PROFILES["virgin-atlantic"].family_of_4_business_feasible is True
    for scarce_pid in ("qatar-avios", "jal-mileage-bank", "ana-mileage-club"):
        assert AWARD_REALITY_PROFILES[scarce_pid].family_of_4_business_feasible is False

    # AST check: zero forbidden imports and zero floats outside Provenance.confidence helper
    forbidden = {"gateway", "ingestion", "agents", "api", "httpx", "requests", "urllib", "openai"}
    rp_file = AWARDS_DIR / "reality_profiles.py"
    tree = ast.parse(rp_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in forbidden
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            assert node.module.split(".")[0] not in forbidden
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, float)
            and node.value != 0.8
        ):
            raise AssertionError(f"Unexpected float literal {node.value!r} in reality_profiles.py")


def test_family_of_4_business_child_discount_and_scarcity_warnings(tmp_path: Path) -> None:
    prov = _prov()
    edges = [
        TransferEdge(
            id="edge-chase-fb",
            from_id="chase-ur",
            to_id="flying-blue",
            ratio_from=1,
            ratio_to=1,
            min_transfer=1_000,
            increment=1_000,
            transfer_time_hours_typical=0,
            transfer_time_hours_max=1,
            provenance=prov,
        ),
        TransferEdge(
            id="edge-chase-ba",
            from_id="chase-ur",
            to_id="ba-avios",
            ratio_from=1,
            ratio_to=1,
            min_transfer=1_000,
            increment=1_000,
            transfer_time_hours_typical=0,
            transfer_time_hours_max=1,
            provenance=prov,
        ),
    ]
    kb = _kb_with_edges(
        tmp_path,
        edges,
        ["chase-ur", "flying-blue", "ba-avios", "qatar-avios", "jal-mileage-bank"],
    )

    # LAX->CDG is 60,000 Flying Blue Business per adult.
    # 1) When operating_carrier="AF" and ages are established: 2*60k + 2*45k (25% off) = 210,000.
    res = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="LAX",
            destination_or_region="CDG",
            cabin="business",
            travel_date=date(2027, 4, 15),
            booking_date=date(2026, 11, 28),
            wallet_balances={
                "chase-ur": 500_000,
                "jal-mileage-bank": 500_000,
                "ana-mileage-club": 500_000,
            },
            home_currency="USD",
            travelers=4,
            child_travelers_2_to_11=2,
            passenger_ages=[38, 36, 9, 6],
            operating_carrier="AF",
            max_results=20,
            include_buy_points=False,
        ),
        kb,
    )
    by_prog = {d.program_id: d for d in res.deals}

    assert "flying-blue" in by_prog
    fb = by_prog["flying-blue"]
    assert fb.miles_per_adult == 60_000
    assert fb.miles_required == 210_000
    assert fb.child_discount_applied is True
    assert fb.reality_profile is not None
    assert fb.reality_profile.family_of_4_business_feasible is True
    assert not any("FAMILY_SEAT_SCARCITY" in g for g in fb.gotchas)

    # 2) Without operating_carrier, child discount is NOT silently applied (stays 240,000).
    res_unscoped = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="LAX",
            destination_or_region="CDG",
            cabin="business",
            travel_date=date(2027, 4, 15),
            booking_date=date(2026, 11, 28),
            wallet_balances={
                "chase-ur": 500_000,
                "jal-mileage-bank": 500_000,
                "ana-mileage-club": 500_000,
            },
            home_currency="USD",
            travelers=4,
            child_travelers_2_to_11=2,
            max_results=20,
            include_buy_points=False,
        ),
        kb,
    )
    by_prog_unscoped = {d.program_id: d for d in res_unscoped.deals}
    fb_unscoped = by_prog_unscoped["flying-blue"]
    assert fb_unscoped.miles_required == 240_000
    assert fb_unscoped.child_discount_applied is False
    assert fb_unscoped.eligibility_status == "eligibility_unknown"
    assert fb_unscoped.clarifications_needed

    assert "ba-avios" in by_prog_unscoped
    ba = by_prog_unscoped["ba-avios"]
    assert ba.reality_profile is not None
    assert ba.reality_profile.family_of_4_business_feasible is True
    assert not any("FAMILY_SEAT_SCARCITY" in g for g in ba.gotchas)

    for scarce_prog in ("qatar-avios", "jal-mileage-bank", "ana-mileage-club"):
        assert scarce_prog in by_prog_unscoped
        deal = by_prog_unscoped[scarce_prog]
        assert deal.reality_profile is not None
        assert deal.reality_profile.family_of_4_business_feasible is False
        assert any("FAMILY_SEAT_SCARCITY" in g for g in deal.gotchas)


def test_advisor_deals_and_ask_endpoints_family_and_reality(tmp_path: Path) -> None:
    prov = _prov()
    kb = _kb_with_edges(
        tmp_path,
        [
            TransferEdge(
                id="edge-chase-fb",
                from_id="chase-ur",
                to_id="flying-blue",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1_000,
                increment=1_000,
                transfer_time_hours_typical=0,
                transfer_time_hours_max=1,
                provenance=prov,
            )
        ],
        ["chase-ur", "flying-blue"],
    )
    kb_ctx = load_advisor_kb_context(kb)
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: kb_ctx
    app.dependency_overrides[get_advisor_date] = lambda: date(2026, 11, 28)
    try:
        client = TestClient(app)
        resp = client.post(
            "/advisor/deals",
            json={
                "origin_or_region": "LAX",
                "destination_or_region": "CDG",
                "cabin": "business",
                "travel_date": "2027-04-15",
                "wallet_balances": {"chase-ur": 250_000},
                "home_currency": "USD",
                "travelers": 4,
                "child_travelers_2_to_11": 2,
                "passenger_ages": [38, 36, 9, 6],
                "operating_carrier": "AF",
                "include_buy_points": False,
            },
        )
        assert resp.status_code == 200
        deals = resp.json()["deal_result"]["deals"]
        fb = next(d for d in deals if d["program_id"] == "flying-blue")
        assert fb["miles_required"] == 210_000
        assert fb["reality_profile"]["difficulty_rating"] == "MODERATE"

        ask = client.post(
            "/advisor/ask",
            json={
                "question": "family of 4 with 2 kids flying business to Europe with Chase",
                "points_balances": {"chase-ur": 250_000},
                "use_llm": False,
            },
        )
        assert ask.status_code == 200
        ask_body = ask.json()
        assert ask_body["intent_kind"] == "find_deals"
        assert ask_body["groundedness_ok"] is True
        assert ask_body["computed_result"]["origin_input"] == "USA"
        assert ask_body["computed_result"]["destination_input"] == "EUROPE"
        assert "Reality [" in ask_body["summary_markdown"]
    finally:
        app.dependency_overrides.clear()


def test_dead_route_and_2026_hype_trap_detector(tmp_path: Path) -> None:
    dead_chase_ek = check_deprecated_or_blocked_path(
        source_program_id="chase-ur",
        booking_program_id="emirates-skywards",
        cabin="business",
    )
    assert dead_chase_ek.blocked is True
    assert dead_chase_ek.block_reason is not None
    assert "Oct 16, 2025" in dead_chase_ek.block_reason

    dead_amex_ey = check_deprecated_or_blocked_path(
        source_program_id="amex-mr-us",
        booking_program_id="etihad-guest",
        cabin="business",
    )
    assert dead_amex_ey.blocked is True
    assert dead_amex_ey.block_reason is not None
    assert "June 30, 2026" in dead_amex_ey.block_reason

    dead_lh_first = check_deprecated_or_blocked_path(
        booking_program_id="aeroplan",
        operating_carrier="LH",
        cabin="first",
        booking_date=date(2026, 11, 28),
    )
    assert dead_lh_first.blocked is False
    assert dead_lh_first.eligibility_status == "eligibility_unknown"
    assert any("June 1, 2026" in w for w in dead_lh_first.warnings)

    ek_first_unknown = check_deprecated_or_blocked_path(
        booking_program_id="emirates-skywards",
        operating_carrier="EK",
        cabin="first",
        booking_date=date(2026, 11, 28),
    )
    assert ek_first_unknown.blocked is False
    assert ek_first_unknown.eligibility_status == "eligibility_unknown"
    assert ek_first_unknown.clarifications_needed

    ek_first_blue = check_deprecated_or_blocked_path(
        booking_program_id="emirates-skywards",
        operating_carrier="EK",
        cabin="first",
        booking_date=date(2026, 11, 28),
        program_statuses={"emirates-skywards": "blue"},
        passenger_ages=[35],
    )
    assert ek_first_blue.blocked is True
    assert ek_first_blue.eligibility_status == "ineligible"
    assert ek_first_blue.block_reason is not None
    assert "STATUS_LOCKED" in ek_first_blue.block_reason

    ek_first_silver = check_deprecated_or_blocked_path(
        booking_program_id="emirates-skywards",
        operating_carrier="EK",
        cabin="first",
        booking_date=date(2026, 11, 28),
        program_statuses={"emirates-skywards": "silver"},
        passenger_ages=[35, 10],
    )
    assert ek_first_silver.blocked is False
    assert ek_first_silver.eligibility_status == "eligible"

    # Verify find_best_point_deals filters out dead Chase->Emirates edge cleanly
    prov = _prov()
    kb = _kb_with_edges(
        tmp_path,
        [
            TransferEdge(
                id="legacy-dead-chase-ek",
                from_id="chase-ur",
                to_id="emirates-skywards",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1_000,
                increment=1_000,
                transfer_time_hours_typical=0,
                transfer_time_hours_max=1,
                provenance=prov,
            )
        ],
        ["chase-ur", "emirates-skywards"],
    )
    deal_res = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="DXB",
            cabin="business",
            travel_date=date(2027, 4, 15),
            booking_date=date(2026, 11, 28),
            wallet_balances={"chase-ur": 150_000},
            home_currency="USD",
            include_buy_points=False,
        ),
        kb,
    )
    assert not any(d.program_id == "emirates-skywards" for d in deal_res.deals)
    assert any("Oct 16, 2025" in n for n in deal_res.notes)

    # Roadmap also surfaces dead-path & 2026 fee/lock reality traps cleanly
    blocked_rm = build_award_booking_roadmap(
        origin="JFK",
        destination="DXB",
        cabin="business",
        travel_date=date(2027, 4, 15),
        booking_date=date(2026, 11, 28),
        cash_fare_minor=400_000,
        booking_program_id="emirates-skywards",
        miles_required=90_000,
        source_program_id="chase-ur",
        wallet_source_balances={"chase-ur": 90_000},
    )
    assert any("DEAD_ROUTE" in r and "Oct 16, 2025" in r for r in blocked_rm.risks_and_gotchas)


def test_review_card_radar_dry_run_and_human_approved_apply(tmp_path: Path) -> None:
    db_path = tmp_path / "card_bank.sqlite3"
    conn = sqlite3.connect(db_path)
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
            from_program_name TEXT NOT NULL,
            bonus_details_raw TEXT NOT NULL,
            start_date_raw TEXT,
            end_date_raw TEXT,
            source_url TEXT NOT NULL,
            evidence_file TEXT NOT NULL,
            evidence_fidelity TEXT NOT NULL,
            needs_verification INTEGER NOT NULL DEFAULT 1,
            verified_by TEXT NOT NULL DEFAULT 'UNVERIFIED'
        );
        INSERT INTO transfer_partners VALUES (
            'edge-chase-vs',
            'Chase UR',
            'Virgin Atlantic Flying Club',
            'airline',
            '1:1',
            'Instant',
            'https://example.invalid/chase-vs',
            'Synthetic'
        );
        """
    )
    conn.close()

    prop_path = tmp_path / "2026-11-28.json"
    prop_payload = {
        "run_date": "2026-11-28",
        "proposals": [
            {
                "category": "transfer_bonus",
                "region": "US",
                "source_email_id": "email-bonus-01",
                "summary": "Chase UR 30% bonus to Virgin Atlantic through Dec 15, 2026",
                "exact_quote": "Transfer Chase UR with 30% bonus to Virgin Atlantic.",
                "structured_fields": {
                    "from_program_name": "Chase Ultimate Rewards",
                    "to_program_name": "Virgin Atlantic Flying Club",
                    "bonus_pct": 30,
                    "start_date_raw": "2026-11-28",
                    "end_date_raw": "2026-12-15",
                    "source_url": "https://example.invalid/chase-vs-30",
                },
            },
            {
                "category": "program_rule_or_partner_change",
                "region": "GLOBAL",
                "source_email_id": "email-note-02",
                "summary": "Airline partner tweak requiring manual follow-up.",
                "exact_quote": "Partner rule change note.",
                "structured_fields": {"program_id": "etihad-guest"},
            },
            {
                "category": "transfer_bonus",
                "region": "US",
                "source_email_id": "email-rejected-03",
                "summary": "Unverified rumor bonus that operator declines",
                "exact_quote": "Unconfirmed rumor.",
                "structured_fields": {
                    "from_program_name": "Amex MR",
                    "to_program_name": "Aeroplan",
                    "bonus_pct": 15,
                },
            },
        ],
    }
    prop_path.write_text(json.dumps(prop_payload), encoding="utf-8")

    # 1. Dry-run makes zero SQLite or JSONL mutations
    rc_dry = radar_cli_main(["--dry-run", "--file", str(prop_path)])
    assert rc_dry == 0
    with sqlite3.connect(db_path) as check_conn:
        assert check_conn.execute("SELECT COUNT(*) FROM transfer_bonuses").fetchone()[0] == 0
    assert not (tmp_path / "approved_notes.jsonl").exists()
    assert not (tmp_path / "2026-11-28.approvals.jsonl").exists()

    # 2. Interactive apply: approve #1 (bonus), approve #2 (note), reject #3 (bonus)
    answers = iter(["y", "y", "n"])
    summary = review_proposals(
        files=[prop_path],
        apply=True,
        card_bank_path=db_path,
        prompt_fn=lambda _msg: next(answers),
        now_iso="2026-11-28T23:45:00+00:00",
    )
    assert summary["approved_bonuses"] == 1
    assert summary["approved_notes"] == 1

    with sqlite3.connect(db_path) as check_conn:
        rows = check_conn.execute(
            "SELECT bonus_id, from_program_name, bonus_details_raw, verified_by, "
            "needs_verification FROM transfer_bonuses"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0][1] == "Chase Ultimate Rewards"
    assert "30% transfer bonus from Chase Ultimate Rewards to Virgin Atlantic" in rows[0][2]
    assert rows[0][3] == "HUMAN_APPROVED"
    assert rows[0][4] == 0

    notes_lines = (tmp_path / "approved_notes.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(notes_lines) == 1
    assert json.loads(notes_lines[0])["source_email_id"] == "email-note-02"

    audit_lines = (tmp_path / "2026-11-28.approvals.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(audit_lines) == 2

    # Ensure loader parses the newly approved bonus cleanly!
    overlay = load_advisor_kb_context(card_bank_path=db_path)
    assert overlay.card_bank_active is True
    assert overlay.bonuses_added == 1

    # Sanity check unused variable timedelta import prevented if unneeded
    assert date(2026, 11, 28) + timedelta(days=1) == date(2026, 11, 29)


def test_planner_max_tokens_bumped_for_two_week_itineraries() -> None:
    cfg = load_agent_config()
    assert cfg.llm["planner"].max_tokens == 4096
    assert cfg.anthropic is not None
    assert cfg.anthropic["planner"].max_tokens == 4096
