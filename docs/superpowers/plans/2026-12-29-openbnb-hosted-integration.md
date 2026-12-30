# OpenBnB (Airbnb stays) Integration Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A signed-in traveller on an allowed account picks "Airbnb (whole home)", and the finished plan shows a real listing with its price, inside the trip budget, with a link to book it on Airbnb.

**Architecture:** Add a second transport to the existing `gateway/travel/adapters/openbnb/` adapter that talks to the hosted server `https://mcp.openbnb.ai/mcp` over Streamable HTTP with OAuth. Build that adapter by default inside `api/confirmed_planning.py::build_travel_service`, behind flags and an account allowlist. Let complete rental quotes into costing. Add the choice to the quick form.

**Tech Stack:** Python 3.11+, FastAPI, `mcp>=2.3,<3`, `keyring>=25`, pytest; Next.js with the generated API client.

**Spec:** `docs/specs/09_target_platform_architecture.md` §10, `docs/specs/16_data_gateway_and_adapters.md`.

## Start here (cold start)

1. Read `CLAUDE.md`, `docs/DEVELOPMENT_WORKFLOW.md`, then this file. Read the newest rows of `DEVIATIONS.md`.
2. **Ready to start (2026-12-29):** the work that blocked this plan is committed as `fb96e48` on the local branch `landing/journey-openings` (not pushed). Branch `feat/openbnb-hosted` from that commit, not from origin, in a new worktree. Line numbers below were read before that commit and may have moved.
3. Already built, do not rebuild: the OpenBnB adapter, normalizer, price parsing, sanitizer, link check, call budget, circuit breaker, rental search in `TravelInventoryService.search(rental=...)`, the rental request in `agents/confirmed_trip.py`, and the "Rental discoveries" cards in `travel-inventory.tsx`.
A new worktree has none of the ignored files. Before the gate, link `backend/.venv` and `backend/catalogs` and install or link `frontend/node_modules`.
4. Missing: nothing creates the adapter outside tests; it only speaks to the local scraper; rental quotes get price basis `unknown` so they never enter the budget; the live hotel pick demands star ratings; the form cannot ask for a rental.

## Settled decisions (do not reopen)

| # | Decision | Why |
|---|---|---|
| D1 | The app uses the **hosted** server, never the local scraper. | Spec 09 §10: the app never disables robots handling, and the local server cannot search with it on. |
| D2 | Only account ids in `TRIPWISE_OPENBNB_USER_IDS` get Airbnb results. Empty means nobody. | OpenBnB terms allow personal or internal use and forbid redistributing its data as your own product without written permission. Every search also spends the owner's balance. |
| D3 | One search per plan. No listing-detail or maps calls. | Cost and scope. |
| D4 | Free credit only. No top-up without the owner's say. | USD 0 ceiling; the account is prepaid with no auto-charge. |
| D5 | Local runs only. The production profile keeps refusing live providers. | Existing guard in `api/runtime_config.py`. Public deployment is a separate decision. |

Airbnb's own terms prohibit automated access. The owner was told on 2026-12-29 and chose to proceed. This reverses the 2026-12-27 row "may Airbnb results from OpenBnB be used? Decision: no" (Task 5 records it).

## Global Constraints

- Money is integer minor units; convert currencies only with the existing `price_in_home`. No LLM computes any figure.
- Every quote keeps `needs_verification=True`, `status="verify_required"` and the source-method warning.
- Env: `TRIPWISE_GATEWAY_LIVE_ENABLED=1` and `TRIPWISE_OPENBNB_ENABLED=1` turn it on; `TRIPWISE_OPENBNB_KILL_SWITCH=1` wins.
- Allowed remote tools: `airbnb_search` in the app; `account_balance` only in scripts. Anything else is `permission_denied` before dispatch.
- Host is exactly `mcp.openbnb.ai`. No redirects on authenticated requests. `User-Agent: TripWise/1.0`. If that is blocked (HTTP 403), stop and report; never imitate another client.
- Tokens live in the OS keychain (service `tripwise-openbnb-mcp`), never in the repo, logs or traces.
- Contract changes ship with `openapi.json`, generated client, zod schemas and MSW in one PR.
- No paid call in any automated test. Live calls happen only in the four smoke tests, **10¢ hard cap in total**.

## Review Focus

1. Balance used up or token expired: the plan still finishes, on a hotel, and says why (Task 2).
2. A listing priced "before taxes" or per night only: never counted as the stay total (Task 3).
3. Two or more rooms asked: listings are shown, none is counted (Task 3).
4. The same trip re-priced or edited the same day: no second paid search (Task 2).
5. A second, non-allowed account on the same machine: zero calls to OpenBnB (Task 2).

---

### Task 1: Sign in and capture one real answer

**Files:**
- Create: `backend/gateway/travel/adapters/openbnb/hosted_oauth.py`, `hosted_transport.py`, `scripts/bootstrap_oauth.py`, `scripts/smoke_hosted.py`
- Create: `backend/gateway/travel/adapters/openbnb/fixtures/hosted_search_singapore.json` (synthetic values, real shape, `"origin": "synthetic_fixture"`)
- Modify: `normalize.py`, `contracts.py`, `fixture_transport.py` (origin), `backend/gateway/travel/product.py:125`
- Test: `backend/evals/test_openbnb_hosted_transport.py`

**Interfaces:**
- Consumes: `OpenBnBTransport.call_tool(tool_name: str, arguments: Mapping[str, Any]) -> OpenBnBToolResult`; `gondola/oauth.py` `OAuthTokens`, `KeychainTokenStore`, `KeychainClientInfoStore`; `gondola/scripts/bootstrap_oauth.py` as the pattern.
- Produces: `HostedOpenBnBTransport(token_store: TokenStore)` implementing `OpenBnBTransport`, returning `origin="openbnb_hosted_live"`; `HostedOpenBnBTransport.tool_names() -> list[str]`; `has_stored_token() -> bool`.

- [ ] **Step 1:** Subclass the two keychain stores with service names `tripwise-openbnb-mcp` and `tripwise-openbnb-mcp-client-info`. OpenBnB has no OAuth scopes (`scope=""`); do not copy Gondola's scope pinning. Write `bootstrap_oauth.py`. The owner runs it once and signs in in the browser.
- [ ] **Step 2: Write the failing tests**

```python
def test_tool_outside_allowlist_is_refused_before_any_request():
    # call_tool("maps_search_places", {}) raises TravelGatewayError "permission_denied"; fake session saw 0 calls
def test_host_other_than_mcp_openbnb_ai_is_refused():
def test_missing_token_raises_provider_unavailable_without_opening_a_browser():
def test_secret_never_appears_in_repr_or_error_text():
def test_expired_access_token_is_refreshed_and_the_new_one_saved():
    # stored expires_at in the past; fake token endpoint; the store holds the new token and expires_at
```

Gondola hit this (G3.2.2): the `mcp` SDK treats a token with no local expiry as valid and never refreshes it. Persist `expires_at` and hand it back on load.

- [ ] **Step 3:** Implement the transport. Reuse `mcp_readonly.py` helpers for endpoint allowlisting, payload size cap and error mapping.
- [ ] **Step 4: Smoke test 1 (free).** `cd backend && python -m gateway.travel.adapters.openbnb.scripts.smoke_hosted --check`
  Pass: prints the tool names (including `airbnb_search`), its input schema and the balance. **0¢.**
- [ ] **Step 5: Smoke test 2 (one search).** `... smoke_hosted --search Singapore 2027-03-17 2027-03-21 --adults 2 --save ../tmp/openbnb-hosted.json`
  Pass: at least one listing with a total for 4 nights; the balance drops by exactly $0.02. **2¢.** The raw answer stays in ignored `tmp/`; never commit it.
- [ ] **Step 6:** Compare the saved answer and schema with `OpenBnBSearchResult` and the existing `airbnb_search` argument list. Where they differ, map in the hosted transport so `parse_search_payload` is unchanged. Write the synthetic fixture in the real shape. Add `"openbnb_hosted_live"` to every `origin` Literal; regenerate the contract and frontend client and update `frontend/src/lib/api/schemas.ts:170`.
- [ ] **Step 7:** Test `test_hosted_fixture_parses_to_complete_or_labelled_quotes` passes; `make gate`; commit `feat(openbnb): hosted transport and sign-in`.

### Task 2: Turn it on for allowed accounts

**Files:**
- Modify: `backend/api/confirmed_planning.py` (`build_travel_service`, `start_confirmed_job`), `backend/api/saved_trips.py:921`, `backend/api/post_plan.py:1573`, `backend/api/runtime_config.py`
- Create: `backend/gateway/travel/adapters/openbnb/cache.py`
- Test: `backend/evals/test_openbnb_wiring.py`

**Interfaces:**
- Consumes: `HostedOpenBnBTransport`, `build_openbnb_adapter(...)`, the existing `OpenBnBCallBudget(db, calls_per_plan=1, total_ceiling=100)`. The default ceiling is 40 searches for all time; 100 equals the $2 free credit. Raise it only if the owner tops up.
- Produces: `build_travel_service(..., user_id: str | None = None)`; `openbnb_allowed(user_id: str | None, env: Mapping[str, str]) -> bool` in `openbnb/registry.py`; `CachedOpenBnBTransport(inner, db_path, now, ttl=timedelta(hours=24))`.

- [ ] **Step 1: Write the failing tests** (fake transport, call counter)

```python
def test_allowed_account_with_rental_style_searches_once():            # calls == 1
def test_other_account_and_empty_allowlist_make_no_call():             # calls == 0
def test_kill_switch_wins_over_enable_flag():                          # calls == 0
def test_hotel_style_makes_no_airbnb_call():                           # calls == 0
def test_same_search_within_24h_is_served_from_cache():                # calls == 1 after two plans
def test_no_token_or_no_balance_still_finishes_with_hotel_and_says_why():
def test_production_profile_refuses_openbnb_flag():
```

- [ ] **Step 2:** Run `pytest evals/test_openbnb_wiring.py -v`; expect FAIL.
- [ ] **Step 3:** Implement. The default builder runs only when live gateway, OpenBnB flag, no kill switch, allowed `user_id` and a stored token all hold. Keep the injected `openbnb_adapter` for replay. Pass `user_id` from all three callers. Pass `bare_dollar_currency="USD"` only if smoke test 2 showed `$` prices in US dollars. Add `openbnb` to `LIVE_PROVIDER_FLAGS`. Cache key: canonical JSON of the search arguments; a cached entry keeps its original `retrieved_at`. The hosted registry entry is `source_method="community_mcp"`, `live_data=True`.
- [ ] **Step 4:** Tests pass; `make gate`; commit `feat(openbnb): enable hosted search for allowed accounts`.

### Task 3: Count a rental in the budget

**Files:**
- Modify: `backend/gateway/travel/price_scope.py` (`hotel_price_scope`), `service.py` (rental branch uses it), `backend/agents/gateway_estimator.py` (the live hotel pick near line 570)
- Test: `backend/evals/test_openbnb_costing.py`

**Interfaces:**
- Consumes: rental `HotelQuote`s (`property_kind="vacation_rental"`, `review_score_scaled` 0–10000, `evidence.completeness`, `evidence.deep_link_url`).
- Produces: `hotel_price_scope` returns `basis="party_total", scope_verified=True` for an `openbnb` quote when `rooms == 1`, completeness is not `"partial"`, and the deep link is set; `_select_rental_candidate(quotes, spec, kb, home_ccy) -> tuple[HotelQuote | None, list[GatewayDiagnostic]]`.

Rule: minimum review score by style is budget 8000, balanced 9000, luxury 9600, with `review_count >= 3`; unrated listings are shown but not counted. Among those, take the lowest total in home currency, then the higher score, then the id. No star or neighbourhood test; add the diagnostic "Rental was searched city-wide, not in your planned neighbourhood." A rental pick beats a hotel pick only when rentals were searched.

- [ ] **Step 1: Write the failing tests**

```python
def test_cheapest_listing_meeting_the_score_floor_is_costed():
def test_before_taxes_nightly_only_and_partial_quotes_are_not_costed():
def test_two_rooms_counts_no_rental():
def test_unrated_or_two_review_listing_is_not_costed():
def test_usd_total_is_converted_with_the_kb_rate_and_line_keeps_source_currency():
def test_no_eligible_rental_falls_back_to_hotel_with_reason():
```

A quote carrying the note "Provider states the total is before taxes." is not costed, even though its completeness is `taxes_uncertain` like a quote that merely lacks a tax line.

- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement. **Step 4:** Pass, goldens unchanged, `make gate`, commit `feat(openbnb): cost an eligible rental`.

### Task 4: Let the traveller ask for it

**Files:**
- Modify: `frontend/src/lib/wizard/types.ts`, `frontend/src/lib/plan/quick-session.ts`, `frontend/src/components/product/plan/quick-form.tsx`, `travel-inventory.tsx`
- Test: `frontend/tests/plan-form.test.ts`

**Interfaces:**
- Produces: `WizardData.stay: "hotel" | "rental"` (default `"hotel"`). For `"rental"`, `quickAnswer("stay_preferences", w)` returns `{ lodging_styles: ["vacation_rental"], neighborhood_priorities: [], room_count: 1, room_needs: [], location_price_tradeoff: "no_preference" }`; for `"hotel"` it still returns `null`.

The control "Where to stay: Hotel / Airbnb (whole home)" shows only when the visitor is signed in and `NEXT_PUBLIC_RENTALS_ENABLED=1`. The result card shows the listing title, the total, "Found on Airbnb via OpenBnB. Check the price before booking." and a "View on Airbnb" link. Render fields only; compute nothing.

- [ ] **Step 1:** Failing tests `rental choice sends the vacation_rental lodging style`, `hotel choice leaves stays to the planner`, `choice is hidden when signed out or the flag is off`.
- [ ] **Step 2:** Implement. **Step 3:** `make fe-lint fe-typecheck fe-token-lint fe-contrast fe-build` and the unit tests pass; commit `feat(plan): choose an Airbnb stay`.

### Task 5: Prove it end to end and record it

**Files:**
- Modify: `backend/gateway/travel/adapters/openbnb/scripts/smoke_hosted.py` (add `--balance`), `DEVIATIONS.md`
- Create: `reports/openbnb_hosted_integration.md`

- [ ] **Step 1: Smoke test 3 (the real flow).** Start the API with `TRIPWISE_GATEWAY_LIVE_ENABLED=1 TRIPWISE_OPENBNB_ENABLED=1 make dev-api`, and the web app with `NEXT_PUBLIC_API_MODE=live NEXT_PUBLIC_RENTALS_ENABLED=1 npm run dev` in `frontend/` (without the first it serves mock data). Register a local test account, put its `id` from `GET /auth/me` in `TRIPWISE_OPENBNB_USER_IDS`, restart, then in the browser plan DEL→SIN, 17–21 March 2027, 2 adults, Airbnb.
  Pass: the budget's stay line is an Airbnb listing; its total equals the listing's total converted at the stored rate; the link opens that listing. Planning the same trip again leaves the balance unchanged. **At most 2¢** (0¢ if OpenBnB treats it as a repeat of smoke test 2).
- [ ] **Step 2: Smoke test 4 (off means off).** Plan once with `TRIPWISE_OPENBNB_KILL_SWITCH=1`, and once from a second account.
  Pass: both plans finish on a hotel, and `--balance` before and after is identical. **0¢.**
- [ ] **Step 3:** Add `DEVIATIONS.md` rows: SCOPE+ owner-requested hosted OpenBnB; reversal of the 2026-12-27 "no"; D2 and the rental scoring rule. Write the report: what works, the balance before and after, what is off.
- [ ] **Step 4:** `make gate`; commit `docs(openbnb): record hosted integration`. Do not push or merge; report back.

## Cost

| Smoke test | What it proves | Cost |
|---|---|---|
| 1 | Sign-in and tool list | 0¢ |
| 2 | One real search parses | 2¢ |
| 3 | Form to budget, then a repeat from cache | 0–2¢ |
| 4 | Kill switch and other accounts | 0¢ |

About 4¢ in total. The 10¢ cap leaves room for three retries.

## Not included

Maps tools, listing details, booking, access for other users (needs OpenBnB's written permission: contact@openbnb.ai), production deployment, and the signed-out plan flow.

## Kickoff prompt

```
Implement the plan in the TripPlanner repo. The plan file is not committed, so read it here:
/Users/himanshu_jain/TripPlanner/.worktrees/journey-openings/docs/superpowers/plans/2026-12-29-openbnb-hosted-integration.md
Setup: create a new worktree and branch feat/openbnb-hosted from commit fb96e48 (local branch
landing/journey-openings, not origin). Copy the plan file into that worktree and commit it there
first. Read CLAUDE.md, docs/DEVELOPMENT_WORKFLOW.md and the plan's "Start here" section.
Skills: superpowers:using-git-worktrees, superpowers:executing-plans, superpowers:test-driven-development,
superpowers:systematic-debugging, superpowers:verification-before-completion, superpowers:requesting-code-review.
Hard rules: no paid call outside the four smoke tests; 10 cents total; never print or commit a token or
a raw provider answer; the app never disables robots handling; no golden number changes; ask me before
the browser sign-in in Task 1.
Done: all four smoke tests pass, make gate and the frontend checks pass, the report is written.
Do not push or merge. Report back with what works, the balance spent, and what is still off.
```
