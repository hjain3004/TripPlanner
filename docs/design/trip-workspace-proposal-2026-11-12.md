# Trip workspace — discussion draft

Date: 2026-11-12. Status: proposal for discussion, not an approved implementation brief.

Superseded as consolidated design guidance by [the comprehensive frontend handoff](frontend-handoff/README.md). Retained as the earlier discussion record; use the handoff for implementation planning.

This chat owns brainstorming, product design, planning, and review only. Coding and implementation belong to the user's other agents. Do not interpret this document as permission to implement, install dependencies, activate providers, or replace the current design contract.

## Design intent

A light, premium travel workspace with destination-specific artwork and a restrained neo-brutalist postcard identity. Preserve the full specified feature set. Calm comes from hierarchy and useful grouping, not removing capabilities. The user's example colors are not palette requirements. Landing-page design is separate.

Impeccable guides task-focused product design; Emil guides interaction feel; MotionSites informs selective spatial continuity and destination expression. Their examples do not override real product behavior, accessibility, factual provenance, or the existing stack. No palette, new font, animation library, or generated asset is selected by this proposal.

## Product navigation

- Trips: saved trips, resumable drafts where supported, revision age and status; New trip is the principal creation action.
- Wallet: owned cards, manually supplied points balances, card-specific details and welcome-window inputs.
- Profile: travel preferences and their consent history/controls; account, authentication and privacy settings.
- A selected trip opens its workspace. Trip-specific navigation is separate from global navigation.

Working labels for trip views: Overview, Itinerary, Flights, Stays, Costs & points, Checklist. These are proposed labels, not API or route names.

## Feature coverage

| Home | Required content and actions | Connections |
|---|---|---|
| Guided setup and Trip brief | Origin, destinations, dates/flexibility, travelers, budget, style, interests, pace, food, accessibility, flight/stay preferences, wallet and optimization priorities; amend answers; no-preference controls; explicit Build my trip confirmation | Profile preferences are reused transparently; this-trip-only and durable profile changes remain distinct |
| Trip overview | Destination cover, trip summary, selected flight/stay summaries, cost summary, unresolved constraints, evidence age, next required decision | Links to the exact day, option, financial section, or verification item |
| Itinerary | Day-by-day activities, timing/travel context, map, add/remove/replace/reorder/move controls, search for places, line-level payment guidance | Shared selection with map; details panel; recompute and explanation freshness |
| Flights | Cash options, segments, supported fare conditions, alternatives, date flexibility observations, selected option; eligible quote or explicitly labeled traveler-estimate selection flow | Preview cost/payment consequences, approve relevant changes; cached observations stay separate from selectable quotes |
| Stays | Neighborhood/property discovery, date bands, alternatives, comparable rates with occupancy/room/tax scope; supported quote or traveler-estimate selection | Map context and deterministic cost/payment preview |
| Costs & points: trip cost | Gross cost, discounts, fees/forex, cash due now, rewards/deferred value, effective cost, recommendation reasoning and supported alternatives | Visible compact summary elsewhere; all amounts from backend artifacts |
| Costs & points: how to pay | Card/channel/offer per expense, cap/exclusion implications, held-card welcome-window context | Inline guidance on relevant itinerary/flight/stay items; full explanation here |
| Costs & points: redemption | Cash-versus-points evidence, award status, transfer paths/ratios, timing, bonuses, shortfall and leftovers, verification before transfer | Award-seat evidence never implied by a transfer calculation; no transfer execution |
| Costs & points: other card offers | Conditional unheld-card information when supported, timing, costs, exclusions, assumptions | Clearly separated below the complete held-card strategy; no application or approval-likelihood claim |
| Checklist | Verify inventory, price scope and applicable terms; verify awards before transfer; supported external verification/booking links; unresolved decisions | Readiness is not a booked/paid/transferred status; task progress must match supported state persistence |
| Trip conversation | Explain a decision, request an edit, clarify ambiguity, propose scoped replans or broader changes | Visible beside artifacts on wide screens; explicit proposals/approval for changes requiring it; typed direct controls remain available |
| Save and history | Explicit save/new revision, reopen historical revision, rerun where supported, delete trip | Saved age and evidence age stay visible; no automatic claim of current prices |
| Wallet | Owned card references, nicknames/allowed optional fields, manual balances, welcome-window dates/prior-spend inputs where supported | Changes can require explicit recomputation; no bank linking or credential collection |
| Profile and account | Preference review/edit/consent, sign-in/out, registration/password behavior supported by backend, export/delete account data | No silent preference memory; expired-session and unsaved-work states designed |
| Weather context | Available weather/forecast/climate information and source/date/limits | Context near the relevant day; climate explicitly not forecast; no automatic weather-driven itinerary rewrite |
| Evidence throughout | Source, verification/retrieval dates, confidence, estimated/cached/stale/verify-required status, pricing completeness and assumptions | Essential labels remain beside claims; expandable detail adds evidence without concealing the status |

Operator financial-ingestion/review tooling is not traveler navigation. Optional alerts, browser extensions and loyalty OAuth are not silently added to this workspace scope.

## Desktop composition

1. Compact global header: Trips, Wallet, Profile and account controls.
2. Compact trip identity: destination artwork/title, dates, travelers, editable brief, save/revision state. Do not make a promotional hero consume the working viewport.
3. Trip navigation plus concise financial summary. Cash now and effective cost must be explicitly distinguished; points/deferred value are not cash savings.
4. During setup: conversation and typed controls beside the evolving brief. Providers/planning begin only after confirmation.
5. After planning: persistent conversation at the left on sufficiently wide screens; the selected trip view takes the main area.
6. In Itinerary, the main area contains a substantial day list and map. Day selection connects both. Details occupy the map's region temporarily or a contained overlay rather than creating a fourth narrow column.
7. In Flights/Stays, comparison content gets the width it needs. Retain a map where geographically useful; do not reserve a large map beside every financial table.
8. Costs & points uses clearly separated sections for total cost, payment allocation and redemption. These remain one discoverable destination, not a wall of equal-weight statistic tiles.

At intermediate widths, conversation remains readily accessible but can collapse; preserve drafts and selection. This adapts the existing conversation-beside-artifacts requirement to available space rather than replacing it with a chat-only flow.

## Mobile composition

- Preserve trip identity and current view with compact navigation.
- Itinerary and map are switchable views sharing day and place selection.
- Place details use a sheet with visible close control and non-gesture alternatives.
- Conversation opens as a dedicated view/sheet; returning restores the same day, selection and scroll context.
- Cost summary expands into the full financial view; avoid stacking several fixed bars above the keyboard.
- Every feature has a touch and keyboard-accessible path. No hover-only information or drag-only editing.

## Interaction and state rules

- Click/tap selection links itinerary, map and details. Hover may preview but does not commandeer the map camera.
- Manual map exploration retains camera control; explicit Show day route restores framing.
- Globe exploration is a user-requested design proposal, not an existing capability. Use it for journey-scale context; local maps for day planning. Availability of map data/runtime must be confirmed by implementers within the zero-spend boundary.
- Reordering previews placement immediately; show pending recomputation separately. Render financial changes only from confirmed backend output. Failure preserves a recoverable prior state.
- Direct manipulation and conversational edits target the same trip state. Broad changes show a concrete proposal and required approval before execution.
- Applied changes and saved revisions are different states. Do not imply autosave where only explicit save exists.
- Loading reports actual known stages; do not invent progress percentages or a guaranteed completion time.
- Plan missing-data, partial-provider, stale/expired-quote, cash-only, no-award-data, long-trip, long-label, conflict, failed-update, unauthenticated and reduced-motion cases.
- A selected destination theme may change editorial artwork/accent surfaces. Control meaning, state meaning and geometry remain consistent. Multi-destination chapters can carry local artwork without repeatedly recoloring the whole workspace.
- Existing Japan-only stamp restrictions remain binding. Postcard art is not evidence, verification, or a booking confirmation.

## Evidence and delivery status

This is read-only design research, not a live acceptance run or complete branch audit. Primary checkout: claude/primary-checkout-snapshot at 998bf32. Older CURRENT_STATE and frontend architecture docs identify historical commits and must not be read as November status.

- Existing UI evidence: primary /plan source and auth-saved-trip-ui worktree at a9efea0 include planning/results, itinerary components, conversation route, wallet and profile surfaces. Route/component existence is not proof of every live workflow.
- Backend/API evidence in integrate-selection-acquisition-readiness worktree at 515c045: reports describe saved-trip/revision operations, post-plan actions, flight/stay selection with preview/approval, weather context, held-card welcome status, and conditional acquisition assessment. These reports do not establish completed traveler UI for those capabilities.
- CP4 report explicitly says UI acceptance pending. Flight discovery observations are non-bookable; documented sample round-trip mismatch prevents claiming the retained sample is a selectable real round-trip quote. Traveler estimates are a separate supported scenario path.
- Welcome-status report says approved offer data is empty and the delivered default returns unknown/no approved offer. Do not design a default screen that fabricates available bonuses.
- Weather integration is documented offline with live activation pending. Maps/globe interaction does not imply live inventory, tracking or weather.
- The unified workspace, interactive globe, new postcard transition and final destination-variable visual system in this proposal are design work awaiting review and implementation.

## Planning sequence and handoff

Next produce low-fidelity compositions of the same content-rich itinerary workspace at desktop and mobile sizes. Compare information access and panel allocation before choosing colors or motion. No implementation is authorized by this draft.

The first representative scenario should include a populated itinerary, one selected place, a visible map, selected flight/stay summaries, a cost summary, a meaningful verification warning, an editable brief and a pending/failed edit state. Use existing clearly labeled fixtures for financial examples; never invent amounts for a mockup.

After the composition is chosen, develop its visual treatment and state-by-state interaction storyboard. Only then prepare agent handoffs with explicit ownership: shared components/tokens; workspace/map/itinerary; conversation/account/saving; flights/stays/financial views. API additions or unsupported behavior require a separately stated implementation dependency. No agents are dispatched by this plan.

## Source anchors

- docs/specs/08_product_vision.md: target capabilities, outputs, evidence and non-goals.
- docs/specs/17_accounts_and_persistence.md: wallets, revisions, account/privacy boundaries.
- docs/specs/18_card_acquisition_and_welcome_offers.md: held/unheld separation and constraints.
- docs/superpowers/specs/2026-08-21-conversational-trip-planning-design.md: setup, confirmation, consent and post-plan workspace.
- frontend/design/CONTRACT.md: visual roles, theme semantics and philatelic placement.
- Inspected branch reports: cp4_backend_actions.md, hotel_selection_budgeting.md, flight_selection_budgeting.md, a4_closure.md, held_card_welcome_status.md, card_acquisition_case_b.md, weather_planning_integration.md.
