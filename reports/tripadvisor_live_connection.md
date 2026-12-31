# Tripadvisor Live Connection Report

**Date:** 2026-12-31
**Branch:** `feat/tripadvisor-live` (local commits only; not pushed, no PR, not merged)
**Base:** `origin/feat/real-prices-only` (`2b70980`)
**Execution mode:** Offline-verified end to end + 1 agentic live check (403, 0 billed) + 1 standard catalog live check (200, 1 billed). Live `/allowlist`, `/locations/{id}`, and end-to-end button press are paused pending owner confirmation.

## 1. What a traveler can now do

When `TRIPWISE_TRIPADVISOR_LIVE_ENABLED=1` and a traveler is signed in, each place in their planned itinerary shows a **Tripadvisor rating** button that fetches its current rating, review count, and Tripadvisor link on demand (`POST /places/tripadvisor`). Results appear under a separate "From Tripadvisor" label with the read time, keep only the numeric Location ID in a local cache, and are never saved with the trip or sent to any AI model.

## 2. Live requests sent (no Tripadvisor content recorded)

| # | Route | Purpose | Result | Latency | Ledger change |
|---|---|---|---|---|---|
| 1 (initial plan) | `POST /api/recommendations/search?version=1` | Check whether Discover key allows agentic search (`sg-gardens-by-the-bay`, 300 m, `limit=3`) | **HTTP 403** (`permission_denied`) | 531 ms | `0 -> 0` (released; 4xx unbilled) |
| 1 (change of route) | `GET /api/catalog/locations/search?version=1&size=1` | Resolve `sg-gardens-by-the-bay` (`Singapore`, `SG`) | **HTTP 200**, 1 result; `matched: False` because parser had not unwrapped `data[].location` (fixed offline afterward) | 322 ms | `0 -> 1` (remaining `899 / 900`) |

- Because the first catalog check returned `matched: False`, `/allowlist` and `/locations/{id}` were not called, and a false `no_match` row for `sg-gardens-by-the-bay` was written in `~/.tripwise/tripadvisor-location-ids.sqlite`.
- Owner checked the Tripadvisor dashboard after both runs and reported no usage metrics shown yet.
- API key was never printed, opened, or sourced as a whole `.env` file during the standard-endpoints run (loaded with the single-key `sed` command from the plan).

## 3. Budget status

- **Updated plan budget:** 4 new lookups maximum
- **Used:** **1 of 4** (`consumed: 1`, `reserved: 0`, `remaining: 899` in `~/.tripwise/tripadvisor-entities.sqlite`)
- **Remaining:** **3 of 4** (paused before spending them: 2 needed to verify catalog unwrap → `APPEND` → `/locations/{id}`, 1 needed for the final live button press)

## 4. Verification checks

| Check | Result | Notes |
|---|---|---|
| Backend `pytest -q` | **fail** on initial full run, then **pass** on targeted reruns | 3 failures in the full run: (1) `test_place_boundary.py` flagged `httpx` in `gateway/places/` -> fixed cleanly by moving `httpx` to `backend/gateway/tripadvisor_http.py` behind a protocol (`cd6b197`), test untouched; (2) `test_redteam_phase3_accounts_api.py` flagged `TripadvisorRatingRequest` not subclassing `WholeNumbers` -> fixed (`cd6b197`); (3) `test_a3_card_products.py` failed early during the full run because the worktree DB was unseeded at that point, and passed on immediate rerun. Full suite was not re-run a second time to save runtime. |
| `mypy --strict core/ accounts/ planning/ agents/ api/ gateway/` | **pass** | 0 issues |
| `mypy --strict ingestion/` | **pass** | 0 issues |
| `mypy --strict welcome/` | **pass** | 0 issues |
| `ruff check accounts/ planning/ agents/ gateway/ evals/ ingestion/ welcome/ scripts/live_sources.py scripts/check_tripadvisor_live.py scripts/check_tripadvisor_rating_live.py` | **pass** | 0 issues |
| `ruff check core/ api/` | **pass** | Exact 5 pre-existing baseline findings (`B008` in `api/auth.py` and `api/main.py`); 0 new |
| `scripts/check-contract-drift.sh` | **pass** | `CONTRACT_DRIFT_OK` (re-verified after `cd6b197`) |
| `frontend npx tsc --noEmit` | **pass** | 0 errors |
| `frontend npx vitest run` | **pass** | All test files green |
| `frontend npm run lint` | **pass** | 0 errors (15 pre-existing warnings) |
| `frontend node scripts/token-lint.mjs` | **pass** | 0 violations across 15 rules |
| `frontend npm run build` | **pass** | Built cleanly after APFS CoW copy of `node_modules` (Turbopack rejects symlinked `node_modules` outside project root) |
| `frontend node scripts/no-dead-classes.mjs` | **pass** | 0 dead classes |
| `frontend npx playwright test --config=e2e/playwright.config.ts f3-results i6-itinerary i6-a11y` | **pass** | Rewritten `frontend/design/refs/` images restored |
| `diff -u CLAUDE.md AGENTS.md` | **pass** | Identical |

## 5. Differences between Tripadvisor docs and the real API

1. **Agentic search (`POST /api/recommendations/search?version=1`):**
   - Official v1 docs specify `geo.id`, not `geo.geo_id` (corrected in `frontend/TripAdvisorAPI.md`).
   - Self-service Discover keys return **HTTP 403** (`permission_denied`).
2. **Catalog search (`GET /api/catalog/locations/search?version=1&size=1`):**
   - Docs summary pages show flat `data[]` items with `names: {name, localized_name}`, scalar `overall_rating`, and `urls.web`.
   - The real `?version=1` response wraps each entry under **`data[].location`**, with:
     - `names`: array of `{language: str, primary: bool, value: str}`
     - `overall_rating`: `{count: int, icon_url: str, rating: float}`
     - `urls`: `{official: str, tripadvisor: {main: str, photos: str, questions_answers: str, write_review: str}}`
     - `addresses`: array of `{city, country_code, country_name, formatted, language, postal_code, street_address, street_address2}`
   - Unwrap fix added in `locations_transport.py` (`f638aa5`) with regression test matching the exact real wrapped shape.

## 6. Not done or not certain

- Live `POST /api/allowlist?version=1` (`APPEND` only) and live `GET /api/locations/{id}?version=1` have not been sent yet (waiting for owner go-ahead on the remaining 3 lookups).
- The final live press of the **Tripadvisor rating** button on a planned trip has not been run yet.
- The false `no_match` row for `sg-gardens-by-the-bay` in `~/.tripwise/tripadvisor-location-ids.sqlite` should be cleared right before retrying the catalog check once approved.
- Display/brand-guideline gap: the UI uses text attribution only ("From Tripadvisor · read at ...") with no Tripadvisor logo, no review quotes, and no photo/write-review links.
- Tripadvisor's dashboard still showed no usage metrics when checked by the owner; billing lag vs. dashboard view location is unverified.
- No live code review skill (`ecc:security-review`) was available in this environment.
