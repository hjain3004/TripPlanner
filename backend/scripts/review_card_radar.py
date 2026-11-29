"""60-Second Human-Approval Card-Radar Proposal Reviewer & SQLite Applier.

Reads daily proposal JSON files generated in ``~/tripwise-ingestion-data/card-radar-proposals/``
(or ``--file PATH``). Default mode (``--dry-run``) previews proposals with zero mutations.
``--apply --card-bank PATH`` requires interactive y/n approval per proposal:
- Approved ``transfer_bonus`` proposals upsert into SQLite ``transfer_bonuses`` with
  ``verified_by = 'HUMAN_APPROVED'`` and ``needs_verification = 0``, plus an immutable
  JSONL audit record alongside the proposal file.
- Approved non-bonus proposals (devaluations, cap changes, traps, welcome offers) append
  an approved review entry to ``approved_notes.jsonl`` without mutating unknown tables.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_PROPOSALS_DIR = Path("~/tripwise-ingestion-data/card-radar-proposals").expanduser()


def _discover_proposal_files(
    *,
    file_path: str | None = None,
    proposals_dir: str | None = None,
) -> list[Path]:
    if file_path is not None:
        target = Path(file_path).expanduser().resolve()
        if not target.is_file():
            raise SystemExit(f"Proposal file not found: {target}")
        return [target]
    root = (
        Path(proposals_dir).expanduser().resolve()
        if proposals_dir is not None
        else DEFAULT_PROPOSALS_DIR
    )
    if not root.is_dir():
        return []
    return sorted(
        p
        for p in root.glob("*.json")
        if not p.name.endswith(".approvals.json") and p.is_file()
    )


def _slugify(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-") or "bonus"


def _extract_bonus_fields(
    proposal: dict[str, Any],
    run_date: str,
) -> tuple[str, str, str, str, str, str]:
    sf = proposal.get("structured_fields")
    fields = sf if isinstance(sf, dict) else {}

    from_prog = str(
        fields.get("from_program_name")
        or fields.get("from_program")
        or fields.get("issuer")
        or "Unknown Program"
    ).strip()
    to_prog = str(
        fields.get("to_program_name")
        or fields.get("to_program")
        or fields.get("partner_name")
        or fields.get("program_id")
        or "Unknown Partner"
    ).strip()

    pct_raw = fields.get("bonus_pct") or fields.get("bonus_percent")
    bonus_details = str(fields.get("bonus_details_raw") or "").strip()
    if not bonus_details:
        if pct_raw is not None:
            bonus_details = f"{int(pct_raw)}% transfer bonus from {from_prog} to {to_prog}"
        else:
            bonus_details = str(proposal.get("summary") or f"Transfer bonus from {from_prog}")

    start_raw = str(fields.get("start_date_raw") or fields.get("valid_from") or run_date).strip()
    end_raw = str(fields.get("end_date_raw") or fields.get("valid_to") or "").strip()
    source_url = str(
        fields.get("source_url")
        or proposal.get("source_url")
        or f"email:{proposal.get('source_email_id') or 'manual'}"
    ).strip()

    email_id = str(proposal.get("source_email_id") or "")
    digest = hashlib.sha256(
        f"{email_id}|{from_prog}|{to_prog}|{bonus_details}|{start_raw}|{end_raw}".encode()
    ).hexdigest()[:12]
    bonus_id = f"radar-{_slugify(from_prog)}-{_slugify(to_prog)}-{digest}"
    return bonus_id, from_prog, bonus_details, start_raw, end_raw, source_url


def _upsert_transfer_bonus(
    conn: sqlite3.Connection,
    *,
    bonus_id: str,
    from_program_name: str,
    bonus_details_raw: str,
    start_date_raw: str,
    end_date_raw: str,
    source_url: str,
    evidence_file: str,
) -> None:
    cols_info = conn.execute("PRAGMA table_info(transfer_bonuses)").fetchall()
    col_names = {str(row[1]) for row in cols_info}
    if not col_names:
        raise RuntimeError("Target SQLite database lacks transfer_bonuses table")

    row_values: dict[str, Any] = {
        "bonus_id": bonus_id,
        "from_program_name": from_program_name,
        "bonus_details_raw": bonus_details_raw,
        "start_date_raw": start_date_raw,
        "end_date_raw": end_date_raw,
        "source_url": source_url,
        "evidence_file": evidence_file,
        "evidence_fidelity": "human_approved_radar_proposal",
        "needs_verification": 0,
        "verified_by": "HUMAN_APPROVED",
    }
    present_cols = [c for c in row_values if c in col_names]
    placeholders = ", ".join("?" for _ in present_cols)
    col_sql = ", ".join(present_cols)
    update_cols = [c for c in present_cols if c != "bonus_id"]
    update_sql = ", ".join(f"{c} = excluded.{c}" for c in update_cols)
    sql = (
        f"INSERT INTO transfer_bonuses ({col_sql}) VALUES ({placeholders}) "
        f"ON CONFLICT(bonus_id) DO UPDATE SET {update_sql}"
    )
    conn.execute(sql, [row_values[c] for c in present_cols])
    conn.commit()


def _append_jsonl(log_path: Path, entry: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def review_proposals(
    *,
    files: list[Path],
    apply: bool,
    card_bank_path: Path | None,
    prompt_fn: Callable[[str], str] = input,
    now_iso: str | None = None,
) -> dict[str, int]:
    """Preview or interactively approve & apply Card-Radar proposals."""
    counts = {"files": len(files), "proposals": 0, "approved_bonuses": 0, "approved_notes": 0}
    if apply and card_bank_path is None:
        raise SystemExit("--apply requires --card-bank PATH")

    conn: sqlite3.Connection | None = None
    if apply and card_bank_path is not None:
        resolved_bank = card_bank_path.expanduser().resolve()
        if not resolved_bank.is_file():
            raise SystemExit(f"Card-bank SQLite file not found: {resolved_bank}")
        conn = sqlite3.connect(resolved_bank)

    try:
        for prop_file in files:
            data = json.loads(prop_file.read_text(encoding="utf-8"))
            run_date = str(data.get("run_date") or "")
            proposals = data.get("proposals")
            if not isinstance(proposals, list):
                continue

            print(f"\n=== {prop_file.name} (run_date={run_date}, items={len(proposals)}) ===")
            approval_log = prop_file.with_name(f"{prop_file.stem}.approvals.jsonl")
            notes_log = prop_file.parent / "approved_notes.jsonl"

            for idx, prop in enumerate(proposals, start=1):
                if not isinstance(prop, dict):
                    continue
                counts["proposals"] += 1
                category = str(prop.get("category") or "unknown")
                region = str(prop.get("region") or "GLOBAL")
                summary = str(prop.get("summary") or "")
                quote = str(prop.get("exact_quote") or "")
                action_label = (
                    "UPSERT transfer_bonuses"
                    if category == "transfer_bonus"
                    else "LOG approved_notes.jsonl"
                )
                print(f"[{idx}] ({category} | {region}) -> {action_label}")
                print(f"    Summary: {summary}")
                if quote:
                    print(f"    Quote:   {quote}")

                if not apply:
                    continue

                try:
                    answer = prompt_fn(f"    Approve proposal [{idx}]? [y/N]: ").strip().lower()
                except EOFError:
                    answer = "n"
                if answer not in {"y", "yes"}:
                    print("    Skipped.")
                    continue

                timestamp = now_iso or datetime.now(UTC).isoformat()
                if category == "transfer_bonus":
                    assert conn is not None
                    (
                        bonus_id,
                        from_prog,
                        details_raw,
                        start_raw,
                        end_raw,
                        source_url,
                    ) = _extract_bonus_fields(prop, run_date)
                    _upsert_transfer_bonus(
                        conn,
                        bonus_id=bonus_id,
                        from_program_name=from_prog,
                        bonus_details_raw=details_raw,
                        start_date_raw=start_raw,
                        end_date_raw=end_raw,
                        source_url=source_url,
                        evidence_file=str(prop_file),
                    )
                    _append_jsonl(
                        approval_log,
                        {
                            "approved_at": timestamp,
                            "verified_by": "HUMAN_APPROVED",
                            "needs_verification": False,
                            "action": "upsert_transfer_bonus",
                            "bonus_id": bonus_id,
                            "bonus_details_raw": details_raw,
                            "source_email_id": prop.get("source_email_id"),
                            "proposal_file": prop_file.name,
                        },
                    )
                    counts["approved_bonuses"] += 1
                    print(f"    Applied bonus {bonus_id} (verified_by=HUMAN_APPROVED).")
                else:
                    note_record = {
                        "approved_at": timestamp,
                        "verified_by": "HUMAN_APPROVED",
                        "needs_verification": False,
                        "action": "approved_curator_note",
                        "category": category,
                        "region": region,
                        "source_email_id": prop.get("source_email_id"),
                        "summary": summary,
                        "structured_fields": prop.get("structured_fields", {}),
                        "proposal_file": prop_file.name,
                    }
                    _append_jsonl(notes_log, note_record)
                    _append_jsonl(approval_log, note_record)
                    counts["approved_notes"] += 1
                    print(f"    Logged approved curator note to {notes_log.name}.")
    finally:
        if conn is not None:
            conn.close()
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Review Card-Radar proposals with human y/n approval before SQLite writes."
    )
    parser.add_argument(
        "--file",
        default=None,
        help="Path to a single proposal JSON file",
    )
    parser.add_argument(
        "--dir",
        default=None,
        help="Directory of Card-Radar proposal JSON files (default ~/tripwise-ingestion-data/...)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview proposals without writing anything (default when --apply is omitted)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Interactively approve proposals (y/n) and write approved changes",
    )
    parser.add_argument(
        "--card-bank",
        default=None,
        help="Path to target structured_cards_bank.sqlite3 (required with --apply)",
    )
    args = parser.parse_args(argv)

    apply_mode = bool(args.apply) and not bool(args.dry_run)
    if args.apply and args.dry_run:
        raise SystemExit("Specify either --dry-run or --apply, not both")

    files = _discover_proposal_files(file_path=args.file, proposals_dir=args.dir)
    if not files:
        print("No proposal JSON files found.")
        return 0

    bank_path = Path(args.card_bank) if args.card_bank else None
    summary = review_proposals(
        files=files,
        apply=apply_mode,
        card_bank_path=bank_path,
    )
    print(
        f"\nDone ({'APPLY' if apply_mode else 'DRY-RUN'}): "
        f"{summary['proposals']} proposal(s) across {summary['files']} file(s); "
        f"approved bonuses={summary['approved_bonuses']}, "
        f"approved notes={summary['approved_notes']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
