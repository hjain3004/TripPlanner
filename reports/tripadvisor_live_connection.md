# Tripadvisor Live Connection Report

**Date:** 2026-12-31
**Branch:** `feat/tripadvisor-live` (local commits only; not pushed, no PR, not merged)
**Base:** `origin/feat/real-prices-only` (`2b70980`)
**Execution mode:** Offline-verified end to end + 1 agentic live check (403, 0 billed) + 2 standard catalog live checks (200, 1 billed each; total **2** used, **898** left).

## 1. What a traveler can now do

When `TRIPWISE_TRIPADVISOR_LIVE_ENABLED=1` and a traveler is signed in, each place in their planned itinerary shows a **Tripadvisor rating** button that fetches its current rating, review count, and Tripadvisor link on demand (`POST /places/tripadvisor`). Results appear under a separate "From Tripadvisor" label with the read time, keep only the numeric Location ID (and `allowlist_done` flag) in a local cache, and are never saved with the trip or sent to any AI model.

## 2. Live requests sent (no Tripadvisor content recorded)

| # | Route | Purpose | Result | Latency | Ledger change |
|---|---|---|---|---|---|
| 1 (initial plan) | `POST /api/recommendations/search?version=1` | Check whether Discover key allows agentic search (`sg-gardens-by-the-bay`, 300 m, `limit=3`) | **HTTP 403** (`permission_denied`) | 531 ms | `0 -> 0` (released; 4xx unbilled) |
| 1 (change of route) | `GET /api/catalog/locations/search?version=1&size=1` | Resolve `sg-gardens-by-the-bay` (`Singapore`, `SG`) | **HTTP 200**, 1 result; `matched: False` because parser had not unwrapped `data[].location` | 322 ms | `0 -> 1` (`899` left) |
| 2 (change of route) | `GET /api/catalog/locations/search?version=1&size=1` | Retry after unwrapping `data[].location` (false `no_match` row cleared first) | **HTTP 200**, 1 result; `matched: False` under 300 m / previous matcher | 323 ms | `1 -> 2` (`898` left) |

- `/allowlist` and `/locations/{id}` have not been called yet.
- Owner checked the Tripadvisor dashboard after the earlier runs and reported no usage metrics shown yet.
- API key was never printed, opened, or sourced as a whole `.env` file during the standard-endpoints runs (loaded with the single-key `sed` command from the plan).

## 3. Budget status

- **Updated plan budget:** 4 new lookups maximum
- **Used:** **2 of 4** (`consumed: 2`, `reserved: 0`, `remaining: 898` in `~/.tripwise/tripadvisor-entities.sqlite`)
- **Remaining:** **2 of 4**

## 4. Review fixes completed offline (TDD)

1. Strict normalized name equality (removed substring matching): ignores case, accents, punctuation, leading `"the"`, city name, and country name; rejects mismatched country code when returned.
2. Distance ceiling: keeps 300 m, allowing up to 2 km only when names are strictly equal and our own catalog/KB has no other place with that normalized name in that city.
3. Allowlist persistence: added `allowlist_done` column (migrating existing DB rows cleanly with default `0`). Transient failures on `APPEND` leave `allowlist_done=0` so later presses retry `APPEND` before details; 403/404 still mark done and carry on to details.
4. Shared locking: per-`place_id` locks are shared at module level across transport instances using the same ID store path (tested with two separate transports).
5. Check script safety: `scripts/check_tripadvisor_rating_live.py` never writes `no_match` rows.
6. Mock handler: removed made-up `4.2` rating / `123` reviews from `frontend/src/mocks/handlers.ts`; returns `not_found` by default.
7. Browser tests: added `frontend/e2e/tripadvisor-rating.spec.ts` covering `found`, `not_found`, `unavailable`, and `signed out` on desktop (1440 px) and phone (390 px), with test values confined to the test file.

## 5. Verification checks

| Check | Result | Notes |
|---|---|---|
| Backend `pytest` shard `0-m` | **pass** | Clean after freeing disk space (0 failures; seeded worktree KB first) |
| Backend `pytest` shard `n-z` | **pass** | 0 failures |
| `mypy --strict core/ accounts/ planning/ agents/ api/ gateway/` | **pass** | 0 issues |
| `mypy --strict ingestion/` | **pass** | 0 issues |
| `mypy --strict welcome/` | **pass** | 0 issues |
| `ruff check accounts/ planning/ agents/ gateway/ evals/ ingestion/ welcome/ scripts/live_sources.py scripts/check_tripadvisor_live.py scripts/check_tripadvisor_rating_live.py` | **pass** | 0 issues |
| `ruff check core/ api/` | **pass** | Exact 5 pre-existing `B008` baseline findings in `api/auth.py` and `api/main.py`; 0 new |
| `scripts/check-contract-drift.sh` | **pass** | `CONTRACT_DRIFT_OK` |
| `diff -u CLAUDE.md AGENTS.md` | **pass** | Identical |
| `frontend npx tsc --noEmit` | **pass** | 0 errors |
| `frontend npx vitest run` | **pass** | All test files green |
| `frontend npm run lint` | **pass** | 0 errors (15 pre-existing warnings) |
| `frontend node scripts/token-lint.mjs` | **pass** | 0 violations across 15 rules |
| `frontend npm run build` | **pass** | Built cleanly |
| `frontend node scripts/no-dead-classes.mjs` | **pass** | 0 dead classes |
| Playwright `tripadvisor-rating.spec.ts` (`chromium` + `mobile`) | **pass** | `found`, `not_found`, `unavailable`, and `signed out` verified at 1440 px and 390 px |
| Playwright `f3-results i6-itinerary i6-a11y` | **52 passed, 12 skipped** | Hit `ENOSPC` writing `test-results/.last-run.json` after tests finished; `frontend/design/refs/` restored |

## 6. Differences between Tripadvisor docs and the real API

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

## 7. Not done or not certain

- Live `POST /api/allowlist?version=1` (`APPEND` only), live `GET /api/locations/{id}?version=1`, and the final live button press remain unverified until the diagnostic check succeeds.
- Display/brand-guideline gap: the UI uses text attribution only ("From Tripadvisor · read at ...") with no Tripadvisor logo, no review quotes, and no photo/write-review links.
- Tripadvisor's dashboard still showed no usage metrics when last checked by the owner.
