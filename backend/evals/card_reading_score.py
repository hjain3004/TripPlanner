"""Compare an AI's reading of a card with the values a person already checked.

Used before AI reading is trusted for a new card: run it on cards whose answers are known.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ingestion.review_rows import flatten_row
from ingestion.verification import canonical_value


@dataclass(frozen=True)
class ReadingScore:
    correct: tuple[str, ...]
    blank: tuple[str, ...]  # known to us, not given by the reader
    wrong: tuple[str, ...]
    extra: tuple[str, ...]  # given by the reader, unknown to us: a person must check it


def _facts(row: Mapping[str, Any]) -> dict[str, str]:
    return {
        path: canonical_value(value)
        for path, value in flatten_row(dict(row)).items()
        if path != "id" and not path.startswith("provenance") and value is not None
    }


def score(draft_row: Mapping[str, Any], known_row: Mapping[str, Any]) -> ReadingScore:
    draft, known = _facts(draft_row), _facts(known_row)
    shared = draft.keys() & known.keys()
    return ReadingScore(
        correct=tuple(sorted(path for path in shared if draft[path] == known[path])),
        blank=tuple(sorted(known.keys() - draft.keys())),
        wrong=tuple(sorted(path for path in shared if draft[path] != known[path])),
        extra=tuple(sorted(draft.keys() - known.keys())),
    )
