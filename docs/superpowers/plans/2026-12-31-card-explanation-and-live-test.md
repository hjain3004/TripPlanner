# Card explanation and first live test: Implementation Plan

> **For agentic workers:** use superpowers:executing-plans (or subagent-driven-development) to work through this task by task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** For each payment in a trip, say which card to use, what it gives back or costs, and how the next-best card compares; and build the tool the owner will run for the first real Claude test.

**Architecture:** Code picks the cards and computes every amount, as today. Claude gets anonymous facts ("card A", "a gain") and writes sentences with named blanks such as `{{card}}`. Code checks the sentences and fills the blanks. If a check fails, sentences written by code are used, with no second call.

**Tech stack:** Python 3.14, Pydantic, SQLite, httpx, pytest; Next.js, TypeScript, Vitest, Playwright.

**Spec:** steps 4 and 5 of `/Users/himanshu_jain/TripPlanner/.worktrees/journey-openings/docs/superpowers/plans/2026-12-30-llm-build-plan.md`, and section 9 of `/Users/himanshu_jain/TripPlanner/Cardinerary one plan for the AI side.md`. Where this plan differs, follow this plan; "Decisions" says why.

## Global constraints

- **No real Claude call and no spending.** Never open, print, copy, link or `source` any `.env`. Never run `--live`. The owner runs it.
- Own worktree `/Users/himanshu_jain/TripPlanner/.worktrees/card-explanation`, branch `feat/card-explanation`. Base: `origin/main` if PR 108 is merged, else `origin/feat/real-prices-only`. Do not touch the main checkout or another worktree.
- Commit locally after each task. **Do not push, open a PR or merge.**
- Claude never does money math. Do not change `backend/core/`, `docs/specs/`, `backend/evals/golden/` or any golden value.
- No made-up prices, cards or programs in new code or tests. Use the existing seeds and `evals/place_facts.yaml`. Only travelers and Claude's replies may be invented.
- The new text path runs only with `TRIPWISE_TWO_CALL_PLANNER=on`. With it off, Claude's prompts and calls are exactly as before.
- The contract, generated client, mocks and page change together. `CLAUDE.md` and `AGENTS.md` stay identical.
- Log choices as rows at the end of `DEVIATIONS.md`. Plain words in anything a traveler reads.

Setup: Python is `/Users/himanshu_jain/TripPlanner/backend/.venv/bin/python` (call it `$PY`; run from the worktree's `backend/`). The disk is nearly full (about 4.5 GB free): get `node_modules` with `cp -cR ../award-prices/frontend/node_modules frontend/node_modules` from the worktree root, which takes almost no space.

## Decisions already made

1. **Claude never sees a card name, place, amount, points balance, destination or date.** It gets letters, spending categories and "gain / extra cost / even". This is stricter than the research report, which sent names and fact ids. It protects the traveler, and text from a bank page cannot reach the prompt.
2. **Blanks have readable names** (`{{runner_up_card}}`), not `{{F7}}`, so mixing up two facts is less likely and easy to spot.
3. **Often a card costs money.** In the owner's test trips, foreign fees are larger than the rewards on many tickets. The text must say so plainly and never call it a saving.
4. **The runner-up is often the same card used in another place.** Only mention a runner-up when it is a different card.
5. **Points advice stays as the text code already writes.** It was just rewritten and carries the "check seats before you transfer" rule. Claude does not write about points.
6. The trip summary and itinerary overview also stay code-written in this path. Claude writes the overview of the card plan and one note per payment.
7. **One call, no second try.** A bad reply means code's sentences for the whole plan.
8. Code's sentences appear in every mode, so travelers get the explanation with AI off too.

## Review focus

Each has a test in the task named.

- Fees larger than rewards: says it costs extra, never "saves" (tasks 1, 2).
- Amounts under one whole rupee, or a tie: says "about the same", never "₹0 more" (task 1).
- An empty wallet, or a plan with no prices: no paid call and no note (tasks 1, 3).
- A reply that swaps, repeats or skips payments, or writes its own number in digits or words: rejected (task 2).
- The live test is interrupted, or run again: the $2 limit still counts what was already spent (task 5).

## File map

| File | Job |
|---|---|
| `backend/agents/explainer_brief.py` (new) | Facts, code's sentences, the prompt, checking and filling the reply |
| `backend/agents/prompts/explainer.v1.md` (new) | Instructions to Claude |
| `backend/agents/explainer.py`, `pipeline.py`, `models.py` | Use it when two-call is on; new field `why` |
| `contract/`, generated client, `payment-strategy-card.tsx`, `plan-body.tsx`, mocks | Show `why` |
| `backend/agents/llm_budget.py`, `llm_factory.py`, `backend/api/account.py` | Spending record in a folder that is not wiped |
| `backend/scripts/ai_live_test.py` (new), `Makefile` | The owner's live test |

---

### Task 1: The facts, and sentences written by code

**Files:** create `backend/agents/explainer_brief.py`, `backend/evals/test_card_explanation.py`. Modify `backend/agents/models.py` (`PaymentStrategyRow`), `backend/agents/explainer.py` (`_payment_rows`).

**Produces:**

```python
Outcome = Literal["gain", "extra_cost", "even"]

@dataclass(frozen=True)
class PaymentFacts:
    line_id: str
    category: str                  # SpendCategory value
    card_id: str
    runner_up_card_id: str | None  # only when it is a different, real card
    outcome: Outcome
    runner_up_outcome: Outcome | None
    tie: bool
    has_offer: bool
    values: dict[str, str]         # blank name -> finished text

def payment_facts(assignment: LineAssignment, kb: KnowledgeBase | None) -> PaymentFacts | None
def payment_reason(assignment: LineAssignment, kb: KnowledgeBase | None) -> str
```

`PaymentStrategyRow` gains `why: str = ""`, filled by `_payment_rows` from `payment_reason`.

Rules:

- `payment_facts` is `None` when the amount is 0, the card is `cash_only`, or `kb` is `None` or lacks the card. Then `why` is `""`.
- `outcome` comes from `benefit_minor` in **whole currency units** (`abs(minor) // minor_units_per_major(currency)`): zero is `even`, else by sign.
- Amounts use `whole_amount(abs(minor), currency)`, names use `card_name`, places use `where`.
- `values` keys: always `item`, `amount`, `card`, `where`; `gain` or `extra_cost` by outcome; `runner_up_card` when there is one, with `runner_up_gain` or `runner_up_extra_cost` by its outcome; `difference` when there is a runner-up and no `tie`.
- `tie` is true when `delta_minor` is zero in whole units.

Exact sentences, joined by one space:

| Case | Text |
|---|---|
| gain | `Use {card} {where}. It gives back about {gain}.` |
| extra cost | `Use {card} {where}. Its fees come to about {extra_cost} more than its rewards.` |
| even | `Use {card} {where}. Its rewards and fees about cancel out.` |
| runner-up, tie | `{runner_up_card} would come out about the same.` |
| runner-up, otherwise | `{runner_up_card} would leave you about {difference} worse off.` |

- [ ] **Step 1: failing tests.** Get assignments from the trip in `evals/test_two_call_planning.py` (`make_spec`, `GOOD_DAYS`). It already has a gain, extra costs, and a runner-up that is the same card. Assert:

```python
def test_a_gain_names_the_card_and_amount        # flight: "gives back about ₹4,100"; no runner-up sentence (same card)
def test_fees_above_rewards_are_called_a_cost    # poi:sg-hawker-maxwell: "₹42 more than its rewards"; "gives back" not in text
def test_a_different_runner_up_is_compared       # hotel: "₹960 worse off" and the other card's name
def test_a_tie_says_about_the_same               # model_copy with delta_minor=0
def test_less_than_one_rupee_is_even             # model_copy with benefit_minor=-40; no "₹0" in text
def test_no_price_no_card_or_no_kb_gives_no_reason
def test_rows_carry_the_reason                   # _payment_rows(...)[i].why == payment_reason(...)
```

- [ ] **Step 2:** `$PY -m pytest -q evals/test_card_explanation.py`. Expect import errors.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** same command passes, and so do `evals/test_cp4_recompute.py evals/test_trips_from_dubai.py evals/test_m2_reporting.py`.
- [ ] **Step 5:** commit `feat(plan): say why each card was picked`.

### Task 2: What Claude is told, and checking its reply

**Files:** modify `backend/agents/explainer_brief.py`, `backend/evals/test_card_explanation.py`, `backend/evals/test_llm_wire.py` (add `CardStory`). Create `backend/agents/prompts/explainer.v1.md`.

**Consumes:** task 1. **Produces:**

```python
EXPLAINER_PROMPT_VERSION = "explainer.v1"
MAX_PAYMENTS_SENT = 12

class PaymentNote(BaseModel):   # extra="forbid"
    payment: str                # max_length=12, such as "L1"
    text: str                   # max_length=400

class CardStory(BaseModel):     # extra="forbid"
    overview: str               # max_length=600
    payments: list[PaymentNote]

@dataclass(frozen=True)
class ExplainerBrief:
    system: str
    user_prompt: str
    payments: dict[str, PaymentFacts]   # "L1" -> facts
    overview_values: dict[str, str]
    overall: Literal["lower", "higher", "same"]
    forbidden_names: tuple[str, ...]

@dataclass(frozen=True)
class RenderedStory:
    overview: str
    reasons: dict[str, str]             # real line id -> text

class StoryRejected(ValueError):        # .reason is a short code, never the reply's text

def build_explainer_brief(kernel: KernelResult, kb: KnowledgeBase | None) -> ExplainerBrief | None
def render_story(story: CardStory, brief: ExplainerBrief) -> RenderedStory
```

- `build_explainer_brief` is `None` when no payment has facts. It sends the 12 largest payments (ties by line id); the rest keep code's sentence.
- Cards become letters in order of first appearance, chosen card before runner-up.
- `overview_values`: `trip_cost` (`gross_minor`), `cost_after_rewards` (`effective_cost_minor`), and `card_a`, `card_b`… for **chosen** cards only. `overall` compares the two totals in whole units.
- `forbidden_names`: every card name and issuer in the knowledge base, and every program name in `core/loyalty/`.

The user prompt is one table. Send nothing else:

```text
<payments>
id | kind of spending | card | where to pay | result | bank offer used | runner-up card | runner-up result | blanks you may use
L1 | flights | A | on the airline's own website | gain | no | none | - | item, amount, card, where, gain
L2 | hotels | A | directly with the hotel | gain | no | B | gain, but less | item, amount, card, where, gain, runner_up_card, runner_up_gain, difference
</payments>
<overview>
after rewards and fees the trip costs: lower
blanks you may use: trip_cost, cost_after_rewards, card_a
</overview>
Write the overview and one note for each payment.
```

The runner-up result is `gain, but less`, `extra cost`, `even`, or `about the same` for a tie.

`prompts/explainer.v1.md`, exactly:

```markdown
You write the short card advice that sits beside a trip plan. The reader holds a few credit cards and suspects they often use the wrong one. For each payment they want to know which card to use and why, in words they can act on at the counter.

Our code has already chosen the cards and worked out every figure. You never calculate and you never see the figures. Wherever a name or an amount belongs, write its blank in double braces, such as {{card}} or {{gain}}. Our code puts the checked value there. Use only the blanks listed for that payment, spelled exactly as listed. In the overview, use only the overview's own blanks.

Never write a number, as digits or as words, and never name a card, bank, program or place. You were not given them, so any you write would be invented, and one wrong figure about money makes the reader distrust the whole plan.

For each payment, write one or two short sentences:
- Name the card with {{card}}, and say how to pay when it helps.
- When the result is "gain", say what it gives back, using {{gain}}.
- When the result is "extra cost", say plainly that the fees are more than the rewards, using {{extra_cost}}. It is still the cheapest of their cards. Never call it a saving.
- When the result is "even", say the rewards and fees about cancel out.
- When there is a runner-up card, say how it compares, after the chosen card. When there is none, do not mention one.

For the overview, write two sentences on the card plan as a whole: which card does most of the work, and what the trip costs after rewards and fees.

Write every payment exactly once, with its id. Use plain, friendly English, and vary the wording so the notes do not read like a form. Say "use", not "you must use", because the reader decides. Avoid sales words such as "best" or "guaranteed".
```

`render_story` rejects the **whole** reply, in this order (reason code in brackets):

1. Payment ids are not exactly the brief's ids, once each (`payments`).
2. A blank not allowed in that text, or a stray `{` or `}` after removing valid blanks (`blank`).
3. In the text outside blanks: any character whose Unicode category starts with `N`, or is `Sc`, or `%` (`number`).
4. Outside blanks, whole words, any case: `three`…`twenty`, the tens to `ninety`, `hundred`, `thousand`, `lakh(s)`, `crore(s)`, `million`, `percent`, `per cent`, `half`, `double`, `triple`, `twice` (`number_word`). `one` and `two` are allowed.
5. Outside blanks, whole words, matching case: any `forbidden_names` entry (`name`). Any case: `guarantee`, `guaranteed` (`promise`).
6. A payment without `{{card}}`, or with `{{runner_up_card}}` before it (`card`).
7. A payment without its `{{gain}}` or `{{extra_cost}}` when it has one (`outcome`).
8. When the outcome is `extra_cost`, or for the overview when `overall` is `higher`: `save`, `saves`, `saving`, `savings`, `gain`, `gains`, `profit` outside blanks (`false_saving`).

Then collapse whitespace and fill the blanks.

- [ ] **Step 1: failing tests:**

```python
def test_prompt_holds_nothing_personal      # no card id, card name, issuer, item label, digit-bearing amount, "SIN", "Singapore", "2027", points balance
def test_a_good_story_is_filled_in          # keyed by real line id; no "{{" left
def test_a_bad_story_is_rejected            # parametrized: at least one case for each of the 9 codes, asserting .reason
def test_one_and_two_are_ordinary_words
def test_the_prompt_file_obeys_its_own_examples   # every blank named in the file exists in some PaymentFacts.values
def test_only_the_largest_twelve_are_sent
def test_no_priced_payment_means_no_brief
```

- [ ] **Step 2:** run, expect failures. **Step 3:** implement. **Step 4:** passes, with `evals/test_llm_wire.py`.
- [ ] **Step 5:** commit `feat(llm): card explanation prompt and reply checks`.

### Task 3: Connect it

**Files:** modify `backend/agents/explainer.py`, `backend/agents/pipeline.py`, `backend/evals/test_two_call_planning.py`.

**Consumes:** `build_explainer_brief`, `render_story`. **Produces:** `run_explainer(..., two_call: bool = False)`; `build_final_report(..., reasons: Mapping[str, str] | None = None)`, whose entries replace `why` on matching rows.

- `run_pipeline` passes `two_call=two_call`. Nothing else passes it: the two refresh routes cannot reach Claude today and stay as they are.
- When `two_call` is true:
  - The base text is `explain_without_model(...)`.
  - No brief: use the base text, make **no call**, add no caveat.
  - Otherwise call `llm.complete_json(node="explainer", ..., schema=CardStory)` once. Do **not** use `complete_with_repair`.
  - Success: `payment_overview` is the rendered overview, and `reasons` go to `build_final_report`.
  - Any failure: base text plus this one caveat: `The AI card notes were not available, so fixed rules wrote them.` Log only the exception's type and the rejection code, never the reply.
- When `two_call` is false, behaviour does not change.

- [ ] **Step 1: tests.** `explained()` in the existing file must now return a valid `CardStory` for that trip; build it from the brief. Update tests that use it. Add:

```python
def test_claude_writes_the_card_notes            # rows' why and payment_overview come from the story
def test_a_rejected_story_costs_one_call         # invocations["explainer"] == 1; code's sentences; the caveat once
def test_a_failed_call_is_not_retried_by_the_explainer
def test_nothing_priced_means_no_explainer_call  # estimate with zero amounts; dict(invocations) == {"planner": 1}
def test_an_empty_wallet_means_no_explainer_call
def test_the_real_request_holds_no_cards         # extend test_whole_plan_through_the_claude_client: check all 3 bodies, not bodies[:2]
def test_the_old_path_still_uses_the_old_prompt
```

- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** the full backend suite passes (`$PY -m pytest -q`; split into parallel groups if slow).
- [ ] **Step 5:** commit `feat(llm): Claude explains the card choices in the two-call plan`.

### Task 4: Show it on the page

**Files:** `contract/openapi.json` and the generated client (use the repo's own steps; `make contract-check` must pass), `frontend/src/components/product/payment-strategy-card.tsx`, `frontend/src/components/product/plan/plan-body.tsx`, `frontend/src/mocks/handlers.ts`, one Vitest file.

- `PaymentStrategyCard` gets `why?: string`. When not empty, show it as a paragraph between the item line and "Benefit", outside the "See the working" fold, in existing text styles and colours. Add no colour, icon or "AI" label.
- `plan-body.tsx` passes the `why` of the `payment_strategy` row with the same `line_id`.
- The page never builds or edits this text. "Not checked by a person" labels stay visible.
- In mocks, set `why` only on rows whose sentence matches that mock's own figures.

- [ ] **Step 1:** failing test: the sentence shows for the matching payment; nothing extra renders when `why` is `""` or missing.
- [ ] **Step 2:** implement and regenerate.
- [ ] **Step 3:** `npx tsc --noEmit`, `npx vitest run`, `make contract-check fe-lint fe-token-lint fe-no-dead-classes`, and `make fe-e2e-f3` pass. If Playwright rewrites pictures in `design/refs/`, restore them unless this change caused the difference; list any you update.
- [ ] **Step 4:** look at a results page at 375 px and at desktop width, light and dark. The longest sentence must wrap without pushing the amount off the card.
- [ ] **Step 5:** commit `feat(frontend): show why each card was picked`.

### Task 5: The live-test tool, and a spending record that lasts

**Files:** create `backend/scripts/ai_live_test.py`, `backend/evals/test_ai_live_test.py`. Modify `Makefile`, `backend/agents/llm_budget.py`, `backend/agents/llm_factory.py`, `backend/api/account.py`.

**5a. Spending record.** Without `TRIPWISE_DATA_DIR` the record is in `/tmp`, which the Mac clears, and then the "lifetime" limit starts again. Add `spend_ledger_path(env) -> Path` to `llm_budget.py`: `$TRIPWISE_DATA_DIR/llm_spend.sqlite3`, else `~/.tripwise/llm_spend.sqlite3`, creating the folder with mode 700. Use it in both other files. No test may write to the real home folder.

**5b. The tool.** `python -m scripts.ai_live_test` with no option is a **rehearsal**: made-up replies through a mock transport, no key read, no network. It prints the trips, number of calls, and the most they could cost.

`--live` refuses unless `TRIPWISE_AI_LIVE_TEST_CONFIRMED=1` and `ANTHROPIC_API_KEY` are set and `TRIPWISE_LLM_KILL_SWITCH` is not `1`. It then makes **at most 20 calls**, one after another:

| Calls | What | Settings |
|---|---|---|
| 5 | Card explanations | Haiku 5.5, low |
| 10 | Day plans: the same 5 trips at low, then medium | Sonnet 5.6 |
| 5 | Reading free text (`raw_request`) | Haiku 5.5, low |

- Trips (development ones only; refuse any `held_out` trip):
  - Explanations: `sin-solo-culture-02`, `vie-veg-food-13`, `vie-luxury-points-15`, `par-solo-culture-27`, `par-luxury-points-30`
  - Day plans and free text: `sin-solo-culture-02`, `bom-family-06`, `vie-luxury-points-15`, `lon-veg-food-23`, `par-luxury-points-30`
- **Real prices for the explanations.** Catalog places cost 0, so without this there is nothing to explain. For the rule-based plan of each trip, set a line's amount from the official `ticket_price` in `evals/place_facts.yaml` (status `found`), changed with `agents.estimator.price_in_home` and multiplied by travelers, then run `run_kernel`. Checked on 2026-12-31: each of these five has at least one priced line, and two have a different runner-up card. No flight or hotel price is used; the report must say so.
- `--catalog-root` picks the place files. Vienna needs `/Users/himanshu_jain/TripPlanner/.worktrees/journey-openings/backend/catalogs`. A missing catalog stops the tool **before** any call.
- **Limits.** Own ledger `~/.tripwise/ai-live-test/llm_spend.sqlite3`, used again on every run. Fixed in code: lifetime, monthly and daily 2,000,000 micro-USD; per call 250,000. The environment cannot raise them. A lower existing setting wins.
- A new `AnthropicMessagesClient` for each call, with `PlanBudget(max_calls=1)` and its own `plan_id`. This blocks retries and planner repairs, so we see how often the **first** reply is good.
- Use the app's own functions: `run_brief_planner`, `build_explainer_brief` with `render_story`, `run_intake`.
- Stop the run at once on 401, 403, a spending refusal, or two calls failing in a row for the same reason.
- Record for each call: model, effort, seconds, stop reason, the numbers in Claude's `usage` object as received, cost from the ledger, whether the reply was usable, and which checks failed. Never the key or request headers.
- For free text, score only the city and number of travelers; these requests have no dates, so asking for dates is a correct answer.
- Save `report.md` and `replies.json` in `~/.tripwise/ai-live-test/<UTC time>/` after **every** call, so an interruption loses nothing. Never write them into the repository.
- End with a verdict. **Go:** at one effort level at least 4 of 5 day plans pass every check, the middle time is under 60 s, and the middle cost of one plan plus one explanation is under $0.08. **Stop:** more than 1 of 10 day-plan replies is unusable, or that cost is above $0.15. Otherwise **"Owner to decide"**. Print all filled-in explanations under it for the owner to read.

`Makefile`: `ai-test-rehearsal` (no `.env`) and `ai-test-live` (loads `backend/.env` the way `dev-live` does, then `--live`). `ai-test-live` must **not** set the confirmation itself.

- [ ] **Step 1: failing tests**, all with `httpx.MockTransport` and a temporary home:

```python
def test_rehearsal_needs_no_key_and_no_network
def test_live_refuses_without_the_confirmation       # and without the key; and with the kill switch
def test_never_more_than_twenty_requests             # count at the transport, with every reply bad
def test_limits_cannot_be_raised_by_settings
def test_a_second_run_counts_the_first               # ledger near $2: refused before any request
def test_a_missing_catalog_stops_before_any_request
def test_held_out_trips_are_refused
def test_every_explanation_trip_has_a_priced_line    # skip only if the catalogs are not on this computer
def test_a_refused_key_stops_the_run                 # 401: exactly 1 request
def test_reports_never_hold_the_key
def test_the_verdict                                 # go, stop and undecided
def test_spend_record_is_not_in_tmp
```

- [ ] **Step 2:** implement; tests pass.
- [ ] **Step 3:** run `make ai-test-rehearsal` with the Vienna catalog root. Keep the output for your report.
- [ ] **Step 4:** commit `feat(llm): owner-run live test with a fixed $2 limit`.

### Task 6: Final checks

- [ ] Full backend suite; `mypy --strict` on `agents/ api/ core/ scripts/ai_live_test.py`; ruff on changed files; `make contract-check`; `$PY -m scripts.anthropic_preflight --mock`.
- [ ] `git diff --stat <base>` shows nothing in `backend/core/`, `docs/specs/` or `backend/evals/golden/`.
- [ ] Search the diff for `sk-ant` and for any key value: nothing.
- [ ] Add `DEVIATIONS.md` rows for decisions 1, 2, 5, 7 and 8 and the new record location. Write `reports/card_explanation.md`: what a traveler sees, what was checked, what was not.
- [ ] Commit, then **stop**.

## Report back

1. Commits, and whether each task is done.
2. Three real examples of `why`: a gain, an extra cost, and one with a runner-up.
3. The full prompt text sent for one trip, so the owner can see that nothing personal is in it.
4. The rehearsal output, including the most the live test could cost.
5. Check results as pass or fail, with any failure pasted.
6. Screenshots of the page at both widths.
7. Anything you changed, skipped or were unsure about.

The Tripadvisor branch also edits `Makefile`, `DEVIATIONS.md` and the contract. Do not try to combine them; whichever merges second is fixed then.
