"""Add card facts that two AI readings agree on, or undo one run.

    python -m scripts.card_facts add  --jobs JOBS.yaml --policies POLICIES.yaml --data-dir DIR
    python -m scripts.card_facts undo --apply-id ID --data-dir DIR

``JOBS.yaml`` is a list. Paths in it are relative to the file itself::

    - capture: pages/gold.html
      url: https://bank.example/cards/gold
      policy_id: example-bank-cards
      document_class: card_page        # or tnc_pdf
      captured_at: 2026-12-29T03:00:00+00:00
      cards: {example-gold: Gold}      # id: the name printed on the page
      first: drafts/gold.gemini.json   # two readers from different makers
      second: drafts/gold.claude.json

Nothing is fetched and no model is called. See ``ingestion/auto_facts.py`` for the checks.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from core.db import SEEDS_DIR
from ingestion.auto_facts import AutoFactsError, Job, add_facts, undo
from ingestion.contracts import PageKind, SourcePolicyRecord
from ingestion.reading_pack import CardDraft, ReadingPackError


def _now() -> datetime:
    return datetime.now(UTC)


def load_jobs(jobs: Path, policies: Path) -> list[Job]:
    records = {
        policy.policy_id: policy
        for policy in map(
            SourcePolicyRecord.model_validate, yaml.safe_load(policies.read_text("utf-8"))
        )
    }

    def draft(name: str) -> CardDraft:
        return CardDraft.model_validate(json.loads((jobs.parent / name).read_text("utf-8")))

    def job(raw: dict[str, Any]) -> Job:
        captured = raw["captured_at"]
        when = captured if isinstance(captured, datetime) else datetime.fromisoformat(captured)
        if when.tzinfo is None:
            raise ValueError(f"{raw['capture']}: captured_at needs a time zone")
        return Job(
            capture=jobs.parent / raw["capture"],
            url=raw["url"],
            policy=records[raw["policy_id"]],
            document_class=PageKind(raw["document_class"]),
            captured_at=when,
            cards=raw["cards"],
            first=draft(raw["first"]),
            second=draft(raw["second"]),
        )

    return [job(raw) for raw in yaml.safe_load(jobs.read_text("utf-8"))]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add")
    add.add_argument("--jobs", type=Path, required=True)
    add.add_argument("--policies", type=Path, required=True)
    add.add_argument("--seeds-dir", type=Path, default=SEEDS_DIR)
    back = commands.add_parser("undo")
    back.add_argument("--apply-id", required=True)
    for command in (add, back):
        command.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "undo":
            names = undo(args.apply_id, data_dir=args.data_dir, now=_now)
            print(f"Undone. Restored: {', '.join(names)}")
            return 0
        result = add_facts(
            load_jobs(args.jobs, args.policies),
            seeds_dir=args.seeds_dir,
            data_dir=args.data_dir,
            now=_now,
        )
    except (AutoFactsError, ReadingPackError, ValueError, KeyError, OSError) as error:
        print(f"Nothing was changed: {error}", file=sys.stderr)
        return 1
    for name in result.added:
        print(f"Added    {name}")
    for line in result.left_out:
        print(f"Left out {line}")
    if result.apply_id:
        print(f"Undo with: --apply-id {result.apply_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
