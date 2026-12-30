"""Offline check of how old the stored facts are (spec 05 section 7).

Usage: python -m scripts.check_data_freshness [--today 2026-12-28]

An old fact is a warning: someone should read its source again. A fact whose check date is
missing, unreadable or in the future is an error, and the command fails. Nothing is changed.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

BACKEND = Path(__file__).resolve().parents[1]
CATALOGS = (
    BACKEND / "core" / "seeds",
    BACKEND / "core" / "loyalty",
    BACKEND / "welcome" / "data",
)
OFFER_DAYS = 90
RULE_DAYS = 365
_SHORT_LIVED = ("offer", "bonus")


@dataclass(frozen=True)
class Finding:
    level: str  # "error" or "warning"
    where: str
    problem: str


def _files(roots: tuple[Path, ...]) -> list[Path]:
    return sorted(
        path
        for root in roots
        for path in ([root] if root.is_file() else [*root.rglob("*.yaml"), *root.rglob("*.yml")])
    )


def _sources(node: Any, where: str) -> Iterator[tuple[str, Any]]:
    """Every provenance block, and every list row that should have one but does not."""
    if isinstance(node, dict):
        if "provenance" in node:
            yield where, node["provenance"]
        for key, value in node.items():
            if key != "provenance":
                yield from _sources(value, f"{where}.{key}")
    elif isinstance(node, list):
        for index, item in enumerate(node):
            name = str(item.get("id", index)) if isinstance(item, dict) else str(index)
            yield from _sources(item, f"{where}[{name}]")


def _checked_on(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def check_file(path: Path, *, today: date) -> list[Finding]:
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        return [Finding("error", path.name, f"cannot be read ({type(exc).__name__})")]
    findings: list[Finding] = []
    # Every row of a plain list of facts must say where it came from.
    if isinstance(document, list):
        for index, row in enumerate(document):
            if not isinstance(row, dict) or "provenance" not in row:
                name = row.get("id", index) if isinstance(row, dict) else index
                findings.append(Finding("error", f"{path.name}[{name}]", "has no provenance"))
    for where, source in _sources(document, path.name):
        value = source.get("last_verified") if isinstance(source, dict) else None
        checked = _checked_on(value)
        if value is None:
            findings.append(Finding("error", where, "has no last_verified date"))
        elif checked is None:
            findings.append(Finding("error", where, "has an unreadable last_verified date"))
        elif checked > today:
            findings.append(Finding("error", where, f"was checked in the future ({checked})"))
        else:
            limit = (
                OFFER_DAYS if any(word in where.lower() for word in _SHORT_LIVED) else RULE_DAYS
            )
            age = (today - checked).days
            if age > limit:
                findings.append(
                    Finding("warning", where, f"was last checked {age} days ago (limit {limit})")
                )
    return findings


def check(roots: tuple[Path, ...] = CATALOGS, *, today: date) -> list[Finding]:
    files = _files(roots)
    if not files:
        return [Finding("error", "catalogs", "no files were found")]
    return [finding for path in files for finding in check_file(path, today=today)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args(argv)
    findings = check(tuple(args.paths) or CATALOGS, today=args.today or date.today())
    for finding in findings:
        print(f"{finding.level.upper()}: {finding.where} {finding.problem}")
    errors = sum(finding.level == "error" for finding in findings)
    print("FRESHNESS_FAILED" if errors else "FRESHNESS_OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
