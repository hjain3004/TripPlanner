# Hosted OpenBnB Integration Report

Branch: `feat/openbnb-hosted` (branched from `landing/journey-openings` at `fb96e48`).
Scope: local, allowlisted personal use only. Ongoing live traffic remains disabled by default, and the production runtime profile continues to refuse `TRIPWISE_OPENBNB_ENABLED=1`.

## What works now

- A signed-in traveler whose account id is listed in `TRIPWISE_OPENBNB_USER_IDS` (with `TRIPWISE_GATEWAY_LIVE_ENABLED=1`, `TRIPWISE_OPENBNB_ENABLED=1`, no kill switch, an OS keychain token in `tripwise-openbnb-mcp`, and `NEXT_PUBLIC_RENTALS_ENABLED=1`) can choose **Airbnb (whole home)** on Step 3 of `/plan`.
- `api/confirmed_planning.py::build_travel_service` wires `HostedOpenBnBTransport` (`https://mcp.openbnb.ai/mcp`, Streamable HTTP + OAuth, no custom `User-Agent`, `follow_redirects=False`, host-validated OAuth requests, `airbnb_search` only) behind `OpenBnBCallBudget(calls_per_plan=1, total_ceiling=100)`.
- Eligible single-unit (`rooms == 1`) rental quotes with a validated Airbnb listing URL, non-partial completeness, no before-tax disclaimer, and qualifying review score/count (`review_count >= 3`; style floor budget `8000`, balanced `9000`, luxury `9600`) enter the deterministic budget converted via the stored KB FX rate (`price_in_home`), while keeping `status="verify_required"`, `needs_verification=True`, the source-method notice (`"Found on Airbnb via OpenBnB. Check the price before booking."`), and a `"View on Airbnb"` deep link.
- Multi-room requests (`rooms >= 2`), missing tokens, kill switch (`TRIPWISE_OPENBNB_KILL_SWITCH=1`), non-allowed accounts, empty allowlists, or zero qualifying listings refuse/skip OpenBnB cleanly and complete the plan on a hotel fallback.
- Post-plan provider-invalidating updates (`agents/post_plan_execution.py::refresh_provider_inventory` and `api/post_plan.py`) pass `build_rental_inventory_request` when `"hotel"` is refreshed (preserving retained rental discoveries on flight-only refreshes) and scope each accepted update's budget to `f"{session_id}:cp4:{proposal_id}"` so consecutive updates keep Airbnb while retries of the same update reuse the same per-update budget slot (within the `total_ceiling=100` lifetime limit).
- When flags are off, neither `hosted_oauth.py` nor `hosted_transport.py` is imported into `sys.modules`.

## Smoke tests & balance spent

Starting balance: **USD 2.00**. Final balance: **USD 1.98**. Total spent: **USD 0.02 (2¢)** across all four smoke tests (budget cap: 10¢). No raw provider responses or tokens were printed or committed.

| Smoke test | What ran | Observed result | Spend | Balance after |
|---|---|---|---:|---:|
| 1 — Free discovery (`--check`) | Live `tools/list` + `account_balance` without custom `User-Agent` | Succeeded (no HTTP 403); discovered `airbnb_search` (with `roomTypes`, `location`, `checkin`, `checkout`, `adults`) and `account_balance` | 0¢ | USD 1.98 |
| 2 — One real search | Authorized live search: Singapore, `2027-03-17` to `2027-03-21`, 2 adults, entire home | 18 raw listings; offline replay yielded 16 dated quotes with validated Airbnb links (all `taxes_uncertain`) and 2 excluded price-reconciliation mismatches | 2¢ | USD 1.98 |
| 3 — Real browser flow + repeat | Live local API (`total_ceiling=4`) + live Next.js `/plan`; allowed account planned DEL→SIN `2027-03-17`..`2027-03-21`, 2 adults, Airbnb, twice in sequence | Run 1 (`d8f0626939ad429e9b85625cb68d10f3`) and Run 2 (`5318e601906643b7a582abb61862d929`) both costed the same validated Airbnb listing (`$701.90` USD exact reconciled itemization) at `₹60,714.35` (`701.90 × 86.50` stored KB rate), rendered the OpenBnB notice and `View on Airbnb` link (`https://www.airbnb.com/rooms/<id>`); call ledger recorded 1 call per plan (2 total) and OpenBnB's 24h free repeat kept balance unchanged | 0¢ | USD 1.98 |
| 4 — Off means off | Same trip planned under `TRIPWISE_OPENBNB_KILL_SWITCH=1` (`06aad7656454481680be90742fb677a2`), then without kill switch from a second non-allowed account (`2a3bc85f4a4e492a89d2804505aa3df7`) | Both finished on sample hotel `Marina Bay Harbourview` (`₹64,000.00`), zero Airbnb links or OpenBnB attribution, zero new rows in `openbnb-calls.sqlite`, identical `--balance` before and after | 0¢ | USD 1.98 |

After Smoke Tests 3 and 4 completed, `total_ceiling` in `backend/api/confirmed_planning.py` was raised from `4` to `100` (matching the USD 2.00 prepaid free credit at USD 0.02/search) and verified by unit test.

## Verification

- **Backend unit/eval suite:** Full suite (`TRIPWISE_REQUIRE_REGIONAL_CATALOGS=1 .venv/bin/pytest -q`) passed after seeding `core/tripwise.sqlite`; focused OpenBnB + G3b boundaries suite, `mypy --strict`, `ruff check`, golden diff check, and `scripts/check-contract-drift.sh` passed before the final clean-tree commit (`make gate` is executed on the resulting clean commit).
- **Frontend checks:** `make fe-lint fe-typecheck fe-token-lint fe-contrast fe-build` and full Vitest suite (36 files, 488 tests) passed.
- **Boundary checks (`test_g3b_boundaries.py`):** Exact equality allowlists enforced (`api/confirmed_planning.py` for production import; `hosted_oauth.py` and `hosted_transport.py` for `httpx2` and `mcp` alongside existing `mcp_client.py`); flags-off lazy-load check added; robots, evasion-word, SQLite, and file-writing checks remain unchanged.

## What is still off / known limits

1. **Live OAuth refresh not yet exercised:** Token expiry restoration and host-restricted refresh requests are verified offline (`test_openbnb_hosted_oauth.py`), but the live keychain token remained valid during all smoke tests, so a live `refresh_token` rotation has not yet occurred.
2. **Listing titles from hosted search:** OpenBnB's hosted `airbnb_search` returns room/bed summary text (e.g., `1 bedroom, 1 queen bed, 1 bathroom`) in `structuredContent.primaryLine` rather than a marketing property title, so the stay line and card display that summary.
3. **Taxes remain uncertain:** All 16 accepted live Singapore quotes lacked an itemized taxes line (`taxes_uncertain`), and 2 of 18 raw listings were excluded because displayed and itemized prices did not reconcile; every listing stays `verify_required`.
4. **Single-unit stays only:** Multi-room (`rooms >= 2`) rental searches are refused before dispatch and fall back to hotels because OpenBnB exposes no unit-count filter.
5. **Silent fallback messaging in Smoke 4 UI:** When OpenBnB is disabled by the kill switch or skipped for a non-allowed account, the finished page shows standard sample-hotel notices rather than a dedicated banner stating why Airbnb was skipped.
6. **Pre-existing local dev noise:** Local browser smoke runs logged `404`s for git-ignored `/journey/scenes/*.webp` assets and an initial `409 Conflict` on `GET /planning/sessions/.../workspace` before workspace initialization; both are outside OpenBnB scope.
7. **Out of scope:** Maps tools, listing-detail lookups, booking, non-allowlisted user access (requires OpenBnB's written permission via `contact@openbnb.ai`), production deployment, and the signed-out plan flow.
