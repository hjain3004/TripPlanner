"""Hold and stopover rules, the wider airport list, and the age check on stored facts."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from agents.concierge import _places_named
from core.awards import CURATED_AIRPORTS, GLOBAL_AIRPORTS
from core.awards.airport_lookup import load_airport_lookup
from core.awards.global_charts import GLOBAL_PARTNER_CHARTS
from core.awards.hold_policies import (
    AWARD_HOLD_POLICIES,
    hold_advice,
    saver_code_advice,
    stopover_advice,
)
from core.awards.roadmap import build_award_booking_roadmap
from gateway.reference.airports.compact import compact_from_bytes
from scripts.check_data_freshness import CATALOGS, check, main

TODAY = date(2026, 12, 28)
FIXTURES = Path(__file__).parents[1] / "gateway/reference/airports/fixtures"


# --- hold and stopover rules ----------------------------------------------------------- #


def test_every_rule_waits_for_a_person_and_names_its_page() -> None:
    for program_id, policy in AWARD_HOLD_POLICIES.items():
        assert program_id in GLOBAL_PARTNER_CHARTS
        assert policy.needs_verification and policy.provenance.needs_verification
        assert policy.provenance.verified_by == "UNVERIFIED"
        assert (policy.provenance.source_url or "").startswith("https://")
        assert (policy.hold == "available") == (policy.hold_hours is not None)


def test_a_program_with_no_rule_says_it_is_unknown() -> None:
    assert "do not say" in hold_advice("some-program")
    assert stopover_advice("some-program") is None


def test_saver_letters_are_only_for_star_alliance_airlines() -> None:
    for cabin, letter in (("economy", "X"), ("business", "I"), ("first", "O")):
        advice = saver_code_advice("SQ", cabin)  # type: ignore[arg-type]
        assert advice is not None and f"class {letter}." in advice
    assert saver_code_advice("BA", "business") is None
    assert saver_code_advice("SQ", "premium") is None


def test_the_booking_steps_carry_the_rules_after_the_blocking_check() -> None:
    roadmap = build_award_booking_roadmap(
        origin="DEL",
        destination="SIN",
        operating_carrier="SQ",
        booking_program_id="krisflyer",
        cabin="business",
        travel_date=date(2027, 2, 10),
        booking_date=TODAY,
        cash_fare_minor=180_000,
    )
    first, second = roadmap.steps[0], roadmap.steps[1]
    assert first.blocking and first.detail.startswith("VERIFY (blocking):")
    assert "class I." in first.detail
    assert "Holding seats:" in second.detail
    stopovers = [risk for risk in roadmap.risks_and_gotchas if risk.startswith("Stopovers:")]
    assert len(stopovers) == 1 and "One free stopover" in stopovers[0]
    assert "hold_policy:krisflyer:needs_verification" in roadmap.provenance_warnings


# --- airports ---------------------------------------------------------------------------- #


def test_the_list_built_from_ourairports_loads_with_whole_number_places(tmp_path: Path) -> None:
    raw = (FIXTURES / "ourairports_sample.csv").read_bytes()
    text = compact_from_bytes(raw, retrieved=TODAY)
    assert text == compact_from_bytes(raw, retrieved=TODAY)
    assert "Public Domain" in text.splitlines()[0] and "2026-12-28" in text.splitlines()[0]
    path = tmp_path / "airports.csv"
    path.write_text(text)
    airports = load_airport_lookup(path)
    delhi = airports["DEL"]
    assert (delhi.lat_micro_deg, delhi.lon_micro_deg) == (28_566_500, 77_103_100)
    assert airports["DEL"].country == "IN"


def test_a_code_two_airports_share_is_left_out(tmp_path: Path) -> None:
    saved = (FIXTURES / "ourairports_duplicate_iata.csv").read_text()
    path = tmp_path / "airports.csv"
    # The saved pair is one open airport and one closed one, so the open one is kept.
    path.write_text(compact_from_bytes(saved.encode(), retrieved=TODAY))
    assert list(load_airport_lookup(path)) == ["DEL"]
    raw = saved.replace(",no,", ",yes,").replace(",closed_airport,", ",medium_airport,").encode()
    path.write_text(compact_from_bytes(raw, retrieved=TODAY))
    assert load_airport_lookup(path) == {}


def test_a_missing_list_is_fine_and_a_damaged_one_is_not(tmp_path: Path) -> None:
    assert load_airport_lookup(tmp_path / "none.csv") == {}
    path = tmp_path / "airports.csv"
    path.write_text("iata,name\nDEL,Delhi\n")
    with pytest.raises(ValueError, match="columns"):
        load_airport_lookup(path)


def test_hand_checked_airports_win_and_words_are_not_read_as_codes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert all(GLOBAL_AIRPORTS[code] is airport for code, airport in CURATED_AIRPORTS.items())
    monkeypatch.setitem(GLOBAL_AIRPORTS, "FOR", GLOBAL_AIRPORTS["DEL"])
    assert [code for _, code in _places_named("MILES FOR DEL")] == ["DEL"]


# --- age of stored facts ------------------------------------------------------------------ #


def _facts(tmp_path: Path, name: str, text: str) -> tuple[Path, ...]:
    path = tmp_path / name
    path.write_text(text)
    return (path,)


def test_old_facts_only_warn(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    row = "- id: a\n  provenance: {last_verified: 2026-08-01}\n"
    assert check(_facts(tmp_path, "cards.yaml", row), today=TODAY) == []
    offers = _facts(tmp_path, "offers.yaml", row)
    assert [f.level for f in check(offers, today=TODAY)] == ["warning"]
    assert main(["--today", "2026-12-28", str(offers[0])]) == 0
    assert "WARNING" in capsys.readouterr().out


@pytest.mark.parametrize(
    "row",
    [
        "- id: a\n",
        "- id: a\n  provenance: {source_url: https://x.example}\n",
        "- id: a\n  provenance:\n",
        "- id: a\n  provenance: {last_verified: soon}\n",
        "- id: a\n  provenance: {last_verified: 2027-01-01}\n",
        "- id: a\n  provenance: {last_verified: 20261228}\n",
        "- [broken\n",
    ],
)
def test_a_missing_or_impossible_date_fails(tmp_path: Path, row: str) -> None:
    path = _facts(tmp_path, "cards.yaml", row)
    assert "error" in {f.level for f in check(path, today=TODAY)}
    assert main(["--today", "2026-12-28", str(path[0])]) == 1


def test_the_stored_facts_have_usable_dates() -> None:
    assert [f for f in check(CATALOGS, today=datetime.now(UTC).date()) if f.level == "error"] == []
