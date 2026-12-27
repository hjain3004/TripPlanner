# Signed-in travel provider acceptance

**Status: offline integration in progress; live acceptance pending.** No new provider, model or credential requests have been made for this work. Persistent live-provider configuration remains disabled. Historical responses are not current prices or independent checkout verification.

## Application path

Authenticated confirmation constructs inventory requests from the confirmed brief and runs the existing inventory and deterministic costing paths. Explicitly enabled Kiwi and Trivago adapters can supply eligible evidence; sample inventory remains the fallback. Kiwi party scope requires the response to establish the matching one-adult party. Trivago pricing is limited to one adult and one room. Uncertain taxes and other provider limitations remain visible. Dates, occupancy, currency and other request scope are checked. Critic loops and edits reuse admitted inventory rather than silently searching again.

An explicit rental preference can invoke a caller-injected OpenBnB adapter. Synthetic offline listings with incomplete stay pricing appear as discovery-only results with a provenance label and a warning that the budget does not include them. No nightly amount is promoted to a stay total. An injected OpenBnB result with an otherwise complete price is still an alternative, not a budgeted hotel: payment-channel/hosted-contract acceptance is not established. The rental request must match the confirmed stay; the adapter cannot filter for the selected neighborhood.

OpenBnB is not automatically constructed for production. Its previously reviewed stdio scraper retains its separate human activation guard. The hosted service identifies Altmatter LLC as its operator, advertises OAuth and a separate hosted MCP at `https://mcp.openbnb.ai/mcp`, and names `airbnb_search` and `airbnb_listing`; it advertises charges of $0.02 per search or detail call. The hosted wire schema, account entitlement, provenance and applicable upstream permissions have **not** been established, and must not be inferred from the distinct open-source stdio implementation. No hosted initialization, discovery, OAuth or tool request has been made. A human decision on the stated source restriction and bounded provider access is still required.

## Evidence by provider

| Provider | Prior evidence | This task | Limits and current health |
| --- | --- | --- | --- |
| Kiwi | Retained real response, 2026-12-25 23:07:34 UTC, DEL–SIN return 17–21 March 2027, one adult. | Offline replay through signed-in API, with original capture timestamp. | INR 31,879; stale; additional charges and availability need verification. Current health not checked. |
| Trivago | Retained real response, 2026-12-25 23:07:34 UTC, Singapore, same dates, one adult and one room. | Offline replay through signed-in API, with original capture timestamp. The scripted itinerary selected Travelodge Harbourfront Singapore, INR 34,827, rather than the prior report's Hotel NuVe Urbane selection. | Stale; prices and conditions require checking. Current health not checked. |
| OpenBnB | No accepted live application result. | Synthetic fixture through the confirmed application path as discovery only. | Hosted contract and access pending; no live result or current-health claim. |
| Open-Meteo | Prior sanitized forecast capture; see `reports/g4_open_meteo_weather_context.md`. | Existing confirmed-planning weather service retained. | Current health not checked. Beyond-horizon climate context is not a forecast. |
| Seats.aero | Prior cached award capture, 2026-11-27; see `reports/free_mcp_travel_adapters.md`. | Existing quick-planner cached-award implementation retained. | Not freshly checked; anonymous horizon is at most 60 days and cached inventory is not guaranteed availability. Confirmed-brief inventory does not yet surface these cached awards. |
| Gondola | Prior hotel/rates and flight observations, 2026-11-05/06; see `reports/gondola_planning_integration.md`. | Existing explicit opt-in confirmed-planning integration retained. | Current authentication and health not checked. Incomplete flight observations are not bookable quotes. |

## Offline demonstration

A real loopback API process with a scripted model and fixture transports replayed the retained Kiwi and Trivago responses. A task-local user completed the interview and confirmed, saved the report, stopped the actual backend process, started a new backend against the same SQLite data, and reopened the saved revision. An activity edit preserved both source amounts; a second user received 404. Selection used the historical capture time, while the returned job correctly marked the expired flight stale. This is a **historical replay**, not a new provider request. The private scratch data and replay script are under `/private/tmp`; neither the response bodies nor credentials are committed.

Focused backend regressions passed (152 before the final scope-guard regression; the focused new-file run passed 9). Changed-module strict mypy and Ruff passed before the final scope guard. Contract export/client regeneration was byte-stable and in sync. Frontend TypeScript, ESLint (15 existing warnings), token lint, Vitest (243 tests) and production build passed. A 1440×900 headless-browser inspection of the real local API and saved revision confirmed the stale labels and source amounts; external browser requests were blocked. Screenshots are in `/private/tmp/tripwise-signed-in-trips.png` and `/private/tmp/tripwise-signed-in-detail.png`. Final full gate and fresh bounded provider acceptance remain pending.

No bookings, payments, transfers, provider credential access, live activation, deployment, push or merge occurred.

## Bounded acceptance on 2026-12-27 UTC

The owner authorized one Kiwi search, one Trivago search, one Seats.aero cached-award search, a bounded Open-Meteo forecast probe if the audited installation could be located, and OpenBnB initialization/tool discovery. One-call durable markers and ledgers were used; no automatic retry or further provider call was made.

- **Kiwi:** the authorized DEL–SIN return search returned 15 prices at 00:21:19 UTC. A replay through the signed-in interview, confirmation, costing and save API selected INR 31,996, retaining the capture timestamp and `live` status at replay time. This is evidence of the returned quote, not a guarantee of checkout price or complete taxes and baggage.
- **Trivago:** the authorized Singapore search returned 73 prices at 00:21:19 UTC. The private capture's sanitization incorrectly serialized decimal coordinates as strings. The existing location validation consequently declined to budget the returned stays and the signed-in report used the labeled sample fallback; returned offers remained visible as alternatives. This is a **local capture failure**, not evidence that the provider omitted coordinates. The original numeric wire types were not retained, and must not be reconstructed from assumptions. No repeat search was made.
- **Seats.aero:** the authorized 20 January DEL–SIN search returned 25 cached award observations at 00:21:32 UTC. Cached observations do not establish bookable availability; the confirmed-brief award wiring limitation above remains. Update, 2026-12-27: the wiring now exists and is display only (`backend/evals/test_confirmed_trip_awards.py`); no live answer has gone through it yet.
- **OpenBnB:** the single authorized initialization failed in 0.14 seconds with an `ExceptionGroup`, before `tools/list`. The diagnostic did not retain the leaf exception, so the underlying cause is unknown. No OAuth, discovery, search, details, charge or account activity occurred. This is a diagnostic capture limitation, not a finding about provider behavior.
- **Open-Meteo:** no new call was made because the existing audited installation could not be located in the checked task/worktree and temporary directories. No new installation was made.

The unchanged `make gate` passed on clean commit `936da81e3add8438092fa49bc4ed8d846f363ae9`: 3,795 backend tests passed, one skipped, four warnings; strict mypy, Ruff, `GOLDENS_OK`, `CONTRACT_OK`, `BRIEFS_IDENTICAL`, and `TREE_CLEAN` passed. This report-only update requires the gate to be repeated on the eventual final commit. Private sanitized captures and durable markers are under `/private/tmp/tripwise-bounded-provider-acceptance/`; they are not committed. Live acceptance remains incomplete and ongoing traffic stays disabled.

## Authorized replacement attempts

On 2026-12-27 the owner separately authorized one replacement Trivago search and one OpenBnB initialization with at most one tool-list request. Durable one-use markers were separate from the first attempts; no automatic retries occurred.

- The corrected Trivago capture returned 74 prices with coordinates at 00:44:04 UTC. Offline replay through the signed-in interview and confirmation selected ST Signature Chinatown at INR 18,528 for the four-night stay and saved/reopened the report. This is a returned stay price, with taxes and final availability still requiring verification. The Kiwi quote from the earlier attempt had expired by this replay, so the flight was a labeled sample; the two live results have **not** been demonstrated together as concurrently fresh.
- OpenBnB initialization failed again in 0.13 seconds with an `MCPError`, before tool listing. The diagnostic recorded the leaf exception type but not its safe status or message; the cause remains unknown. No OAuth, tool listing, search, details, account change or charge occurred. A further request is not authorized by these attempts.

The earlier temporary screenshot and demo paths may be removed by the operating system; private replacement artifacts are under `/private/tmp/tripwise-provider-retry/` and are not committed. These results do not establish OpenBnB live readiness or activate ongoing provider traffic.

## Additional authorized OpenBnB initialization diagnostic

The owner authorized one further bounded, unpaid diagnostic. On 2026-12-27 the single initialization failed in 0.35 seconds before tool listing with `MCPError` code `-32603`, message `Server returned an error response`. Inspection of the installed MCP SDK's `client/streamable_http.py` shows that it generates this generic message for many non-2xx HTTP responses when no parseable JSON-RPC error is returned; the same code/message could also originate in a JSON-RPC error. The HTTP status was not captured, so neither authentication nor a provider-side defect can be concluded. No tool call, OAuth flow, account change, payment or additional request was made. The hosted contract and live activation remain blocked. A future separately authorized diagnostic must capture the HTTP status without recording credentials or response secrets.
