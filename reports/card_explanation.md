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
- `Makefile` adds `ai-test-rehearsal` (no `.env`) and `ai-test-live` (loads `backend/.env` without setting confirmation). Both accept `CATALOG_ROOT` and forward it as `--catalog-root`.

## Follow-up fixes before the owner-run live test

1. **Daily plan-count limit ignored:** `ai_live_test.py` uses a fixed `paid_plans_per_user_per_day` (`FIXED_PAID_PLANS_PER_DAY = 1_000`) instead of reading `TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY`, so setting it to `5` no longer stops a 20-call run at call 6. The `$2.00`, `$0.25`, and 20-call limits remain enforced.
2. **Capture reset and metadata on every call:** `_MetaCaptureTransport.reset()` runs before every explanation, planner, and intake call, recording `stop_reason` and numeric `usage` for all three call kinds (not only explanations).
3. **Raw reply text saved:** `replies.json` saves scrubbed `raw_reply` text for every call, including rejected replies, without ever saving request/response headers or the API key.
4. **First planner failure recorded accurately:** `BriefPlannerResult` adds optional `first_failure`, `first_failure_detail`, and `first_failed_checks` fields capturing why the first `planner` attempt failed (exception type, budget scope, or failed-check list). `ai_live_test.py` no longer runs `check_without_model` on the rule-based fallback.
5. **Local limits are not Claude failures:** When `LLMBudgetExceeded` blocks the first planner call, the run stops immediately with that reason and omits that call from verdict records. Whenever a run stops early for any reason, `compute_verdict` never returns `"Go"` (returning `"Stop"` if a stop rule fired, otherwise `"Incomplete"`) and prints `"Run incomplete (stopped early): ..."`.
6. **Status-based 401/403 detection:** All three call kinds check `capture.last_status in (401, 403)` instead of searching error message text for `"401"`/`"403"`.
7. **Makefile `CATALOG_ROOT` forwarding:** Both `ai-test-rehearsal` and `ai-test-live` accept `CATALOG_ROOT` and pass `--catalog-root "$(CATALOG_ROOT)"`.
8. **Ledger folder permissions:** `spend_ledger_path` sets mode `0700` only on the default `~/.tripwise` folder and does not alter permissions on `TRIPWISE_DATA_DIR`.
9. **Negative card benefit display:** `PaymentStrategyCard` renders negative `benefit_minor` as **Extra cost** with the unsigned amount and neutral `text-text` color (no minus sign, no green savings color). An audit of `frontend/src/components/product/` confirmed it is the only plan-page component displaying a card's `benefit_minor`.
10. **Local gzip HTTP verification:** Tests exercise `ai_live_test.py` against a real local `http.server` on `127.0.0.1` returning `Content-Encoding: gzip` replies (in addition to `MockTransport`). `_MetaCaptureTransport` decompresses gzip bodies cleanly and strips `content-encoding`/`content-length` so both capture and `httpx.Client` read valid decoded JSON.

## What was checked

- Backend full suite run in parallel shards (after follow-up fixes): all three shards passed with no failures.
- Targeted follow-up regressions (`evals/test_ai_live_test.py` including the `127.0.0.1` gzip server test, and `frontend/tests/payment-strategy-why.test.ts`): passed.
- Rehearsal (`make ai-test-rehearsal CATALOG_ROOT=/Users/himanshu_jain/TripPlanner/.worktrees/journey-openings/backend/catalogs`): exited cleanly, completed all 20 calls, worst-case reservation total **$0.9936**, `Verdict: Go`, default `~/.tripwise/ai-live-test/llm_spend.sqlite3` untouched.
- `mypy --strict agents/ api/ core/ scripts/ai_live_test.py`: passed.
- `ruff check agents/llm_budget.py agents/planner.py scripts/ai_live_test.py evals/test_ai_live_test.py`: passed.
- `python -m scripts.anthropic_preflight --mock`: passed (earlier Task 6 run; unchanged since).
- `scripts/check-contract-drift.sh`: passed (`CONTRACT_DRIFT_OK`).
- Frontend `tsc --noEmit`, `vitest run`, `eslint` (0 errors, 15 pre-existing warnings), `token-lint`, `next build`, and `no-dead-classes`: all passed.
- Playwright visual check of the **Extra cost** card (`₹42.00`, neutral color, no minus sign, trust badge retained) at desktop (`1280×900`) and phone (`375×812`) with `overflow: false`.
- No changes in `backend/core/`, `docs/specs/`, or `backend/evals/golden/`. No real API key in the diff.

## What was not checked

- **No real Claude API calls** were made, and `--live` was never executed (reserved for the owner).
- No live flight or hotel prices are used in the explanation live-test trips; reports note this explicitly.
- The Tripadvisor branch also edits `Makefile`, `DEVIATIONS.md`, and the contract and was left untouched.
- One unrelated visual detail was observed on scrolled screenshots: the sticky `PlanNav` bar sits slightly behind the floating `TripWise` header pill.
- `make fe-e2e-f3` was run during Task 4 and was not re-run after the single-line `Extra cost` label/color change; desktop and phone screenshots of the modified card were inspected directly instead.
