# Motion, interaction and geographic views

> **15 November update:** Read [the cinematic-direction review](../cinematic-direction-2026-11-15.md) first. It revises the proposed visual direction, primary payment placement, summonable post-plan chat, capability-based navigation and scene workflow. Older prescriptions below remain background where they conflict; authoritative project specifications are unchanged.

## 1. Motion identity

The app feels responsive, physically coherent and calm. One signature links destination postcard → trip identity → itinerary/map selection. Small controls answer the user immediately. Spatial movement has a reason, a stable origin and a reversible destination.

This is not a request for animation everywhere. High-frequency operations receive less movement than occasional exploration. A strong designed moment and reliable everyday behavior reinforce one another.

The following timings are authored starting points, not measured performance claims. Tune them against the rendered interaction and actual devices, keeping the documented intent. Do not change every duration independently.

## 2. Motion roles

| Role | Default duration | Curve / behavior | Typical use |
|---|---|---|---|
| Immediate | 0ms | Direct | Keyboard selection/navigation, reduced-motion spatial changes, financial values |
| Press | 120ms in, 150ms out | Responsive ease-out | Physical button feedback |
| Quiet feedback | 160ms | Ease-out | Opacity/selection indicator |
| Small entry | 180ms | cubic-bezier(0.23, 1, 0.32, 1) | Anchored popover |
| Panel | 240ms enter, 180ms exit | cubic-bezier(0.32, 0.72, 0, 1) | Details drawer/sheet |
| Relocation | Target settle around 220–280ms | Damped, interruptible; minimal overshoot | Neighbor positions after a drag |
| Editorial continuity | 360ms, no delay | cubic-bezier(0.22, 1, 0.36, 1) | One trip-cover transition |
| Geographic framing | 300–450ms, user-triggered only | Map engine's supported ease, interruptible | Focus on place/day bounds |

Existing theme durations are 180/320/650ms in the inspected baseline. These role-specific values are proposals for scoped operational tokens, not permission to overwrite the shared base values used by existing screens. Reuse existing equivalents where they satisfy the intent; centralize any new motion roles.

Keyboard-initiated actions have no decorative transition or delay. Do not animate a tab indicator slowly behind keyboard focus. Reduced motion uses the final position immediately; a brief opacity change is optional only if helpful. Do not make users wait for a fade either.

## 3. Interaction recipes

### M01 — Primary button press

Trigger: pointer/touch press on an enabled action. Default: translate the visible button face 1px toward its hard shadow over 120ms; restore over 150ms. Keep the hit target stable. Do not shrink all text/control geometry and also translate it. Flat icon controls use a restrained pressed fill with immediate state, not a shadow invented for the effect.

Activation happens on the proper input event, not animation completion. Keyboard activation is immediate with a visible focus ring. Pending requests retain button width and a readable label. A successful check state reflects actual success. A disabled action does not animate as though it accepted the press.

### M02 — Destination cover to workspace

Trigger: explicit open of a trip from the collection. One image surface preserves its crop/focal point while translating/scaling toward the compact workspace cover. Default duration 360ms; title transition is a simple opacity change, no letter scramble. Main controls render and become usable immediately.

The next route must not wait for an image download or a fixed timeout. If shared-element continuity is unavailable, use a 160ms image opacity transition with stable dimensions; do not add another router or experimental dependency merely for this effect. No animation on history restoration/keyboard navigation; reduced motion is instant. Reopening the same trip repeatedly should not replay a theatrical entrance.

### M03 — Day selection

Trigger: day control. Active label/indicator updates immediately. The corresponding list content is available immediately; optional outgoing/incoming opacity treatment is 120–160ms with no stagger. Map emphasis follows the actual day selection. Camera reframes only if needed or explicitly requested; no automatic zoom for every hover.

Do not reset selection/scroll in unrelated trip tabs. Keyboard selection is immediate. Focus stays on the initiating control unless a navigation change requires focus on the new heading.

### M04 — Place selection and details

Click/tap a marker or row: update selection in all views immediately. If the marker is already visible, leave the camera alone. If offscreen, frame it with enough padding for open details. A 240ms details entry may translate 12px with opacity 0→1, or slide a mobile sheet from its actual edge. Do not scale from zero.

Quickly choosing another place updates the current panel; it does not queue close/open sequences. Escape/Close reverses from the current position and restores focus to the source. Preserve a close control on touch. When the panel represents the same region with different content, maintain its geometry and show pending content honestly.

### M05 — Dragging itinerary items

Pointer dragging tracks directly; do not put a spring between the pointer and the object being placed. Use existing drag primitives, pointer capture and multi-touch protection. Indicate an insertion slot; neighbors relocate smoothly with transforms. The drag preview may use the existing hard shadow, never a dramatic tilt.

On drop: settle around 220–280ms with negligible bounce. Start the supported mutation independently of that settlement. Block conflicting edits according to the existing concurrency model; reading, scrolling and inspecting remain usable.

On rejection/failure: explain the error and return to the prior valid arrangement or preserve the clearly marked pending state according to the contract. Announce moves and failures accessibly. Keyboard move buttons/options perform the same operation immediately; users never need to drag.

### M06 — Proposal preview and application

Trigger: a supported flight/stay selection or conversation request. Preview shows affected scope and server-provided consequence fields in a stable panel. No animated financial interpolation. Apply changes only through the actual approval operation. Pending, applied, rejected and stale proposal states are distinct.

After success, highlight affected content using an existing selection/state treatment. Do not flash the whole page or fire confetti. If the explanation is stale, leave its label until a real refresh completes. Applied is not automatically saved.

### M07 — Menus, popovers and tooltips

Anchored popover: opacity 0→1 and scale 0.98→1 over 180ms, with origin at the trigger. Exit 120ms. Centered modal remains centered. Overlay placement escapes clipping ancestors using existing primitives. Focus behavior and Escape handling follow the component's semantics.

Tooltip: use the existing accessible delay; an initial target of 400ms is reasonable if a value is needed. Adjacent tooltip browsing skips the delay and entry animation once a tooltip is open. Tooltip text never contains the sole copy of essential evidence or an actionable control. Touch gets a deliberate accessible disclosure where needed.

### M08 — Mobile place sheet

Entry 240ms, exit 180ms; direction from the bottom. Content scroll and drag handle have distinct roles. Apply damping at bounds, support a clear Close button, and ignore additional pointers during a drag. Dismiss only on meaningful downward displacement or velocity, never a tiny accidental touch. Use the library's tested gesture behavior before inventing thresholds.

A sheet cannot dismiss silently while it contains an unsent destructive action or a form requiring confirmation. Restore focus and preserve the underlying selection. Safe-area and virtual-keyboard geometry must be checked on a real touch device when available. Reduced motion removes the sheet travel.

### M09 — Save and notification

Button label/state confirms the real response. A concise toast may enter with opacity plus 8px vertical movement over 180ms and exit over 120ms in the same direction. It does not cover the main action or critical warning. Critical failures remain in context rather than disappearing on a timer.

No fabricated Undo. If a timed notification pauses on hover/focus or hidden tab, preserve that behavior. Save conflict explains that a newer revision/state exists; it does not announce success and then revert.

### M10 — Planning completion

Keep layout dimensions stable from skeleton to report. Data becomes usable immediately. A 180ms opacity transition can soften the swap. No arbitrary 900ms waiting sequence in the new operational surface. Historical F3 completion choreography is a recorded conflict; do not silently rewrite the old route.

Stage progression reflects events, not elapsed time. No default perpetual ambient shimmer in reduced mode. Show final monetary values directly. A skeleton never hides already-available useful data.

## 4. Geographic interaction specification

### Local map

Reuse the existing lazy TripMap/MapLibre seam and licensed/approved data configuration. Maintain one canonical selected day/place shared with the list. Hover preview is separate from selection. Markers are distinguishable with label/shape/number as well as color. Meaningful map controls have names and adequate targets.

List entry selection exposes details; marker selection exposes the same details and scrolls the associated item into view when appropriate. Avoid a loop where map movement triggers list selection which triggers another camera movement. Manual camera movement sets an explicit user-controlled state until a deliberate framing action.

Retain map attribution and supported map keyboard controls. If canvas accessibility is limited, provide complete equivalent list actions rather than making the entire interactive map inaccessible. Do not apply inert to controls that are meant to work merely to clear an audit.

No coordinate inference from image content or vague city names in the frontend. Missing locations stay unplotted. Do not draw precise walking/driving routes from straight-line segments. Distinguish a schematic connection from a routed path. Do not infer durations from visual distance. Antimeridian/country-scale framing, dense marker clusters and overlapping locations need exercised cases.

### Globe / journey overview

The user requested an interactive map/globe. Preserve that requirement in the roadmap and first dependency assessment. Its job is origin/destination/multi-stop orientation and deliberate exploration; the detailed local map serves daily decisions.

Default behavior: a static camera on entry; user can rotate/zoom using supported controls; route connection uses real admitted endpoints; selecting a destination offers an explicit local-view action. No auto-spinning sphere, pulsating global dots, invented live flight positions or cinematic camera flight after every input.

A route arc is labeled as the planned connection, not an aircraft's actual trajectory. If there is only one destination, show its relation to origin without inventing other stops. Globe, map and destination list share selection. Mobile can enter geographic exploration explicitly without loading a second heavy renderer in the background.

Dependency decision: establish whether the installed approved map engine can support the desired projection within its existing data, accessibility and performance boundaries. Do not claim support from a skill example or a version number. If unavailable, deliver the existing 2D map/list and report the globe as deferred with the exact missing capability. Do not remove the requirement. three.js is installed and allowed for one destination scene per workspace page, and for the landing journey under spec 13 §1a (DELIVERY conflict C3, resolved 2026-12-17). Decorative WebGL elsewhere stays out.

“Live map” means an interactive geographic surface here. Real-time inventory, location tracking, traffic, weather and flight tracking are separate evidence capabilities and are not implied.

## 5. MotionSites: use the library deeply, translate deliberately

MotionSites was studied as a collection of authored compositions, not a bag of visual effects. Its detailed examples are useful because they specify layers, subject scale, timing and mobile behavior. Preserve that precision in our work.

| Reference / technique | Useful principle | Translation into this app |
|---|---|---|
| Mostar Guide | A place remains recognizable through changes in scale and scene | Destination cover and local map preserve identity across transitions; do not copy its long pinned scroll |
| Interactive Discovery | Interaction reveals relevant information about the subject | Selection reveals place detail/evidence; do not use a cursor spotlight hiding essential content |
| 3D Collectible Hero | A selected object has clear visual priority; supporting items are subordinate | Selected trip cover/option stands out in an orderly collection; no looping carousel as primary trip navigation |
| Media framing and text protection | Subject position and readable text are planned together | Per-asset focal points and separate HTML labels, with crop review at actual sizes |
| Sliding-fill / hard-shadow button | Material and feedback belong together | Small press displacement toward the existing hard shadow |
| Selectable chip group | Selection feels acknowledged and affects the summary | Proper control semantics, immediate check state, explicit brief update; reserve check space to avoid width animation |
| Desktop grid to mobile rail | Composition adapts to the available area | Trip collection becomes a readable grid/list; a rail is only for a small optional gallery with explicit navigation |
| Fail-safe entrances | Content remains usable if animation fails | Visible default state, immediate keyboard/reduced-motion path |
| Real 3D object / spatial scene | Depth should serve the actual subject | Geographic exploration only after the map-engine decision; no generic sphere added as decoration |

Potential later expressive surface: an optional destination exploration view with image-led chapters and an explicit geographic handoff. This is a design candidate, not a new mandatory feature or permission to build a second travel product. The landing page is now specified separately in spec 13 §1a (2026-12-17).

### Concrete template corrections

These are reviews of reference recipes, not claims of defects in current app code.

| Before: reference recipe | After: project adaptation | Why |
|---|---|---|
| Remove focus outlines on sight cards | Retain visible focus and semantic controls | Keyboard users must see and activate selection |
| Controls enabled only near the end of a long reveal | Controls usable as soon as content exists | Animation cannot gate the task |
| Ignore navigation for a fixed 650ms animation lock | Retarget/cancel visual motion; serialize only actual data mutations | Repeated input should not feel dropped |
| Render a canvas mask to a data URL each pointer frame | Do not use this effect in the workspace | Expensive work without task value |
| Chip check scales from 0 and animates width/margin | Reserved icon slot; opacity or tiny transform from a visible scale | Stable layout and project motion constraints |
| Whole page switches theme with each carousel selection | Stable functional palette; local image/selection change | Predictable semantics and calmer repeated use |
| Full-screen blur and copied glass material | Opaque readable content; limited approved overlay treatment | Preserve the postcard world and legibility |

## 6. Engine and performance rules

Reuse the installed stack. The inspected package includes motion, GSAP, Lenis, dnd-kit and MapLibre; their presence does not mean all should run on every route. Motion is the project's default component-animation library; existing GSAP/Lenis restrictions remain as documented. No CDN copy of a second version.

One owner controls a given transform. Do not let Motion, CSS and GSAP concurrently animate the same element/property. Cancellation/unmount cleans timers, listeners and animation work. No React component tree rerender for every pointer frame when a local gesture/motion value can serve it. Stop offscreen/hidden work.

Prefer transform/opacity for operational movement; do not animate width, height, padding or margin contrary to the existing budget. Reveal content in its final layout, with transform/opacity polish as needed. Avoid animated shadow/filter on repeated rows. Financial text is never blurred, rolled or interpolated.

Hardware acceleration is conditional on property, renderer, browser and implementation. A CSS/WAAPI animation is not automatically GPU-fast; Motion shorthand is not a universal diagnosis either. Measure the installed implementation under load. [Motion performance guidance](https://motion.dev/docs/performance) and [browser animation guidance](https://web.dev/articles/animations-guide) explain why compositor-friendly properties help and why profiling is still necessary.

Map interaction and artwork decoding compete for resources. Load one geographic renderer when needed, size images to their actual role, and avoid mounting a globe plus a map plus video in the same viewport. The map is the heavy interactive visual in the itinerary workspace; background effects do not get an additional budget by default.

## 7. Accessibility and validation

Respect reduced motion at initial render and when preference changes. Remove camera flights, parallax, drag-settlement decoration and shared-element travel; keep direct manipulation and all content. WCAG's animation-from-interactions criterion is Level AAA, but the project independently requires reduced-motion support; do not mislabel it as an AA-only obligation. [W3C explanation](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html)

Validate normal speed, slowed playback, interrupted opening/closing, rapid re-selection, keyboard-only use, touch, reduced motion, missing media, background-tab return and a busy main thread. Still screenshots verify composition, not smoothness. Capture an actual interaction recording or browser trace for motion acceptance. Report whether touch was tested on real hardware or emulation.

Success is the user retaining control and understanding a change. Frame-rate targets alone cannot establish that an interaction is well designed.
