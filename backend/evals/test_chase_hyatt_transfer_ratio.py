"""Chase to World of Hyatt: 4:3 for most cards, with the exception shown to the user."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agents.concierge import (
    ConciergeIntent,
    load_advisor_kb_context,
    resolve_active_transfer_bonus,
    run_concierge,
)
from agents.llm import ScriptedLLMClient
from api.advisor import get_advisor_date, get_advisor_kb_ctx
from api.main import app
from core.db import load_kb, seed_database


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("TRIPWISE_CARD_BANK_PATH", raising=False)
    db_path = tmp_path / "seed.sqlite"
    seed_database(db_path=db_path)
    context = load_advisor_kb_context(load_kb(db_path))
    monkeypatch.setitem(app.dependency_overrides, get_advisor_kb_ctx, lambda: context)
    monkeypatch.setitem(app.dependency_overrides, get_advisor_date, lambda: date(2026, 12, 23))
    yield TestClient(app)


def roadmap(client: TestClient, program: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        "/advisor/award-roadmap",
        json={
            "origin": "USA",
            "destination": "SIN",
            "travel_date": "2027-03-15",
            "cash_fare_minor": 65_000,
            "currency": "USD",
            "booking_program_id": program,
            "miles_required": 15_000,
            "taxes_yq_minor": 0,
            "wallet_source_balances": {"chase-ur": 20_000},
            "source_program_id": "chase-ur",
            **extra,
        },
    )
    assert response.status_code == 200, response.text
    return dict(response.json()["roadmap"])


def test_fifteen_thousand_hyatt_points_need_twenty_thousand_chase_points(
    client: TestClient,
) -> None:
    assert roadmap(client, "world-of-hyatt")["source_points_needed"] == 20_000


def test_the_sapphire_reserve_exception_is_shown(client: TestClient) -> None:
    notes = [r for r in roadmap(client, "world-of-hyatt")["risks_and_gotchas"] if "Reserve" in r]
    assert len(notes) == 1
    assert "1:1" in notes[0]


def test_the_note_is_left_out_when_it_does_not_apply(client: TestClient) -> None:
    own_ratio = roadmap(client, "world-of-hyatt", transfer_ratio_from=1, transfer_ratio_to=1)
    assert own_ratio["source_points_needed"] == 15_000
    for result in (own_ratio, roadmap(client, "united-mileageplus")):
        assert not any("Reserve" in risk for risk in result["risks_and_gotchas"])


def test_the_exception_is_shown_when_asked_in_plain_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TRIPWISE_CARD_BANK_PATH", raising=False)
    db_path = tmp_path / "seed.sqlite"
    seed_database(db_path=db_path)
    intent = ConciergeIntent(
        intent_kind="award_roadmap",
        origin="USA",
        destination="SIN",
        booking_program_id="world-of-hyatt",
        miles_required=15_000,
        taxes_yq_minor=0,
        cash_fare_minor=65_000,
        source_program_id="chase-ur",
        source_points_available=20_000,
    )
    result = run_concierge(
        "15,000 Hyatt points from Chase",
        kb_ctx=load_advisor_kb_context(load_kb(db_path)),
        use_llm=True,
        llm=ScriptedLLMClient({"concierge_parse": [intent]}),
        today=date(2026, 12, 23),
    )
    assert result.computed_result["source_points_needed"] == 20_000
    assert "Reserve" in result.summary_markdown


def test_internal_notes_on_other_rows_are_not_shown(tmp_path: Path) -> None:
    from evals.fixtures.legacy_arithmetic_seeds import with_legacy_transfer_seeds

    db_path = tmp_path / "seed.sqlite"
    seed_database(db_path=db_path)
    kb = with_legacy_transfer_seeds(load_kb(db_path))
    demo_edges = [e for e in kb._transfer_edges if e.provenance.notes]
    assert demo_edges
    for edge in demo_edges:
        resolved = resolve_active_transfer_bonus(
            kb,
            source_program_id=edge.from_id,
            target_program_id=edge.to_id,
            on_date=date(2026, 12, 23),
        )
        assert resolved.ratio_note is None
