# Wire `/advisor/deals` and Concierge `find_deals` Integration

- **Branch:** `codex/wire-advisor-deals-endpoint`
- **Base:** `origin/main` (`f0aa1ec`)
- **Execution Mode:** FastAPI router (`POST /advisor/deals`), 3-step Concierge (`find_deals` intent), and CLI (`scripts/ask_tripwise.py`) wired directly into `core.awards.deal_finder.find_best_point_deals` against opt-in read-only `structured_cards_bank.sqlite3` (`TRIPWISE_CARD_BANK_PATH`) or fallback reference catalog (`load_loyalty_overlay_kb`). Live gateway cash/award benchmarks (`Kiwi` + `<=60d` `Seats.aero`) are opt-in and fail-soft (`use_live_benchmarks=True` + `TRIPWISE_GATEWAY_LIVE_ENABLED=1`); default remains 100% offline/deterministic. Zero LLM money math.

## Working Capability Delivered

1. **`POST /advisor/deals` (`backend/api/advisor.py`)**
   - Accepts `AdvisorDealsRequest` (`origin_or_region`, `destination_or_region`, `cabin`, `travel_date`, `wallet_balances`, `baseline_valuations_micro`, `home_currency`, `cash_benchmark_minor`, `max_source_points_budget`, `include_buy_points`, `max_results`, `use_live_benchmarks`, optional `booking_date`, `user_home_country`).
   - Calls `find_best_point_deals(...)` against `load_advisor_kb_context()` and returns `{card_bank_active, deal_result, live_benchmarks_used, provenance_warnings}`, preserving every deal's `verification_url` deep link and `VERIFY (blocking):` Step 1.
   - When `use_live_benchmarks=True` and `TRIPWISE_GATEWAY_LIVE_ENABLED=1`, pulls optional `Kiwi` cash fare benchmarks and `<=60d` `Seats.aero` cached award observations via `gateway.travel.live_orchestrator.fetch_gateway_inventory_sync` (failing soft on offline/provider errors or `>60d` horizon).

2. **`find_deals` Concierge & CLI Wiring (`backend/agents/concierge.py`, `backend/scripts/ask_tripwise.py`)**
   - Extended `ConciergeIntentKind` and `ConciergeIntent` with `"find_deals"`, multi-card balance extraction (`80k Chase and 100k HDFC Infinia`), multi-origin/region expansion (`INDIA` / `US` -> `EUROPE`, `USA` -> `JAPAN`), and ranked summary rendering with 1-click verification URLs and `VERIFY (blocking):` steps verified by `verify_numeric_groundedness`.
   - Kept all existing Scenarios 1–7 routing intact.

3. **Contract Sync & Verification**
   - Regenerated `contract/openapi.json`, `frontend/src/lib/api/generated/`, exports in `frontend/src/lib/api/index.ts`, and MSW handlers in `frontend/src/mocks/handlers.ts` without modifying frontend UI components.
   - Added end-to-end tests in `backend/evals/test_advisor_api_and_concierge.py` covering `POST /advisor/deals` (USA->EUROPE 5k transfer bonus, INDIA->EUROPE HDFC Infinia -> Finnair -> Avios 2-hop bridge, USA->DOH Qsuites buy-points promo, multi-currency pooling), `POST /advisor/ask` (`find_deals` natural-language routing + groundedness), and offline/mock-enabled `use_live_benchmarks` behavior (zero `pytest.mark.skipif`).

## Remaining Limitations

- All award charts, operational rules, buy-points promos, and card-bank transfer edges carry `UNVERIFIED` / `needs_verification=True` provenance; live seat availability and taxes/fees must be verified at the returned `verification_url` before moving points.
- Live gateway benchmark tests exercise injected mock adapters (`GatewayProviderFactories`) and disabled offline fail-soft; external live Kiwi/Seats.aero network calls were not invoked in automated tests.
