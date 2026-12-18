# Screens and flows

> **15 November update:** Read [the cinematic-direction review](../cinematic-direction-2026-11-15.md) first. It revises the proposed visual direction, primary payment placement, summonable post-plan chat, capability-based navigation and scene workflow. Older prescriptions below remain background where they conflict; authoritative project specifications are unchanged.

Read [design system](DESIGN_SYSTEM.md) for shared geometry and [coverage](COVERAGE_AND_EVIDENCE.md) for implementation limits. Routes below are product concepts unless an existing route is explicitly named. Do not invent an API because a screen needs data.

## 1. Trips: the personal front door

**Job:** start a trip, resume work, or reopen a saved plan.

First viewport: Trips title, New trip action, meaningful draft/saved distinction, and the user's actual trips. Each trip has a destination image when approved, title, dates, travelers if supported, last-saved/revision age and appropriate status. Use postcard geometry without tilting the entire grid. A cover is a link to a trip; delete/overflow controls are separate named buttons, never nested inside a link.

Default grid: three columns only when each card remains at least 280px; two on tablet; one on phone. Cover image ratio 3:2 with its focal point recorded. Titles and dates remain HTML below or beside the art. Do not hide essential trip status until hover. No autoplay carousel, random masonry positions, fake passport stamps or statistics about trips the system has not observed.

Empty: a concise invitation and New trip. No invented sample trip inside the user's saved list. A demo entry, if the existing product supports one, is explicitly labeled and separate from personal data. Signed out: explain what sign-in enables without pretending local edits are already saved. Saved trip age remains visible when reopened; expired prices do not become current by opening them.

## 2. Guided trip setup

**Job:** express the trip accurately without completing a dense administrative form.

Use the existing conversational question model and typed controls. Preserve its short core backbone and bounded follow-ups; this design does not change decision count or orchestration. Before planning begins, gather the required origin/destination, dates/flexibility, travelers, style/budget, pace, interests, dietary/accessibility needs, flight/stay preferences, cards/balances and optimization objective.

Desktop: conversation/question area around 55–60% of the working width; evolving brief on the right. The current question is dominant. Previous answers remain available for correction; do not animate every message. The brief becomes more specific as answers are confirmed, not through fabricated predictions.

Mobile: question and controls lead; a labeled View trip brief control opens the current summary. No huge persistent image above every question. Keyboard must not cover Continue, errors, or the focused input.

Use date controls with direct text entry where supported, clear multi-select states, labeled numeric inputs, and proper currency context. A budget slider must have an equivalent precise input. Chips are for bounded options, not a replacement for every kind of field. No-preference choices remain explicit for nonessential questions. Preserve answers on Back, errors and recoverable reconnects according to actual session support.

Saved preferences appear as editable defaults with visible origin. If a trip conflicts with a profile preference, offer This trip only and Update my profile through the existing consent flow. No inference becomes persistent preference merely because the user selected a place.

Unknown card: show the supported unresolved/clarification path, not a plausible invented product. Points balances are manual, clearly labeled and optional when the product permits. Never request PAN, CVV, bank login or loyalty password.

### Review and confirmation

Present a compact brief grouped into Journey, Travel style, Flights & stay, Budget & wallet, and Constraints. Each group has an Edit action returning to the relevant answer. Show assumptions/no-preference choices plainly. Build my trip is an explicit action; selecting the final chip never starts provider search automatically.

The legacy five-step wizard remains a supported path if the target branch uses it. Do not reorder its frozen steps while introducing conversational layout. Use the branch's actual current input contract, not an old screenshot.

## 3. Planning progress and interruption

**Job:** understand whether work is continuing and what to do if it cannot finish.

Show the confirmed trip identity, actual stage, brief access, and a stable skeleton of the coming result. No progress percentage derived from time. A stage can take longer than another; do not fabricate continuous movement to imply backend progress. If duration is unknown, say the work is continuing rather than promising seconds remaining.

If the backend exposes usable partial results, show them with incomplete status and actual evidence; otherwise use an honest skeleton. Do not fabricate progressive streaming of a report returned only at completion.

| State | User sees | Action |
|---|---|---|
| Running, known stage | Actual stage label and trip brief | Existing navigation/resume behavior |
| Running, stage unknown | Indeterminate status, preserved brief | No artificial percentage |
| Needs clarification | Specific unanswered question(s) with preserved answers | Amend and resubmit through supported flow |
| Provider partial failure | Available plan sections plus named unavailable domain | Supported retry/verification path |
| Job failure | Clear failure, useful retained input | Retry/edit; no duplicate job creation from repeated clicks |
| Client timeout | “Still checking” or timeout meaning from contract | Resume/status check if supported; don't declare server failure without evidence |
| Session expired | Sign-in needed and truthful draft retention status | Reauthenticate; no claim unsaved work is stored unless it is |

Cancellation appears only if a real cancel operation exists. Leaving a screen is not cancellation. On completion, reveal the result without making the user wait through a full-screen celebration.

## 4. Trip overview

**Job:** understand the proposed journey, its cost and what needs a decision.

First viewport order:

1. Compact editorial destination cover and trip identity.
2. Grounded summary of the plan and visible report/evidence status.
3. Clear cash-now and effective-cost figures, with points/deferred value separately labeled.
4. Selected flight and stay summaries, or explicit missing selection states.
5. A brief itinerary preview and the highest-priority unresolved issue.

Use one editorial composition, not six equally loud cards. Selected flight/stay can be aligned rows with useful details and Change actions. Do not label an option “best” without the applicable computed recommendation. Confidence is a description of the report's evidence, not a satisfaction score.

Overview is orientation, not a second full report. Each summary opens its detailed home. Preserve source labels on factual summaries; a compact display is not an exemption from provenance. Overview should remain understandable without the conversation panel being read first.

## 5. Itinerary workspace — first implementation slice

**Job:** inspect and adjust actual days while understanding location and consequences.

Wide composition at 1440px: 24px outer gutters; approximately 288px conversation; 24px gap; remaining area divided into itinerary and map with a 24px gap. Use minimum viable column widths, not fixed percentages that force overflow. When three panes no longer fit, collapse conversation to its labeled access control before shrinking the working content. At narrower widths use list/map views.

Trip header includes title, dates, traveler summary, Edit brief, save/revision status. A compact summary shows backend-provided cash now and effective cost with a link to Costs & points. Trip navigation stays visible enough to switch tasks without returning to a home dashboard.

### Spatial sketch — desktop

This is a region diagram, not a screenshot or an additional feature list. Labels describe roles; financial values come from an existing fixture/report.

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ Trips       Wallet       Profile                           New trip     │
├─────────────────────────────────────────────────────────────────────────┤
│ [small destination art]  Trip title · dates · travelers                  │
│                         Edit brief             Revision · Save         │
├─────────────────────────────────────────────────────────────────────────┤
│ Overview   Itinerary   Flights   Stays   Costs & points   Checklist      │
│ Cash now [report field] · Effective cost [report field] · View breakdown │
├────────────────┬───────────────────────────┬────────────────────────────┤
│ Conversation   │ Day/date navigation       │ Map · Show day route       │
│                │                           │                            │
│ Grounded       │ Day heading               │ Actual places and route    │
│ explanation    │ Activity                  │ evidence                   │
│ or proposal    │ Transit context           │                            │
│                │ SELECTED ACTIVITY         │ Selected marker            │
│                │ Payment / evidence        │                            │
│                │ Activity                  │ Details use this region    │
│ Message input  │ Add activity              │ when a place is opened     │
└────────────────┴───────────────────────────┴────────────────────────────┘
```

At a typical 1440×900 working viewport, the compact header/navigation should leave most height for real activities and the map. Do not require scrolling past a full-screen postcard to reach the first activity. The conversation composer stays reachable without overlaying messages. The top cost summary is concise; detailed cost rows belong in their own view.

### Spatial sketch — phone

```text
┌──────────────────────────────┐
│ Trips       Trip title       │
│ Dates · revision     Actions │
│ Current section: Itinerary ▾ │
│ Cash now · View costs        │
├──────────────────────────────┤
│ Day/date     List | Map      │
│ Day heading                  │
│ Activity + evidence          │
│ Transit context              │
│ Activity + payment guidance  │
│ Add activity                 │
│                              │
│ Open conversation            │
└──────────────────────────────┘
```

The section selector exposes every trip section. Open conversation is a labeled persistent/reliably reachable control, not an unlabeled sparkle icon. It need not be fixed if a fixed control would cover content or the keyboard. Details and conversation do not stack as two simultaneous full-height sheets.

### Itinerary anatomy

- Day navigation: day/date and a short supported place/area label. Show the current day; long trips use a navigable list/selector rather than a row of tiny tabs.
- Day heading: real date, grounded day summary if present, relevant constraints and weather context if available.
- Activity row: time/time-of-day as supplied, place name, area, duration if supplied, cost where relevant, trust state, and clear details/edit controls.
- Transit connector: supported mode/time/distance. Estimated values are labeled. Missing route evidence does not become a precise travel time.
- Payment guidance: brief card/channel guidance on payable rows, linked to its explanation.
- Add activity appears at sensible insertion positions. Replace and Remove remain discoverable; drag is optional convenience.
- Unscheduled time is described honestly, not filled with invented attractions.

Use linework to express ordering. Avoid full-size image cards for every meal and transfer; media can appear in selected details and meaningful editorial day headers. Typical row padding 16px; content determines height. Long descriptions expand in place or in details rather than forcing a fixed-height crop.

### Map and details

Map markers use actual admitted coordinates. Day selection filters/emphasizes the relevant set; a selected activity and marker share state. Click/tap opens details. Hover may highlight but does not repeatedly pan the camera. Map drag/zoom remains under user control until Show day route or explicit place selection requests framing.

Details on desktop occupy the map-side region or a contained panel; keep the selected itinerary row visible. On mobile use a sheet with accessible close and full-view affordance. Include the full name, factual image if licensed/available, description, supported practical fields, source/evidence, and supported add/replace/remove action. Decorative destination artwork must not masquerade as a photograph of this venue.

No image: use a clean text-led details layout. Missing coordinates: keep the place usable in the list and say Location unavailable; do not put it at 0,0. Routing unavailable: show admitted markers and state route limitation; a straight connector is schematic, not a walkable route.

### Edit lifecycle

For direct moves/adds/removes/replacements, follow the existing operation contract and concurrency rules. Visually preview placement when safe; indicate updating costs separately. Prevent conflicting mutations, not all reading/navigation. Recompute success updates all affected views from one canonical report. Failure restores or retains a clearly identified prior valid state and offers Retry where safe.

If prose is stale after a numeric edit, label it and offer the existing explicit refresh. Never update prose locally with invented costs. An Undo control requires a supported reversible operation; otherwise use the existing edit/retry model. Do not add a fake undo toast.

## 6. Flights

**Job:** understand suitable itineraries and how selecting one affects the trip.

Header retains request summary: airports, dates, travelers, cabin and relevant flexibility. Changes to these are provider-invalidating proposals, not silent local filters. Supported filters remain visible and distinguish local filtering from a new search.

Option rows prioritize departure/arrival local dates and times, airports, stops, duration, and price scope. Show timezone/day-offset information only from supported data. Expand fare/baggage/refund/tax details; unknown is explicit. Do not make a flight look fully priced when fees or party coverage are incomplete.

Separate three content classes visually and semantically:

1. Eligible selectable cash quotes with identity, freshness and price completeness.
2. Cached/discovery observations that help exploration but cannot be selected as bookable fares.
3. Traveler-entered planning estimates, labeled as user assertions rather than provider evidence.

The selected option has a clear state. Compare meaningful alternatives using aligned fields, with mobile comparison grouped by option and a clear field order. Do not add a synthetic trend chart without observations. Date bands retain their observed/cached meaning and coverage limitations.

Selection flow: inspect → Preview change → server-computed affected totals/payment strategy → Apply change when required → updated workspace → explicit save revision. Read-only preview must not mutate the plan. Prevent stale proposals from applying after another relevant change. An external provider link is labeled for verification; the app never executes booking.

## 7. Stays

**Job:** choose a practical location/property and understand comparable price conditions.

Show dates, guests/rooms and key stay preferences. On desktop, property/neighborhood exploration may use a list and map; full rate comparison can use the main width. Supported filters and sorting must reflect actual available fields.

A property row can show real licensed imagery, location, supported amenities, supported rating with source, price and coverage. No generated room photograph or invented star rating. Multiple rates for the same property align dates, occupancy, room/rate conditions, cancellation, currency, taxes and fees before being called comparable. Otherwise label the mismatch.

Flexible stay windows show date bands and price scope without claiming global cheapest inventory. Use wording such as the cheapest supported observed window only when the backend supplies that result.

Selection and traveler-total estimates use the same preview/approval principles as Flights. User totals require the contract's scope and payment-channel assumptions. A changed stay updates the relevant budget and payment assignment from the server; it does not silently rewrite every day or fabricate commute estimates.

## 8. Costs & points

**Job:** understand the complete plan's financial strategy and its trade-offs.

Use a readable ledger, not a bank dashboard. Default order:

1. Trip cost: gross cost, discounts, fees/forex, rewards value, effective cost, cash outlay now, deferred value; each field rendered from the report.
2. How to pay: recommended card/channel/offer for each actual expense; benefit breakdown and grounded explanation.
3. Cash versus points: recommendation and actual supported alternatives, opportunity cost, taxes/surcharges where supplied.
4. Transfer plan: required verification first, then paths/ratios/timing/bonus/shortfall/leftovers as supplied.
5. Other card offers: conditional unheld-card information below the complete owned-card strategy, when the gated data supports it.
6. Assumptions, provenance and required disclaimers, also linked from the relevant claims above.

Financial rows align labels and tabular numbers. Strong emphasis belongs to the decision and actual out-of-pocket requirement, not a giant unsupported savings percentage. A selected comparison row may use a quiet tint and clear selected text. No count-up or digit rolling is added to the new operational workspace; see the historical-spec conflict in DELIVERY.md before changing legacy behavior.

Runner-up disclosure includes the backend-provided delta and reason. Preserve cap fall-through/shared pool explanations and offer exclusions. Show unknown or not applicable distinctly from zero. Do not sum categories, recalculate reward values or infer exchange rates in the UI.

Held-card welcome status appears with the relevant payment line and detailed explanation. Unknown opening/prior-spend information stays unknown. Conditional spend contribution is not a guarantee that the offer threshold will be met.

Unheld-card information never outranks owned-card strategy or claims approval likelihood. Preserve prescribed eligibility/exclusion text and informational framing. No affiliate/application CTA is introduced.

Transfers have REDEEM, PAY_CASH and NO_DATA states. Verification before transfer is visually dominant. The existing checkbox-gated instructional steps remain; the checkbox acknowledges a user action and does not verify availability. Do not equate a valid mathematical transfer path with award seats. All execution happens outside the app.

## 9. Checklist and readiness

**Job:** know what must be checked before independently booking or transferring.

Use an ordered readable checklist with supporting links and evidence. Preserve the contract's step order and verify-before-transfer priority. A checkmark means the user marked a task, not that the app observed a booking, payment or transfer. If completion is in-memory only, do not imply persistence across sessions.

Critical issues also appear in their affected section; Checklist is not a hiding place for stale prices. Broken/missing links receive an honest disabled/explanatory state, not a fabricated provider URL. External links make their destination clear. Do not use a “Book now” button that looks like an in-app purchase.

## 10. Conversation after planning

**Job:** express intent and understand decisions in the context of the visible plan.

Keep messages readable at 16/24 and distinguish user text, system status and assistant explanation without enormous avatar bubbles. A compact composer has a label, send state, pending state and error recovery. Preserve draft text across panel toggles within permitted state. Stop fake typewriter playback of an already complete answer.

Requests map to the existing typed categories: deterministic edit, scoped replan, provider-invalidating change, wallet/objective change, explanation, profile proposal or clarification. A request such as “make this day slower” needs a concrete scoped proposal when the contract requires it, not an immediate animated rewrite.

Proposal anatomy: what changes, which dates/items/domains are affected, supported consequences, what remains uncertain, Apply/Reject or equivalent prescribed controls. No speculative monetary difference before server preview. A profile proposal explicitly names the durable preference change. Broad provider requests require the applicable confirmation; backend work continues only within authorization.

On success, update the shared artifact and a concise message. On refusal, explain the supported reason and preserve the plan. Conversation must not become a second source of truth or obscure a more recent direct edit.

## 11. Wallet

**Job:** maintain card product references and manually supplied balances used by planning.

Use an understandable list/grid with issuer/product text, nickname, allowed optional details and editing controls. Keep decorative bank-card art abstract and subordinate; never imply bank synchronization or render sensitive card credentials. Display the balance's manual nature and appropriate timestamp if actually recorded.

Allow supported add/edit/remove actions; pooled currencies follow backend semantics. Do not visually add duplicated pool balances into a larger total. Empty wallet supports the complete cash-only experience rather than blocking trip planning. Unsupported cards enter the existing clarification path.

Welcome-window fields stay contextual to a held card. Changes do not silently recalculate already-saved revisions. Explain how the updated wallet will affect a new plan or an explicitly approved workspace recomputation.

## 12. Profile, authentication and privacy

Separate travel preferences from account/security settings. Preferences show editable categories and explicit consent-based persistence. Sensitive actions such as account deletion use a clear confirmation with the actual consequences. Data export reports real preparation/download success, not a toast before the operation completes.

Sign-in/registration/logout use supported APIs. Preserve return context where authorized; expired-session errors do not discard a current form silently. Password requirements and error messages match the backend. Do not add social login, email verification or recovery flows without implementation support. Never expose whether an email exists if the backend deliberately uses uniform authentication errors.

Global account screens use the neutral theme; a travel destination does not recolor the entire security experience. Keyboard, password-manager and browser form behaviors remain conventional.

## 13. Saved trips and revisions

Save means the supported explicit operation. A new immutable revision retains the exact report/provenance from that moment. Show revision date and age prominently enough that an old plan cannot look current. Reopen read-only historical snapshots faithfully; do not quietly coerce missing old fields into new claims.

Rerun is a distinct action and can obtain a new result; merely viewing history does not refresh inventory. Compare revisions only to the extent actual contract data supports it; no frontend financial deltas invented for visual polish. Delete trip and delete account are separate operations.

## 14. Shared edge cases

| Case | Required design response |
|---|---|
| Long venue/destination names | Wrap without covering actions; full name in details/accessibility name |
| Many days/activities | Efficient day navigation and stable selection; do not render an enormous tab row |
| Different currencies | Always retain currency; no unqualified totals or client conversion |
| Missing amounts | Explicit unavailable state, never 0 |
| No points / no cards | Complete cash-only plan and honest optional upgrade path |
| Unavailable awards | No-data explanation and verification path, not fake seats |
| Expired quote | Visible stale/expired status; block selection if contract requires |
| Concurrent edit | Preserve canonical state, identify conflict, require refresh/review |
| Save fails | Applied workspace remains distinguished from unsaved revision |
| Image fails | Stable text-led composition and reserved geometry |
| Map fails | Usable ordered place list and available geographic fallback |
| Forecast unavailable | Honest unavailable state; no climate-as-forecast substitution |
| Reduced motion / keyboard | Immediate meaningful state with complete task access |

The design is incomplete if these states are only backend errors with no considered presentation.
