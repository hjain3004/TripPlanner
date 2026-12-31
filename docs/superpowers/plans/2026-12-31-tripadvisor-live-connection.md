# Tripadvisor live connection (agentic search)

Written 2026-12-31 for the agent who builds it. It stands on its own. It replaces every older
Tripadvisor plan in this folder; where they disagree, follow this one.

## Goal

A signed-in traveler looking at a planned trip can:

1. **Search:** type something like "quiet vegetarian lunch" for a city in the trip, press Search, and see
   up to 5 real places from Tripadvisor with rating, review count, review quotes and links.
2. **Look up a place:** press "Tripadvisor rating" on a place in the plan and see its real rating, review
   count and link, or a plain "We couldn't find this place on Tripadvisor".

Each press costs exactly one lookup. Nothing is made up, and nothing from Tripadvisor is saved.

## The lookup budget comes first

The owner has **1,000 free lookups for the life of the account**. After that each one costs money.

- **You may send at most 3 live requests in this whole task**, and only at the points named below.
- No automatic retry, no request on page load, hover or typing, no background request, and no live request
  from any test, ever.
- Before each live request, say in your notes what it will prove. If a request fails, work out why offline
  before you use another.
- When the 3 are used, stop and ask the owner. Do not decide by yourself to send more.

## Setup

1. Work in your own worktree. Never edit the main checkout: it holds the owner's unsaved work.
   - Run `gh pr view 108 --json state` and `git fetch origin`.
   - If PR 108 is merged, start from `origin/main`. Otherwise start from `origin/feat/real-prices-only`,
     because you need its files.
   - `git worktree add .worktrees/tripadvisor-live -b feat/tripadvisor-live <that base>`
2. Copy this file into the same folder in your worktree and commit it first.
3. Python is `/Users/himanshu_jain/TripPlanner/backend/.venv/bin/python`, called `$PY` below. The worktree
   has no `.venv`.
4. The disk is nearly full. Run `df -h /System/Volumes/Data` before `npm ci` in `frontend/`. With less than
   3 GB free, stop and tell the owner. Delete only files you created.

## Read first, in this order

1. `CLAUDE.md`, above all "Real numbers only" and the five non-negotiables
2. `docs/DEVELOPMENT_WORKFLOW.md` and the last 15 rows of `DEVIATIONS.md`
3. The official pages. They win over the owner's summary in `frontend/TripAdvisorAPI.md`:
   - https://docs.terra.tripadvisor.com/reference/recommendationssearch-1
   - https://docs.terra.tripadvisor.com/docs/usage-based-pricing
   - https://docs.terra.tripadvisor.com/docs/api-access-and-limits
   - https://docs.terra.tripadvisor.com/docs/caching-policy
   - https://docs.terra.tripadvisor.com/docs/linking-policy
   - https://docs.terra.tripadvisor.com/docs/display-requirements.md
   - https://docs.terra.tripadvisor.com/docs/api-master-terms
4. All of `backend/gateway/places/adapters/tripadvisor/`, and `backend/evals/test_tripadvisor_adapter.py`
5. `backend/api/main.py` (`/places/search`), `backend/api/access.py`, `backend/api/limits.py`,
   `backend/api/runtime_config.py`, `backend/scripts/live_sources.py`
6. `docs/specs/12*` section 8, on changing the API contract

## Skills to use, if your tool has them

- superpowers:using-git-worktrees
- superpowers:test-driven-development
- superpowers:systematic-debugging
- superpowers:verification-before-completion
- andrej-karpathy-skills:karpathy-guidelines
- ecc:security-review, before the final commit

If you don't have a skill, say so and carry on.

## What the official pages say (read 2026-12-31; check them again)

- `POST https://terra.tripadvisor.com/api/recommendations/search?version=1`, key in the `X-API-Key` header.
- Body: `query` (required), `geo` (required), `top_level_categories`, `limit` (default 5),
  `exclude_location_ids`, `response_preference` (`quality` or `speed`). An unknown field gives a 400.
- `geo` takes `search_area` (`centroid_latitude`, `centroid_longitude`, `search_radius_meters`), or `id`, or
  `name`. The owner's summary says `geo_id`; the official page says `id`.
- **Each call is billed as one entity, whatever `limit` is.** Failed calls (4xx, 5xx) are not billed.
- Each result is a `location` or an `experience`, with `review_sources` (`id`, `snippet`). A location has
  `names`, `coordinates`, `traveler_ratings.overall` (`rating`, `count`), `urls.tripadvisor.main`,
  `opening_hours`, `status` and more. No link is documented for an `experience`.

**Not settled by the pages, so step 1 must find out:**

- Whether a self-service Discover key may use this search at all. If not, the answer is a 403.
- Whether these calls use the 1,000 free lookups or a separate allowance. Treat each as one of the 1,000.

## What exists in the code, and its traps

- `LiveTripadvisorMcpTransport` is a locked shell with no client behind it. Leave it alone. Build a REST
  transport beside it.
- `TripadvisorEntityLedger` allows 900 lookups for life. Keep that number and its reserve, reconcile and
  release steps.
- `TripadvisorTerraAdapter.search_places` can plug into `/places/search`. **Do not connect it there.** The
  site calls that route while the person types, and what they pick is saved with the trip.

## Step 1. Connection, limit and one real request

Build this offline, with tests, before anything else.

**Transport:** `backend/gateway/places/adapters/tripadvisor/recommendations_transport.py`

- `httpx`, already in the project. No new dependency.
- Host and path fixed in code, HTTPS only, no redirects, 512 KB response limit, no retry. Time limit 20
  seconds; change it only if the first request shows a need.
- The key goes only in the `X-API-Key` header: never in a URL, log, error, test or commit. Reuse
  `redact_secret`.
- Turn 400, 401, 403, 404, 429 and 5xx into the existing `PlaceGatewayError` codes. Accept unknown extra
  response fields. A missing field is missing, never 0.

**Switches:** it runs only when `TRIPWISE_TRIPADVISOR_LIVE_ENABLED=1`, `TRIPWISE_TRIPADVISOR_API_KEY` is set
and `TRIPWISE_TRIPADVISOR_KILL_SWITCH` is off. Add it to `LIVE_PROVIDER_FLAGS`, to `LIVE_SOURCES` in the
Makefile, to `scripts/live_sources.py`, to both `.env.example` files, and to the tests that list the live
sources. Production must keep refusing it.

**Limit:** use the ledger with `is_billable=True`, in one file shared by every checkout on this computer:
`~/.tripwise/tripadvisor-entities.sqlite`, or inside `TRIPWISE_DATA_DIR` when that is set. Tests use a
temporary folder. Reserve 1 before each call.

- An answer of 200 uses 1. A 4xx or 5xx answer uses 0.
- A timeout, a cut connection or an unreadable 200 uses 1, because it may have been billed.

**Live request 1.** The key is in `/Users/himanshu_jain/TripPlanner/backend/.env`. Never open, print or copy
that file. Load it in the same command that runs your check script:

    ( set -a; . /Users/himanshu_jain/TripPlanner/backend/.env; set +a; TRIPWISE_TRIPADVISOR_LIVE_ENABLED=1 $PY -m scripts.<your check> )

Look up one well-known Singapore place from our own catalog, using its coordinates and `limit` 3. Print only:
the status code, field names and types, how many results came back, whether one matched, and the time taken.
Print no names, ratings or review text.

**Then stop and report to the owner.** Ask the owner to open the Tripadvisor dashboard and read how much usage
went up. Carry on only when the owner replies.

- 403: this key can't use the search. Stop. Do not switch to another endpoint by yourself.
- Usage rose by more than 1: stop. The limit has to change first.
- Key missing or refused: stop. Do not work around it.

## Step 2. API route: `POST /places/tripadvisor`

- The body is one of two shapes, never both:
  - `destination` + `query` (3 to 200 characters)
  - `destination` + `place_id`. The server finds the name and coordinates in our own catalog or knowledge
    base. An unknown id gets a 404 and sends nothing.
- Needs sign-in and the same CSRF check as other signed-in POST routes. Add a policy in `api/limits.py`, and
  allow each user 10 requests a day.
- Refuse a query that contains an email address or a phone number, because the terms forbid personal data.
  Send nothing else about the person: no name, trip, dates, cards or budget.
- For a search, `geo` is the center of the trip's city with a sensible radius, and `limit` is 5. For a place,
  `geo` is the place's own point with a 300 m radius, `query` is its name, and `limit` is 3.
- For a place, accept a result only if it is within 300 m AND the names match after ignoring case, accents and
  punctuation (equal, or one contains the other). If two fit equally well, answer `not_found`.
- Refuse the second of two identical requests from the same user while the first is still running, so a double
  press costs one lookup.
- Answer with `Cache-Control: no-store`: `status` (`found`, `not_found`, `unavailable`), `read_at`, and
  `results` in Tripadvisor's own order. For `unavailable`, give a plain reason: switched off, limit reached,
  busy, or not reachable.
- Pass on only links that are https on tripadvisor.com or a subdomain of it. Leave out a result with no such
  link, because the terms require one.
- Add `tripadvisor_available` to `GET /planning/options`, so the site can hide the feature when it is off.

## Step 3. Site

- A "Tripadvisor" search box on the results page, and a "Tripadvisor rating" button on each place in the
  itinerary (start at `frontend/src/components/product/itinerary-timeline.tsx`). Show both only when
  `tripadvisor_available` is true and the person is signed in.
- The box sends only when the person presses Search or Enter, never while they type. Disable the button while
  a request runs.
- Show results in a section of their own, under "From Tripadvisor", with the time they were read. Keep
  Tripadvisor's order. Do not mix them with our places.
- Follow the linking and display pages: the place name and the review count link to its Tripadvisor page, and
  a review quote links to its source. Show each review quote exactly as it came.
- There is no "add to trip" button in this version, because that would save Tripadvisor's content.
- Keep results only in the component's memory. Never localStorage or sessionStorage.
- Text credit only, no logo. Report anything the display rules require that this lacks.
- The site calculates nothing. Use the existing design tokens and components. It must work by keyboard and at
  390 px wide.

## Step 4. API contract

Update `contract/openapi.json`, the generated client (`npm run gen:api`), the mock handlers and the UI
together, in one commit.

## Step 5. Live requests 2 and 3

Only after every offline check passes. With a local test account and a real planned trip, use one request for
the search box and one for the place button. Confirm that both show correctly and that the ledger went up by
exactly 2. Take no screenshots of the results.

## Hard rules

- Tripadvisor content is never stored: not in the database, saved trips, traces, logs, tests, screenshots or
  your report. Only the numeric Location ID may be kept.
- Tripadvisor content is never sent to an AI model. The terms forbid it for anything travelers use.
- It never changes the budget, the card choice or the order of our places.
- Do not change frozen money logic, golden test values or anything in `docs/specs/`.
- Do not weaken or delete a test to make it pass.
- Tests use real places from our own catalog, with rating and review values that are clearly test values.
  Real ones can't be saved; explain this in `DEVIATIONS.md`.
- `CLAUDE.md` and `AGENTS.md` stay identical.

## Tests that must exist

- With any switch off, no request is sent.
- The key never appears in an error, a log or a URL.
- 400, 401, 403, 404, 429, 500, a timeout, a redirect, an oversized answer and broken JSON are all handled,
  and each uses the right number of lookups.
- The limit survives a restart, is shared by two processes, and blocks the call that would pass 900.
- Wrong place, too far away, and two equal matches all give `not_found`.
- Signed out, unknown `place_id`, a query with an email address, and the 11th request of the day send nothing.
- Two quick presses send one request, and typing sends none.
- A saved trip contains no Tripadvisor content.

## Done when these all pass

From `backend/`:

    $PY -m pytest -q
    $PY -m mypy --strict core/ accounts/ planning/ agents/ api/ gateway/
    $PY -m mypy --strict ingestion/
    $PY -m mypy --strict welcome/
    $PY -m ruff check accounts/ planning/ agents/ gateway/ evals/ ingestion/ welcome/ scripts/live_sources.py
    $PY -m ruff check core/ api/        # 5 older findings exist; add none

From the repo root:

    PY=/Users/himanshu_jain/TripPlanner/backend/.venv/bin/python scripts/check-contract-drift.sh

From `frontend/`:

    npx tsc --noEmit
    npx vitest run
    npm run lint
    node scripts/token-lint.mjs
    npm run build
    node scripts/no-dead-classes.mjs
    npx playwright test --config=e2e/playwright.config.ts f3-results i6-itinerary i6-a11y

The browser tests rewrite pictures in `design/refs`. Restore any you did not mean to change.

Also add rows to `DEVIATIONS.md` (this is a `SCOPE+`), update the Tripadvisor row in `docs/CURRENT_STATE.md`,
correct what is out of date in `frontend/TripAdvisorAPI.md`, and write
`reports/tripadvisor_live_connection.md`.

## Finish

Commit on `feat/tripadvisor-live` in small, clear commits. **Do not push, open a PR or merge.** Report:

1. What a traveler can now do, in two sentences
2. What each live request showed, without any Tripadvisor content
3. Live requests sent, and lookups used according to the ledger
4. Each check above: pass or fail, with the output of any failure
5. Differences between the pages and the real API
6. Anything not done or not certain
