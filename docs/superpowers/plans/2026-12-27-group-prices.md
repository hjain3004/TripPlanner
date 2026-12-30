# Found prices for couples and families: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:executing-plans (or superpowers:subagent-driven-development) to work through this task by task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Let couples and families put a found flight or hotel price in their plan, but only once we know the price covers all of them.

**Architecture:** One small file decides which found prices count, replacing the copies in `service.py` and `gateway_estimator.py`. Part A unlocks hotels for two adults sharing a room, from answers we already have. Part B used six free searches, which the owner approved on 27 December 2026; its results decided what else unlocked.

**Tech stack:** Python, Pydantic, pytest, Next.js, Vitest.

**Spec:** `docs/specs/16_data_gateway_and_adapters.md` §§5, 8–17 (read-only).

## What we know

| Question | Answer | Evidence |
|---|---|---|
| Why are groups refused? | Only one adult (and one room) was ever checked | `service.py` scope rules, `DEVIATIONS.md` 2026-12-25 |
| Does Trivago say who an offer is for? | Yes, in the offer's own link: `rc-<rooms>-<adults>` | Search for 1 adult: every offer says `rc-1-1`. Search for 2 adults: all 73 say `rc-1-2`, with matching dates and hotel |
| Is Trivago's price for the whole stay? | Yes: it is the nightly price times the nights (within ₹1) on all 73 | `adapters/trivago/fixtures/search_hotels_singapore_live.json` |
| Does Trivago's price cover two or more rooms? | **Unknown** | Never searched |
| Can Trivago price a child? | It accepts `children_ages`, such as `10-12-14`. We send only a count today, so ages are lost | [Composio's copy of the tool's inputs](https://docs.composio.dev/toolkits/trivago_mcp.md) |
| Is Kiwi's price for everyone or per person? | **Unknown.** It repeats the passenger count, but does not say what the price covers | Both saved flight fixtures and the saved return search are for 1 adult; no public page we could read says |

A per-person price wrongly read as a total would halve a couple's flight cost, so nothing is assumed.

## What each group gets

| Group | After Part A | Hoped for after Part B (two rooms did not make it; see the result at the end) |
|---|---|---|
| 2 adults, 1 room | Found hotels; sample flights | Found hotels and flights |
| 2 or more adults, several rooms | Sample prices, reason shown | Found flights; found hotels, up to 2 adults a room |
| Adults with children aged 2 or over | Sample prices, reason shown | Found flights; found hotels for 1 room with 2 adults and 1 child |
| Any group with a child under 2 | Sample prices, reason shown | Same: not tested, so still refused |
| 3 or more adults in one room | Sample prices, reason shown | Found flights; sample hotels |

The quick planner asks only for a number of travelers and assumes one room and all adults. Asking it for rooms and ages is separate work.

## Global constraints

- Live prices stay switched off. **Task 4 sends nothing without a new, explicit yes from the owner.** This plan is not that yes.
- No spending, keys, accounts or bookings. Never call Kiwi's `feedback-to-devs`.
- Money is whole minor units worked out in Python. The website shows amounts and never calculates them.
- Never multiply a found price by travelers, rooms or nights. If a price turns out to be per person or per room, it stays refused; ask the owner.
- Keep source, fetch time, expiry and "needs checking" on every price.
- `backend/core/`, golden values and `docs/specs/` do not change. No change to `contract/openapi.json` is expected; if one appears, stop and find out why.
- Tests never use the network. Put new test files in `backend/evals/`.
- Work on top of the uncommitted swap fixes in this folder. Never reset, stash, clean or switch branch. `frontend/public/journey/` has no backup: do not touch it.
- **Do not commit or push** unless the owner asks. Private captures never go in the repository, which is public.
- Report pass or fail, not test counts.

## Review focus

1. A couple's found price is counted twice after an edit, a swap, or saving and reopening. It must stay the same total. (Task 2)
2. An offer link has a missing, odd or different guest code. That offer must not count, and the others must be unaffected. (Task 1)
3. Two adults ask for two rooms. They must keep the sample price and see why. (Task 2)
4. A 12 to 17-year-old is searched as a child on a flight. They must be searched as an adult. (Task 3)
5. A family plan saved before this change is swapped. It must get the usual "make the plan again" message, not a crash. (Task 3)

## Files

Backend paths below are under `backend/`.

| File | Job |
|---|---|
| Create `gateway/travel/price_scope.py` | The only place that decides whether a found price counts |
| `gateway/travel/adapters/trivago/normalize.py` | Read the guest code from the offer link |
| `gateway/travel/adapters/trivago/adapter.py` | Send children's ages |
| `gateway/travel/contracts.py` | `HotelSearchRequest.children_ages` |
| `gateway/travel/service.py`, `agents/gateway_estimator.py` | Use `price_scope.py`; remove their own rules |
| `agents/confirmed_trip.py` | Ages to hotels; 12 and over as adults on flights |
| `frontend/src/lib/plan/price-choice.ts` (from the repository root) | Say who the price is for |
| Create `evals/test_group_prices.py` | Tests for all of the above |

---

## Part A: no searches needed (built 2026-12-27)

### Task 1: Read who a Trivago offer is for

**Files:** modify `adapters/trivago/normalize.py`, and `_PUBLIC_NOTES` in `agents/gateway_estimator.py`; test `evals/test_group_prices.py`.

**Produces:** `offer_occupancy(deep_link: str | None) -> tuple[int, int] | None`, giving `(rooms, adults)`; and the evidence note `trivago_link_confirms_rooms_and_guests`.

- [x] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("code", "expected"), [
    ("rc-1-2", (1, 2)), ("rc-1-1", (1, 1)),
    ("rc-1-2-7", None), ("rc-0-2", None), ("rc-x", None), ("", None),
])
def test_offer_link_says_who_it_is_for(code, expected):
    link = f"https://www.trivago.in/en-IN/lm/x?search=100-1%3Bdr-20261227-20261230%3B{code}"
    assert offer_occupancy(link) == expected

def test_offer_with_two_guest_codes_is_not_trusted(): ...   # "rc-1-1;rc-1-2" -> None
def test_saved_two_adult_answer_is_confirmed_on_every_offer(): ...
    # normalize the committed fixture with adults=2, rooms=1: every quote has the note
def test_offer_for_someone_else_is_dropped_and_the_rest_kept(): ...
    # same fixture, one link changed to rc-1-1: that quote is absent, all others remain
```

- [x] **Step 2:** Run `pytest evals/test_group_prices.py`. Expect failure: `offer_occupancy` does not exist.
- [x] **Step 3:** Implement. Parse the `search` query value with `urllib.parse`, split it on `;`, and accept exactly one part matching `rc-<rooms>-<adults>` in full, both at least 1. In the normalizer: a readable code that differs from the request drops the offer; a matching code on an adults-only search adds the note; no readable code keeps the offer without the note. Public wording: "Trivago priced this for the rooms and guests you searched for."
- [x] **Step 4:** Run the file again, then `evals/test_free_mcp_adapters.py`. Expect both to pass.

### Task 2: One rule for which prices count, with couples' hotels allowed

**Files:** create `gateway/travel/price_scope.py`; modify `service.py` (both scope blocks), `gateway_estimator.py` (`_select_live_flight_candidate`, `_select_live_hotel_candidate`, and the four scopes built near line 1168), `frontend/src/lib/plan/price-choice.ts`; test `evals/test_group_prices.py`, `evals/test_live_price_search.py`, `frontend/tests/price-choice.test.ts`.

**Consumes:** the Task 1 note. **Produces:**

```python
def flight_price_scope(quote: FlightQuote, *, needs_return: bool) -> QuotePriceScope
def hotel_price_scope(quote: HotelQuote) -> QuotePriceScope
```

Both fill in `travelers`; the hotel one also fills in `rooms`. Rules, with anything else `scope_verified=False`:

| Price | Counts when |
|---|---|
| Sample | As today, including `basis="unknown"` for more than one room |
| Kiwi | As in `service.py` today: 1 adult, return trip if needed, `kiwi_response_confirms_passenger_scope` present |
| Trivago, 1 adult, 1 room | As today: not `partial`, and has a payment channel |
| Trivago, 2 adults, 1 room, no children | The same, and `trivago_link_confirms_rooms_and_guests` is present |
| Any other provider | Never |

- [x] **Step 1: Write the failing tests**

```python
def test_couple_can_use_a_confirmed_hotel_price(): ...        # cost_eligible is True, travelers 2, rooms 1
def test_couple_without_a_guest_code_is_refused(): ...        # cost_eligible is False
@pytest.mark.parametrize(("adults", "children", "infants", "rooms"),
    [(2, 0, 0, 2), (3, 0, 0, 1), (2, 1, 0, 1), (2, 0, 1, 1)])
def test_other_groups_keep_the_sample_stay_and_say_why(...): ...  # diagnostic "room_capacity_unverified"
def test_kiwi_price_for_two_is_still_refused(): ...           # diagnostic "group_price_unverified"
def test_couples_hotel_total_is_never_multiplied(): ...
    # replay the two-adult fixture through a signed-in plan: hotel line == the offer's total_minor
    # after a day edit, a hotel swap there and back, and save + reopen
def test_quick_and_signed_in_planners_agree(): ...            # same quote, same scope from both paths
```

- [x] **Step 2:** Run them. Expect the couple tests to fail with `cost_eligible` False.
- [x] **Step 3:** Implement, then delete the old rules from both callers. Judge each hotel offer by `hotel_price_scope`, instead of refusing every group at the top of `_select_live_hotel_candidate`. Both planners must give the reason when a group's found hotels are refused: "We can't confirm that found hotel prices cover your whole group, so the budget uses a sample stay." The existing three-traveler refusal test must still pass.
- [x] **Step 4:** In `priceCovers`, when `rooms` is known and a found price is confirmed, return "for 2 travelers in 1 room" (plurals handled). Add a Vitest case. Refusal text stays as it is.
- [x] **Step 5:** Run both backend files, `evals/test_signed_in_live_inventory.py`, `evals/test_gateway_pipeline_wiring.py`, `evals/test_selection_swap_seam.py` and `npx vitest run tests/price-choice.test.ts`. Expect all to pass.

### Task 3: Send the right ages

**Files:** modify `contracts.py`, `confirmed_trip.py`, `adapters/trivago/adapter.py`; test `evals/test_group_prices.py`.

**Produces:** `HotelSearchRequest.children_ages: list[int] = []`. Its length must equal children plus infants when given. An empty list stays valid, so plans already saved still load.

- [x] **Step 1: Write the failing tests**

```python
def test_hotel_search_sends_each_childs_age(): ...
    # ages [7, 1] -> args["children"] == 2 and args["children_ages"] == "7-1"
def test_adults_only_search_is_unchanged(): ...              # neither key is sent
def test_teenagers_are_searched_as_adults_on_flights(): ...
    # 2 adults, ages [13, 7, 1] -> flight TravelerMix(adults=3, children=1, infants=1)
    # hotel stays TravelerMix(adults=2, children=2, infants=1), children_ages [13, 7, 1]
def test_family_plan_saved_before_this_change_is_refused_cleanly(): ...
    # hotel preview -> 409 "STALE_HOTEL_INVENTORY"; plan unchanged
```

- [x] **Step 2:** Run them and see them fail.
- [x] **Step 3:** Implement in `build_inventory_requests` and `_build_search_args`. Twelve is the usual airline cut-off, but Kiwi's own is unconfirmed; Task 4 checks its wording.
- [x] **Step 4:** Run the file and `evals/test_signed_in_live_inventory.py`. Expect both to pass.

**End of Part A:**

- [x] Run the full backend suite, strict mypy, ruff, the contract comparison, frontend type check, lint, Vitest and build.
- [x] On the real screens with made-up prices, plan for two adults, swap to a found hotel, edit a day, save and reopen. Then check that three adults are refused with a reason.
- [x] Add each decision to `DEVIATIONS.md`, leaving existing entries alone.
- [x] Show the owner, then stop. Part B needs their yes.

---

## Part B: approved and done 2026-12-27

### Task 4: Six free searches, once each

Delhi to Singapore and back, 17 to 21 March 2027, economy, INR. No key, account, payment or booking. What is sent: places, dates, guest counts, cabin, currency, market, and a made-up child's age of 7.

| # | Service | Who | What it settles |
|---|---|---|---|
| 1 | Kiwi | 1 adult | Baseline |
| 2 | Kiwi | 2 adults | Total or per person |
| 3 | Kiwi | 2 adults, 1 child | Whether the child is included |
| 4 | Trivago | 2 adults, 1 room | Baseline |
| 5 | Trivago | 2 adults, 2 rooms | Total or per room |
| 6 | Trivago | 2 adults, 1 child, 1 room | Whether ages are accepted, and how the link shows them |

- [x] **Step 1:** Write a one-off script in a scratch folder, reusing the existing adapters and the one-send pattern: create a `.sent` marker before sending, save the raw answer before reading it, one call per search, no retry. Also request Kiwi's tool list once, and save its description for the age bands. The default run only prints what would be sent.
- [ ] **Step 2 (partly done, see the result below):** Check both services' current terms; they were last reviewed on 2026-11-27. Then show the owner the printout, including the tool-list request, and ask.
- [x] **Step 3:** After a clear yes, run searches 1 to 3 close together, then 4 to 6. A failed search is reported, not repeated.
- [x] **Step 4:** Compare the same flights (same flight numbers and times) and the same hotel offers (same hotel, booking site and terms). Use the middle ratio, and require at least 5 matches.

| Compare | Clear yes | Anything else |
|---|---|---|
| 2 against 1 | 1.8 to 2.2: total for all adults | About 1.0 means per person. Kiwi groups stay refused |
| 3 against 2 | 1.2 to 1.6, and the reply repeats 2 adults and 1 child: child included | Children stay refused on flights |
| 5 against 4 | 1.7 to 2.2, and the link shows 2 rooms: total for all rooms | About 1.0 means per room. Several rooms stay refused |
| 6 | The link shows 1 room, 2 adults and the child | Children stay refused in hotels |

Search 6 may cost the same as search 4, because children often stay free. The link decides, not the price.

### Task 5: Unlock only what was shown

**Files:** modify `price_scope.py` and `offer_occupancy`; test `evals/test_group_prices.py`; record results in `DEVIATIONS.md` and `reports/live_price_search.md`.

- [x] **Step 1:** For each "clear yes", write a failing test using invented prices in the exact shape seen. For anything else, write a test that it is still refused.
- [x] **Step 2:** Widen the rules, each only if its row above was a clear yes:
  - Kiwi adults: 1 to 9, when the reply repeats the same count.
  - Kiwi children: at least 1 adult and no one under 2.
  - Trivago rooms: no children, no more than 2 adults a room, link matches. **Not unlocked; see the result below.**
  - Trivago child: only 1 room with 2 adults and 1 child, link matches.
- [x] **Step 3:** Replay the six saved answers with the network blocked, through the interview, confirm, swap, save and reopen. Each total must equal the raw price exactly.
- [x] **Step 4:** Repeat the end-of-Part-A checks. Live prices stay off.

**Result:** group flights and a couple with one child are allowed. Two rooms passed the test above but stay refused, because some sites' totals look like the price of one room. Step 2 of Task 4 is only partly done: Kiwi's terms and Trivago's full terms could not be read. See `reports/live_price_search.md`.

## Not covered

Switching live prices on, children under 2, three or more adults in one room, rooms and ages in the quick planner, other providers, booking.
