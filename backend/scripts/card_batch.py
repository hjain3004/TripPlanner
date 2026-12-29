"""Prepare the saved cards for two AI readers, then add what both agree on.

    python -m scripts.card_batch prepare --config WATCH.yaml --policies POLICIES.yaml --home DIR
    python -m scripts.card_batch next    --home DIR --maker gemini [--count 10]
    python -m scripts.card_batch check   --policies POLICIES.yaml --home DIR --maker gemini
    python -m scripts.card_batch add     --policies POLICIES.yaml --home DIR

``prepare`` writes ``read/<card>.txt`` and ``list.json``; each reader saves its answers in
``drafts/``. ``shared.yaml`` may list documents that speak for all of a bank's cards, or that give
points-transfer rates (``about: transfers``). Nothing is fetched and no model is called.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import yaml

from core.db import SEEDS_DIR
from core.loyalty.catalog_loader import BANK_RATES_PATH, load_loyalty_reference_catalog
from ingestion.auto_facts import AutoFactsError, add_facts
from ingestion.auto_transfers import add_transfers
from ingestion.card_batch import (
    Entry,
    Page,
    Prepared,
    check_answers,
    next_files,
    prepare,
    prepare_shared,
    ready_jobs,
    ready_transfers,
)
from ingestion.card_watch import WatchConfig, bank_folder, saved_pages
from ingestion.config_loaders import read_structured
from ingestion.contracts import SourcePolicyRecord
from ingestion.reading_pack import ReadingPackError, private_output


def _policies(path: Path) -> dict[str, SourcePolicyRecord]:
    rows = yaml.safe_load(path.expanduser().read_text("utf-8"))
    return {row.policy_id: row for row in map(SourcePolicyRecord.model_validate, rows)}


def _entries(home: Path) -> list[Entry]:
    return [
        Entry.model_validate(row) for row in json.loads((home / "list.json").read_text("utf-8"))
    ]


def _add(home: Path, policies: dict[str, SourcePolicyRecord]) -> None:
    """Add cards first, so that a new card's transfer rates can follow in the same run."""

    def now() -> datetime:
        return datetime.now(UTC)

    entries = _entries(home)
    jobs, notes = ready_jobs(entries, home=home, policies=policies)
    cards = add_facts(jobs, seeds_dir=SEEDS_DIR, data_dir=home / "data", now=now)
    in_app = {row["id"] for row in yaml.safe_load((SEEDS_DIR / "cards.yaml").read_text("utf-8"))}
    known = {row.id for row in load_loyalty_reference_catalog().programs}
    moves, unread = ready_transfers(entries, home=home, policies=policies)
    rates = add_transfers(
        moves,
        rates_path=BANK_RATES_PATH,
        data_dir=home / "data",
        sources=in_app | known,
        now=now,
    )
    for line in notes + unread + cards.left_out + rates.left_out:
        print(f"Left out {line}")
    for name in cards.added + rates.added:
        print(f"Added    {name}")
    for done in (cards, rates):
        if done.apply_id:
            print(f"Undo with: scripts.card_facts undo --apply-id {done.apply_id}")


def _prepare(config: WatchConfig, home: Path, policies: dict[str, SourcePolicyRecord]) -> Prepared:
    index_file = home / "documents" / "index.json"
    index = json.loads(index_file.read_text("utf-8")) if index_file.exists() else {}
    in_app = {row["id"] for row in yaml.safe_load((SEEDS_DIR / "cards.yaml").read_text("utf-8"))}
    of_site = {
        row.domain: row.policy_id
        for row in policies.values()
        if "tnc_pdf" in row.allowed_page_classes
    }
    every, saved = Prepared(), saved_pages(config)
    with ProcessPoolExecutor(max_workers=4) as pool:
        waiting = []
        for site in config.sites:
            bank = bank_folder(site.bank)
            folder = config.data_dir / "card-watch" / "pages" / bank
            pages = [
                Page(slug, url, folder / f"{slug}.html") for slug, (url, _) in saved[bank].items()
            ]
            waiting.append(
                pool.submit(
                    prepare,
                    bank,
                    pages,
                    home=home,
                    issuer=site.bank,
                    page_policy=site.source_policy_id,
                    policies=policies,
                    documents=index,
                    documents_home=home / "documents",
                    document_policy=of_site,
                    known=site.card_ids,
                    in_app=in_app,
                    country=site.country,
                )
            )
        for one in waiting:
            done = one.result()
            every.entries += done.entries
            every.skipped += done.skipped
    shared = home / "shared.yaml"
    for row in yaml.safe_load(shared.read_text("utf-8")) if shared.exists() else []:
        source = Entry.model_validate(row)
        try:
            entry = prepare_shared(source, every.entries, home=home, policies=policies)
        except (ReadingPackError, ValueError) as error:  # one bad document keeps the rest
            every.skipped.append(f"{source.doc_id}: {error}")
            continue
        every.entries.append(entry)
    rows = [entry.model_dump(mode="json") for entry in every.entries]
    (home / "list.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), "utf-8")
    return every


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.card_batch")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, needs in (
        ("prepare", ("--config", "--policies", "--home")),
        ("next", ("--home",)),
        ("check", ("--policies", "--home")),
        ("add", ("--policies", "--home")),
    ):
        command = commands.add_parser(name)
        for option in needs:
            command.add_argument(option, type=Path, required=True)
        if name in {"next", "check"}:
            command.add_argument("--maker", required=True, help="gemini, codex or claude")
        if name == "next":
            command.add_argument("--count", type=int, default=10)
    args = parser.parse_args(argv)
    try:
        home = private_output(str(args.home))
        if args.command == "prepare":
            config = WatchConfig.model_validate(read_structured(args.config.expanduser()))
            done = _prepare(config, home, _policies(args.policies))
            for line in done.skipped:
                print(f"Skipped  {line}")
            cards = {card for entry in done.entries for card in entry.cards}
            print(f"Ready    {len(cards)} cards in {home / 'read'}")
        elif args.command == "next":
            found = next_files(_entries(home), home=home, maker=args.maker, count=args.count)
            print("\n".join(map(str, found)) or "Nothing left to read.")
        elif args.command == "check":
            checked = check_answers(
                _entries(home), home=home, policies=_policies(args.policies), maker=args.maker
            )
            for doc_id, problems in checked.items():
                for problem in problems:
                    print(f"{doc_id}: {problem}")
            good = sum(not problems for problems in checked.values())
            print(f"{good} of {len(checked)} answers pass")
        else:
            _add(home, _policies(args.policies))
    except (AutoFactsError, ReadingPackError, ValueError, KeyError, OSError) as error:
        print(f"Nothing was changed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
