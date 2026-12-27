# Five-agent session, 27 December 2026

**Where it is:** on branch `landing/journey-openings`, together with PR #83 (`71b17c7`). The films, photographs and 3D models in `frontend/public/journey/` are licensed or too large for git and are not included; without them the site shows its stand-ins.

## What a traveler can now do

1. **Change a finished plan by typing** ("make day 2 lighter", "remove Hawker Chan"). They see the change, then press Apply or Keep my plan. Signed-in guided plans only.
2. **Look at the other hotels and flights that were compared**, preview the new total and card payments, and swap. Sample data has only one of each, so there is nothing to swap until live prices are on.
3. **Check a card's welcome offer** against a saved trip, in the wallet. No offer is approved yet, so it says that and shows what the trip puts on the card.
4. **See award seats spotted earlier**, marked as not confirmed and kept out of the budget. Off until live search is on; covers trips within 60 days.

Also fixed: ₹0.00 cards in "How to pay", repeated opening-hours notes, US-style dates on price cards, quick-plan edits after PR #83 (they now send the job id), one-day pace changes being ignored, one-day re-plans repeating a stop, and expired prices looking current after a typed change. Later the same day: a lighter day keeps a sight and a meal it already had, changed dates give full days, "no pace preference" no longer breaks a typed change, and notes no longer name removed stops.

## Checked

- Full backend suite, `mypy --strict`, ruff, contract drift: pass, run without the regional-catalog guard (see below).
- Website type check, lint, unit tests, production build: pass. Browser specs for plan, wallet, trips, advisor, account, sign-in and accessibility: pass on desktop size.
- Real browser against the real local API, no AI model: ask, apply, refuse nonsense, edit by hand, reload, save, reopen. The saved trip matched the changed plan exactly.

## Not checked

- Nothing was searched live. No hotel or flight swap has been done with real prices, and a flight swap has not been clicked through at all.
- Asking in words for new dates, travelers, cabin or wallet cards was not tried in a browser.

## Next

1. **Owner:** approve the new Axis Atlas transfer rates. The three old ones switch off by themselves after 31 December 2026.
2. **Owner:** decide whether `make gate` should stop requiring the Dubai and New York place lists.
