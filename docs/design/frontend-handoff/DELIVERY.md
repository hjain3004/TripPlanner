# Implementation and review handoff

> **15 November update:** Read [the cinematic-direction review](../cinematic-direction-2026-11-15.md) first. It revises the proposed visual direction, primary payment placement, summonable post-plan chat, capability-based navigation and scene workflow. Older prescriptions below remain background where they conflict; authoritative project specifications are unchanged.

## 1. Mandate for coding agents

Implement within the owner's assigned scope, in the existing application, using this package as design guidance. Preserve every specified product capability and all numeric/provenance/permission boundaries. Do not redesign from scratch, import a template application, or ask the owner to pick routine spacing/easing values.

This design chat does not implement or dispatch coding work. The owner can paste the briefs below into the agents they choose. No agent is authorized by this document alone to spend, activate a provider, publish, merge another branch, or change a frozen contract.

## 2. Establish the real base first

The primary checkout inspected here is claude/primary-checkout-snapshot at 998bf32, with unrelated user changes. It is not a safe assumption that it contains the newest frontend/API integration. The auth-saved-trip-ui worktree inspected at a9efea0 contains additional conversation/wallet/profile code. Other integration branches contain newer backend capabilities.

Before editing:

1. Read applicable AGENTS, DEVELOPMENT_WORKFLOW, DEVIATIONS, newest relevant report and the current milestone specifications.
2. Identify the intended implementation branch and its actual commit. Inspect existing route/component/API support. Use an isolated branch/worktree as appropriate; preserve all other work.
3. Read the current Next.js installed guidance as required by frontend/AGENTS. Package versions in a template or this historical checkout are not the installed SDK contract.
4. Run/open the existing supported local app or fixture workflow early. Capture its real state before broad changes. If it cannot run, name the exact dependency and keep preparatory work bounded.
5. Record the feature/API dependencies for the assigned slice. Code presence, MSW behavior, offline API tests and live acceptance are distinct evidence.

Do not refetch remote state or activate live providers merely to make a design claim. Local read-only branch inspection is sufficient to choose a safe implementation baseline with the owner’s existing project instructions.

## 3. Sequence: one useful vertical slice before broad parallel work

### Slice A — workspace foundation and itinerary

Owner: one frontend implementation agent. Deliver a runnable workspace using existing typed fixtures and supported itinerary operations. Reuse current components and state ownership. Include trip header/navigation, conversation region, day list/map selection, place details, costs summary, save-state distinction and a real verification warning. Required states: loading, populated, partial, failed edit and reduced motion.

Use the default layout in SCREENS_AND_FLOWS. An optional second itinerary-emphasis composition can help one bounded comparison; it must use the same content and controls. Do not maintain two production experiences or wait indefinitely for art. Natural theme and a correctly labeled existing asset/text-led cover are acceptable while the artwork pilot is pending.

Exercise: open the fixture trip → select a day/place → inspect the matching map/details → perform one supported itinerary edit → observe real recompute result or honest failure → inspect payment guidance and evidence. Clearly distinguish fixture APIs from a real backend. Preserve the existing application path until replacement is functionally demonstrated.

### Slice B — shared interaction and visual foundation

After the first slice establishes the shell, centralize approved component-role tokens, motion recipes and common states. Fix the concrete layout/state problems seen in Slice A. Do not build a speculative component library ahead of real screens. Integrate accepted artwork only after the asset handoff is complete.

### Slice C — parallel feature completion

Once shared shell/state contracts are stable, independent owners may implement conversation/account, travel comparison and financial views. Their boundaries are below. They must consume the same selected trip/report, proposal lifecycle and evidence components. No separate mini-app or new design system per owner.

### Slice D — integration and acceptance

Run the complete traveler path on the integrated branch and the existing applicable gates. Inspect desktop/mobile with actual content, then exercise keyboard, reduced motion and failure recovery. Use one independent review of the completed change as the project workflow requires. Fix demonstrated defects, rerun their workflows and complete required gates; do not add repeated broad audits as a substitute for delivery.

These slices sequence implementation; they do not reduce the complete feature map. Any assigned feature not delivered remains explicitly tracked by capability and dependency.

## 4. Ownership for 3–4 coding agents

| Owner | Files/concerns it should own | Must coordinate rather than edit independently |
|---|---|---|
| A: shell and integration | Shared trip workspace, navigation, canonical UI state boundaries, common components, token/motion additions, itinerary/map integration | API/generation changes; domain sections owned by others |
| B: conversation, account and saving | Guided setup, brief review, conversation/proposals, profile, wallet, authentication/saved-trip UI wiring | Shared header/tokens, backend state semantics |
| C: travel options | Flights/stays, evidence-class separation, comparison, selection preview/approval, weather presentation | Shared proposal lifecycle and money formatting |
| D: financial views and integration review | Costs/payment/points/transfers/checklist, held/unheld-offer placement, full-flow review after implementation | Kernel arithmetic, shared components owned by A |

With three agents, combine C and D or run financial work after the travel selection slice. D's review is independent only for work D did not implement; use a different reviewer for D's own changes. Do not call self-review independent.

Assign actual file paths after inspecting the chosen branch. The table is a responsibility boundary, not a demand to create named directories. A owns shared integration edits; other agents propose changes to A instead of concurrently editing the shell/token files.

Integration contract to agree before parallel changes:

- Canonical report/session/revision source and mutation owner.
- Selected day/place and hover-preview state, with no duplicated canonical report.
- Mobile navigation uses the shared labeled Trip section selector; desktop uses the shared labeled tabs.
- Pending/conflicting edit handling and stale-proposal semantics.
- Saved versus applied state and explicit revision save operation.
- Exact generated API types and mock/real transport mode.
- Shared evidence/money/error primitives and component styling roles.

These are UI responsibilities; do not invent a new domain model that competes with the backend.

## 5. Copy-ready first-agent brief

> Implement the first itinerary workspace slice described in docs/design/frontend-handoff/README.md and SCREENS_AND_FLOWS.md. Read project instructions and identify the appropriate current branch before editing; the primary snapshot may be old. Preserve existing user/worktree changes.
>
> Reuse the current Next.js stack, semantic tokens, generated types, fixtures, map and itinerary components. Build the default wide layout with conversation beside a main itinerary/map area, and the documented mobile list/map/detail/conversation adaptations. Include complete selection linkage, one supported itinerary-edit/recompute workflow, visible evidence, cost summary and honest save state. Do not change kernel math or imply live providers.
>
> Use the existing Natural/approved destination theme and available correctly identified assets. Do not generate or buy assets, add a new framework, install another animation/map engine or implement the deferred landing page. Apply the concrete motion rules only after basic interaction works. Record any specification conflict from DELIVERY.md rather than silently choosing a template behavior.
>
> Deliver a runnable local path, actual desktop/mobile captures, demonstrated interaction states and a concise limitation list. Label synthetic fixtures versus real backend execution. Complete existing applicable checks. Do not report component/test counts as product progress.

## 6. Follow-on agent briefs

### B — conversation/account/saved trips

> Implement the supported conversation, brief-review, account/wallet/profile and saved-trip flows using the shared workspace and existing contracts. Preserve mandatory Build my trip confirmation, explicit broad-change/profile approvals, manual balance semantics, explicit revision saves and historical report age. Do not create a chat-only replacement for the visual plan. Do not add unsupported auth flows or browser storage. Exercise sign-in/session expiry, resume where supported, a proposal approval/rejection, save/reopen and relevant error paths. Coordinate shell/API changes with their owners.

### C — flights/stays/weather

> Implement the documented travel comparison sections and the existing preview/approval paths. Keep admissible quotes, non-bookable observations and traveler estimates distinct. Show complete price scope and unknown fields; never infer taxes, baggage, availability or routes. Reuse shared map, evidence and proposal components. Weather is contextual and may be unavailable; climate is not forecast. Demonstrate the actual supported local path and a refused/stale selection, without activating live providers.

### D — financial experience

> Implement the cost ledger, line-level card/channel/offer strategy, runner-up explanation, cash-versus-points and transfer states, checklist, and supported welcome-offer UI. Render typed backend fields through existing formatting; no new financial calculations. Preserve cash-now/deferred/effective distinctions, verify-before-transfer and held/unheld separation. Exercise cash-only, no-award-data, stale evidence, incomplete welcome data and a successful computed strategy using existing fixtures. Retain disclaimers verbatim. Independently review the integrated work of other owners, and obtain independent review for your own changes.

## 7. Specification conflict register

This register prevents a later model from treating incompatible skill rules as simultaneous requirements. It does not edit read-only specs or silently waive frozen behavior. Log actual implementation departures in DEVIATIONS as required.

| ID | Conflict | Resolution for this handoff |
|---|---|---|
| C1 | Taste Skill requires full-screen sections, hero choreography, no captions, randomized palettes | Those are marketing-page instructions; app mode follows the user's task-first brief and project truth. Retain evidence captions/attribution; no palette lottery for app components |
| C2 | MotionSites examples use pills/glass/large radii/soft shadows and copied assets | Translate composition and interaction ideas into existing square postcard tokens. Verify media rights. No CSS reset, template application or remote media copied automatically |
| C3 | User wants globe; spec 13 originally excluded WebGL/Three.js effects. **Resolved:** three.js is allowed for a destination scene (2026-11-16) and for the landing journey (spec 13 §1a, 2026-12-17) | Preserve the interactive geographic requirement. Existing approved map is allowed; determine installed engine projection support. A three.js globe on the landing needs no further decision. In the planning workspace, a dedicated globe engine follows spec 13's one-scene rule. Provide map/list fallback and report the globe gap |
| C4 | Older specs require pinned results, count-ups, confetti and Lenis; current contract requests restrained motion; user now wants an operational workspace | New workspace defaults to immediate numbers and purposeful transitions. Keep legacy behavior intact until replacing its route is explicitly in scope; follow spec 06 precedence and record the bounded visual redesign. Do not silently delete a frozen call graph, intake sequence or contract while removing spectacle |
| C5 | Emil/Impeccable examples allow blur, height animation or custom scrollbars; spec 13 requires transform/opacity and no layout animation | Operational defaults use transform/opacity, final layout, native scrolling. No blurred financial text. A new exception needs its project decision and measured reason |
| C6 | Skill examples treat CSS/WAAPI/GPU or a Motion property as universally fast/slow | Verify installed behavior and profile. Use official guidance, not an unconditional acceleration promise |
| C7 | Old theme prose says Singapore; current visual contract is Japan plus Natural; user wants destination variation | Use actual approved allowlist and neutral fallback. No Japan image attached to Singapore data. New packs follow existing release criteria; no city-string guessing |
| C8 | Research guidelines reserve MotionSites for marketing; user later explicitly asks for it in this app design | Apply its spatial/composition craft as documented. Its generic promotional defaults still do not override app truth, accessibility or zero-spend limits |
| C9 | Skills encourage global initializers, DESIGN.md replacement, hooks or gates | This task is documentation only. Do not reset existing design systems/tooling as a side effect. Use current project gates; add only scoped artifacts needed for assigned implementation |
| C10 | Existing MoneyText/ANTI_GENERIC descriptions may simplify currency formatting | Reuse the actual approved formatter and currency contract; do not assume every currency has two decimals or copy arithmetic snippets from prose |

Only surface a blocking owner decision when it truly changes a frozen boundary, needs spend/credentials/legal approval/deployment, or cannot be resolved conservatively. Do not hold the whole workspace hostage to optional globe technology or an absent final image.

## 8. Acceptance: demonstrate behavior

| Scenario | Pass means |
|---|---|
| New trip | Supported controls collect required answers; edits survive Back; explicit review/confirmation starts planning |
| Planning failure/clarification | Correct recovery state, retained input and truthful progress; no fabricated completion |
| Populated itinerary | Readable days/items, all required data/evidence, usable map/list/details linkage |
| Itinerary edit | Supported operation updates canonical result, money and freshness correctly; rejected edit is recoverable |
| Flight/stay change | Non-bookable evidence cannot masquerade as a selectable quote; preview/apply/stale states work |
| Financial review | Values trace to computed artifacts; cash/deferred/effective distinctions and verify-first remain visible |
| Conversation change | Typed scope/proposal and required approval; synchronized artifact, no duplicate state |
| Wallet/profile | Manual and consent semantics hold; cash-only remains complete |
| Save/reopen | Actual persistence verified; historical values/age preserved; failed save never claims success |
| Mobile | Same capabilities through deliberate views/sheets, readable content and no keyboard obstruction |
| Missing assets/providers | Useful fallback without invented media, coordinates, prices or inventory |

A browser mock proves only mock-mode behavior. An API-only acceptance proves only that API path. A screenshot proves composition, not live service integration or smoothness. Report those distinctions plainly.

## 9. Visual and interaction review

Capture representative routes/states at 1440, 1024, 768 and 390px; add 320px and zoom/reflow stress where needed. Existing required 390/768/1440 gates remain. Include short-height desktop and long-content cases. Record commit, route, fixture/backend mode, viewport, theme, browser and reduced-motion setting alongside captures.

Inspect the actual images, not merely screenshot existence. Check: focal hierarchy; no wasted dashboard tiles; readable type; aligned edges; consistent control geometry; actual media crops; complete evidence; long names; empty/error/pending states; and feature discoverability. Do not substitute a new golden for an unexplained visual regression.

For motion, record selection → details → interrupted close/reopen → drag/edit → result. Test keyboard, touch and reduced motion. Inspect at normal and slowed speed. Real-device gesture checks are preferable; state when only emulation was available.

Use a Before / After / Why markdown table for UI-code review as Emil's skill requests. Findings must identify a concrete defect or observed usability issue. Do not invent arbitrary redesign requests after the agreed direction is implemented.

MotionSites' scoring rubric is useful as an editorial review aid, adapted to Operate mode: first-glance task clarity, signature continuity, typography, composition, color/contrast, media, purposeful motion, mobile, copy and state polish. A self-assigned score never overrides a broken workflow or mandatory gate, and no screenshot score is claimed by this documentation.

## 10. Existing technical gates and performance

Run the chosen branch's existing type/lint/contract/accessibility/browser checks relevant to the change and required milestone gates. If schemas change, API schema, generated client, fixtures and consuming UI ship together per spec 12. Do not edit generated types manually or weaken financial/provenance assertions.

Retain Gate F4 targets: LCP ≤2.5s, CLS ≤0.1, INP ≤200ms on the specified measurement path; Lighthouse accessibility ≥95 does not substitute for keyboard/semantic checks. Keep GSAP/Lenis/MapLibre/confetti out of initial JS as prescribed, loading only where needed. Measure the actual built route, not a blank fixture or one cached screenshot.

No new dependency just to satisfy a template. Confirm disk/runtime availability before large builds; reuse existing environments. If font/network setup prevents a local build, explain that exact failure instead of fabricating visual validation or silently swapping the approved font. A scoped local font solution must preserve rights and intended typography.

Accessibility review includes form labels/errors, focus order/return, no focus trapped by maps, dialog semantics, target sizes, reduced motion, contrast, semantic tables, screen-reader announcements and non-drag alternatives. Whole-map inert is not an acceptable way to make required controls disappear from the audit.

## 11. Completion handoff format

Return:

1. What the traveler can now do, through the actual route.
2. The demonstrated input/action/result and execution mode.
3. Desktop/mobile captures and, for motion, a recording or trace.
4. Remaining feature dependencies and exact limitations.
5. Required check results as pass/fail; explain failures.
6. Relevant files/branch/commit and any specification deviations.

Do not lead with lines of code, test totals, component counts or commit counts. Do not claim a complete frontend while required screens are only mock controls or disabled placeholders.
