"""The ten cities that were prepared by hand, and which tests use them.

They have place lists, pictures and sample data that no other place has, so a test that passes on
them says nothing about the rest of the world. New tests use other places. Older ones are listed in
``tests_on_the_ten_cities.txt``; that list may only get shorter.

    make test-world      every test that does not use one of the ten, with the ten switched off
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from agents.places import CITY_OF_AIRPORT
from gateway.catalog.regions import NO_PREPARED_CITIES, prepared_regions

EVALS = Path(__file__).parent
REPO = EVALS.parent.parent
OLDER_TESTS = EVALS / "tests_on_the_ten_cities.txt"
# Files that have to name the ten in order to keep them out.
ABOUT_THE_RULE = {"backend/evals/test_without_the_ten_cities.py"}


@cache
def _mention() -> re.Pattern[str]:
    regions = prepared_regions().values()
    names = "|".join(re.escape(region.city_name) for region in regions)
    codes = "|".join(sorted({region.iata for region in regions} | CITY_OF_AIRPORT.keys()))
    # A code counts where it is a value or part of a route. Three letters in prose do not.
    way = r"\s*(?:\bto\b|->|→|-)\s*"
    return re.compile(
        rf"\b(?:{names})\b|[\"'`](?:{codes})[\"'`]"
        rf"|\b(?:{codes}){way}[A-Z]{{3}}\b|\b[A-Z]{{3}}{way}(?:{codes})\b"
    )


def names_one_of_the_ten(text: str) -> bool:
    return _mention().search(text) is not None


@cache
def uses_the_ten(path: Path) -> bool:
    """Whether a test file, or a helper in ``evals`` that it imports, names one of the ten."""
    text = path.read_text(encoding="utf-8")
    if names_one_of_the_ten(text):
        return True
    helpers = {
        EVALS / f"{name}.py"
        for found in re.findall(r"from evals(?:\.(\w+))? import ([\w, ]+)", text)
        for name in ([found[0]] if found[0] else re.findall(r"\w+", found[1]))
    }
    return any(
        uses_the_ten(helper)
        for helper in helpers
        if helper.is_file() and helper != path and helper.name != "prepared_cities.py"
    )


def every_test() -> list[Path]:
    """Backend tests and the app's own unit and browser tests."""
    frontend = REPO / "frontend"
    return sorted(
        [
            *EVALS.glob("test_*.py"),
            *(frontend / "tests").glob("**/*.test.ts"),
            *(frontend / "e2e").glob("**/*.spec.ts"),
        ]
    )


def older_tests() -> set[str]:
    lines = OLDER_TESTS.read_text(encoding="utf-8").splitlines()
    return {line for line in lines if line and not line.startswith("#")}


__all__ = [
    "NO_PREPARED_CITIES",
    "names_one_of_the_ten",
    "older_tests",
    "every_test",
    "uses_the_ten",
]
