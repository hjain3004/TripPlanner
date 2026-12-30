# Real return-flight and stay prices

Date: 2026-12-25. Branch: `codex/live-prices`, based on `origin/main` at `7d36280aa4fce29fd2e7e12bdcfe293b3a4fa57b`.

Status: implemented and demonstrated with two owner-approved live responses replayed offline. Ongoing live prices remain disabled; no activation, push, PR or merge is authorized.

## What a visitor can do

The quick planner can display a saved return-flight total and a four-night hotel total with their source, original fetch time, provider details link and explicit checks before booking. Every flight segment, airline and airport-local departure/arrival is shown. The stay shows its name, booking site and cancellation terms.

Removing a stop recalculates activities and payment allocation while retaining the server-owned flight and stay lines. Refreshing the explanation preserves those prices too. Neither path accepts travel prices from the browser. A job reference is owner-checked exactly like reading the job; the trip, stay area and dates must match. After an anonymous job is lost on restart, an edit returns `RETAINED_PRICES_UNAVAILABLE`, rather than quietly inserting sample prices. The actual process-restart refusal was exercised.

Expired evidence remains visible as an old estimate, with its original amounts and sources. Reads and edits compute expiry in Python; a small page timer also updates the label while a page remains open. Expiry never triggers a provider call. Sample-only requests keep their prior behavior.

## What was actually fetched

The owner explicitly approved both requests after the no-network dry run:

| Search | Exact scope | Capture time (UTC) | Outcome |
| --- | --- | --- | --- |
| Kiwi `search-flight` | DEL–SIN return, 17–21 March 2027, 1 adult, economy, INR | 2026-12-25 23:07:34.089896 | Successful return itineraries |
| Trivago `trivago-accommodation-search` | Singapore, 17–21 March 2027, 1 adult, 1 room, India market, INR | 2026-12-25 23:07:34.894571 | Successful stay offers |

Each search was dispatched once. Durable `.sent` markers remain beside the private responses. No retries, other dates, additional travelers, keys, sign-ins, payments, bookings or financial data were sent. All subsequent planning, browser checks and edits used saved-response transports, not the public services.

The Trivago response used a structured `accommodations` field. The existing parser read only `output`, so it initially produced no hotels. The parser now accepts the observed field while preserving the older envelope and ignoring the provider's untrusted `system_message`. The new committed regression uses invented identifiers and values, not a captured response.

## Manual comparison with the answers

### Flight: ₹31,879 (3,187,900 paise)

The selected Kiwi itinerary explicitly says `tripType: return`, has outbound and inbound legs, and gives a single INR `price` of `31879.0`. Its response also identifies one adult and no children/infants. This is the whole returned itinerary total, not two one-way totals or a guessed group multiplier.

- Outbound: IndiGo Airlines **6E1203**, DEL → SIN, **17 March 2027 09:20 → 17:45**.
- Return: Air India Limited **AI2381**, SIN → DEL, **21 March 2027 08:00 → 11:35**.
- Every selected raw segment, airline and wall-clock timestamp matched the normalized report. The saved result also includes an alternative that departs on 17 March and arrives on 18 March; its overnight date is preserved.
- The provider identifier contains a separate-ticket marker. The self-transfer/baggage/missed-connection warning remains visible. The owner explicitly chose to retain the cheapest-flight rule with this warning, rather than introduce a single-ticket preference.
- The provider reports one personal item and no included cabin/checked bags for this result. Extras and tax scope must still be checked at checkout.

Times supplied without offsets remain represented as UTC-shaped timestamps in the existing internal contract, but are labelled and displayed as airport-local clock times. No elapsed duration is calculated from these timestamps.

### Stay: ₹36,893 (3,689,300 paise)

The selected offer is **Hotel NuVe Urbane**, **4 stars**, via **Agoda**, for **17–21 March 2027**. The raw deal's `price_per_stay` is exactly `₹36,893`. Its rounded `price_per_night` is `₹9,223`; multiplying that by four would be one rupee lower and is deliberately not used. Breakfast is not included and cancellation is **non-refundable**.

The cheapest offer across the whole city was not automatically selected. The selected stay meets the balanced comfort threshold and the documented proximity rule for the planned Marina Bay area. This proximity rule is a planning heuristic, not proof of a formal neighborhood boundary.

Both selected offers retain INR, `needs_verification: true`, `taxes_uncertain`, their original capture times and a 15-minute expiry. Source and detail links were checked as HTTPS on Kiwi/Trivago domains (including `trivago.in`). No claim that all fees are included, or that a booking is guaranteed, was added.

## Rules and defects fixed

1. Edits and explanation refresh reuse trusted stored travel lines and sources. A missing or foreign job cannot supply retained prices; foreign and missing jobs have indistinguishable errors. Changed trip/dates/area cannot reuse another trip's prices.
2. Fetch time uses an injectable UTC clock rather than midnight on the booking date. `compute_status` ages summaries on reads and edits, and the page marks expiry without replacing prices.
3. Stays require explicit stars: budget ≥1, balanced ≥3, luxury 5. Review rating is never used as stars. Location must match an explicit provider area, the planned catalog cell, or fall within 3 km of the centroid of known stops in the named area. Missing location/stars cannot qualify. One-room capacity for groups is unestablished, so the live stay is excluded and sample fallback is disclosed.
4. Kiwi totals for more than one traveler are not admitted to the budget. Their alternative scope remains unknown; a separate, approved group search would be needed to establish it.
5. Every retry must reserve another call before dispatch. A one-call allowance cannot produce two sends.
6. Travel warnings are plain sentences. The backend summary includes all flight segments and stay conditions. The frontend response validator was also fixed: it had been stripping the new flight-leg field even though the API returned it.

Rules and owner decisions are recorded in `DEVIATIONS.md`. No financial arithmetic, card data, seeds, goldens, authoritative specs, provider default switches or session-interview pricing path were changed.

## Acceptance evidence and reproducibility

Private task-local evidence is under ignored `tmp/live-price-search/`. It contains raw answers, the original sent markers, a manual-comparison audit, API reports, browser edit/refresh results, screenshots and command logs. None of these provider captures is committed. Committing a raw or scrubbed capture still needs separate owner approval.

Observed working checks:

- Raw response comparison: return-trip price/scope, all selected legs/times, overnight alternative, exact stay total, cancellation terms and HTTPS source links.
- Real local API plus 1440-pixel browser page: remove a stop, refresh explanation, retain both money lines and source identities; visible expiry after the actual deadline.
- Actual API process restart: lost anonymous job gives the typed refusal and no replacement report.
- Offline regressions: disabled-path parity, empty/error/malformed-response sample fallback, group scope, room capacity, comfort/area, expiry and retry accounting.
- Strict typing and lint for the changed backend modules.
- Frontend TypeScript, Vitest, ESLint, token lint and production build; existing lint warnings remain.
- Repeated OpenAPI/client generation and `scripts/check-contract-drift.sh` passed. Request, generated client, mocks, response validator and page changes ship together.

The final full-backend command is the unchanged `make seed` followed by `make gate`, with all regional catalogs present and task-local runtime state. It runs **after this report is committed**. Its exact commit, exit code and full output are recorded in ignored `tmp/live-price-search/gate-result.json` and `gate.log` and in the completion message, so a focused run is never substituted for that gate.

The first full-run attempt used a scratch directory inside this checkout. Controlled-publication tests correctly refused it as protected repository data; a single-case reproduction confirmed the cause. That invalid run was stopped, its log retained separately, and scratch was moved to a new task-owned directory under `/private/tmp/`. No guard or test assertion was weakened.

Not run: GitHub CI (nothing was pushed), phone acceptance (out of scope), another live search, multi-adult live pricing, paid models, booking or activation. The services' terms were not re-reviewed for ongoing activation; their previous review is dated 2026-11-27. A current terms review and separate owner approval remain necessary before any activation.

## Preview and remaining limits

The task-owned preview uses backend port **8011** and frontend port **3111**, with provider transports replaced by the saved files. Port 3000 and existing worktrees were left alone. The preview scripts and screenshots are ignored local artifacts; restarting the preview uses no new public searches.

This path serves the quick planner. The interview planner stays on its existing sample path. On the newer `landing/journey-openings` design branch, signed-in users are routed to that interview flow; this change does not make real prices available there.

The live flags remain off in persistent configuration. Temporary replay-only flags are confined to the task-owned API process, which has no live Kiwi/Trivago transport. These captures are already old prices and must be shown as such; future availability, full fees and group scope remain uncertain.

## Update, 27 December 2026: six searches for couples and families

Six free searches, each sent once with no retry, between 21:50 and 21:52 UTC. No key, account, payment or booking. Sent: Delhi to Singapore and back, 17 to 21 March 2027, economy, INR, guest counts, India market, and a made-up child's age of 7. All six were answered. Live prices are still switched off.

| Question | What the answers show | Result |
|---|---|---|
| Is Kiwi's price for everyone? | 8 matching trips: two adults cost 2.0 times one adult | Allowed |
| Does it include a child? | 8 matching trips: 1.5 to 1.6 times the price for two adults, and the reply repeats 2 adults and 1 child | Allowed, age 2 or older |
| Does a Trivago link name the child? | Every link reads 1 room, 2 adults, age 7 | Allowed for 2 adults and 1 child in 1 room |
| Is a two-room price for both rooms? | 22 matching offers: usually 2.0 times one room, and every link reads 2 rooms. But at 3 of 25 hotels one site asks about half of another on the same terms | Still refused |

The three two-room hotels are Butternut Tree, J8 and Summer View. None was in the one-room answer, so they could not be checked. One more search, for one room at one of them, would show whether that site quotes per room.

The saved answers were then replayed through the real app with outside connections blocked, for one adult, a couple, a couple in two rooms, and a family of three. Planning, swapping, saving and reopening kept every found total equal to the raw price.

Terms: Trivago's public page offers this service free and without a key, and states no limits on this use. Its full terms page and all of Kiwi's pages refused an automated reader on this date, so neither set of terms has been read again since 27 November 2026. Someone needs to read them in a browser before live prices are switched on.

Trivago's tool notes say a city search should use its search by distance, which returns more hotels. TripWise uses the search by name. That is worth changing before live prices are switched on.

The raw answers are private and not in the repository.

## Update, 29 December 2026: one live trip through the real app

The owner approved one live trip with at most four searches. Two were sent, one to each site, with no retry. A signed-in test account answered the interview for two adults, Delhi to Singapore and back, 17 to 21 March 2027, and the app planned the trip in 18 seconds. The live switches existed only inside that one test process, which could look up no other outside address. The planner used fixed rules, not a paid model.

- **Prices shown:** return flights ₹64,327 for both travellers, and four nights at a 3-star hotel for ₹27,207. Both carry the warning to check extras before paying, and the flight also warns about separate tickets.
- **Compared with the sites' answers:** every flight price and all 75 hotel offers equal the raw answers, and every hotel offer was for two adults in one room.
- **Compared with sample prices:** the same trip on samples shows ₹82,000 for flights and ₹64,000 for the hotel. The whole trip is ₹1,51,700 with found prices and ₹2,06,166 with samples.
- **After switching off:** the trip reopened with the same prices and no new search, a new trip used sample prices, and no live site was enabled. The prices become old estimates after 15 minutes.
- **Daily count:** both searches are in the app's shared count.

Not checked: opening the booking links, the price at checkout, and how this trip looks on the page. Live prices are off. Both sites' terms still need reading in a browser before they are left on. The raw answers are private and not in the repository.

## Update, 29 December 2026: one live trip with award seats

The owner approved one live trip with at most two Seats.aero searches. Two requests were sent: one seat search and one question about the wait on the cheapest connecting seat. There was no retry. The trip was for one adult, Delhi to Singapore, on 20 January 2027 in economy. Kiwi and Trivago stayed off, so the cash prices in this plan were samples.

- **Seats found:** 25 of the 46 the site had. The cheapest was 29,040 LifeMiles points plus USD 24.16 with one stop. The only nonstop was 40,000 Aeroplan points plus CAD 71.50.
- **Compared with the site's answer:** points, taxes, stops and seats equal the raw answer for all six seats shown.
- **Age:** the LifeMiles seats had been seen about three hours earlier. The Aeroplan seats had been seen almost ten days earlier, so they are more likely to be gone. The page gives the time each one was last seen.
- **After switching off:** the trip reopened with the same seats and no new search, a new trip made no award search, and no live site was enabled.
- **Two faults found and fixed with the saved answer, without another search:** the only nonstop was left out because ties were broken at random, and seats could not be told apart because their flights were not named.

Not checked: whether any of these seats can still be booked, the return flight, and the other 21 seats. The app does not yet say whether the traveler's own card points can reach these programs. The raw answers are private and not in the repository.
