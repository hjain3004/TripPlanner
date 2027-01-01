"""Planning with no AI model connected: complete, honest plans or a clear question."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from agents.explainer import _checklist, _display_amounts
from agents.llm_factory import build_llm_client
from agents.models import FinalReport, PipelineStatus, PlanResponse
from agents.no_model import NO_MODEL_CAVEAT, DeterministicLLMClient
from agents.pipeline import run_pipeline
from agents.request_parser import parse_trip_request
from api.runtime_config import validate_runtime_config
from core.db import SEEDS_DIR, KnowledgeBase, load_kb, seed_database
from core.models import UserWallet
from core.optimizer.wording import rupees

TODAY = date(2026, 12, 22)
CODE_WORDS = re.compile(
    r"pos_abroad|ota_generic|direct_airline|direct_hotel|bank_portal|cash_only|per-diem estimate "
    r"via|MVP|DCC|SGD cents|minor units|geo-cell|hdfc-infinia|axis-atlas"
)


@pytest.fixture(scope="module")
def kb(tmp_path_factory: pytest.TempPathFactory) -> KnowledgeBase:
    db = tmp_path_factory.mktemp("kb") / "kb.sqlite"
    seed_database(SEEDS_DIR, db)
    return load_kb(db)


@pytest.fixture(autouse=True)
def seeded_places_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """These tests must not depend on which place catalogs a machine has installed."""
    monkeypatch.setattr("agents.retrieval.default_catalog_root", lambda: tmp_path)


def plan(
    kb: KnowledgeBase, tmp_path: Path, text: str, wallet: UserWallet | None = None
) -> PlanResponse:
    return run_pipeline(
        raw_request=text,
        kb=kb,
        llm=DeterministicLLMClient(),
        wallet_override=wallet,
        booking_date=TODAY,
        trace_dir=tmp_path / "traces",
    )


def traveler_text(report: FinalReport) -> str:
    return "\n".join(
        [
            report.summary,
            report.itinerary_overview,
            report.payment_overview,
            report.footer,
            *report.caveats,
            *report.assumptions,
            *report.booking_checklist,
            *(row.action_sentence for row in report.payment_strategy),
        ]
    )


@pytest.mark.parametrize("provider", ["deterministic", "scripted"])
def test_provider_setting_selects_the_no_model_client(provider: str) -> None:
    client = build_llm_client(env={"TRIPWISE_LLM_PROVIDER": provider})
    assert isinstance(client, DeterministicLLMClient)


def test_startup_accepts_no_model_mode_and_rejects_a_typo(tmp_path: Path) -> None:
    env = {"TRIPWISE_ENV": "production", "TRIPWISE_DATA_DIR": str(tmp_path)}
    assert validate_runtime_config({**env, "TRIPWISE_LLM_PROVIDER": "deterministic"}) == []
    issues = validate_runtime_config({**env, "TRIPWISE_LLM_PROVIDER": "determinstic"})
    assert [issue.variable for issue in issues] == ["TRIPWISE_LLM_PROVIDER"]


@pytest.mark.parametrize(
    "text",
    [
        "DEL to SIN, 2027-02-10 to 2027-02-15, 2 travelers, food, vegetarian",
        "5 days in Singapore from Delhi for 2 adults, Feb 10 to Feb 15 2027, food, vegetarian",
    ],
)
def test_parser_reads_wizard_and_plain_text(kb: KnowledgeBase, text: str) -> None:
    parsed = parse_trip_request(text, kb, today=TODAY, wallet_supplied=False)
    assert parsed.unresolved == []
    spec = parsed.spec
    assert spec is not None
    assert (spec.origin_city, spec.destination_city, spec.travelers) == ("DEL", "SIN", 2)
    assert (spec.start_date, spec.end_date) == (date(2027, 2, 10), date(2027, 2, 15))
    assert spec.interests == ["food"]
    assert spec.dietary == ["vegetarian"]


@pytest.mark.parametrize(
    ("text", "question"),
    [
        ("Delhi to Singapore, one traveler, five nights", "missing travel dates"),
        ("Delhi to Xyzzyqq, 2027-02-10 to 2027-02-15", "Xyzzyqq"),
        ("Singapore, 2027-02-10 to 2027-02-15", "missing starting city"),
    ],
)
def test_missing_facts_are_asked_for_not_guessed(
    kb: KnowledgeBase, tmp_path: Path, text: str, question: str
) -> None:
    response = plan(kb, tmp_path, text)
    assert response.status is PipelineStatus.NEEDS_CLARIFICATION
    assert question in " ".join(response.unresolved)


def test_a_destination_without_places_fails_with_a_readable_reason(
    kb: KnowledgeBase, tmp_path: Path
) -> None:
    response = plan(kb, tmp_path, "DEL to DXB, 2027-02-10 to 2027-02-15")
    assert response.status is PipelineStatus.ERROR
    assert response.error_code == "DESTINATION_DATA_MISSING"
    assert "Dubai" in (response.error or "")


@pytest.mark.parametrize("cards", [[], ["hdfc-infinia", "axis-atlas"]])
def test_complete_report_is_honest_and_in_plain_words(
    kb: KnowledgeBase, tmp_path: Path, cards: list[str]
) -> None:
    wallet = UserWallet(card_ids=cards, points_balances={})
    report = plan(kb, tmp_path, "DEL to SIN, 2027-02-10 to 2027-02-14, 2 travelers", wallet).report
    assert report is not None
    assert report.caveats[0] == NO_MODEL_CAVEAT
    text = traveler_text(report)
    assert CODE_WORDS.findall(text) == []
    assert rupees(report.optimizer_result.gross_minor) in report.summary
    assert "last verified on 2026-" in report.footer
    checklist = "\n".join(report.booking_checklist)
    assert "transfer" not in checklist.casefold()
    assert "daily estimate" not in checklist
    assert ("HDFC Bank Infinia Metal" in checklist) is bool(cards)
    # The two seeded food places are eaten at, not booked.
    assert "Maxwell" not in checklist


def test_a_recommended_transfer_keeps_the_blocking_check_first(
    kb: KnowledgeBase, tmp_path: Path
) -> None:
    from evals.fixtures.legacy_arithmetic_seeds import with_legacy_transfer_seeds

    wallet = UserWallet(card_ids=["hdfc-infinia"], points_balances={"voyager-prime": 400_000})
    report = plan(
        with_legacy_transfer_seeds(kb),
        tmp_path,
        "DEL to SIN, 2027-02-10 to 2027-02-14",
        wallet,
    ).report
    assert report is not None and report.transfer_advice is not None
    advice = report.transfer_advice.model_copy(deep=True)
    advice.recommendation.plan_id = advice.plans[0].id
    steps = _checklist(report.optimizer_result.assignments, advice, kb)
    assert steps[0].startswith("VERIFY (blocking):")
    assert steps[0] == advice.plans[0].checklist_steps[0]
    assert any(step.startswith("If you do not use the points plan above: book") for step in steps)


def test_amounts_use_indian_grouping() -> None:
    assert [rupees(v) for v in (0, 99_900, 100_000, 21_021_100, 1_234_567_800, -6_200)] == [
        "₹0", "₹999", "₹1,000", "₹2,10,211", "₹1,23,45,678", "-₹62",
    ]  # fmt: skip
    assert _display_amounts("It costs ₹210,211, or ₹ 1,000.") == "It costs ₹2,10,211, or ₹1,000."


@pytest.fixture
def client(kb: KnowledgeBase, tmp_path: Path) -> Iterator[TestClient]:
    api_main.app.dependency_overrides[api_main.get_kb] = lambda: kb
    api_main.app.dependency_overrides[api_main.get_llm] = DeterministicLLMClient
    try:
        yield TestClient(api_main.app)
    finally:
        api_main.app.dependency_overrides.clear()


def test_plan_endpoint_completes_and_prose_can_be_refreshed(client: TestClient) -> None:
    created = client.post("/plan", json={"raw_request": "DEL to SIN, 2027-02-10 to 2027-02-14"})
    assert created.status_code == 202
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        body = client.get(f"/plan/{created.json()['job_id']}").json()
        if body["status"] not in {"queued", "running"}:
            break
        time.sleep(0.05)
    assert body["status"] == "complete", body
    report = body["report"]
    refreshed = client.post(
        "/plan/refresh-prose",
        json={
            "trip_spec": report["trip_spec"],
            "itinerary": report["itinerary"],
            "kernel_result": {
                "optimizer_result": report["optimizer_result"],
                "transfer_advice": report["transfer_advice"],
            },
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["caveats"][0] == NO_MODEL_CAVEAT
