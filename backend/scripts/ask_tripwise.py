"""Interactive / one-shot CLI for the TripWise Concierge & Card Data Bank.

Examples:
    python scripts/ask_tripwise.py "flying from usa to europe in 5000 chase or amex points"
    python scripts/ask_tripwise.py --card-bank /path/to/structured_cards_bank.sqlite3 \\
        --llm anthropic "DEL->LHR business 37500 Virgin Atlantic Feb 1 2027"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

# Allow running directly via `python scripts/ask_tripwise.py` from `backend/`.
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from agents.concierge import load_advisor_kb_context, run_concierge  # noqa: E402
from agents.llm_factory import build_llm_client  # noqa: E402


def _parse_balances(raw_items: list[str]) -> dict[str, int]:
    balances: dict[str, int] = {}
    for item in raw_items:
        for chunk in item.split(","):
            piece = chunk.strip()
            if not piece:
                continue
            if "=" not in piece:
                raise SystemExit(
                    f"Invalid --balances entry {piece!r}; expected program=points (chase-ur=5000)"
                )
            key, val_str = piece.split("=", 1)
            balances[key.strip()] = int(val_str.strip())
    return balances


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ask TripWise Concierge a travel/rewards question."
    )
    parser.add_argument("question", help="Plain-English question about points, flights, or hotels")
    parser.add_argument(
        "--card-bank",
        default=None,
        help="Optional path to structured_cards_bank.sqlite3 (defaults to TRIPWISE_CARD_BANK_PATH)",
    )
    parser.add_argument(
        "--llm",
        choices=("none", "anthropic", "openai_compatible", "scripted"),
        default="none",
        help="Optional LLM provider for intent parsing & grounded explanation (default: none)",
    )
    parser.add_argument(
        "--cards",
        action="append",
        default=[],
        help="Held card slugs/names (repeatable or comma-separated, e.g. --cards hdfc-infinia)",
    )
    parser.add_argument(
        "--balances",
        action="append",
        default=[],
        help="Held point balances as program=points (repeatable or comma-separated, chase-ur=5000)",
    )
    parser.add_argument(
        "--currency",
        default="USD",
        help="Home currency ISO code (default: USD)",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Override today's evaluation date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--statuses",
        action="append",
        default=[],
        help="Loyalty program elite tiers as program=tier (e.g. emirates-skywards=silver)",
    )
    parser.add_argument(
        "--ages",
        default=None,
        help="Comma-separated passenger ages (e.g. 35,33,8,6)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit full structured JSON result after summary",
    )
    args = parser.parse_args(argv)

    cards: list[str] = []
    for raw in args.cards:
        cards.extend(part.strip() for part in raw.split(",") if part.strip())
    balances = _parse_balances(args.balances)
    statuses: dict[str, str] = {}
    for item in args.statuses:
        for chunk in item.split(","):
            piece = chunk.strip()
            if not piece:
                continue
            if "=" not in piece:
                raise SystemExit(
                    f"Invalid --statuses entry {piece!r}; expected program=tier"
                )
            key, val = piece.split("=", 1)
            statuses[key.strip()] = val.strip()
    ages: list[int] | None = (
        [int(x.strip()) for x in args.ages.split(",") if x.strip()]
        if args.ages
        else None
    )
    eval_date = date.fromisoformat(args.date) if args.date else date.today()

    kb_ctx = load_advisor_kb_context(card_bank_path=args.card_bank)
    use_llm = args.llm != "none"
    llm_client = None
    if use_llm:
        env = dict(os.environ)
        env["TRIPWISE_LLM_PROVIDER"] = args.llm
        llm_client = build_llm_client("pipeline", user_id="cli-operator", env=env)

    res = run_concierge(
        args.question,
        wallet_cards=cards,
        points_balances=balances,
        home_currency=args.currency,
        use_llm=use_llm,
        llm=llm_client,
        kb_ctx=kb_ctx,
        today=eval_date,
        program_statuses=statuses,
        passenger_ages=ages,
    )

    bank_status = (
        f"ACTIVE ({kb_ctx.card_bank_path}, +{kb_ctx.edges_added} edges, "
        f"+{kb_ctx.bonuses_added} bonuses)"
        if kb_ctx.card_bank_active
        else "INACTIVE (fallback: unverified reference catalog)"
    )
    print(f"Intent:         {res.intent_kind}")
    print(f"Card Data Bank: {bank_status}")
    print(f"Groundedness:   {'OK' if res.groundedness_ok else 'FALLBACK_REJECTED_LLM'}")
    print()
    print(res.summary_markdown)

    steps = res.computed_result.get("steps")
    if isinstance(steps, list) and steps:
        print("\nChecklist Steps:")
        for step in steps:
            if isinstance(step, dict):
                print(f"  {step.get('step_number')}. {step.get('detail')}")

    deals = res.computed_result.get("deals")
    if isinstance(deals, list) and deals:
        print("\nTop Deal Verification URLs & Checklists:")
        for deal in deals[:5]:
            if not isinstance(deal, dict):
                continue
            rp = deal.get("reality_profile")
            badge = (
                f" [{rp.get('difficulty_rating')} | T-{rp.get('calendar_open_days')}d]"
                if isinstance(rp, dict)
                else ""
            )
            print(
                f"  #{deal.get('rank')} {deal.get('origin')}->{deal.get('destination')} "
                f"({deal.get('program_id')}, {deal.get('miles_required')} mi{badge}): "
                f"{deal.get('verification_url')}"
            )
            for idx, dstep in enumerate(deal.get("steps", []), start=1):
                print(f"     {idx}. {dstep}")
            for gotcha in deal.get("gotchas", []):
                if isinstance(gotcha, str) and gotcha.startswith(
                    (
                        "FAMILY_SEAT_SCARCITY",
                        "2026_TRAP",
                        "PRICING_TRAP",
                        "OPERATIONAL_TRAP",
                        "PARTNER_",
                        "ELIGIBILITY_",
                        "CHILD_DISCOUNT_",
                        "REVIEWED_PROFILE_NOTE",
                        "AMEX_REGION_VERIFY",
                        "AVAILABILITY_NOT_CHECKED",
                        "DEAD_ROUTE",
                    )
                ):
                    print(f"     ! {gotcha}")

    if res.provenance_warnings:
        print("\nProvenance & Verification Warnings:")
        for warn in res.provenance_warnings:
            print(f"  - {warn}")

    if args.json:
        print("\nComputed JSON:")
        print(json.dumps(res.model_dump(mode="json"), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
