"""How a site's robots.txt is read (RFC 9309), on made-up files."""

from __future__ import annotations

from ingestion.preflight import RobotsRules

PAGE = "https://www.example-bank.test/cards/gold"
PDF = "https://www.example-bank.test/docs/terms.pdf"


def test_a_ban_on_a_short_bot_name_inside_ours_is_not_about_us() -> None:
    rules = RobotsRules.parse("User-agent: *\nAllow: /\n\nUser-agent: es\nDisallow: /\n")
    assert rules.allowed(PAGE)


def test_a_ban_on_our_own_name_is_obeyed() -> None:
    for name in ("Tripwise-FinancialIngestion", "tripwise-financialingestion/1.0"):
        rules = RobotsRules.parse(f"User-agent: *\nAllow: /\n\nUser-agent: {name}\nDisallow: /\n")
        assert not rules.allowed(PAGE)


def test_a_blank_line_does_not_end_a_group() -> None:
    rules = RobotsRules.parse("User-agent: *\n\nDisallow: /private\n\nDisallow: *.pdf\n")
    assert rules.allowed(PAGE)
    assert not rules.allowed(PDF)


def test_several_groups_for_everyone_are_read_together() -> None:
    rules = RobotsRules.parse(
        "User-agent: *\nDisallow: /docs\nUser-agent: other\nDisallow: /\n"
        "User-agent: *\nCrawl-delay: 5\nDisallow: /private\n"
    )
    assert rules.allowed(PAGE)
    assert not rules.allowed(PDF)
    assert not rules.allowed("https://www.example-bank.test/private/x")
    assert rules.crawl_delay() == 5
