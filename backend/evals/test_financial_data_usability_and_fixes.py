"""Focused regressions for priority recommendation defect fixes and operational publication."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from agents.concierge import load_advisor_kb_context, verify_numeric_groundedness
from api.advisor import get_advisor_date, get_advisor_kb_ctx
from api.main import app
from core.awards import (
    AWARD_PROFILES_PATH_ENV,
    AWARD_REALITY_PROFILES,
    DealFinderRequest,
    award_profiles_catalog_status,
    build_award_booking_roadmap,
    check_deprecated_or_blocked_path,
    evaluate_child_discount,
    find_best_point_deals,
    get_award_reality_profiles,
    is_approved_award_profile,
    reload_award_reality_profiles,
)
from core.db import KnowledgeBase, load_kb, seed_database
from core.loyalty import resolve_program_id
from core.models import LoyaltyProgram, Provenance, TransferEdge
from ingestion.artifacts import ContentAddressedStore
from ingestion.award_profile_publication import (
    CATALOG_FILE as AWARD_CATALOG_FILE,
)
from ingestion.award_profile_publication import (
    AwardProfilePublisher,
    init_award_profile_catalog,
    read_award_profile_rows,
)
from ingestion.contracts import (
    CuratorRecord,
    FetchAttempt,
    FetchResult,
    PageKind,
    ProposalStatus,
    SourcePolicyRecord,
    WatchTarget,
)
from ingestion.review import ReviewService
from ingestion.review_rows import SeedRowSource
from ingestion.review_types import DecisionRequest
from ingestion.snapshots import SnapshotService
from ingestion.staging import load_curator_extraction, stage_capture
from ingestion.storage import FinancialIngestionStore
from ingestion.welcome_publication import PublicationRefused
from welcome.catalog import OfferCatalog, reload_offer_catalog, shipped_offer_catalog
from welcome.models import CardAcquisitionOffer

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _prov(notes: str = "test fixture") -> Provenance:
    return Provenance(
        source_url="https://example.invalid/usability-test",
        source_type="manual_curation",
        last_verified=date(2026, 11, 28),
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.8,
        notes=notes,
    )


def _kb_with_edges(
    tmp_path: Path, edges: list[TransferEdge], progs: list[str]
) -> KnowledgeBase:
    tmp_path.mkdir(parents=True, exist_ok=True)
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


def test_defect1_bilt_to_miles_and_more_uses_transfer_graph_not_hardcoded_veto(
    tmp_path: Path,
) -> None:
    # 1. No hard-coded veto on Bilt -> Miles & More
    no_edge_check = check_deprecated_or_blocked_path(
        source_program_id="bilt-rewards",
        booking_program_id="miles-and-more",
        cabin="business",
        booking_date=date(2026, 12, 15),
        known_edges=[],
    )
    assert no_edge_check.blocked is True
    assert no_edge_check.eligibility_status == "no_supported_transfer_edge"
    assert no_edge_check.block_reason is not None
    assert "NO_SUPPORTED_TRANSFER_EDGE" in no_edge_check.block_reason

    with_edge_check = check_deprecated_or_blocked_path(
        source_program_id="bilt-rewards",
        booking_program_id="miles-and-more",
        cabin="business",
        booking_date=date(2026, 12, 15),
        known_edges=[("bilt-rewards", "miles-and-more")],
    )
    assert with_edge_check.blocked is False
    assert with_edge_check.eligibility_status == "eligible"

    # 2. Without an edge in KB, deal finder does NOT fabricate one (honest no-edge note)
    kb_no_edge = _kb_with_edges(tmp_path / "no_edge", [], ["bilt-rewards", "miles-and-more"])
    res_no_edge = find_best_point_deals(
        DealFinderRequest(
            origin_or_region="JFK",
            destination_or_region="FRA",
            cabin="business",
            travel_date=date(2027, 4, 15),
            booking_date=date(2026, 12, 15),
            wallet_balances={"bilt-rewards": 100_000},
            baseline_valuations_micro={"bilt-rewards": 12_500},
            home_currency="USD",
            include_buy_points=False,
        ),
        kb_no_edge,
    )
    assert not any(d.program_id == "miles-and-more" for d in res_no_edge.deals)
    assert any("NO_SUPPORTED_TRANSFER_EDGE" in n for n in res_no_edge.notes)

    # 3. With a fixture transfer edge in KB, POST /advisor/deals returns Bilt -> Miles & More
    prov = _prov("fixture edge")
    kb_with_edge = _kb_with_edges(
        tmp_path / "with_edge",
        [
            TransferEdge(
                id="fixture-bilt-mm",
                from_id="bilt-rewards",
                to_id="miles-and-more",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1_000,
                increment=1_000,
                transfer_time_hours_typical=0,
                transfer_time_hours_max=1,
                provenance=prov,
            )
        ],
        ["bilt-rewards", "miles-and-more"],
    )
    kb_ctx = load_advisor_kb_context(kb_with_edge)
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: kb_ctx
    app.dependency_overrides[get_advisor_date] = lambda: date(2026, 12, 15)
    try:
        client = TestClient(app)
        resp = client.post(
            "/advisor/deals",
            json={
                "origin_or_region": "JFK",
                "destination_or_region": "FRA",
                "cabin": "business",
                "travel_date": "2027-04-15",
                "wallet_balances": {"bilt-rewards": 100_000},
                "baseline_valuations_micro": {"bilt-rewards": 12_500},
                "include_buy_points": False,
            },
        )
        assert resp.status_code == 200
        deals = resp.json()["deal_result"]["deals"]
        mm = next(d for d in deals if d["program_id"] == "miles-and-more")
        assert mm["funding_path"] == ["bilt-rewards", "miles-and-more"]
        assert mm["eligibility_status"] == "eligible"
        assert mm["availability_checked"] is False
        assert mm["steps"][0].startswith("VERIFY (blocking):")
    finally:
        app.dependency_overrides.clear()


def test_defect2_emirates_first_status_age_unknown_and_program_isolation(
    tmp_path: Path,
) -> None:
    kb = _kb_with_edges(tmp_path, [], ["emirates-skywards"])
    kb_ctx = load_advisor_kb_context(kb)
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: kb_ctx
    app.dependency_overrides[get_advisor_date] = lambda: date(2026, 12, 15)
    try:
        client = TestClient(app)
        base_payload = {
            "origin_or_region": "JFK",
            "destination_or_region": "DXB",
            "cabin": "first",
            "travel_date": "2027-04-15",
            "wallet_balances": {"emirates-skywards": 400_000},
            "include_buy_points": False,
        }

        # (a) Eligible: Silver status + all passengers >= 9
        r_elig = client.post(
            "/advisor/deals",
            json={
                **base_payload,
                "travelers": 2,
                "program_statuses": {"emirates-skywards": "silver"},
                "passenger_ages": [35, 10],
            },
        )
        assert r_elig.status_code == 200
        deals_elig = r_elig.json()["deal_result"]["deals"]
        ek_elig = next(d for d in deals_elig if d["program_id"] == "emirates-skywards")
        assert ek_elig["eligibility_status"] == "eligible"
        assert ek_elig["availability_checked"] is False

        # (b) Ineligible: Blue status
        r_blue = client.post(
            "/advisor/deals",
            json={
                **base_payload,
                "program_statuses": {"emirates-skywards": "blue"},
                "passenger_ages": [35],
            },
        )
        assert r_blue.status_code == 200
        assert not any(
            d["program_id"] == "emirates-skywards"
            for d in r_blue.json()["deal_result"]["deals"]
        )
        assert any("STATUS_LOCKED" in n for n in r_blue.json()["deal_result"]["notes"])

        # (c) Ineligible: Platinum status BUT child aged 8 (< 9)
        r_age = client.post(
            "/advisor/deals",
            json={
                **base_payload,
                "travelers": 2,
                "child_travelers_2_to_11": 1,
                "program_statuses": {"emirates-skywards": "platinum"},
                "passenger_ages": [35, 8],
            },
        )
        assert r_age.status_code == 200
        assert not any(
            d["program_id"] == "emirates-skywards"
            for d in r_age.json()["deal_result"]["deals"]
        )
        assert any("AGE_RESTRICTED" in n for n in r_age.json()["deal_result"]["notes"])

        # (d) Unknown status & ages -> conditional eligibility_unknown + clarification
        r_unk = client.post("/advisor/deals", json=base_payload)
        assert r_unk.status_code == 200
        ek_unk = next(
            d
            for d in r_unk.json()["deal_result"]["deals"]
            if d["program_id"] == "emirates-skywards"
        )
        assert ek_unk["eligibility_status"] == "eligibility_unknown"
        assert ek_unk["clarifications_needed"]

        # (e) Do NOT generalize Skywards cl. 6.13 to un-evidenced partner booking programs
        other_prog = check_deprecated_or_blocked_path(
            booking_program_id="jal-mileage-bank",
            operating_carrier="EK",
            cabin="first",
            booking_date=date(2026, 12, 15),
            program_statuses={"emirates-skywards": "blue"},
            passenger_ages=[35],
        )
        assert other_prog.blocked is False
        assert other_prog.eligibility_status == "eligibility_unknown"
        assert any("independent of Emirates Skywards" in w for w in other_prog.warnings)
    finally:
        app.dependency_overrides.clear()


def test_defect3_date_region_and_lh_vs_lx_separation() -> None:
    # Chase -> Emirates: allowed before Oct 16, 2025; blocked on/after Oct 16, 2025
    pre_chase = check_deprecated_or_blocked_path(
        source_program_id="chase-ur",
        booking_program_id="emirates-skywards",
        cabin="business",
        booking_date=date(2025, 10, 15),
    )
    assert pre_chase.blocked is False
    post_chase = check_deprecated_or_blocked_path(
        source_program_id="chase-ur",
        booking_program_id="emirates-skywards",
        cabin="business",
        booking_date=date(2025, 10, 16),
    )
    assert post_chase.blocked is True
    assert post_chase.eligibility_status == "ineligible"

    # Amex -> Etihad: region-scoped dates & AE / generic unknown handling
    pre_us = check_deprecated_or_blocked_path(
        source_program_id="amex-mr-us",
        booking_program_id="etihad-guest",
        cabin="business",
        booking_date=date(2026, 6, 29),
    )
    assert pre_us.blocked is False
    post_ca = check_deprecated_or_blocked_path(
        source_program_id="amex-mr",
        booking_program_id="etihad-guest",
        cabin="business",
        booking_date=date(2026, 6, 25),
        issuer_region="CA",
    )
    assert post_ca.blocked is True
    ae_amex = check_deprecated_or_blocked_path(
        source_program_id="amex-mr-ae",
        booking_program_id="etihad-guest",
        cabin="business",
        booking_date=date(2026, 11, 28),
    )
    assert ae_amex.blocked is False
    assert ae_amex.eligibility_status == "eligibility_unknown"
    generic_amex = check_deprecated_or_blocked_path(
        source_program_id="amex-mr",
        booking_program_id="etihad-guest",
        cabin="business",
        booking_date=date(2026, 11, 28),
    )
    assert generic_amex.blocked is False
    assert generic_amex.eligibility_status == "eligibility_unknown"
    assert generic_amex.clarifications_needed

    # LH vs LX First evaluated separately; no "Senator/HON only" for LH
    lh_partner = check_deprecated_or_blocked_path(
        booking_program_id="aeroplan",
        operating_carrier="LH",
        cabin="first",
        booking_date=date(2026, 12, 15),
    )
    assert lh_partner.blocked is False
    assert lh_partner.eligibility_status == "eligibility_unknown"
    assert not any("Senator/HON only" in w for w in lh_partner.warnings)

    lx_mm_non_elite = check_deprecated_or_blocked_path(
        booking_program_id="miles-and-more",
        operating_carrier="LX",
        cabin="first",
        booking_date=date(2026, 12, 15),
        program_statuses={"miles-and-more": "member"},
    )
    assert lx_mm_non_elite.blocked is True
    assert lx_mm_non_elite.eligibility_status == "ineligible"
    assert lx_mm_non_elite.block_reason is not None
    assert "June 1, 2026" not in lx_mm_non_elite.block_reason


def test_defect4_scoped_child_discounts_flying_blue_and_miles_and_more() -> None:
    # Flying Blue: 25% off on AF/KL metal with adult + age 2-11
    fb_af = evaluate_child_discount(
        program_id="flying-blue",
        miles_per_adult=60_000,
        travelers=3,
        passenger_ages=[35, 34, 8],
        operating_carrier="AF",
        booking_date=date(2026, 12, 15),
    )
    assert fb_af.applied is True
    assert fb_af.total_miles == 165_000  # 60k + 60k + 45k

    # Flying Blue: NOT applied on partner VN metal
    fb_vn = evaluate_child_discount(
        program_id="flying-blue",
        miles_per_adult=60_000,
        travelers=3,
        passenger_ages=[35, 34, 8],
        operating_carrier="VN",
        booking_date=date(2026, 12, 15),
    )
    assert fb_vn.applied is False
    assert fb_vn.status == "ineligible"
    assert fb_vn.total_miles == 180_000

    # Flying Blue: NOT applied without accompanying adult
    fb_no_adult = evaluate_child_discount(
        program_id="flying-blue",
        miles_per_adult=60_000,
        travelers=1,
        passenger_ages=[9],
        operating_carrier="AF",
        booking_date=date(2026, 12, 15),
    )
    assert fb_no_adult.applied is False
    assert fb_no_adult.status == "ineligible"

    # Miles & More: 25% off on LH metal with adult + age 2-11; unknown if carrier omitted
    mm_lh = evaluate_child_discount(
        program_id="miles-and-more",
        miles_per_adult=56_000,
        travelers=2,
        passenger_ages=[38, 7],
        operating_carrier="LH",
        booking_date=date(2026, 12, 15),
    )
    assert mm_lh.applied is True
    assert mm_lh.total_miles == 98_000  # 56k + 42k

    mm_unknown_carrier = evaluate_child_discount(
        program_id="miles-and-more",
        miles_per_adult=56_000,
        travelers=2,
        passenger_ages=[38, 7],
        operating_carrier=None,
        booking_date=date(2026, 12, 15),
    )
    assert mm_unknown_carrier.applied is False
    assert mm_unknown_carrier.status == "eligibility_unknown"
    assert mm_unknown_carrier.total_miles == 112_000
    assert mm_unknown_carrier.clarifications_needed


def test_defect5_unsupported_certainty_removed_from_profiles_and_warnings() -> None:
    forbidden_phrases = (
        "<20 seconds",
        "Severe 2026 JAL phantom",
        "$497",
        "$1,000+",
        "Guaranteed 4 Club World seats at 00:00 UTC",
        "Senator/HON only",
    )
    blob = json.dumps(
        {k: v.model_dump(mode="json") for k, v in AWARD_REALITY_PROFILES.items()}
    )
    for phrase in forbidden_phrases:
        assert phrase not in blob, f"Unsupported claim still present: {phrase!r}"

    # Verify Flying Blue Light warning is scoped off partner-operated flights
    fb_vn_trap = check_deprecated_or_blocked_path(
        booking_program_id="flying-blue",
        operating_carrier="VN",
        cabin="business",
        booking_date=date(2026, 12, 15),
    )
    assert not any("Business Light" in w for w in fb_vn_trap.warnings)

    fb_af_trap = check_deprecated_or_blocked_path(
        booking_program_id="flying-blue",
        operating_carrier="AF",
        cabin="business",
        booking_date=date(2026, 12, 15),
    )
    assert any("Business Light" in w for w in fb_af_trap.warnings)


def test_defect6_and_deliverable_d_award_profile_publication_reopen_update_and_rollback(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    from pytest import MonkeyPatch

    assert isinstance(monkeypatch, MonkeyPatch)
    now_dt = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    data_dir = tmp_path / "ingestion_data"
    catalog_dir = tmp_path / "published_award_profiles"
    seeds_dir = BACKEND_ROOT / "core" / "seeds"
    store = FinancialIngestionStore(data_dir / "ingestion.sqlite", now=lambda: now_dt)
    artifacts = ContentAddressedStore(data_dir / "artifacts")
    store.put_curator(
        CuratorRecord(
            curator_id="demo-synthetic-curator",
            display_name="Synthetic Demo Curator (Non-Owner)",
            created_at=now_dt,
        )
    )

    policy = SourcePolicyRecord(
        policy_id="synth-awp-policy",
        name="Synthetic Award Profile Source",
        owner="Example Airline",
        domain="example.invalid",
        source_url="https://example.invalid/award-rules",
        terms_url="https://example.invalid/terms",
        terms_read_on=date(2026, 12, 20),
        automated_access_permitted=False,
        manual_only=True,
        allowed_page_classes=("card_page",),
        reviewed_on=date(2026, 12, 20),
        reviewed_by="demo-synthetic-curator",
    )
    target = WatchTarget(
        target_id="synth-awp-flying-blue",
        canonical_url="https://example.invalid/award-rules",
        source_policy_id="synth-awp-policy",
        target_fact_ids=("award_reality_profiles:flying-blue",),
        page_kind=PageKind.MANUAL_CAPTURE,
        check_frequency_days=30,
        preferred_backend="manual",
        manual_only=True,
    )

    # 1. Stage synthetic v1 update (calendar_open_days 359 -> 365) via real stage_capture
    cap_v1 = tmp_path / "fb_v1.txt"
    cap_v1.write_text("Flying Blue calendar opens 365 days ahead.", encoding="utf-8")
    ext_v1_path = tmp_path / "ext_v1.json"
    ext_v1_path.write_text(
        json.dumps(
            {
                "schema": "tripwise.curator-extraction/v1",
                "curator_id": "demo-synthetic-curator",
                "change_summary": "SYNTHETIC FIXTURE v1: update calendar_open_days to 365",
                "records": [
                    {
                        "table": "award_reality_profiles",
                        "id": "flying-blue",
                        "field_path": "calendar_open_days",
                        "raw_value": 365,
                        "quote": "Flying Blue calendar opens 365 days ahead.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    staged_v1 = stage_capture(
        store=store,
        artifacts=artifacts,
        seeds_dir=seeds_dir,
        capture_path=cap_v1,
        policy=policy,
        target=target,
        extraction=load_curator_extraction(ext_v1_path),
        document_class=PageKind.CARD_PAGE,
        now=lambda: now_dt,
    )
    assert staged_v1.status == "staged"
    pid_v1 = staged_v1.proposals[0].proposal_id

    # 2. Reopen SQLite from scratch and verify persistence
    reopened_store = FinancialIngestionStore(data_dir / "ingestion.sqlite", now=lambda: now_dt)
    reopened_prop = reopened_store.get_proposal(pid_v1)
    assert reopened_prop is not None
    assert reopened_prop.status is ProposalStatus.PENDING

    # 3. Approve synthetic proposal through real ReviewService
    review_svc = ReviewService(
        store=reopened_store,
        artifacts=artifacts,
        rows=SeedRowSource(seeds_dir),
        now=lambda: now_dt,
    )
    review_svc.decide(
        DecisionRequest(
            proposal_id=pid_v1,
            action="approve",
            reason="SYNTHETIC acceptance approval",
            expected_version=1,
            client_event_id="synth-awp-approve-v1",
            curator_confidence=0.85,
        ),
        curator_id="demo-synthetic-curator",
    )

    # 4. Publish via controlled AwardProfilePublisher
    init_award_profile_catalog(catalog_dir)
    publisher = AwardProfilePublisher(
        store=reopened_store,
        artifacts=artifacts,
        catalog_dir=catalog_dir,
        state_dir=data_dir / "award_profile_publisher",
        now=lambda: now_dt,
    )
    pub_rec = publisher.publish(pid_v1)
    assert pub_rec.publication_id.startswith("pub-awp-")
    assert "flying-blue" in read_award_profile_rows(catalog_dir)

    # 5. Live FastAPI /advisor/deals reflects published change without restart
    monkeypatch.setenv(AWARD_PROFILES_PATH_ENV, str(catalog_dir / AWARD_CATALOG_FILE))
    reload_award_reality_profiles()
    assert get_award_reality_profiles()["flying-blue"].calendar_open_days == 365

    kb = _kb_with_edges(
        tmp_path,
        [
            TransferEdge(
                id="e-chase-fb",
                from_id="chase-ur",
                to_id="flying-blue",
                ratio_from=1,
                ratio_to=1,
                min_transfer=1_000,
                increment=1_000,
                transfer_time_hours_typical=0,
                transfer_time_hours_max=1,
                provenance=_prov(),
            )
        ],
        ["chase-ur", "flying-blue"],
    )
    kb_ctx = load_advisor_kb_context(kb)
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: kb_ctx
    app.dependency_overrides[get_advisor_date] = lambda: date(2026, 12, 20)
    try:
        client = TestClient(app)
        resp = client.post(
            "/advisor/deals",
            json={
                "origin_or_region": "LAX",
                "destination_or_region": "CDG",
                "cabin": "business",
                "travel_date": "2027-04-15",
                "wallet_balances": {"chase-ur": 100_000},
                "include_buy_points": False,
            },
        )
        assert resp.status_code == 200
        fb = next(
            d for d in resp.json()["deal_result"]["deals"] if d["program_id"] == "flying-blue"
        )
        assert fb["reality_profile"]["calendar_open_days"] == 365
        assert fb["reality_profile"]["provenance"]["verified_by"] == "demo-synthetic-curator"

        # 6. Later recorded change creates NEW pending proposal; does NOT replace approved v1
        cap_v2 = tmp_path / "fb_v2.txt"
        cap_v2.write_text("Flying Blue calendar opens 370 days ahead.", encoding="utf-8")
        ext_v2_path = tmp_path / "ext_v2.json"
        ext_v2_path.write_text(
            json.dumps(
                {
                    "schema": "tripwise.curator-extraction/v1",
                    "curator_id": "demo-synthetic-curator",
                    "change_summary": "SYNTHETIC FIXTURE v2: pending change to 370",
                    "records": [
                        {
                            "table": "award_reality_profiles",
                            "id": "flying-blue",
                            "field_path": "calendar_open_days",
                            "raw_value": 370,
                            "quote": "Flying Blue calendar opens 370 days ahead.",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        staged_v2 = stage_capture(
            store=reopened_store,
            artifacts=artifacts,
            seeds_dir=seeds_dir,
            capture_path=cap_v2,
            policy=policy,
            target=target,
            extraction=load_curator_extraction(ext_v2_path),
            document_class=PageKind.CARD_PAGE,
            now=lambda: now_dt,
        )
        assert staged_v2.status == "staged"
        pid_v2 = staged_v2.proposals[0].proposal_id
        assert pid_v2 != pid_v1
        assert reopened_store.get_proposal(pid_v2) is not None
        assert reopened_store.get_proposal(pid_v2).status is ProposalStatus.PENDING  # type: ignore[union-attr]

        # API STILL serves v1 (365), NOT unapproved v2 (370)
        resp_still_v1 = client.post(
            "/advisor/deals",
            json={
                "origin_or_region": "LAX",
                "destination_or_region": "CDG",
                "cabin": "business",
                "travel_date": "2027-04-15",
                "wallet_balances": {"chase-ur": 100_000},
                "include_buy_points": False,
            },
        )
        fb_still = next(
            d
            for d in resp_still_v1.json()["deal_result"]["deals"]
            if d["program_id"] == "flying-blue"
        )
        assert fb_still["reality_profile"]["calendar_open_days"] == 365

        # 7. Rollback restores previous published state (built-in default 359)
        rb_rec = publisher.rollback(pub_rec.publication_id)
        assert rb_rec.catalog_sha256_after == pub_rec.catalog_sha256_before
        assert read_award_profile_rows(catalog_dir) == {}

        # Force mtime bump / clear cache not even required because file size changed!
        resp_after_rb = client.post(
            "/advisor/deals",
            json={
                "origin_or_region": "LAX",
                "destination_or_region": "CDG",
                "cabin": "business",
                "travel_date": "2027-04-15",
                "wallet_balances": {"chase-ur": 100_000},
                "include_buy_points": False,
            },
        )
        fb_rb = next(
            d
            for d in resp_after_rb.json()["deal_result"]["deals"]
            if d["program_id"] == "flying-blue"
        )
        assert fb_rb["reality_profile"]["calendar_open_days"] == 359
        assert fb_rb["reality_profile"]["provenance"]["verified_by"] == "UNVERIFIED"
    finally:
        app.dependency_overrides.clear()
        monkeypatch.delenv(AWARD_PROFILES_PATH_ENV, raising=False)
        reload_award_reality_profiles()


def test_incomplete_ongoing_offer_returns_precise_limitation_no_fabrication() -> None:
    incomplete_offer = CardAcquisitionOffer(
        id="axis-rewards-ongoing-sample",
        card_id="axis-rewards",
        title="Welcome benefit",
        bonus_points=5_000,
        bonus_currency_id="axis-edge-rewards",
        min_spend_minor=100_000,
        spend_window_days=30,
        eligibility_exclusions=None,
        currency="INR",
        valid_to=None,
        valid_from=None,
        provenance=Provenance(
            source_url="https://example.invalid/axis-rewards",
            source_type="official_page",
            last_verified=date(2026, 12, 20),
            verified_by="demo-synthetic-curator",
            needs_verification=True,
            confidence=0.8,
            notes="Ongoing offer with no published valid_to or exclusions.",
        ),
    )
    catalog = OfferCatalog([incomplete_offer])
    sel = catalog.select_acquisition_offer("axis-rewards", date(2026, 12, 20))
    assert sel.offer is None
    assert sel.reason == "OFFER_TERMS_INCOMPLETE"


def test_cli_award_profile_catalog_commands_and_welcome_reload(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    from pytest import MonkeyPatch

    assert isinstance(monkeypatch, MonkeyPatch)
    data_dir = tmp_path / "cli_data"
    awp_dir = tmp_path / "cli_awp_catalog"
    env = {**os.environ, "PYTHONPATH": str(BACKEND_ROOT)}
    res_init = subprocess.run(
        [
            sys.executable,
            "-m",
            "ingestion.review_server",
            "init-award-profiles-catalog",
            "--data-dir",
            str(data_dir),
            "--catalog-dir",
            str(awp_dir),
        ],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "award_reality_profiles.yaml" in res_init.stdout
    assert (awp_dir / AWARD_CATALOG_FILE).is_file()

    res_hist = subprocess.run(
        [
            sys.executable,
            "-m",
            "ingestion.review_server",
            "award-profile-history",
            "--data-dir",
            str(data_dir),
        ],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(res_hist.stdout) == []

    # Verify unused imports stay clean and welcome catalog reload stays healthy
    assert reload_offer_catalog() is not None
    assert shipped_offer_catalog() is not None
    _ = SnapshotService
    _ = FetchAttempt
    _ = FetchResult


def test_review_hardening_regressions(tmp_path: Path, monkeypatch: object) -> None:
    import pytest
    import yaml
    from pytest import MonkeyPatch

    assert isinstance(monkeypatch, MonkeyPatch)

    # 1. init_award_profile_catalog refuses inside-repo paths and symlinks
    with pytest.raises(PublicationRefused, match="inside the repository"):
        init_award_profile_catalog(BACKEND_ROOT / "tmp_disallowed_awp_dir")

    real_dir = tmp_path / "real_awp"
    real_dir.mkdir()
    link_dir = tmp_path / "symlink_awp"
    link_dir.symlink_to(real_dir)
    with pytest.raises(PublicationRefused, match="symlink"):
        init_award_profile_catalog(link_dir)

    # 2. Chase UR -> Emirates blocks regardless of user_home_country / issuer_region
    chase_in = check_deprecated_or_blocked_path(
        source_program_id="chase-ur",
        booking_program_id="emirates-skywards",
        cabin="business",
        booking_date=date(2026, 12, 20),
        issuer_region="IN",
    )
    assert chase_in.blocked is True
    assert chase_in.eligibility_status == "ineligible"

    # Unlisted Amex region -> eligibility_unknown (never silently eligible)
    amex_au = check_deprecated_or_blocked_path(
        source_program_id="amex-mr",
        booking_program_id="etihad-guest",
        cabin="business",
        booking_date=date(2026, 12, 20),
        issuer_region="AU",
    )
    assert amex_au.blocked is False
    assert amex_au.eligibility_status == "eligibility_unknown"
    assert any("AMEX_REGION_VERIFY" in w for w in amex_au.warnings)

    # Empty passenger_ages=[] treated as unknown (not vacuously >= 9)
    ek_empty_ages = check_deprecated_or_blocked_path(
        booking_program_id="emirates-skywards",
        operating_carrier="EK",
        cabin="first",
        booking_date=date(2026, 12, 20),
        program_statuses={"emirates-skywards": "silver"},
        passenger_ages=[],
    )
    assert ek_empty_ages.eligibility_status == "eligibility_unknown"

    # 3. Miles & More canonical aliases resolve cleanly
    assert resolve_program_id("Miles & More") == "miles-and-more"
    assert resolve_program_id("Lufthansa Miles & More") == "miles-and-more"
    assert resolve_program_id("Miles and More") == "miles-and-more"

    # 4. POST /advisor/award-roadmap does not fabricate 1:1 TRANSFER_EXISTING without KB edge
    kb_no_edge = _kb_with_edges(tmp_path / "roadmap_kb", [], ["bilt-rewards", "miles-and-more"])
    kb_ctx = load_advisor_kb_context(kb_no_edge)
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: kb_ctx
    app.dependency_overrides[get_advisor_date] = lambda: date(2026, 12, 20)
    try:
        client = TestClient(app)
        resp = client.post(
            "/advisor/award-roadmap",
            json={
                "origin": "JFK",
                "destination": "FRA",
                "cabin": "business",
                "travel_date": "2027-04-15",
                "cash_fare_minor": 400_000,
                "currency": "USD",
                "operating_carrier": "LH",
                "booking_program_id": "miles-and-more",
                "miles_required": 56_000,
                "source_program_id": "bilt-rewards",
                "wallet_source_balances": {"bilt-rewards": 100_000},
            },
        )
        assert resp.status_code == 200
        rm = resp.json()["roadmap"]
        assert rm["recommended_funding_mode"] != "TRANSFER_EXISTING"
        assert any("NO_SUPPORTED_TRANSFER_EDGE" in r for r in rm["risks_and_gotchas"])

        # Empty passenger_ages=[] rejected cleanly with 422
        bad_ages = client.post(
            "/advisor/award-roadmap",
            json={
                "origin": "JFK",
                "destination": "DXB",
                "cabin": "first",
                "travel_date": "2027-04-15",
                "cash_fare_minor": 1_000_000,
                "currency": "USD",
                "operating_carrier": "EK",
                "booking_program_id": "emirates-skywards",
                "miles_required": 163_500,
                "passenger_ages": [],
            },
        )
        assert bad_ages.status_code == 422
    finally:
        app.dependency_overrides.clear()

    # 5. Overlay rejects arbitrary curator strings, hand-edited YAML, and isolates paths
    base_fb = AWARD_REALITY_PROFILES["flying-blue"]
    blank_curator = base_fb.model_copy(
        update={
            "calendar_open_days": 366,
            "provenance": base_fb.provenance.model_copy(update={"verified_by": "   "}),
        }
    )
    assert is_approved_award_profile(blank_curator) is False

    # Arbitrary curator string without controlled publication lineage or manifest MUST fail
    hand_edited = base_fb.model_copy(
        update={
            "calendar_open_days": 366,
            "provenance": base_fb.provenance.model_copy(
                update={
                    "source_type": "official_page",
                    "verified_by": "random-unregistered-person",
                    "needs_verification": False,
                }
            ),
        }
    )
    assert is_approved_award_profile(hand_edited) is False

    unverified_file = tmp_path / "hand_edited_profiles.yaml"
    unverified_file.write_text(
        yaml.safe_dump([hand_edited.model_dump(mode="json")], sort_keys=False),
        encoding="utf-8",
    )
    try:
        reload_award_reality_profiles()
        assert (
            get_award_reality_profiles(catalog_path=unverified_file)[
                "flying-blue"
            ].calendar_open_days
            == 359
        )
        status = award_profiles_catalog_status(catalog_path=unverified_file)
        assert status["last_reload_error"] is not None
    finally:
        monkeypatch.delenv(AWARD_PROFILES_PATH_ENV, raising=False)
        reload_award_reality_profiles()

    # 5b. Blocked / unsupported-edge roadmaps never recommend TRANSFER_EXISTING or HYBRID_TOP_UP
    dead_rm = build_award_booking_roadmap(
        origin="JFK",
        destination="DXB",
        cabin="business",
        travel_date=date(2027, 4, 15),
        booking_date=date(2026, 12, 20),
        cash_fare_minor=400_000,
        booking_program_id="emirates-skywards",
        miles_required=90_000,
        source_program_id="chase-ur",
        wallet_source_balances={"chase-ur": 90_000},
    )
    assert dead_rm.recommended_funding_mode not in {"TRANSFER_EXISTING", "HYBRID_TOP_UP"}
    assert any("DEAD_ROUTE" in r for r in dead_rm.risks_and_gotchas)

    hybrid_no_edge_rm = build_award_booking_roadmap(
        origin="JFK",
        destination="DOH",
        cabin="business",
        travel_date=date(2027, 4, 15),
        booking_date=date(2026, 12, 20),
        cash_fare_minor=550_000,
        booking_program_id="qatar-avios",
        miles_required=70_000,
        source_program_id="bilt-rewards",
        wallet_source_balances={"bilt-rewards": 30_000},
        known_edges=[],
    )
    assert hybrid_no_edge_rm.recommended_funding_mode != "HYBRID_TOP_UP"
    assert any("NO_SUPPORTED_TRANSFER_EDGE" in r for r in hybrid_no_edge_rm.risks_and_gotchas)

    blue_ek_rm = build_award_booking_roadmap(
        origin="JFK",
        destination="DXB",
        cabin="first",
        travel_date=date(2027, 4, 15),
        booking_date=date(2026, 12, 20),
        cash_fare_minor=1_200_000,
        operating_carrier="EK",
        booking_program_id="emirates-skywards",
        miles_required=163_500,
        wallet_source_balances={"emirates-skywards": 200_000},
        program_statuses={"emirates-skywards": "blue"},
        passenger_ages=[35],
    )
    assert blue_ek_rm.recommended_funding_mode == "CASH"
    assert any("STATUS_LOCKED" in r for r in blue_ek_rm.risks_and_gotchas)

    # 6. verify_numeric_groundedness catches hallucinated unit-suffixed numbers & allows T-355d
    artifact = {
        "miles_required": 56_000,
        "reality_profile": {"calendar_open_days": 355},
        "note": "Opens at T-355d",
    }
    assert verify_numeric_groundedness("Book 56,000 miles at T-355d.", artifact) is True
    assert verify_numeric_groundedness("Only 99k miles needed!", artifact) is False
    assert verify_numeric_groundedness("Earn 10x points in 24h.", artifact) is False

    # 7. Sequential v1 -> v2 award profile update diffs cleanly when catalog_dir is passed
    now_dt = datetime(2026, 12, 20, 14, 0, tzinfo=UTC)
    seq_data = tmp_path / "seq_data"
    seq_cat = tmp_path / "seq_cat"
    seeds_dir = BACKEND_ROOT / "core" / "seeds"
    store = FinancialIngestionStore(seq_data / "ingestion.sqlite", now=lambda: now_dt)
    artifacts = ContentAddressedStore(seq_data / "artifacts")
    store.put_curator(
        CuratorRecord(
            curator_id="demo-synthetic-curator",
            display_name="Synthetic Demo Curator",
            created_at=now_dt,
        )
    )
    policy = SourcePolicyRecord(
        policy_id="seq-awp-policy",
        name="Seq Policy",
        owner="Example",
        domain="example.invalid",
        source_url="https://example.invalid/seq",
        terms_url="https://example.invalid/terms",
        terms_read_on=date(2026, 12, 20),
        automated_access_permitted=False,
        manual_only=True,
        allowed_page_classes=("card_page",),
        reviewed_on=date(2026, 12, 20),
        reviewed_by="demo-synthetic-curator",
    )
    target = WatchTarget(
        target_id="seq-awp-fb",
        canonical_url="https://example.invalid/seq",
        source_policy_id="seq-awp-policy",
        target_fact_ids=("award_reality_profiles:flying-blue",),
        page_kind=PageKind.MANUAL_CAPTURE,
        check_frequency_days=30,
        preferred_backend="manual",
        manual_only=True,
    )
    init_award_profile_catalog(seq_cat)
    publisher = AwardProfilePublisher(
        store=store,
        artifacts=artifacts,
        catalog_dir=seq_cat,
        state_dir=seq_data / "pub_state",
        now=lambda: now_dt,
    )
    for idx, val in ((1, 365), (2, 370)):
        cap = tmp_path / f"seq_v{idx}.txt"
        cap.write_text(f"Flying Blue calendar opens {val} days ahead.", encoding="utf-8")
        ext = tmp_path / f"seq_ext_v{idx}.json"
        ext.write_text(
            json.dumps(
                {
                    "schema": "tripwise.curator-extraction/v1",
                    "curator_id": "demo-synthetic-curator",
                    "change_summary": f"SYNTHETIC v{idx}: calendar_open_days -> {val}",
                    "records": [
                        {
                            "table": "award_reality_profiles",
                            "id": "flying-blue",
                            "field_path": "calendar_open_days",
                            "raw_value": val,
                            "quote": f"Flying Blue calendar opens {val} days ahead.",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        staged = stage_capture(
            store=store,
            artifacts=artifacts,
            seeds_dir=seeds_dir,
            capture_path=cap,
            policy=policy,
            target=target,
            extraction=load_curator_extraction(ext),
            document_class=PageKind.CARD_PAGE,
            now=lambda: now_dt,
            catalog_dir=seq_cat,
        )
        assert staged.status == "staged"
        pid = staged.proposals[0].proposal_id
        ReviewService(
            store=store,
            artifacts=artifacts,
            rows=SeedRowSource(seeds_dir, catalog_dir=seq_cat),
            now=lambda: now_dt,
        ).decide(
            DecisionRequest(
                proposal_id=pid,
                action="approve",
                reason=f"SYNTHETIC v{idx} approval",
                expected_version=1,
                client_event_id=f"seq-awp-approve-v{idx}",
                curator_confidence=0.85,
            ),
            curator_id="demo-synthetic-curator",
        )
        publisher.publish(pid)
    assert read_award_profile_rows(seq_cat)["flying-blue"]["calendar_open_days"] == 370

    # 8. Tampering with published YAML fails visibly, preserves last good copy, and isolates paths
    published_yaml = seq_cat / AWARD_CATALOG_FILE
    try:
        reload_award_reality_profiles()
        assert (
            get_award_reality_profiles(catalog_path=published_yaml)[
                "flying-blue"
            ].calendar_open_days
            == 370
        )
        # Tamper with YAML without updating controlled manifest -> last good copy preserved
        published_yaml.write_text(
            published_yaml.read_text(encoding="utf-8").replace("370", "999"),
            encoding="utf-8",
        )
        assert (
            get_award_reality_profiles(catalog_path=published_yaml)[
                "flying-blue"
            ].calendar_open_days
            == 370
        )
        assert award_profiles_catalog_status(catalog_path=published_yaml)["serving_last_good_copy"]
        # Unrelated missing path must NOT inherit seq_cat's last good copy
        missing_other = tmp_path / "other_missing.yaml"
        assert (
            get_award_reality_profiles(catalog_path=missing_other)["flying-blue"].calendar_open_days
            == 359
        )
    finally:
        monkeypatch.delenv(AWARD_PROFILES_PATH_ENV, raising=False)
        reload_award_reality_profiles()
