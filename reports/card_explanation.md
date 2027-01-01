# Card explanation and owner-run live test

## What a traveler sees

Every priced payment card row under **How to pay** now carries a plain-language `why` sentence explaining:

- which card to use and where to pay,
- whether the card gives money back, costs more in fees than it earns in rewards, or about cancels out (never calling an extra cost a saving, and treating amounts under one whole unit as even),
- how a different runner-up card compares (omitted when the runner-up is the same card on another channel, and stating "about the same" on a whole-unit tie).

Code-written sentences appear in every mode, including with AI off, an empty wallet, or no priced items. On the results page, the sentence sits between the item line and **Benefit**, outside the **See the working** fold, with existing text styles and colors and no extra color, icon, or "AI" label. All "not checked by a person" trust badges remain visible.

When `TRIPWISE_TWO_CALL_PLANNER=on` and at least one payment has facts, Claude receives only anonymous card letters, spending categories, payment channels, bank-offer flags, outcome words, and allowed readable blanks (such as `{{card}}`, `{{gain}}`, `{{extra_cost}}`, `{{runner_up_card}}`) — never card names, places, amounts, points balances, destinations, or dates. Exactly one call is made (`CardStory` disables transport retries and fallback models). If the reply fails any validation check or the call errors, code-written sentences are used with a single plain caveat.

Points-transfer advice, trip summary, and itinerary overview remain code-written.

## Owner-run live test and durable spend ledger

- `spend_ledger_path(env)` moves the default spend ledger out of `/tmp` to `~/.tripwise/llm_spend.sqlite3` (directory mode `0700`) unless `TRIPWISE_DATA_DIR` is set.
- `backend/scripts/ai_live_test.py` runs a zero-cost mock **rehearsal** by default (using a temporary ledger so it never consumes the owner's live budget) and refuses `--live` unless `TRIPWISE_AI_LIVE_TEST_CONFIRMED=1` and `ANTHROPIC_API_KEY` are set and `TRIPWISE_LLM_KILL_SWITCH` is not `1`.
- `--live` is hard-capped in code at **20 calls**, **$2.00** lifetime/monthly/daily, and **$0.25** per call (lower env caps win; higher ones are clamped), with `PlanBudget(max_calls=1)` per call, saving `report.md` and `replies.json` after every call under `~/.tripwise/ai-live-test/<UTC>/` and never writing keys or headers.
- Rehearsal on 2026-12-31 with `/Users/himanshu_jain/TripPlanner/.worktrees/journey-openings/backend/catalogs` reported worst-case reservation total **$0.9936** across 20 calls (`evals/place_facts.yaml` ticket prices; no flight or hotel prices used).
- `Makefile` adds `ai-test-rehearsal` (no `.env`) and `ai-test-live` (loads `backend/.env` without setting confirmation).

## What was checked

- Backend full suite run in parallel shards (after merging `origin/feat/real-prices-only` `35956f8` for the 1 January date fix).
- `mypy --strict agents/ api/ core/ scripts/ai_live_test.py` clean.
- `ruff check` clean across all touched Python files.
- `python -m scripts.anthropic_preflight --mock` passed.
- `scripts/check-contract-drift.sh` passed (`CONTRACT_DRIFT_OK`).
- Frontend `tsc --noEmit`, `vitest run`, `eslint` (0 errors, 15 pre-existing warnings), `token-lint`, `next build`, `no-dead-classes`, and `make fe-e2e-f3` passed.
- Desktop (`1280×900`) and phone (`375×812`) visual checks in light and dark color schemes confirmed wrapping with no horizontal overflow.
- No changes in `backend/core/`, `docs/specs/`, or `backend/evals/golden/`. No real API key in the diff.

## What was not checked

- **No real Claude API calls** were made, and `--live` was never executed (reserved for the owner).
- No live flight or hotel prices are used in the explanation live-test trips; reports note this explicitly.
- The Tripadvisor branch also edits `Makefile`, `DEVIATIONS.md`, and the contract and was left untouched.
- One unrelated visual detail was observed on scrolled screenshots: the sticky `PlanNav` bar sits slightly behind the floating `TripWise` header pill.
