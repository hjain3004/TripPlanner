# Design system

> **15 November update:** Read [the cinematic-direction review](../cinematic-direction-2026-11-15.md) first. It revises the proposed visual direction, primary payment placement, summonable post-plan chat, capability-based navigation and scene workflow. Older prescriptions below remain background where they conflict; authoritative project specifications are unchanged.

Companion to [the handoff](README.md). Values are design defaults to validate in the existing token system; no CSS or product changes are made here.

## 1. Visual direction

Mood: light, composed, inviting. Structure: editorial neo-brutalism. Subject: a real journey with places, timing, money and choices.

Use square editorial surfaces, decisive ink rules, restrained hard offset shadows, destination artwork, and readable contemporary UI typography. Keep the postcard's physical character at the outer framing level. Internal rows and controls should organize content without creating nested boxes everywhere.

The visual hierarchy is: destination/trip identity → current task → relevant choice → supporting details → evidence. Evidence may be smaller but cannot become illegible or absent. A critical warning takes priority over aesthetic hierarchy.

### What makes this specific

- A day structure that connects to a route and place selection.
- Cash-now, effective-cost and deferred-value distinctions with precise labels.
- Payment guidance attached to actual spend lines.
- Clear relationships between flights, stays and their itinerary dates.
- Postcard imagery attached to actual trip identity rather than unrelated decoration.
- Changes that show their effects on the existing plan.

Generic gradients, sparkles, orbiting AI logos, repeated icon-heading-description cards, fabricated testimonials and dashboard statistic tiles cannot stand in for those relationships.

## 2. Typography

Keep the established families: **Poiret One** for approved display roles, **Schibsted Grotesk** for UI, **Roboto Mono** for actual metadata. Do not import another font because a MotionSites example uses it. Do not rename the product to a template brand.

| Role | Default size / line height | Weight / tracking | Use |
|---|---|---|---|
| Destination cover title | 40/44 desktop, 32/36 mobile | Existing display role, 400; no faux bold | Overview cover and approved large marks |
| Functional page title | 28/34 desktop, 24/30 mobile | UI 600, -0.02em | Wallet, preferences, dense workspace heading |
| Section heading | 20/26 | UI 600, -0.01em | Day heading, comparison section |
| Item title | 16/22 | UI 600, normal | Venue, property, selected option |
| Body | 16/24 | UI 400, normal | Reading and form content |
| Compact row text | 14/20 | UI 400/500, normal | Supporting itinerary/comparison content |
| Evidence/metadata | 13/18 | UI 400; mono only for codes/time/trace | Provenance, airport codes, timestamps |
| Financial emphasis | 24/30 primary, 16/22 rows | UI 600, tabular numerals | Backend-provided totals and comparison values |

All values are CSS-pixel-equivalent targets implemented in rem. Honor user font scaling. The current theme exposes larger fluid headings; use component-role tokens for dense app headings instead of globally shrinking marketing/display tokens. Add scoped tokens through the existing token architecture if needed, with a documented mapping.

Poiret's existing stroked display treatment must be visually tested at the actual size; never shrink a large stroked mark into a cramped control. Functional headings can use the UI family immediately. No new display face is necessary for the first slice.

Use sentence case for UI labels. Avoid all-caps paragraphs, exaggerated letter spacing, fake technical eyebrows and decorative section numbers. A day number, itinerary order or real step index carries information and is appropriate. Let long destination/venue names wrap. Do not truncate the only accessible copy of a name. Keep prose around 60–70 characters per line when practical; compact tables need their own measure.

## 3. Color and themes

The user's cosmic-latte/sage/burgundy/amber examples indicate a level of sophistication, not a palette. Do not reproduce them as a checklist. Do not infer a scientifically guaranteed emotion from a hue name.

Use the existing semantic roles: bg, surface, surface-raised, text, text-muted, border, primary/on-primary, accent roles, warning, danger, success and savings. No raw color literals in app components. Existing Natural and Japan packs supply starting values; exact production values remain in theme files rather than duplicated here.

| Layer | Remains stable | May vary by destination |
|---|---|---|
| Functional system | Text hierarchy, control states, meaning of warnings, placement and geometry | Carefully validated semantic color values |
| Editorial system | Postcard frame, crop conventions, caption hierarchy | Illustration/photography, restrained surface tint, accent relationships |
| Content | Evidence standards and readable structure | Place names, route, season, dates, subject details |

Default: Natural for global Trips/Wallet/Profile and unsupported destinations. Japan only when the explicit approved country-code resolver permits JP. New country packs require allowlisting and their existing release checks. A Singapore fixture does not grant permission to label Japan art as Singapore. Until Singapore artwork/theme is approved, use Natural and correctly identified content.

Build country packs first; city/season imagery can vary within a pack. A distinct city/season token palette needs a brief and validation, not ad-hoc component colors. For multi-destination trips use the neutral functional shell, with local art at destination boundaries; never re-theme on scroll or map hover.

Large surfaces stay low-chroma. Retain enough lightness difference to distinguish page, content and selected states. Use dark ink for primary actions; imagery can carry richer color. Do not force every image into the accent hue. Limit small high-chroma emphasis to the actual selection/action rather than assigning a different bright color to every section.

Contrast is measured per rendered pairing, including selected, hover, disabled explanatory text and map overlays. Body text target at least 4.5:1; large text at least 3:1; meaningful control boundaries/focus indicators at least 3:1 against adjacent colors where applicable. These targets do not claim current tokens pass. Color is never the only state signal. Missing contrast evidence is a validation task, not permission to claim AA.

## 4. Geometry, depth and spacing

Spacing vocabulary: 4, 8, 12, 16, 24, 32, 48 CSS px equivalents. Use 8–12 within a field group; 16 between related rows/groups; 24–32 between sections. Avoid independently invented spacing scales per agent.

| Element | Default |
|---|---|
| Main editorial panel | Square corners; existing 2px destination-ink frame where framed |
| Internal divider | 1px semantic line; no independent offset shadow |
| Postcard/featured trip surface | Existing zero-blur shadow-1 token; shadow-2 reserved for exceptional editorial emphasis |
| Ordinary row, table cell, field | No hard shadow by default |
| Buttons/inputs | Existing square geometry; at least 44px target height, 12–16px horizontal padding |
| Icon action | 44×44 target; icon typically 18–20px; visible accessible label or name |
| Chip/route node | Existing semantic round exception; selected state also includes text/check/shape |
| Panel padding | 24px desktop, 16px mobile |
| Global gutters | 24px desktop, 20px tablet, 16px phone |
| Focus | Visible token-based ring, approximately 2px with 2px separation; never hidden under sticky regions |

No border-plus-soft-shadow soup. Hard offset shadows are earned by the requested neo-brutalist world; use them selectively. Do not import MotionSites' pill buttons or 40px card radii into the whole system. Existing required alert/notch accents are not removed just because a skill dislikes a motif.

Prioritize one framed container with structured interior over cards within cards. Dense data may be a table; a venue may be a row; a trip cover may be a postcard. Consistency means coherent roles, not forcing every object into one rectangle.

## 5. Responsive shell

Wide app content may expand to 1760px with equal outer gutters. Do not apply the old narrow report max-width to the workspace. Width thresholds are composition defaults and should be driven by available content space as well as viewport.

| Width | Layout |
|---|---|
| 1440+ | Conversation 288–320px; 24px gap; remaining main area splits itinerary/map, each at least ~360px where space permits |
| 1200–1439 | Conversation 272–288px; main list/map split only if minimums fit; otherwise show list/map switch without shrinking text |
| 768–1199 | Conversation opens via a persistent labeled control; main area defaults to one substantial working view; list/map switch |
| Below 768 | Single-column task view; place details as sheet; conversation as dedicated sheet/view; compact trip navigation |
| 320 / zoom stress | Reflow, wrap labels and simplify column composition; preserve every action without page-level horizontal scrolling |

Default global header 56px. Compact trip header typically 88–112px desktop and content-driven on mobile. Trip tabs target 44–48px. These are minimum/planning heights, not fixed boxes that clip wrapped content. Do not consume most of a short laptop screen with chrome. At short heights, reduce decorative cover space before reducing content text or target sizes.

On phones, use a labeled **Trip section** selector showing the current section, with all six section names available through the existing accessible select/navigation primitive. Desktop uses visible labeled tabs. Do not let individual screen owners invent different mobile navigation patterns. Preserve navigation semantics and return focus appropriately; a compact control must not make the other sections undiscoverable.

Prefer document scrolling for reading/comparisons. An itinerary-map workspace may have a bounded list region and map on desktop when it fits; avoid more than one nested scroll area per pane. Every scroll area has an accessible name and visible focus; browser scrolling remains native.

Z-order roles: page content → sticky navigation → map controls within their map → popovers → modal/sheet → urgent toast. Use the existing overlay system and named levels. A map control never paints above a modal; a popover never clips inside a card's overflow frame.

## 6. Component inventory and responsibilities

These are conceptual names; reuse equivalent existing components rather than duplicating them.

| Component | Owns | Must not own |
|---|---|---|
| TripHeader | Identity, brief action, save/revision state | Cost calculation, fabricated booking state |
| TripNavigation | Current section and route/view access | Hidden feature gating based on visual taste |
| ConversationPanel | Messages, typed controls, pending proposals | Independent copy of canonical trip state |
| ItineraryTimeline / RouteSpine | Day grouping, item operations and selection | Invented transit times or geocoding |
| PlaceDetails | Full name, factual imagery, supported details, evidence, actions | Assumed opening times/photos/ratings |
| TripMap | Admitted positions, day/selection linkage and framing | Fabricated coordinates or route precision |
| DecisionLedger | Comparable options and explicit trade-offs | New financial arithmetic/ranking |
| MoneyText | Existing canonical formatting | New optimizer/FX logic |
| PaymentStrategyCard | Assignment, channel, offers, explanation, runner-up | Card eligibility inference |
| TransferPlanPanel | REDEEM/PAY_CASH/NO_DATA, verify-first, supported steps | Executing transfers or implying seats exist |
| TrustChip / EvidenceBadge / ProvenanceBand | Source and trust meaning beside claims | Promoting sample/cached/recomputed to live/verified |
| WhyThis | Expandable grounded explanation | New numerical claims |
| SaveRevisionControl | Supported explicit save and conflict/retry states | Pretend autosave |
| Empty/Error/PartialState | Clear limitation and supported next action | Hiding unsupported features with blank space |

Every interactive component needs default, hover where applicable, focus-visible, pressed/selected, disabled, pending, failure and success behavior. Disabled controls explain why when the reason is not obvious. Use actual disabled semantics; do not rely on opacity.

## 7. Content and evidence language

Use verbs and objects: Build my trip, Edit trip brief, Show day route, Compare flights, Preview change, Apply change, Save revision, View source. Use Update explanation only when that operation exists and is explicitly requested.

Do not display internal terms such as kernel, adapter, CAS, tool call or schema to travelers. A trace identifier can live in error details. Do not invent a friendly explanation that contradicts the actual error.

Examples of appropriate state wording (map to actual backend meaning):

- Updating costs… / Costs updated / Couldn’t update costs. Your previous plan is still available.
- Sample price — verify before booking.
- This estimate was entered by you.
- Weather context unavailable.
- Climate information — not a forecast.
- Explanation predates your last edit.
- Changes applied. Save a revision to keep this version. (Only if this is the actual persistence model.)

Keep legal disclaimers verbatim. Keep applicable source attribution where the licence requires it, including on maps; no skill's footer-only credits rule overrides attribution. Do not hide source, verification date or required confidence behind a tooltip-only affordance.

Avoid fake typing of completed messages, rotating buzzwords, fabricated praise, synthetic customer counts, gamified savings celebrations and repeated “AI-powered” labels. Wit, if used, comes from the existing approved content pack and pauses appropriately; it must not make errors or money feel unserious.
