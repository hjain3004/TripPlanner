"""Reading packs: what an AI is given to read, and the checks on what it hands back.

All text is made up ("Example Bank") and says nothing about any real issuer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from evals.test_card_bank_inserts import InsertEnv
from ingestion.reading_pack import (
    CardDraft,
    ReadingPack,
    ReadingPackError,
    build_reading_pack,
    check_draft,
)
from ingestion.review_server import main

PAGES = {
    1: "Welcome to Example Bank.",
    2: "Example Gold annual fee: INR 2,500. Earn 4 points for every INR 150 spent.",
    3: "Foreign currency mark-up is 3.5% on all cards.",
    4: "Call us on any working day.",
    5: "Example Silver annual fee: INR 900. A foreign currency payment earns up to 9 points.",
}
CARDS = {"example-gold": "Example Gold"}


def document(pages: dict[int, str]) -> tuple[str, dict[int, tuple[int, int]]]:
    text, segments = "", {}
    for number, page in pages.items():
        segments[number] = (len(text), len(text) + len(page))
        text += page + "\n"
    return text, segments


def make_pack(**over: Any) -> ReadingPack:
    text, segments = document(PAGES)
    return build_reading_pack(text, cards=over.get("cards", CARDS), segments=segments)


def record(path: str, raw: str, quote: str, page: int | None = 2, **over: Any) -> dict[str, Any]:
    base = {"table": "cards", "id": "example-gold", "field_path": path}
    return {**base, "raw_value": raw, "quote": quote, "page": page, **over}


FEE = record("annual_fee_minor", "INR 2,500", "Example Gold annual fee: INR 2,500.")


def draft(pack: ReadingPack, **over: Any) -> CardDraft:
    return CardDraft.model_validate(
        {
            "schema": "tripwise.card-draft/v1",
            "drafted_by": "assistant:example",
            "text_sha256": pack.text_sha256,
            "records": [FEE],
            "inserts": [{"table": "cards", "id": "example-gold", "row": {"name": "Example Gold"}}],
            **over,
        }
    )


def problems(pack: ReadingPack, **over: Any) -> tuple[str, ...]:
    return check_draft(draft(pack, **over), pack=pack, curator_id="alice").problems


def test_pack_keeps_only_pages_that_name_a_card_or_state_a_shared_fee() -> None:
    assert make_pack().page_numbers == (2, 3, 5)


def test_pack_text_is_an_exact_copy() -> None:
    text, _ = document(PAGES)
    pack = make_pack()
    assert [page.text for page in pack.pages] == [PAGES[2], PAGES[3], PAGES[5]]
    assert all(page.text in text for page in pack.pages)


def test_a_web_page_is_kept_whole_and_has_no_page_numbers() -> None:
    pack = build_reading_pack(PAGES[2], cards=CARDS, segments=None)
    assert (pack.page_numbers, pack.pages[0].text) == ((), PAGES[2])


def test_garbled_text_is_refused() -> None:
    garbled = "Example Gold " + "(cid:606)(cid:488) " * 3 + "fee"
    with pytest.raises(ReadingPackError, match="not readable"):
        build_reading_pack(garbled, cards=CARDS, segments=None)


def test_unreadable_pages_are_left_out_and_listed() -> None:
    broken = "Example Gold " + "(cid:606)(cid:488) " * 5
    text, segments = document({1: PAGES[2], 2: broken})
    pack = build_reading_pack(text, cards=CARDS, segments=segments)
    assert (pack.page_numbers, pack.unreadable_pages) == ((1,), (2,))


def test_a_card_named_only_on_unreadable_pages_is_refused() -> None:
    broken = "Example Gold " + "(cid:606)(cid:488) " * 5
    text, segments = document({1: PAGES[3], 2: broken})
    with pytest.raises(ReadingPackError, match="not readable"):
        build_reading_pack(text, cards=CARDS, segments=segments)


def test_a_card_the_document_never_names_is_refused() -> None:
    with pytest.raises(ReadingPackError, match="Example Platinum"):
        make_pack(cards={**CARDS, "example-platinum": "Example Platinum"})


def test_the_card_name_is_found_across_case_and_spacing() -> None:
    pack = build_reading_pack("EXAMPLE  gold\nfee INR 1", cards=CARDS, segments=None)
    assert pack.cards == CARDS


def test_a_good_draft_becomes_an_extraction_file() -> None:
    result = check_draft(draft(make_pack()), pack=make_pack(), curator_id="alice")
    assert result.problems == ()
    assert result.extraction is not None
    assert result.extraction.curator_id == "alice"
    assert result.extraction.drafted_by == "assistant:example"
    assert result.extraction.records[0].raw_value == "INR 2,500"


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({"text_sha256": "0" * 64}, "different document"),
        (
            {"inserts": [{"table": "award_chart", "id": "example-gold-award", "row": {}}]},
            "award_chart",
        ),
        ({"inserts": [{"table": "cards", "id": "other-card", "row": {}}]}, "other-card"),
        (
            {
                "inserts": [
                    {
                        "table": "reward_rules",
                        "id": "example-gold-dining",
                        "row": {"card_id": "other-card"},
                    }
                ]
            },
            "card_id",
        ),
        ({"records": [{**FEE, "id": "other-card"}]}, "other-card"),
        ({"records": [{**FEE, "quote": "Example Gold is free."}]}, "not in the document"),
        ({"records": [{**FEE, "page": 3}]}, "page 3"),
        ({"records": [{**FEE, "page": None}]}, "page"),
        (
            {"left_out": [{"card_id": "example-gold", "what": "bonus", "quote": "made up"}]},
            "not in the document",
        ),
        (
            {"left_out": [{"card_id": "other-card", "what": "bonus", "quote": PAGES[3]}]},
            "other-card",
        ),
    ],
)
def test_a_draft_outside_what_was_asked_is_refused(over: dict[str, Any], expected: str) -> None:
    found = problems(make_pack(), **over)
    assert len(found) == 1
    assert expected in found[0]


def test_a_quote_repeated_on_other_pages_is_tied_to_the_cited_page() -> None:
    fee = "Example Gold fee INR 5."
    text, segments = document({1: fee, 2: f"{fee}\nLate payment fee INR 1."})
    pack = build_reading_pack(text, cards=CARDS, segments=segments)
    wanted = record("annual_fee_minor", "INR 5", "Example Gold fee INR 5.", page=2)
    result = check_draft(draft(pack, records=[wanted]), pack=pack, curator_id="alice")
    assert result.extraction is not None
    assert result.extraction.records[0].offset == segments[2][0]


def test_a_quote_repeated_on_the_same_page_must_be_made_longer() -> None:
    pack = build_reading_pack("Example Gold. Fee INR 5. Fee INR 5.", cards=CARDS, segments=None)
    again = record("annual_fee_minor", "INR 5", "Fee INR 5.", page=None)
    assert "longer quote" in problems(pack, records=[again])[0]


def test_the_reviewer_is_told_when_the_page_does_not_name_the_card() -> None:
    pack = make_pack()
    wrong = record("annual_fee_minor", "INR 900", "Example Silver annual fee: INR 900.", page=5)
    result = check_draft(draft(pack, records=[wrong]), pack=pack, curator_id="alice")
    assert result.warnings == (
        "cards example-gold annual_fee_minor: page 5 does not name Example Gold",
    )
    assert result.extraction is not None
    assert result.warnings[0] in (result.extraction.change_summary or "")


def test_the_reviewer_is_told_when_a_higher_rate_has_no_limit() -> None:
    """One page can state a rate and leave its monthly limit to the terms document."""
    pack = make_pack()
    row = {"table": "reward_rules", "id": "example-gold-travel", "row": {"card_id": "example-gold"}}
    where = {"table": "reward_rules", "id": "example-gold-travel"}
    rate = record("earn.points", "4", "Earn 4 points for every INR 150 spent.", **where)
    limit = record("cap.max_points", "4", "Earn 4 points for every INR 150 spent.", **where)
    unlimited = check_draft(draft(pack, records=[rate], inserts=[row]), pack=pack, curator_id="al")
    limited = check_draft(
        draft(pack, records=[rate, limit], inserts=[row]), pack=pack, curator_id="al"
    )
    assert unlimited.warnings == (
        "reward_rules example-gold-travel: no limit is given; look for one in the card's terms",
    )
    assert limited.warnings == ()


def test_the_reviewer_is_told_what_was_left_out() -> None:
    pack = make_pack()
    skipped = {"card_id": "example-gold", "what": "Up to 9 points abroad", "quote": PAGES[5]}
    result = check_draft(draft(pack, left_out=[skipped]), pack=pack, curator_id="alice")
    assert result.extraction is not None
    assert "Up to 9 points abroad" in (result.extraction.change_summary or "")


def test_a_long_list_of_notes_says_how_many_are_not_shown() -> None:
    pack = make_pack()
    many = [
        {"card_id": "example-gold", "what": f"{n} " + "x" * 250, "quote": PAGES[3]}
        for n in range(12)
    ]
    result = check_draft(draft(pack, left_out=many), pack=pack, curator_id="alice")
    assert result.extraction is not None
    summary = result.extraction.change_summary or ""
    assert len(summary) <= 1500
    assert "more in the draft file" in summary


def test_pages_that_repeat_earlier_pages_are_skipped_and_listed() -> None:
    lines = [f"Example Gold term number {n} applies." for n in range(20)]
    text, segments = document({1: "\n".join(lines), 2: "\n".join([*lines[1:], "One more line."])})
    pack = build_reading_pack(text, cards=CARDS, segments=segments)
    assert (pack.page_numbers, pack.repeated_pages) == ((1,), (2,))


def test_a_page_with_new_facts_is_not_a_repeat() -> None:
    lines = [f"Example Gold term number {n} applies." for n in range(5)]
    text, segments = document({1: "\n".join(lines), 2: "\n".join([*lines[1:], "Fee INR 9."])})
    assert build_reading_pack(text, cards=CARDS, segments=segments).page_numbers == (1, 2)


def test_spacing_may_differ_but_the_stored_quote_is_kept() -> None:
    pack = build_reading_pack("Example Gold\n\t\tfee:\n INR 5 a year", cards=CARDS, segments=None)
    loose = record("annual_fee_minor", "INR 5", "Example Gold fee: INR 5", page=None)
    result = check_draft(draft(pack, records=[loose]), pack=pack, curator_id="alice")
    assert result.extraction is not None
    kept = result.extraction.records[0]
    assert (kept.quote, kept.offset) == ("Example Gold\n\t\tfee:\n INR 5", 0)


def test_spacing_inside_a_number_is_not_forgiven() -> None:
    pack = build_reading_pack("Example Gold fee INR 1 5", cards=CARDS, segments=None)
    joined = record("annual_fee_minor", "INR 15", "Example Gold fee INR 15", page=None)
    assert "not in the document" in problems(pack, records=[joined])[0]


def test_a_quote_with_unreadable_symbols_is_flagged() -> None:
    text = "Example Gold annual fee (cid:606)3500 for the year, charged on the first statement."
    pack = build_reading_pack(text, cards=CARDS, segments=None)
    odd = record("annual_fee_minor", "3500", "annual fee (cid:606)3500", page=None)
    result = check_draft(draft(pack, records=[odd]), pack=pack, curator_id="alice")
    assert "unreadable symbols" in result.warnings[0]


def cli_files(env: InsertEnv) -> dict[str, Path]:
    files = {name: env.root / f"{name}.json" for name in ("policy", "target", "pack", "draft")}
    files["extraction"] = env.root / "extraction.json"
    files["policy"].write_text(json.dumps([env.policy().model_dump(mode="json")]))
    target = {
        "target_id": "synth-card",
        "url": "https://www.example.invalid/card",
        "source_policy_id": "synth-issuer",
        "kind": "manual_capture",
        "target": ["synthetic-voyager"],
        "check_frequency_days": 365,
        "backend": "manual",
        "manual_only": True,
    }
    files["target"].write_text(json.dumps([target]))
    return files


def pack_command(env: InsertEnv, files: dict[str, Path], out: Path) -> list[str]:
    return [
        "reading-pack",
        *("--capture", str(env.capture), "--source-policy", str(files["policy"])),
        *("--document-class", "card_page", "--card", "synthetic-voyager=Example Voyager Card"),
        *("--out", str(out)),
    ]


def test_page_to_pack_to_draft_to_proposal(tmp_path: Path) -> None:
    """The whole path: the text the AI quoted is the text staging checks the quotes against."""
    from evals.test_card_bank_inserts import card_insert, card_records

    env = InsertEnv(tmp_path)
    files = cli_files(env)
    assert main(pack_command(env, files, files["pack"])) == 0
    pack = json.loads(files["pack"].read_text())
    assert "Do not calculate" in pack["instructions"]
    assert "draft_format" in pack
    readable = files["pack"].with_suffix(".txt").read_text()
    assert pack["pages"][0]["text"] in readable
    assert pack["text_sha256"] in readable
    assert "Do not calculate" in readable
    files["draft"].write_text(
        json.dumps(
            {
                "schema": "tripwise.card-draft/v1",
                "drafted_by": "assistant:example",
                "text_sha256": pack["text_sha256"],
                "records": card_records(),
                "inserts": [card_insert()],
            }
        )
    )
    check = ["check-draft", "--pack", str(files["pack"]), "--draft", str(files["draft"])]
    out = ["--curator-id", "alice", "--out", str(files["extraction"])]
    assert main([*check, *out]) == 0
    stage = [
        *("stage-capture", "--data-dir", str(env.root), "--capture", str(env.capture)),
        *("--source-policy", str(files["policy"]), "--watch-target", str(files["target"])),
        *("--extraction", str(files["extraction"]), "--document-class", "card_page"),
    ]
    assert main(stage) == 0
    assert len(env.store.list_proposals()) == 1


def test_a_refused_draft_writes_no_extraction_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = make_pack()
    pack_file, draft_file, out = (tmp_path / name for name in ("p.json", "d.json", "e.json"))
    pack_file.write_text(pack.model_dump_json(by_alias=True))
    bad = draft(pack, records=[{**FEE, "quote": "nope"}])
    draft_file.write_text(bad.model_dump_json(by_alias=True))
    command = ["check-draft", "--pack", str(pack_file), "--draft", str(draft_file)]
    assert main([*command, "--curator-id", "alice", "--out", str(out)]) == 2
    assert "not in the document" in capsys.readouterr().err
    assert not out.exists()


def test_bank_text_is_never_written_inside_a_git_checkout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = InsertEnv(tmp_path)
    checkout = tmp_path / "some-repo"
    (checkout / ".git").mkdir(parents=True)
    out = checkout / "pack.json"
    assert main(pack_command(env, cli_files(env), out)) == 2
    assert "git checkout" in capsys.readouterr().err
    assert not out.exists()


def test_table_cells_stay_apart() -> None:
    from ingestion.canonical import canonicalize_html

    page = (
        b"<table><tr><th>Partner</th><th>Rate</th></tr><tr><td>Aero</td><td>1:2</td></tr></table>"
    )
    assert canonicalize_html(page, max_chars=1_000) == "Partner Rate\nAero 1:2"
