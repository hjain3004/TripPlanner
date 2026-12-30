"""Tests for program aliases, SQLite card-bank loader, and Scenarios 3, 6 & 7."""

from __future__ import annotations

import ast
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from core.db import SEEDS_DIR, load_kb, seed_database
from core.loyalty import (
    AVIOS_BRIDGE_EDGES,
    CardBankUnavailableError,
    FreeNightCertOption,
    HeldCardPointsConfig,
    LuxuryProgramBookingOption,
    PartnerValuationSpec,
    audit_wallet_transfers,
    compute_accor_eur_pegged_value_micro,
    evaluate_hotel_stay_cap_split,
    evaluate_luxury_hotel_stay,
    hotel_award_stay_rule_for_program,
    load_card_bank_overlay,
    parse_transfer_ratio,
    parse_transfer_time_hours,
    resolve_observation_source_cards,
    resolve_program_id,
)
from core.models import AwardChartEntry, AwardTarget, EarnRate, Provenance, UserWallet
from core.transfer.pooling import PoolingConfig, solve_pooled_transfer

LOYALTY_DIR = Path(__file__).resolve().parent.parent / "core" / "loyalty"
REAL_CARD_BANK_SQLITE = Path(
    "/Users/himanshu_jain/.codex/visualizations/2026/10/08/"
    "01a119dc-36d9-7b63-9de3-45c7852c1a3d/card-data-bank-2026-11-25/"
    "structured_cards_bank.sqlite3"
)
PROV = Provenance(
    source_type="manual_curation",
    last_verified=date(2026, 11, 28),
    verified_by="UNVERIFIED",
    needs_verification=True,
    confidence=0.8,
)


def _create_synthetic_card_bank_db(db_path: Path) -> Path:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE transfer_partners (
            edge_id TEXT PRIMARY KEY,
            from_program_id TEXT,
            to_partner_name TEXT,
            partner_type TEXT,
            ratio_raw TEXT,
            transfer_time_raw TEXT,
            source_name TEXT,
            source_url TEXT,
            evidence_file TEXT,
            evidence_sha256 TEXT,
            evidence_fidelity TEXT,
            needs_verification INTEGER,
            verified_by TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE transfer_partner_observations (
            observation_id TEXT PRIMARY KEY,
            country TEXT,
            source_program TEXT,
            card_scope TEXT,
            partner_program TEXT,
            ratio_raw TEXT,
            observation_kind TEXT,
            source_url TEXT,
            evidence_file TEXT,
            normalized_sha256 TEXT,
            quote_start INTEGER,
            quote_end INTEGER,
            quote TEXT,
            conditions_quote TEXT,
            valid_from TEXT,
            valid_to TEXT,
            notes TEXT,
            needs_verification INTEGER,
            verified_by TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE transfer_bonuses (
            bonus_id TEXT PRIMARY KEY,
            from_program_name TEXT,
            bonus_details_raw TEXT,
            start_date_raw TEXT,
            end_date_raw TEXT,
            source_url TEXT,
            evidence_file TEXT,
            evidence_fidelity TEXT,
            needs_verification INTEGER,
            verified_by TEXT
        )
        """
    )
    cur.executemany(
        "INSERT INTO transfer_partners VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "tp1",
                "us-chase-ur",
                "Virgin Atlantic Flying Club",
                "airline",
                "1 to 1",
                "Instant",
                "FM",
                "https://frequentmiler.com/transfer-partner-master-list/",
                "f",
                "h",
                "secondary",
                1,
                "UNVERIFIED",
            ),
            (
                "tp2",
                "us-amex-mr",
                "Air Canada Aeroplan®",
                "airline",
                "1,000 Points = 1,000 Aeroplan® Points",
                "~1 hour",
                "FM",
                "https://frequentmiler.com/transfer-partner-master-list/",
                "f",
                "h",
                "secondary",
                1,
                "UNVERIFIED",
            ),
            (
                "tp3",
                "us-amex-mr",
                "Total airline transfer partners",
                "meta",
                "16",
                None,
                "FM",
                "https://frequentmiler.com/transfer-partner-master-list/",
                "f",
                "h",
                "secondary",
                1,
                "UNVERIFIED",
            ),
        ],
    )
    cur.executemany(
        "INSERT INTO transfer_partner_observations VALUES "
        "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "obs-inf-finnair",
                "IN",
                "HDFC Reward Points",
                "Diners Club Black and Infinia",
                "Finnair (Avios)",
                "1:1",
                "base_ratio",
                "https://www.hdfcbank.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
            (
                "obs-inf-ba",
                "IN",
                "HDFC Reward Points",
                "Diners Club Black and Infinia",
                "BA (Avios)",
                "2:1",
                "base_ratio",
                "https://www.hdfcbank.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
            (
                "obs-inf-qatar",
                "IN",
                "HDFC Reward Points",
                "Diners Club Black and Infinia",
                "Qatar (Avios)",
                "2:1",
                "base_ratio",
                "https://www.hdfcbank.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
            (
                "obs-inf-accor",
                "IN",
                "HDFC Reward Points",
                "Diners Club Black and Infinia",
                "All Accor",
                "2:1",
                "base_ratio",
                "https://www.hdfcbank.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
            (
                "obs-inf-kf",
                "IN",
                "HDFC Reward Points",
                "Diners Club Black and Infinia",
                "KrisFlyer",
                "1:1",
                "base_ratio",
                "https://www.hdfcbank.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
            (
                "obs-rg-accor",
                "IN",
                "HDFC Reward Points",
                "HDFC Biz Power and Regalia Gold",
                "All Accor",
                "2:1",
                "base_ratio",
                "https://www.hdfcbank.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
            (
                "obs-amex-vs",
                "IN",
                "Amex India Membership Rewards",
                "All eligible AMEX cards (7 of 7)",
                "Virgin Atlantic",
                "5:4",
                "base_ratio",
                "https://www.americanexpress.com/",
                "e",
                "s",
                0,
                10,
                "q",
                None,
                None,
                None,
                None,
                1,
                "UNVERIFIED",
            ),
        ],
    )
    cur.executemany(
        "INSERT INTO transfer_bonuses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "b-chase-vs",
                "Chase Ultimate Rewards",
                "40% transfer bonus from Chase Ultimate Rewards to Virgin Atlantic Flying Club",
                "11/17/26",
                "12/30/26",
                "https://frequentmiler.com/transfer-partner-master-list/",
                "f",
                "secondary",
                1,
                "UNVERIFIED",
            ),
        ],
    )
    conn.commit()
    conn.close()
    return db_path


def test_program_aliases_and_avios_bridge_edges() -> None:
    assert resolve_program_id("virginatlantic") == "virgin-atlantic"
    assert resolve_program_id("flyingblue") == "flying-blue"
    assert resolve_program_id("turkish") == "turkish-miles-and-smiles"
    assert resolve_program_id("lifemiles") == "avianca-lifemiles"
    assert resolve_program_id("All - The limitless hotel loyalty programme") == "accor-all"
    assert resolve_program_id("Finnair (Avios)") == "finnair-avios"
    assert resolve_program_id("BA (Avios)") == "ba-avios"
    assert resolve_program_id("Qatar (Avios)") == "qatar-avios"
    assert resolve_program_id("us-chase-ur") == "chase-ur"
    assert resolve_program_id("us-amex-mr") == "amex-mr-us"
    assert resolve_program_id("us-capone-miles") == "capital-one-miles"
    assert resolve_program_id("Total airline transfer partners") is None
    assert resolve_observation_source_cards(
        "HDFC Reward Points", "Diners Club Black and Infinia"
    ) == ("hdfc-diners-club-black", "hdfc-infinia")
    # Avios move between the five programs only through British Airways.
    assert len(AVIOS_BRIDGE_EDGES) == 8
    assert all("ba-avios" in (e.from_id, e.to_id) for e in AVIOS_BRIDGE_EDGES)
    assert all(
        e.ratio_from == 1
        and e.ratio_to == 1
        and e.increment == 1
        and e.transfer_time_hours_max == 0
        and e.provenance.verified_by == "UNVERIFIED"
        and e.provenance.needs_verification is True
        for e in AVIOS_BRIDGE_EDGES
    )


def test_ratio_time_parsers_and_missing_sqlite_fail_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert parse_transfer_ratio("1 to 1") == (1, 1, 1000, 1000)
    assert parse_transfer_ratio("2:1") == (2, 1, 1000, 100)
    assert parse_transfer_ratio("5:4") == (5, 4, 1000, 100)
    assert parse_transfer_ratio("2:3") == (2, 3, 1000, 100)
    assert parse_transfer_ratio("2:1.5") == (4, 3, 1000, 100)
    assert parse_transfer_ratio("1,000 Points = 800 Asia MilesTM") == (5, 4, 1000, 100)
    assert parse_transfer_ratio("250 Points = 200 TrueBlue points") == (5, 4, 250, 100)
    assert parse_transfer_ratio("Zero") is None
    assert parse_transfer_ratio("16 (including Virgin Red)") is None
    assert parse_transfer_time_hours("Instant") == (0, 0)
    assert parse_transfer_time_hours("~1 day") == (24, 24)
    assert parse_transfer_time_hours("1 to 2 days") == (24, 48)

    monkeypatch.delenv("TRIPWISE_CARD_BANK_PATH", raising=False)
    seed_database(SEEDS_DIR, tmp_path / "tripwise.sqlite")
    base_kb = load_kb(tmp_path / "tripwise.sqlite")
    with pytest.raises(CardBankUnavailableError):
        load_card_bank_overlay(base_kb)


def test_scenario_3_wallet_transfer_audit_avios_bridge_accor_and_guardrails(tmp_path: Path) -> None:
    db_path = _create_synthetic_card_bank_db(tmp_path / "card_bank.sqlite3")
    seed_database(SEEDS_DIR, tmp_path / "tripwise.sqlite")
    base_kb = load_kb(tmp_path / "tripwise.sqlite")

    overlay = load_card_bank_overlay(base_kb, sqlite_path=db_path, include_avios_bridge=True)
    # base_kb remained completely untouched.
    assert "finnair-avios" not in {p.id for p in base_kb.programs()}
    assert overlay.programs_added > 0
    assert overlay.bonuses_added == 1
    assert overlay.skipped_rows == 1  # meta header row cleanly skipped

    # EUR 1 = INR 92.00 -> Accor 2,000 pts = EUR 40 => INR 1.84 / Accor pt (1_840_000 micro-INR)
    assert compute_accor_eur_pegged_value_micro(fx_eur_to_home_micro=92_000_000) == 1_840_000

    audit = audit_wallet_transfers(
        held_cards=[
            HeldCardPointsConfig(
                card_id="hdfc-infinia",
                points_balance=120_000,
                card_hurdle_micro=1_000_000,  # INR 1.00 SmartBuy hurdle
            ),
            HeldCardPointsConfig(
                card_id="hdfc-regalia-gold",
                points_balance=60_000,
                card_hurdle_micro=500_000,  # INR 0.50 SmartBuy hurdle
            ),
        ],
        transfer_edges=overlay.kb._transfer_edges,
        partner_valuations=[
            PartnerValuationSpec(
                program_id="ba-avios", point_value_micro_home=1_100_000, provenance=PROV
            ),
            PartnerValuationSpec(
                program_id="qatar-avios", point_value_micro_home=1_200_000, provenance=PROV
            ),
            PartnerValuationSpec(
                program_id="finnair-avios", point_value_micro_home=1_100_000, provenance=PROV
            ),
            PartnerValuationSpec(
                program_id="krisflyer", point_value_micro_home=1_200_000, provenance=PROV
            ),
            PartnerValuationSpec(
                program_id="accor-all",
                pegged_fx_currency="EUR",
                pegged_fx_minor_amount=4_000,
                pegged_points_block=2_000,
                provenance=PROV,
            ),
        ],
        fx_to_home_micro={"EUR": 92_000_000},
        has_confirmed_redemption=False,
        announced_devaluation_active=False,
    )

    by_key = {
        (ev.card_id, ev.target_program_id, ev.is_two_hop_bridge): ev for ev in audit.evaluations
    }

    # Infinia direct 2:1 BA/Qatar Avios is VALUE_DESTROYING vs INR 1.00 SmartBuy hurdle!
    assert by_key[("hdfc-infinia", "ba-avios", False)].classification == "VALUE_DESTROYING"
    assert (
        by_key[("hdfc-infinia", "ba-avios", False)].effective_value_micro_per_source_pt == 550_000
    )
    assert by_key[("hdfc-infinia", "qatar-avios", False)].classification == "VALUE_DESTROYING"
    assert (
        by_key[("hdfc-infinia", "qatar-avios", False)].effective_value_micro_per_source_pt
        == 600_000
    )

    # Infinia -> Finnair -> BA (-> Qatar), all 1:1, restores 1:1 yield (2x improvement)!
    assert by_key[("hdfc-infinia", "ba-avios", True)].classification == "VALUE_GAIN"
    assert (
        by_key[("hdfc-infinia", "ba-avios", True)].effective_value_micro_per_source_pt == 1_100_000
    )
    assert by_key[("hdfc-infinia", "qatar-avios", True)].classification == "VALUE_GAIN"
    assert by_key[("hdfc-infinia", "qatar-avios", True)].path_program_ids == (
        "hdfc-infinia",
        "finnair-avios",
        "ba-avios",
        "qatar-avios",
    )
    assert (
        by_key[("hdfc-infinia", "qatar-avios", True)].effective_value_micro_per_source_pt
        == 1_200_000
    )
    assert any(
        arb.card_id == "hdfc-infinia"
        and arb.intermediate_program_id == "finnair-avios"
        and arb.target_program_id == "qatar-avios"
        and arb.gain_multiplier_bp == 20_000
        for arb in audit.bridge_arbitrages
    )

    # Accor ALL 2:1 (~INR 0.92/RP) is NEAR_PARITY (slightly below Infinia's 1.00 hurdle),
    # while being a massive VALUE_GAIN on Regalia Gold (0.50 hurdle -> 184%!).
    assert (
        by_key[("hdfc-infinia", "accor-all", False)].effective_value_micro_per_source_pt == 920_000
    )
    assert by_key[("hdfc-infinia", "accor-all", False)].classification == "NEAR_PARITY"
    assert by_key[("hdfc-regalia-gold", "accor-all", False)].classification == "VALUE_GAIN"

    # Hard expiry + anti-speculative transfer guardrails emitted.
    assert audit.hold_flexible_points_recommended is True
    assert audit.speculative_transfer_warning is not None
    assert "DO NOT SPECULATIVELY TRANSFER" in audit.speculative_transfer_warning
    assert any("HARD_EXPIRY (36m): krisflyer" in w for w in audit.expiry_warnings)


def test_scenario_6_luxury_resort_arbitrage_and_fnc_incompatibility() -> None:
    hilton_rule = hotel_award_stay_rule_for_program("hilton-honors")
    marriott_rule = hotel_award_stay_rule_for_program("marriott-bonvoy")
    assert hilton_rule is not None and marriott_rule is not None

    # 5-night $800/nt + $70/nt resort fee luxury stay under Hilton Honors ($0.006/pt):
    # - Cash: $4,000 + $350 resort fees = $4,350 (435,000 cents)
    # - Hilton 100% Points (95k/nt -> 5th night free = 380k pts = $2,280 opp cost, $0 resort fee)
    # - Mixed 1 FNC + 4 points nights: breaks 5th-night-free -> still spends 4 * 95k = 380k pts!
    hilton_eval = evaluate_luxury_hotel_stay(
        program_id="hilton-honors",
        nightly_cash_rates_minor=[80_000] * 5,
        nightly_points=[95_000] * 5,
        resort_fee_per_night_minor=7_000,
        currency="USD",
        hotel_point_value_micro_major=6_000,
        award_stay_rule=hilton_rule,
        user_has_award_eligibility=True,
        fnc_option=FreeNightCertOption(program_id="hilton-honors", cert_count=1, provenance=PROV),
        luxury_program_options=[
            LuxuryProgramBookingOption(
                program_name="Amex FHR",
                gross_cash_minor=400_000,
                resort_fee_total_minor=35_000,
                property_credit_minor=10_000,  # $100 property credit
                breakfast_value_total_minor=50_000,  # $100/day breakfast for 2
                annual_card_statement_credit_minor=30_000,  # $300 Platinum FHR credit
                card_portal_points_value_minor=40_000,  # 5x MR
                direct_chain_points_value_minor=48_000,  # Hilton Diamond earn preserved!
                earns_chain_loyalty=True,
                provenance=PROV,
            )
        ],
    )
    hilton_opts = {opt.option_kind: opt for opt in hilton_eval.options}
    assert hilton_opts["points"].resort_fees_waived is True
    assert hilton_opts["points"].resort_fees_paid_minor == 0
    assert hilton_opts["points"].free_nights_waived == 1
    assert hilton_opts["points"].points_spent == 380_000
    assert hilton_opts["points_plus_fnc"].fnc_broke_nth_night_free is True
    assert any("FNC_BREAKS_NTH_NIGHT_FREE" in w for w in hilton_eval.warnings)
    assert hilton_opts["luxury_program"].rewards_earned_value_minor == 88_000

    # Under Marriott Bonvoy, mandatory $70/nt ($350 total) resort fees apply on points stays,
    # and FNC +15k top-up works cleanly up to cap+15k while breaking 5th night free.
    marriott_eval = evaluate_luxury_hotel_stay(
        program_id="marriott-bonvoy",
        nightly_cash_rates_minor=[80_000] * 5,
        nightly_points=[95_000] * 5,
        resort_fee_per_night_minor=7_000,
        currency="USD",
        hotel_point_value_micro_major=8_000,  # $0.008/pt
        award_stay_rule=marriott_rule,
        fnc_option=FreeNightCertOption(
            program_id="marriott-bonvoy",
            cert_count=1,
            max_points_per_night=85_000,
            max_topup_points_per_cert=15_000,  # covers 95k night cleanly (+10k topup)
            provenance=PROV,
        ),
    )
    marriott_opts = {opt.option_kind: opt for opt in marriott_eval.options}
    assert marriott_opts["points"].resort_fees_waived is False
    assert marriott_opts["points"].resort_fees_paid_minor == 35_000
    assert marriott_opts["points_plus_fnc"].points_spent == (4 * 95_000) + 10_000
    assert marriott_opts["points_plus_fnc"].fnc_broke_nth_night_free is True


def test_scenario_7_hotel_cap_split_fairmont_singapore() -> None:
    # 4 nights x INR 25,000 = INR 1,00,000 (10,000,000 paise) at Fairmont Singapore (Accor ALL).
    # Infinia SmartBuy 10X: 50 RP/INR 150 (base 5 RP/INR 150), monthly bonus capped at 15,000 RP.
    # Direct booking earns Accor ALL (25 pts/EUR 10 at EUR 1=INR 92) + Axis Atlas + status perks.
    split = evaluate_hotel_stay_cap_split(
        nightly_rates_minor=[2_500_000] * 4,
        currency="INR",
        portal_accelerated_earn=EarnRate(points=50, per_amount_minor=15_000, currency="INR"),
        portal_base_earn=EarnRate(points=5, per_amount_minor=15_000, currency="INR"),
        portal_bonus_cap_points=15_000,
        portal_card_point_value_micro_major=1_000_000,  # INR 1.00/RP
        direct_card_earn=EarnRate(points=2, per_amount_minor=10_000, currency="INR"),
        direct_card_point_value_micro_major=1_800_000,  # INR 1.80/EM (2x Accor)
        hotel_chain_points_per_eur_or_usd_block=25,  # Accor Silver/Base 25 pts per EUR 10
        hotel_chain_block_fx_currency_minor=1_000,
        fx_pegged_to_home_micro=92_000_000,
        hotel_point_value_micro_home=1_840_000,  # INR 1.84/Accor pt
        direct_perks_value_minor=400_000,  # INR 4,000 status/breakfast perk
    )
    assert split.single_portal_checkout.portal_cap_wasted is True
    assert split.single_portal_checkout.portal_points_earned == 18_330  # 3,330 base + 15,000 cap
    assert split.best_split_checkout.portal_nights == 2
    assert split.best_split_checkout.direct_nights == 2
    assert split.recommendation == "SPLIT_STAY"
    assert split.split_beats_single_portal_minor > 0

    # Runtime bool / positive bounds / FNC stay guards.
    with pytest.raises(ValueError, match="positive int"):
        evaluate_hotel_stay_cap_split(
            nightly_rates_minor=[10_000],
            currency="USD",
            portal_accelerated_earn=EarnRate(points=5, per_amount_minor=100, currency="USD"),
            portal_base_earn=EarnRate(points=1, per_amount_minor=100, currency="USD"),
            portal_bonus_cap_points=1000,
            portal_card_point_value_micro_major=10_000,
            minor_per_major=0,
        )
    with pytest.raises(ValueError, match="match stay program_id"):
        marriott_rule = hotel_award_stay_rule_for_program("marriott-bonvoy")
        assert marriott_rule is not None
        evaluate_luxury_hotel_stay(
            program_id="marriott-bonvoy",
            nightly_cash_rates_minor=[50_000],
            nightly_points=[50_000],
            resort_fee_per_night_minor=0,
            currency="USD",
            hotel_point_value_micro_major=8_000,
            award_stay_rule=marriott_rule,
            fnc_option=FreeNightCertOption(program_id="hilton-honors", cert_count=1),
        )
    exceed_eval = evaluate_luxury_hotel_stay(
        program_id="hilton-honors",
        nightly_cash_rates_minor=[50_000],
        nightly_points=[50_000],
        resort_fee_per_night_minor=0,
        currency="USD",
        hotel_point_value_micro_major=6_000,
        award_stay_rule=hotel_award_stay_rule_for_program("hilton-honors"),  # type: ignore[arg-type]
        fnc_option=FreeNightCertOption(program_id="hilton-honors", cert_count=2),
    )
    assert any("FNC_EXCEEDS_STAY_NIGHTS" in w for w in exceed_eval.warnings)


def test_real_card_bank_sqlite_loads_and_feeds_opt2_pooling(tmp_path: Path) -> None:
    seed_database(SEEDS_DIR, tmp_path / "tripwise.sqlite")
    base_kb = load_kb(tmp_path / "tripwise.sqlite")

    if not REAL_CARD_BANK_SQLITE.is_file():
        with pytest.raises(CardBankUnavailableError):
            load_card_bank_overlay(base_kb, sqlite_path=REAL_CARD_BANK_SQLITE)
        return

    overlay = load_card_bank_overlay(base_kb, sqlite_path=REAL_CARD_BANK_SQLITE)
    assert overlay.edges_added >= 200
    assert overlay.bonuses_added >= 5

    # Verify live Chase 40% + Amex 30% Virgin Atlantic bonuses loaded from real DB.
    bonuses_by_edge = {b.edge_id: b for b in overlay.kb._transfer_bonuses}
    chase_vs_edges = [
        e
        for e in overlay.kb._transfer_edges
        if e.from_id == "chase-ur" and e.to_id == "virgin-atlantic"
    ]
    amex_vs_edges = [
        e
        for e in overlay.kb._transfer_edges
        if e.from_id == "amex-mr-us" and e.to_id == "virgin-atlantic"
    ]
    assert chase_vs_edges and len(chase_vs_edges) == 1
    assert any(
        e.id in bonuses_by_edge and bonuses_by_edge[e.id].bonus_bp == 4000 for e in chase_vs_edges
    )
    assert amex_vs_edges and len(amex_vs_edges) == 1
    assert any(
        e.id in bonuses_by_edge and bonuses_by_edge[e.id].bonus_bp == 3000 for e in amex_vs_edges
    )

    # Zero duplicate or conflicting edges across transfer_partners vs observations.
    directed_pairs = [(e.from_id, e.to_id) for e in overlay.kb._transfer_edges]
    assert len(directed_pairs) == len(set(directed_pairs))
    atlas_edges = {
        e.to_id: (e.ratio_from, e.ratio_to) for e in overlay.kb.edges_from(["axis-atlas"])
    }
    assert atlas_edges["aeroplan"] == (1, 2)
    fab_edges = {
        e.to_id: (e.ratio_from, e.ratio_to) for e in overlay.kb.edges_from(["fab-rewards"])
    }
    assert "emirates-skywards" in fab_edges

    # Verify HDFC Infinia 1:1 Finnair vs 2:1 BA/Qatar loaded cleanly from real observations.
    infinia_edges = {
        e.to_id: (e.ratio_from, e.ratio_to) for e in overlay.kb.edges_from(["hdfc-infinia"])
    }
    assert infinia_edges["finnair-avios"] == (1, 1)
    assert infinia_edges["ba-avios"] == (2, 1)
    assert infinia_edges["qatar-avios"] == (2, 1)

    # Verify pooled OPT-2 execution using real SQLite Chase+Amex -> Aeroplan edges.
    award = AwardChartEntry(
        id="real-cb-sfo-sin-aeroplan",
        program_id="aeroplan",
        origin="SFO",
        destination="SIN",
        cabin="business",
        trip_type="one_way",
        miles_cost=75_000,
        fees_minor=6_500,
        fees_currency="USD",
        provenance=PROV,
    )
    pooled = solve_pooled_transfer(
        award=award,
        target=AwardTarget(
            origin="SFO",
            destination="SIN",
            cabin="business",
            trip_type="one_way",
            travelers=1,
            home_currency="USD",
        ),
        program=overlay.kb.program("aeroplan"),
        wallet=UserWallet(
            card_ids=[],
            points_balances={"chase-ur": 40_000, "amex-mr-us": 35_000},
        ),
        edges=overlay.kb.edges_from(["chase-ur", "amex-mr-us"]),
        bonuses=[],
        baseline_valuations={"chase-ur": 15_000, "amex-mr-us": 15_000},
        award_total_fees_minor=6_500,
        cash_price_minor=350_000,
        config=PoolingConfig(),
    )
    assert pooled is not None
    assert pooled.plan.points_consumed == 75_000
    assert pooled.plan.checklist_steps[0].startswith("VERIFY (blocking):")


def test_new_modules_ast_isolation_and_zero_float_math() -> None:
    forbidden = (
        "gateway",
        "api",
        "agents",
        "accounts",
        "ingestion",
        "planning",
        "welcome",
        "socket",
        "subprocess",
        "urllib",
        "http",
        "httpx",
        "requests",
    )
    checked_files = (
        "program_aliases.py",
        "card_bank_loader.py",
        "wallet_audit.py",
        "hotel_arbitrage.py",
    )
    for fname in checked_files:
        path = LOYALTY_DIR / fname
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(
                        alias.name == p or alias.name.startswith(f"{p}.") for p in forbidden
                    ), f"Forbidden import {alias.name} in {fname}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not any(
                    node.module == p or node.module.startswith(f"{p}.") for p in forbidden
                ), f"Forbidden import {node.module} in {fname}"
            if fname != "hotel_brands.py":
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    assert node.func.id != "float", f"float() forbidden in {fname}"
                elif isinstance(node, ast.Constant) and isinstance(node.value, float):
                    # Allow only non-money curator confidence literals (<= 1.0) in provenance.
                    assert (
                        fname in {"program_aliases.py", "card_bank_loader.py"} and node.value <= 1.0
                    ), f"Unexpected float constant {node.value!r} in {fname}"
