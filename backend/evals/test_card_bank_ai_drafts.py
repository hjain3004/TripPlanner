"""An AI-drafted extraction is labelled as one everywhere; a curator's own file is unchanged."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from evals.test_card_bank_inserts import InsertEnv, card_insert, card_records
from evals.test_card_bank_staging import NOW
from ingestion.contracts import PageKind
from ingestion.staging import CuratorExtraction, StageOutcome, stage_capture


def stage(env: InsertEnv, **extra: Any) -> StageOutcome:
    return stage_capture(
        store=env.store,
        artifacts=env.artifacts,
        seeds_dir=env.seeds,
        capture_path=env.capture,
        policy=env.policy(),
        target=env.facts(),
        extraction=CuratorExtraction.model_validate(
            {
                "schema": "tripwise.curator-extraction/v1",
                "curator_id": "alice",
                "records": card_records(),
                "inserts": [card_insert()],
                **extra,
            }
        ),
        document_class=PageKind.CARD_PAGE,
        now=lambda: NOW,
    )


def test_ai_draft_is_labelled_everywhere(tmp_path: Path) -> None:
    env = InsertEnv(tmp_path)
    outcome = stage(env, drafted_by="assistant:example")
    assert (outcome.status, outcome.extraction) == ("staged", "ai-drafted")
    (proposal,) = env.store.list_proposals()
    start = "AI-drafted by assistant:example, submitted by alice: "
    assert proposal.change_summary.startswith(start)
    assert "AI-drafted" in proposal.proposed_row["provenance"]["notes"]
    assert proposal.proposed_row["provenance"]["needs_verification"] is True


def test_a_curators_own_file_keeps_its_label_and_wording(tmp_path: Path) -> None:
    env = InsertEnv(tmp_path)
    outcome = stage(env)
    assert outcome.extraction == "curator-authored"
    (proposal,) = env.store.list_proposals()
    assert proposal.change_summary.startswith("Curator-authored by alice: ")
    note = "draft insert from a curator-authored extraction by alice; unverified"
    assert proposal.proposed_row["provenance"]["notes"] == note


@pytest.mark.parametrize("name", ["", "someone", "assistant:bad name"])
def test_the_ai_must_be_named_in_a_fixed_form(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="drafted_by"):
        stage(InsertEnv(tmp_path), drafted_by=name)
