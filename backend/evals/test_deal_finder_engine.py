"""Deterministic evals for the Global Deal-Finder Engine (charts, pooling, arbitrage)."""

from __future__ import annotations

import ast
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import pytest

from core.awards import (
    GLOBAL_AIRPORTS,
    GLOBAL_BUY_POINTS_OFFERS,
    GLOBAL_OPERATIONAL_RULES,
    GLOBAL_PARTNER_CHARTS,
    HOTEL_AWARD_REFERENCE_CHARTS,
    REGION_GATEWAYS,
    DealFinderRequest,
    build_award_verification_url,
    expand_location_gateways,
    find_best_point_deals,
)
from core.db import SEEDS_DIR, KnowledgeBase, load_kb, seed_database
from core.models import LoyaltyProgram, Provenance, TransferBonus, TransferEdge

AWARDS_DIR = Path(__file__).resolve().parents[1] / "core" / "awards"


def _unverified_prov(notes: str = "deal-finder test fixture") -> Provenance:
    return Provenance(
        source_url="https://example.invalid/deal-finder-test",
        source_type="manual_curation",
        last_verified=date(2026, 11, 28),
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.5,
        notes=notes,
    )


def _seeded_kb(tmp_path: Path) -> KnowledgeBase:
    db_path = tmp_path / "seed_kb.sqlite3"
    seed_database(SEEDS_DIR, db_path)
    return load_kb(db_path)


def _kb_with_extras(
    base_kb: KnowledgeBase,
    *,
    programs: Sequence[LoyaltyProgram] = (),
    edges: Sequence[TransferEdge] = (),
    bonuses: Sequence[TransferBonus] = (),
) -> KnowledgeBase:
    return KnowledgeBase.from_models(
        cards=list(base_kb.cards()),
        reward_rules=[],
        offers=[],
        point_valuations=[],
        fx_rates=list(base_kb._fx.values()),
        loyalty_programs=list(base_kb.programs()) + list(programs),
        transfer_edges=list(base_kb._transfer_edges) + list(edges),
        transfer_bonuses=list(base_kb._transfer_bonuses) + list(bonuses),
    )


def test_global_charts_coverage_and_unverified_provenance() -> None:
    """Global dataset covers >=16 airlines, >=4 hotels, extra gateways, all UNVERIFIED."""
    assert len(GLOBAL_PARTNER_CHARTS) >= 16
    assert len(HOTEL_AWARD_REFERENCE_CHARTS) == 4
    for expected_hotel in (
        "world-of-hyatt",
        "hilton-honors",
        "marriott-bonvoy",
        "accor-all",
    ):
        assert expected_hotel in HOTEL_AWARD_REFERENCE_CHARTS

    for extra_iata in ("MXP", "ATH", "MAD", "IST", "YYZ", "YVR", "BKK", "KUL"):
        assert extra_iata in GLOBAL_AIRPORTS

    for chart in GLOBAL_PARTNER_CHARTS.values():
        assert chart.provenance.verified_by == "UNVERIFIED"
        assert chart.provenance.needs_verification is True
    for hotel in HOTEL_AWARD_REFERENCE_CHARTS.values():
        assert hotel.provenance.verified_by == "UNVERIFIED"
        assert hotel.provenance.needs_verification is True
    for rule in GLOBAL_OPERATIONAL_RULES.values():
        assert rule.provenance.verified_by == "UNVERIFIED"
        assert rule.provenance.needs_verification is True
    for offer in GLOBAL_BUY_POINTS_OFFERS:
        assert offer.provenance.verified_by == "UNVERIFIED"
        assert offer.provenance.needs_verification is True


def test_gateway_expansion_and_verification_deep_links() -> None:
    """Region tokens and single IATAs expand deterministically; invalid tokens fail closed."""
    assert expand_location_gateways("usa") == REGION_GATEWAYS["USA"]
    assert expand_location_gateways("canada") == REGION_GATEWAYS["CANADA"]
    assert expand_location_gateways("EUROPE") == REGION_GATEWAYS["EUROPE"]
    assert expand_location_gateways("sin") == ("SIN",)

    with pytest.raises(ValueError, match="must be >= 0"):
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="LHR",
            cabin="economy",
            travel_date=date(2027, 4, 15),
            baseline_valuations_micro={"chase-ur": -1},
        )

    with pytest.raises(ValueError, match="Unknown airport"):
        expand_location_gateways("NOWHERE")

    url = build_award_verification_url(
        "virgin-atlantic",
        "jfk",
        "lhr",
        date(2027, 4, 15),
        "economy",
    )
    assert url.startswith("https://www.virginatlantic.com/")
    assert "from=JFK" in url
    assert "to=LHR" in url
    assert "depart=2027-04-15" in url
    assert "cabin=economy" in url

    with pytest.raises(ValueError, match="3-letter IATA"):
        build_award_verification_url("virgin-atlantic", "JFK1", "LHR", date(2027, 4, 15), "economy")


def test_scenario_1_usa_to_europe_5k_transfer_sweet_spot(tmp_path: Path) -> None:
    """5,000 Chase UR + 20% bonus unlocks 6,000 Virgin Saver US East -> LHR."""
    base_kb = _seeded_kb(tmp_path)
    prov = _unverified_prov()
    booking_day = date(2026, 11, 28)
    edge = TransferEdge(
        id="edge-chase-virgin-20",
        from_id="chase-ur",
        to_id="virgin-atlantic",
        ratio_from=1,
        ratio_to=1,
        min_transfer=1_000,
        increment=1_000,
        transfer_time_hours_typical=0,
        transfer_time_hours_max=2,
        provenance=prov,
    )
    bonus = TransferBonus(
        id="bonus-chase-virgin-20",
        edge_id="edge-chase-virgin-20",
        bonus_bp=2_000,
        valid_from=booking_day - timedelta(days=5),
        valid_to=booking_day + timedelta(days=15),
        provenance=prov,
    )
    kb = _kb_with_extras(
        base_kb,
        programs=[
            LoyaltyProgram(id="chase-ur", name="Chase UR", kind="card_currency", provenance=prov),
            LoyaltyProgram(
                id="virgin-atlantic",
                name="Virgin Atlantic Flying Club",
                kind="airline",
                provenance=prov,
            ),
        ],
        edges=[edge],
        bonuses=[bonus],
    )

    result = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="USA",
            destination_or_region="EUROPE",
            cabin="economy",
            travel_date=date(2027, 4, 15),
            booking_date=booking_day,
            wallet_balances={"chase-ur": 5_000},
            baseline_valuations_micro={"chase-ur": 15_000},  # $0.015/pt
            cash_benchmark_minor=70_000,  # $700
            max_source_points_budget=5_000,
            include_buy_points=False,
        ),
        kb,
    )

    assert result.deals
    top = result.deals[0]
    assert top.rank == 1
    assert top.program_id == "virgin-atlantic"
    assert top.origin in {"JFK", "BOS", "IAD", "EWR"}
    assert top.destination in {"AMS", "CDG", "LHR"}
    assert top.miles_required == 6_000
    assert top.funding_mode == "DIRECT_TRANSFER"
    assert top.source_points_used == {"chase-ur": 5_000}
    assert top.active_bonus_bp == 2_000
    # 5,000 * $0.015 = $75.00 opp cost + $120.00 YQ = $195.00 total -> saves $505.00
    assert top.points_opportunity_cost_minor == 7_500
    assert top.taxes_yq_minor == 12_000
    assert top.true_effective_cost_minor == 19_500
    assert top.net_savings_vs_cash_minor == 50_500
    assert top.steps[0].startswith("VERIFY (blocking):")
    assert "transfer_bonus:bonus-chase-virgin-20:needs_verification" in top.provenance_warnings


def test_scenario_2_india_wallet_avios_bridge_and_lag_caveats(tmp_path: Path) -> None:
    """HDFC Infinia on DEL -> DOH reaches Qatar through Finnair, then BA, with IN lag caveats."""
    base_kb = _seeded_kb(tmp_path)
    prov = _unverified_prov()
    kb = _kb_with_extras(
        base_kb,
        programs=[
            LoyaltyProgram(
                id="hdfc-infinia",
                name="HDFC Infinia",
                kind="card_currency",
                provenance=prov,
            ),
            LoyaltyProgram(
                id="finnair-avios",
                name="Finnair Plus Avios",
                kind="airline",
                provenance=prov,
            ),
            LoyaltyProgram(
                id="qatar-avios",
                name="Qatar Privilege Club",
                kind="airline",
                provenance=prov,
            ),
        ],
        edges=[
            TransferEdge(
                id="edge-hdfc-finnair",
                from_id="hdfc-infinia",
                to_id="finnair-avios",
                ratio_from=1,
                ratio_to=1,
                min_transfer=100,
                increment=100,
                transfer_time_hours_typical=24,
                transfer_time_hours_max=72,
                provenance=prov,
            )
        ],
    )

    result = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="DEL",
            destination_or_region="DOH",
            cabin="business",
            travel_date=date(2027, 5, 10),
            booking_date=date(2026, 11, 28),
            wallet_balances={"hdfc-infinia": 60_000},
            baseline_valuations_micro={"hdfc-infinia": 1_000_000},  # INR 1.00 / pt
            home_currency="INR",
            user_home_country="IN",
            include_buy_points=False,
        ),
        kb,
    )

    bridges = [
        d
        for d in result.deals
        if d.funding_mode == "TWO_HOP_BRIDGE" and d.program_id == "qatar-avios"
    ]
    assert bridges
    qr = bridges[0]
    assert qr.funding_path == ("hdfc-infinia", "finnair-avios", "ba-avios", "qatar-avios")
    assert any("finnair-avios -> ba-avios -> qatar-avios" in step for step in qr.steps)
    assert qr.miles_required == 30_000
    assert qr.source_points_used == {"hdfc-infinia": 30_000}
    assert any("Transfer lag:" in g and "for IN cards" in g for g in qr.gotchas)
    assert any("hdfc-infinia -> finnair-avios" in s for s in qr.steps)


def test_scenario_3_zero_points_buy_avios_business_arbitrage(tmp_path: Path) -> None:
    """Empty wallet + buy-points promo finds Finnair->Qatar Business JFK->DOH under $1,000."""
    kb = _seeded_kb(tmp_path)

    with_buy = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="DOH",
            cabin="business",
            travel_date=date(2027, 6, 1),
            booking_date=date(2026, 11, 28),
            wallet_balances={},
            cash_benchmark_minor=450_000,  # $4,500 business ticket
            home_currency="USD",
            include_buy_points=True,
        ),
        kb,
        buy_points_offers=GLOBAL_BUY_POINTS_OFFERS,
    )
    assert with_buy.deals
    buy_qr = [
        d
        for d in with_buy.deals
        if d.funding_mode == "BUY_POINTS" and d.program_id == "qatar-avios"
    ]
    assert buy_qr
    top_qr = buy_qr[0]
    # 70,000 Avios via 50% off Finnair promo ($12/1k = $840) + $125 YQ = $965 (96,500 cents)
    assert top_qr.miles_required == 70_000
    assert top_qr.buy_points_cash_minor == 84_000
    assert top_qr.taxes_yq_minor == 12_500
    assert top_qr.true_effective_cost_minor == 96_500
    assert top_qr.net_savings_vs_cash_minor == 353_500
    assert top_qr.funding_path == ("buy:finnair-avios", "ba-avios", "qatar-avios")

    without_buy = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="DOH",
            cabin="business",
            travel_date=date(2027, 6, 1),
            booking_date=date(2026, 11, 28),
            wallet_balances={},
            cash_benchmark_minor=450_000,
            home_currency="USD",
            include_buy_points=False,
        ),
        kb,
    )
    assert without_buy.deals == ()
    assert without_buy.notes


def test_opt2_pooled_transfer_combines_split_cards(tmp_path: Path) -> None:
    """When no single card covers a 60k Business award, OPT-2 pooling combines Chase + Amex."""
    base_kb = _seeded_kb(tmp_path)
    prov = _unverified_prov()
    kb = _kb_with_extras(
        base_kb,
        programs=[
            LoyaltyProgram(id="chase-ur", name="Chase UR", kind="card_currency", provenance=prov),
            LoyaltyProgram(
                id="amex-mr-us", name="Amex MR US", kind="card_currency", provenance=prov
            ),
            LoyaltyProgram(
                id="aeroplan", name="Air Canada Aeroplan", kind="airline", provenance=prov
            ),
        ],
        edges=[
            TransferEdge(
                id="e-chase-ac",
                from_id="chase-ur",
                to_id="aeroplan",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1_000,
                increment=1_000,
                transfer_time_hours_typical=0,
                transfer_time_hours_max=2,
                provenance=prov,
            ),
            TransferEdge(
                id="e-amex-ac",
                from_id="amex-mr-us",
                to_id="aeroplan",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1_000,
                increment=1_000,
                transfer_time_hours_typical=0,
                transfer_time_hours_max=2,
                provenance=prov,
            ),
        ],
    )

    result = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="FRA",
            cabin="business",
            travel_date=date(2027, 7, 1),
            booking_date=date(2026, 11, 28),
            wallet_balances={"chase-ur": 40_000, "amex-mr-us": 40_000},
            baseline_valuations_micro={"chase-ur": 15_000, "amex-mr-us": 18_000},
            cash_benchmark_minor=320_000,
            include_buy_points=False,
        ),
        kb,
    )

    pooled = [
        d
        for d in result.deals
        if d.funding_mode == "POOLED_TRANSFER" and d.program_id == "aeroplan"
    ]
    assert pooled
    ac = pooled[0]
    assert ac.miles_required == 60_000
    assert ac.total_source_points_used == 60_000
    assert set(ac.source_points_used) == {"chase-ur", "amex-mr-us"}
    # Greedy / min-cost OPT-2 takes all 40k cheaper Chase UR first, then 20k Amex MR.
    assert ac.source_points_used["chase-ur"] == 40_000
    assert ac.source_points_used["amex-mr-us"] == 20_000
    assert ac.provenance_warnings

    partial_res = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="FRA",
            cabin="business",
            travel_date=date(2027, 7, 1),
            booking_date=date(2026, 11, 28),
            wallet_balances={"aeroplan": 20_000, "chase-ur": 25_000, "amex-mr-us": 25_000},
            baseline_valuations_micro={
                "aeroplan": 14_000,
                "chase-ur": 15_000,
                "amex-mr-us": 18_000,
            },
            cash_benchmark_minor=320_000,
            include_buy_points=False,
        ),
        kb,
    )
    partial_pooled = next(
        d
        for d in partial_res.deals
        if d.funding_mode == "POOLED_TRANSFER" and d.program_id == "aeroplan"
    )
    assert partial_pooled.source_points_used["aeroplan"] == 20_000
    assert partial_pooled.total_source_points_used == 60_000
    assert any("20,000 existing aeroplan miles" in s for s in partial_pooled.steps)


def test_uk_apd_asymmetry_and_zero_decimal_jpy_math(tmp_path: Path) -> None:
    """Ex-LHR departures surface UK APD gotcha; JPY keeps 1 minor == 1 yen integer math."""
    kb = _kb_with_extras(_seeded_kb(tmp_path))

    ex_lhr = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="LHR",
            destination_or_region="HND",
            cabin="business",
            travel_date=date(2027, 8, 10),
            booking_date=date(2026, 11, 28),
            wallet_balances={"jal-mileage-bank": 100_000},
            baseline_valuations_micro={"jal-mileage-bank": 1_500_000},  # 1.5 JPY/mile
            home_currency="JPY",
            fx_rates={("USD", "JPY"): 150_000_000},
            cash_benchmark_minor=600_000,  # JPY 600,000
            include_buy_points=False,
        ),
        kb,
    )
    to_lhr = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="HND",
            destination_or_region="LHR",
            cabin="business",
            travel_date=date(2027, 8, 20),
            booking_date=date(2026, 11, 28),
            wallet_balances={"jal-mileage-bank": 100_000},
            baseline_valuations_micro={"jal-mileage-bank": 1_500_000},
            home_currency="JPY",
            fx_rates={("USD", "JPY"): 150_000_000},
            cash_benchmark_minor=600_000,
            include_buy_points=False,
        ),
        kb,
    )

    jal_out = next(d for d in ex_lhr.deals if d.program_id == "jal-mileage-bank")
    jal_in = next(d for d in to_lhr.deals if d.program_id == "jal-mileage-bank")
    assert any("UK Air Passenger Duty" in g for g in jal_out.gotchas)
    assert not any("UK Air Passenger Duty" in g for g in jal_in.gotchas)
    # 60,000 JAL miles * 1.5 JPY = JPY 90,000 opp cost; $50 USD * 150 = JPY 7,500 YQ.
    assert jal_out.miles_required == 60_000
    assert jal_out.points_opportunity_cost_minor == 90_000
    assert jal_out.taxes_yq_minor == 7_500
    assert jal_out.true_effective_cost_minor == 97_500

    missing_fx = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="LHR",
            destination_or_region="HND",
            cabin="business",
            travel_date=date(2027, 8, 10),
            booking_date=date(2026, 11, 28),
            wallet_balances={"jal-mileage-bank": 100_000},
            home_currency="JPY",
            include_buy_points=False,
        ),
        kb,
    )
    assert any("missing FX rates" in n for n in missing_fx.notes)


def test_core_awards_ast_purity_and_zero_float_deal_finder() -> None:
    """Zero forbidden network/gateway imports in core/awards and zero floats in deal_finder."""
    forbidden_roots = {
        "gateway",
        "agents",
        "api",
        "httpx",
        "requests",
        "urllib",
        "openai",
        "socket",
        "http",
        "subprocess",
    }
    no_float_files = {"contracts.py", "buy_points.py", "roadmap.py", "deal_finder.py"}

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
                raise AssertionError(f"Unexpected float literal {node.value!r} in {py_file.name}")
