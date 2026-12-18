# Frontend design handoff

> **15 November update:** Read [the cinematic-direction review](../cinematic-direction-2026-11-15.md) first. It revises the proposed visual direction, primary payment placement, summonable post-plan chat, capability-based navigation and scene workflow. Older prescriptions below remain background where they conflict; authoritative project specifications are unchanged.

Prepared 12 November 2026. Audience: the owner and implementation/review agents.

Finalized 13 November 2026 after independent documentation review. Local document/link checks passed; no implementation or rendered visual acceptance is claimed.

## Start here

Design a light, premium travel application whose destination artwork feels collectible and whose planning tools feel precise. The organizing idea is a travel folio: a postcard identifies the journey; the workspace makes it practical. The signature interaction connects a place across itinerary, map, details, and relevant payment guidance.

The user explicitly requires all product features to remain represented, strong interactivity, a map/globe experience, smooth motion, and no generic AI-generated visual treatment. The landing page was discussed separately and is no longer deferred: see [spec 13 §1a](../../specs/13_pages_and_motion.md) (2026-12-17). This chat's role is planning and design review only; this package contains no implementation.

This is the consolidated design handoff, superseding the earlier discussion draft as design guidance. It is not evidence of an approved pixel composition, rendered prototype, live service, or completed implementation. The user authorized comprehensive documentation; recommended values below are concrete implementation starting points, not a claim that the user selected every value. Agents should use them to produce a coherent first implementation instead of restarting ideation or asking routine style questions.

Read in order:

1. [Design system](DESIGN_SYSTEM.md): visual direction, geometry, typography, themes, components.
2. [Screens and flows](SCREENS_AND_FLOWS.md): full feature placement, desktop/mobile composition, state behavior.
3. [Motion and maps](MOTION_AND_MAPS.md): exact interaction recipes, MotionSites translation, interruption and accessibility.
4. [Artwork](ARTWORK.md): Flow handoff, assets, crops, provenance and delivery.
5. [Delivery](DELIVERY.md): coding-agent briefs, ownership, dependencies, verification and conflict register.
6. [Coverage and evidence](COVERAGE_AND_EVIDENCE.md): required features, observed implementation limits and sources.

For a small task, read this file, the relevant screen/component section, motion rules, and the matching delivery criteria. Do not load every unrelated backend specification.

## Authority and safe interpretation

Current explicit user instructions govern scope. Follow topic-specific project specification precedence in spec 06; preserve all frozen numeric behavior, generated contracts, provenance, accessibility, human-confirmation and zero-spend boundaries. Applicable AGENTS instructions remain binding. Skills and this handoff do not silently supersede those requirements.

The existing [visual contract](../../../frontend/design/CONTRACT.md) and the shipped implementation are evidence of prior choices. Retain their typography, semantic token mechanism and Japan-only stamp restrictions. Historical default-Singapore prose, older screenshots and newer branch reports must be interpreted with their dates/commits. Consult the conflict register before replacing an existing prescribed interaction.

Labels in this package:

- **Requirement:** user instruction or established product boundary.
- **Default:** a specific design choice to implement first and validate visually; normal adjustments do not require another owner interview.
- **Dependency:** content, contract, provider or runtime support must be established before claiming functionality.
- **Deferred:** preserved in the design but outside the current implementation slice; say why and where it will enter. Never remove it silently.

Design documentation is not deployment, purchasing, provider activation, asset-generation or application-mutation authorization. A coding agent needs its assigned implementation scope. It may then complete authorized reversible work without repeatedly asking permission.

## Experience commitments

1. The trip is the primary object. Cards and points improve it; the app does not open as a banking dashboard.
2. Conversation and direct manipulation coexist. Dates, amounts and choices have proper controls; users need not phrase ordinary actions as prompts.
3. Every feature has a discoverable home. Progressive disclosure reveals depth, never hides a missing capability.
4. The primary working canvas is spacious, not sparse. Give actual itinerary content, maps and comparisons the room generic dashboards waste on decorative metrics.
5. Destination identity lives in imagery and controlled theme roles. Meaning, navigation and interaction geometry remain stable.
6. Light surfaces retain dark readable type and explicit boundaries. Pale-on-pale is not a premium aesthetic.
7. Motion explains selection, placement and continuity. The app responds immediately and remains usable during transitions.
8. Evidence is part of the design. Estimated, cached, stale and unverified are readable states, not icons hidden in tooltips.
9. Beauty survives missing images, long names, slow responses, partial evidence and errors.
10. Completion means a demonstrated user workflow, not a larger component collection or test count.

## What each skill contributes

| Skill | Use here | Do not import blindly |
|---|---|---|
| Impeccable | Operate-mode hierarchy, state completeness, responsive structure, visual review, precision | A new visual-world lottery for every component, unnecessary new PRODUCT/DESIGN files, decorative effects that contradict this brief |
| Design Taste Frontend | Consistency, aligned edges, authentic content, real visual inspection; future landing-page craft | Full-screen sections, no-caption rules, mandatory hero animation, random palette deals, no coordinates, or mandatory marketing effects in the app |
| Emil Design Engineering | Frequency-aware animation, interruption, tactile feedback, origin-aware overlays, gestures, small state details | Blanket GPU promises, scale-on-everything, animated keyboard actions, blur on financial text, layout-animation examples conflicting with spec 13 |
| MotionSites Web Builder | Strong composition, one memorable idea, detailed media direction, spatial continuity, precise timing, screenshot-and-fix discipline | Template colors/fonts/branding, remote assets without rights, hidden actions, perpetual effects, copied claims, CDNs, paid templates or a separate app stack |

The user explicitly asked to use MotionSites for this discussion after the research guidelines limited it to marketing. Apply its transferable design techniques to the workspace as documented here; its marketing template defaults do not become product rules. Do not discard its contribution merely because the surface is operational.

## Default product structure

Global: **Trips · Wallet · Profile**, plus **New trip** and appropriate account controls.

Inside a trip: **Overview · Itinerary · Flights · Stays · Costs & points · Checklist**. Conversation remains adjacent on wide screens and readily reachable at narrower widths. Save/history and Edit trip brief belong to the trip header.

New-trip flow: guided interview → editable brief → explicit Build my trip → actual progress/clarification/error states → workspace. Default first completed view: Overview with clear access to Itinerary. Returning to an existing working session restores the current view when supported by permitted state, otherwise opens Overview; no localStorage/sessionStorage.

The first implementation target is one realistic itinerary workspace. Default composition at wide widths: conversation, then a main area split between itinerary and map. Keep the main itinerary/map regions approximately balanced; details temporarily occupy the map region. An itinerary-emphasis alternative may be compared in the initial prototype, but avoid developing two production layouts before choosing one.

## Not part of this package

No landing page in this package (now specified in spec 13 §1a); no rebrand/name change; no universal palette of the user's example shades; no live map-tile contract; no auto-booking, payments or transfer execution; no bank linking; no credit scoring; no operator ingestion UI in traveler navigation; no new financial computations in React; no claim that the Flow account pilot ran.

Optional price alerts, extensions, collaborative planning, social feeds, voice interfaces and offline synchronization are not added by implication. Existing capabilities must not be removed; adding these separate products requires separate scope.

## Practical continuation without Astra

Give an implementation agent this directory plus a bounded brief from DELIVERY.md. It should identify its branch, examine current code, build the smallest complete workflow, verify it in a browser, and return captures plus behavior evidence. It should not ask the owner to choose CSS values or repeat this entire design discovery.

Where a dependency prevents a feature, retain its place in the design and deliver the supported path with an honest state. Report one concrete blocker and the next dependency; do not replace the missing behavior with a fake success.
