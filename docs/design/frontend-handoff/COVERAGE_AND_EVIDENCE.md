# Coverage and evidence

This is a design coverage ledger, not a live acceptance report. Evidence was inspected read-only on 12 November 2026. No backend/frontend tests, provider requests or new browser captures were run for this documentation task. Historical reports retain their own commits and limitations.

## 1. Capability coverage

| ID | Required capability | Design home | Evidence/dependency interpretation |
|---|---|---|---|
| F01 | Trip input and flexible dates | Guided setup / Edit brief | Existing wizard and newer conversation route evidence; preserve actual branch contracts |
| F02 | Interests, pace, food, accessibility and stay/flight preferences | Setup / Profile | Conversational design specifies these; no additional inferred memory |
| F03 | Cards and loyalty balances | Wallet / setup | UI route evidence in newer worktree; balances manual |
| F04 | Review and mandatory build confirmation | Trip brief | Explicit conversational requirement |
| F05 | Real progress, clarification, failure and resume | Planning state | Use actual job/session contract; cancellation/resume not invented |
| F06 | Day itinerary and place details | Itinerary | Existing editable itinerary source/report evidence |
| F07 | Add, remove, replace, reorder, move and recompute | Itinerary | Existing operations; retain concurrency and stale prose semantics |
| F08 | Place discovery/search | Itinerary add/replace | Existing catalog/search seam; provider status not inferred |
| F09 | Interactive map | Itinerary / Stays | Existing TripMap/MapLibre seam; actual data configuration must be checked |
| F10 | Interactive globe/journey overview | Geographic exploration | New user-requested design; engine/performance decision pending, not implemented by this document |
| F11 | Flight options and alternatives | Flights | Newer backend report covers selection/preview; frontend integration not established here |
| F12 | Flight flexible-date observations | Flights | Cached observation is non-bookable and not a current quote |
| F13 | Stay windows, neighborhoods and properties | Stays | Required target scope; available data/support must be verified per field |
| F14 | Comparable same-property rates | Stays | Compare only matching dates/occupancy/room/rate/tax scope |
| F15 | Traveler-estimate selection and preview | Flights / Stays | Documented newer API path; explicit user assertion, not live inventory |
| F16 | Cash, fees, discounts, rewards, effective and deferred values | Costs & points / summary | Deterministic computed report fields only |
| F17 | Card/channel/offer per spend and alternatives | Costs & points / payable item | Existing optimizer/report components; no new arithmetic |
| F18 | Cash-versus-points comparison and opportunity cost | Costs & points | Backend computed outputs and evidence; don't infer from a transfer path |
| F19 | Award evidence and transfer steps | Costs & points | Award availability separate; verify-first; all REDEEM/PAY_CASH/NO_DATA states |
| F20 | Held-card welcome window | Payment strategy / Wallet | Backend slice documented; current approved offers may be absent |
| F21 | Unheld-card conditional information | Separate section after held strategy | Gated backend assessment documented; no application or eligibility prediction |
| F22 | Booking/verification checklist and links | Checklist / relevant sections | No in-app booking/payment/transfer execution |
| F23 | Source, confidence, freshness and assumptions | Every relevant claim | Required throughout; unchanged legal disclaimers |
| F24 | Post-plan natural-language requests/proposals | Conversation beside artifacts | CP4 backend report explicitly leaves UI acceptance pending |
| F25 | Scoped replans/provider-invalidating/wallet changes | Proposal and approval flow | Requires actual existing operation and explicit confirmation where specified |
| F26 | Profile memory proposals | Profile / conversation | Consent-based; never silent inference persistence |
| F27 | Save/reopen/revisions/rerun/delete trip | Trips / header/history | Backend persistence evidence; full UI acceptance not claimed |
| F28 | Sign-in/register/logout/password behavior | Account | Existing backend APIs; no unsupported recovery/social login invented |
| F29 | Privacy export/delete | Profile/account | Required account boundary; actual supported APIs must be wired |
| F30 | Weather/forecast/climate context | Day context | Offline integration documented; live activation pending; no automatic replan |
| F31 | Destination-variable visual identity | Editorial covers and approved theme roles | Natural/JP baseline; new packs need existing acceptance process |
| F32 | Smooth interactive motion | Shared interaction layer | Authored recipes, not measured implementation |
| F33 | Responsive, keyboard, reduced-motion complete experience | All screens | Required, not optional polish |
| F34 | Account/provider/asset failure and stale historical state | All affected screens | Explicit recoverable state design |

## 2. Evidence inspected

Primary checkout: /Users/himanshu_jain/TripPlanner, claude/primary-checkout-snapshot, 998bf32. Unrelated modifications and untracked files were present and preserved. The current-state architecture documents in that checkout identify older October baselines and are not claims about current main.

Read relevant authoritative sources:

- [Product vision](../../specs/08_product_vision.md).
- [Implementation protocol](../../specs/06_implementation_protocol.md).
- [Frontend build/gates](../../specs/10_frontend_build_plan.md), [tokens/theming](../../specs/11_design_system_and_theming.md), [pages/motion](../../specs/13_pages_and_motion.md), [component contracts](../../specs/14_component_contracts.md).
- [Accounts/persistence](../../specs/17_accounts_and_persistence.md) and [welcome offers](../../specs/18_card_acquisition_and_welcome_offers.md).
- [Conversational planning design](../../superpowers/specs/2026-08-21-conversational-trip-planning-design.md).
- [Current visual contract](../../../frontend/design/CONTRACT.md), [frontend architecture](../../../frontend/ARCHITECTURE.md), [product primitives rationale](../../../frontend/ANTI_GENERIC.md), source tokens/package/routes, and [historical visual baseline notes](../../../frontend/design/refs/current/README.md).

Additional read-only branch evidence:

- auth-saved-trip-ui worktree at a9efea0: conversation, wallet, profile, plan and results component source. This is source inspection, not a fresh browser run.
- integrate-selection-acquisition-readiness worktree at 515c045: reports for flight_selection_budgeting, hotel_selection_budgeting, cp4_backend_actions, a4_closure, held_card_welcome_status, card_acquisition_case_b and weather_planning_integration. Each report describes its own source branch/commit and should be read before applying status to another checkout.
- fi3-review-dry-run worktree: docs/research/frontend_skill_usage_guidelines.md, the user's researched skill-selection guidance. The later explicit user request expands MotionSites' role in design discussion; existing safety and truth constraints remain.

Historical screenshots inspected earlier in the conversation include results-itinerary-happy-1440 and calm-route-hybrid-polish-1440. They are not current visual acceptance or approval of a final new composition.

## 3. Material limitations to preserve

- CP4 backend/API completion does not mean the synchronized conversation workspace has passed UI acceptance.
- Flight observation strings/discovery evidence remain non-bookable. The documented sample one-way/round-trip identity mismatch means not every retained sample is selectable; the separately labeled traveler estimate path is the demonstrated usable scenario in that report.
- Hotel selection/preview is documented offline. No live availability is established by this design review.
- Held-card welcome API defaults to unknown/no approved offer when approved offer data is empty. A positive welcome bonus example must not be invented for the production default.
- Weather context was integrated offline with live activation pending. Climate evidence is explicitly not forecast.
- Google skill ZIPs/workflow/export tooling exist; account upload, actual model generation and live quality pilot are not demonstrated here.
- The globe, final destination asset family and unified workspace layout are design requirements/proposals with remaining implementation work.

## 4. Skill/reference provenance

User-invoked skills:

- /Users/himanshu_jain/.codex/skills/impeccable/SKILL.md — Operate guidance, shape/new-work references, craft floor and review principles.
- /Users/himanshu_jain/.codex/skills/taste-skill/SKILL.md — visual consistency and browser finish discipline; marketing-specific rules restricted as documented.
- /Users/himanshu_jain/.agents/skills/emil-design-eng/SKILL.md — supplied by the user; interaction decision framework and Before/After/Why review format.
- /Users/himanshu_jain/.codex/skills/motionsites-web-builder/SKILL.md — supplied by the user; read examples index, Mostar Guide, Interactive Discovery, 3D Collectible Hero, technique index, selected chip/surface recipes, craft, spec template and review rubric.

The Impeccable context launcher returned permission denied earlier in this chat. Existing project context was read directly per its fallback. No launcher success, seeded direction, automatic design registry or skill browser gate is claimed.

The package is original project-specific prose, not a redistribution of the template library or its media. Skill installation/licensing records do not establish rights to all assets embedded in examples. No sponsored block is placed in product documentation.

Primary online technical references checked for this handoff:

- [Motion animation performance](https://motion.dev/docs/performance): acceleration depends on renderer/property and implementation; profile real behavior.
- [Browser animation performance](https://web.dev/articles/animations-guide): prefer compositor-friendly properties and inspect actual rendering costs.
- [W3C animation from interactions](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html): nonessential motion control; this particular criterion is AAA, while reduced-motion support is independently required here.

These references inform narrow technical caveats, not a claim that any new interaction was tested.

## 5. Review provenance for future work

For each implementation handoff record route, branch/commit, mode (fixture/replay/real local/live), viewport, theme, asset revisions, the exercised user path and unresolved dependency. Preserve actual failed checks. A proposal file, a skill checklist, a passing mock or a screenshot alone cannot establish complete product delivery.
