# Destination scenes that become useful trips

> **Landing page:** superseded by [spec 13 §1a](../specs/13_pages_and_motion.md) (owner decision, 2026-12-17), which allows scrubbed video, several three.js scenes and an aerial cloud dive. The rest of this document still applies to the planning workspace.

15 November 2026. **Design analysis and proposed workflow; no product implementation or approved visual composition.**

This document reviews the supplied Krung Travel and Mossline prompts and the current Flow pack, including Fable's scene-set additions. Evidence is the prompt text, local source files and official technical documentation. The reference websites were not run: timing, smoothness, responsiveness and final image quality described by the prompts are intentions, not measured results. No generated asset has been accepted.

Read this before the November 13 handoff. It revises that package's proposed direction: lighter editorial surfaces are under consideration; payment strategy moves into the primary trip composition; post-plan conversation is summonable; navigation follows supported workflows. It does not amend authoritative specifications or the existing Japan visual contract. The landing page's final layout remains a separate decision; these references establish useful methods for it.

## 1. What actually makes these references compelling

Both prompts art-direct the image and the interface together. They define foreground, negative space, lighting, crop and transition boundaries before adding controls. That is the transferable discipline. A generic page with a beautiful background will not reproduce it.

**Krung creates atmosphere and continuity.** The city, type, clouds and controls occupy distinct depths. The background resolves into the next surface, so the viewport feels like a composition rather than a stack of unrelated boxes. Selecting a property preserves the image while revealing details. Its emotional promise is hospitality and escape.

**Mossline creates a journey through one world.** Foreground occlusion, matching opening layers, a directed camera move and a quieter destination frame give the illusion of entering the image. Information appears at planned points in that journey. Its strength is staging, not the floating island itself.

Neither prompt implements an arbitrary-view 3D environment. Krung uses photographs, masks, CSS motion and compositing. Mossline uses a prerecorded clip, canvas frame drawing, cut-outs and CSS perspective. A viewer cannot turn the camera to reveal a new side of the island. Calling this distinction out preserves ambition while choosing the right production method.

## 2. Krung: detailed translation

| Technique | Why it works in the described composition | TripPlanner decision |
|---|---|---|
| Full-bleed destination photograph | Immediate sense of place; strong scale contrast against controls | Keep for destination discovery and an optional trip cover. The working itinerary needs room for information. |
| Photo-to-page tonal continuity | Avoids a hard discontinuity at the hero boundary | Adapt using a deliberately composed transition band. Sampled color is an input, not proof of an invisible seam. |
| Giant title integrated with imagery | Gives a clear focal plane and editorial confidence | Use a real HTML destination name, with limited decorative occlusion. Preserve the whole accessible name and readable letters. No financial text inside the image. |
| Clouds at different speeds | Adds atmospheric perspective without modeling a world | Optional, only where the location and conditions support it. Coastal water, tree silhouettes or a roofline can supply depth without universal fog. |
| Circular thumbnails, rings and connector | Communicates selection through scale and proximity | Do not reproduce the recognisable rail. Use a labeled destination/day selector that corresponds to actual choices. Selected states must not reflow controls under the pointer. |
| Masked wipe between scenes | Unifies image and typography in one transition | Do not reproduce the signature mist wipe. Prefer continuity of a selected cover into its trip, with a stationary title or a clean text replacement. |
| Card-to-detail shared image | Preserves object identity across a navigation change | High-value adaptation: trip cover to workspace header; verified place image to place details. Route/history, focus and image crops must stay correct. |
| Search fields integrated into the scene | Makes the photograph actionable | Our action is Start planning or Open trip. A search-looking control must actually edit the trip brief; scrolling to a grid is not search. |
| Warm image-derived UI | Makes the world feel coherent | Derive candidate accent/surface roles per destination, with stable text/status roles and measured contrast. Do not inherit peach/mauve globally. |

Do not carry over these instructions:

- A hidden native cursor and decorative pointer follower reduce clarity and conflict with spec 13.
- Auto-advancing every 5.2 seconds competes with reading and form use. Selection should be deliberate; ongoing decorative movement needs an accessible pause mechanism.
- The 1.25-second wipe and 900 ms image flight are presentation timings, unsuitable defaults for frequent task operations. Hybrid titles during a wipe are particularly poor for comprehension.
- Animating thumbnail top/left/width/height conflicts with the project's transform/opacity performance rule. A future developer must use stable geometry and an appropriate transform-based transition.
- Default five-star ratings, invented reviewers, reused room interiors and a button that turns into “Booked” are fictional demo behavior. TripPlanner must not manufacture inventory evidence or execute bookings.
- The mobile recipe hides explanatory captions but keeps decorative rings. Our priority reverses: preserve task labels and usable controls; simplify the scenery.

## 3. Mossline: detailed translation

| Technique | What it contributes | TripPlanner decision |
|---|---|---|
| Foreground covering part of a headline | A strong depth cue from simple layers | Worth prototyping on a cover, using a true cut-out from the same plate. Keep controls, trust labels and crucial text unobscured. |
| A matched still, foreground and first video frame | Hides the transition between media types | Keep the continuity goal. Use extracted actual frames for the video boundary; AI recreation is not pixel registration. |
| Camera movement through a single scene | Creates an authored emotional progression | Optional discovery/landing moment. Begin with a short movement within one viewpoint, not a high aerial descent to a new street. |
| Local fog behind copy | Art direction anticipates legibility | Solve primarily in composition. A local scrim is legitimate; needing one is not failure. Avoid animated blur across reading surfaces. |
| Hotspots after arrival | Converts spectacle into exploration | Use real map markers for actual stops. Editorial scene annotations cannot imply accurate coordinates, route lengths or selected venues. |
| Information becoming concrete at the destination | Pays off the visual journey | Our payoff is the day's route plus its payment guidance, using typed backend values and visible evidence. |
| A foreground panel concluding the scene | Gives the story an endpoint and restores clarity | Translate to a quiet working surface with stable navigation, not a permanent glass dashboard over moving scenery. |

The prompt also contains fragile engineering choices:

1. **640vh of pinned story is an attention commitment.** It may serve an optional showcase; it should not precede every visit to an itinerary. Returning travelers should reach their working state immediately.
2. **Browser-side frame harvesting is not a production default.** It plays the video, encodes JPEG blobs, then decodes selected blobs during scrolling. That introduces startup work, decode churn and capture gaps. The video callback API reports frames presented for composition, not an offline guarantee of every source frame. [API specification](https://wicg.github.io/video-rvfc/)
3. **Compressed storage and decoded memory differ.** The described code retains JPEG blobs and closes individual image bitmaps; it does not necessarily retain all frames as decoded RGBA. Measure both. Do not claim a small MP4 means a cheap canvas sequence.
4. **Frame lookup needs failure semantics.** A missing first frame, blocked playback, failed cross-origin canvas access or partial cache must leave a usable poster and controls. Loading should not wait forever for a near-complete frame count.
5. **Image-specific coordinates are not reusable layout rules.** Fern-tip pixel coordinates and source-image mask percentages work only for those exact assets. Our scene record must describe focal points, safe areas and crop transforms for each composition.
6. **Hover disclosure is insufficient.** A touch/keyboard user must open and close details explicitly. The same content must exist outside decorative canvas layers.
7. **The mobile station is crowded by construction.** A card and feature list sharing the bottom of a narrow viewport need recomposition, not smaller type.
8. **Counter animation cannot manufacture financial states.** Financial figures render from backend artifacts; do not interpolate money for a marketing effect. The older spec's count-up prescription is a documented conflict for later reconciliation, not permission to invent arithmetic.

## 4. Our proposed visual idea: a destination cover opening into a trip

The user first feels the place, then sees how to make the trip work. A spacious destination composition becomes a compact identifying cover while the itinerary, map and payment strategy take over. Depth establishes place; interaction reveals relationships.

This is an editorial travel identity. A postcard is the framing idea—an image worth keeping, a precise destination caption, a trip worth opening. It need not mean hard shadows around every field, distressed paper, ticket perforations or collectible stamps on everything.

**Stable system:** typography roles, control geometry, spacing rhythm, readable neutral work surfaces, selected-state behavior, evidence language and keyboard interaction.

**Variable destination treatment:** subject, viewpoint, season/light, image crop, a limited accent family, and one characteristic depth layer when useful. Country identity should not depend on flag colors or a collection of stereotypes. The same city can support several seasons without changing the meaning of a warning or verification badge.

Do not adopt the templates' font stacks. The existing Poiret One / Schibsted Grotesk / Roboto Mono roles remain the implementation baseline. If Poiret cannot carry a large integrated destination title, show that limitation in a visual comparison and propose a display-role change explicitly. Do not silently replace it or faux-bold it.

Lighter rules, quieter shadows and a more open canvas are **proposed alternatives** to the current 2px/hard-shadow contract. The next visual comparison should evaluate them against the incumbent using identical trip content. A proposal is not a new approved token system.

### Surface-specific expression

| Surface and visitor intent | Visual intensity | Useful interaction |
|---|---|---|
| Landing: understand the product | One authored destination-to-plan sequence is a candidate; final landing design later | Start planning remains visible without finishing the sequence; demonstrate actual supported product behavior |
| Trips: choose or resume | Strong still covers, clean metadata | Cover opens into its matching trip; no mandatory video or globe |
| Intake: explain preferences | Quiet destination cue beside real controls | Conversation can guide intake; typed inputs and final brief confirmation remain explicit |
| Workspace: edit and decide | Compact cover, stable light canvas | Itinerary selection synchronizes with map and payment guidance |
| Wallet, offers, transfer checklist | Most restrained surfaces | Clear eligibility, sources, cash/points distinction and verify-before-transfer |
| Optional destination exploration | More immersive scene is possible | Explore atmosphere, then return to the unchanged working trip; do not imply scene objects are live inventory |

### Concrete first composition

On a wide screen, the trip title, dates and evidence state introduce the workspace. A prominent payment summary shows backend-provided cash payable and deferred benefit separately, with an Inspect payment plan action. It should not consume the entire screen with KPI tiles.

The main area gives the itinerary and real map comparable importance. Selecting a stop reveals its associated payment guidance near that stop; the map highlights the same selection. A persistent but compact payment summary keeps the product's differentiator in view. Flights and stays receive expanded comparison surfaces only when that checkout has meaningful supported behavior; otherwise they remain honest trip summaries. Conversation opens on request and retains its state when closed.

On a phone, show trip identity, the concise payment summary, then the itinerary. Provide a labeled Map view and a labeled trip-section selector. Switching views preserves the day and selected stop. A scene never pushes the primary action below a long theatrical opening. No hover-only details.

### Signature moments, each with a job

1. **Open a trip:** retain the selected cover's identity as it becomes the workspace cover. Draft duration 280–400 ms; interruptible; direct state change under reduced motion. No need to play a clip before opening.
2. **Focus a day:** the selected day remains anchored while the real map fits its known stops. Users can stop or override camera motion. Missing coordinates stay in the itinerary with an honest location state.
3. **Inspect a stop:** one selection links itinerary row, map marker, details and computed payment recommendation. Do not require the traveler to understand four independent selections.
4. **Change a travel choice:** show the selected item and recomputation state immediately. Replace the payment summary only when the backend result arrives; retain a clearly stale prior result if applicable. Failed recomputation must not display fictional new savings.
5. **Explore a destination, optionally:** let a short, authored movement reveal the setting. Keep Skip/Open trip visible; stop media on leaving. This is an enhancement, not a loading screen or a planning dependency.

The timings above are design starting points, not browser-tested constants. Emil's frequency/purpose principles govern functional motion. Taste contributes strong first-screen subject matter, consistent edges and honest imagery. Impeccable's visitor modes decide where expression belongs.

## 5. Depth and Three.js: choose by interaction, not appearance

| Need | First choice | Why |
|---|---|---|
| Foreground in front of title | DOM image + same-source alpha mask | Real depth cue without a renderer |
| Subtle parallax in a cover | Bounded transforms on matched layers | Works with art-directed crops; disable for touch/reduced motion |
| A fixed cinematic camera move | Pre-rendered video + extracted posters | High visual detail without a navigable mesh |
| Scroll-controlled fixed sequence | Separately profiled media preparation and bounded decode | Only when scrubbing itself earns its cost; do not copy the browser JPEG-capture loop |
| Actual trip geography | Existing MapLibre path and accessible list | Uses supported coordinates and established product behavior |
| Arbitrary orbit, meaningful occlusion or navigable geometry | Potential Three.js scene | Allowed by spec 13: one scene per workspace page, several on the landing (§1a) |

**Current rule (updated 2026-12-17):** three.js is installed. Spec 13 allows one destination scene per page, and the landing journey may use several under §1a. Decorative WebGL elsewhere and cursor-follower effects stay out.

A Three.js scene's brief must specify:

- The camera's real job: an orthographic camera for a stable diagram, perspective only where changing depth matters. Keep the near/far range and field of view appropriate to the scene.
- One shared scene root so related planes/objects preserve registration. Document world units versus screen percentages; attach labels through projection, never pretend arbitrary art coordinates are latitude/longitude.
- A bounded camera path and explicit input ownership. Orbiting a scene must not capture a page's scroll or prevent normal keyboard use.
- Color-space handling for texture inputs and output. A photographic plate should not acquire a second accidental cinematic grade through tone mapping. Verify the canvas-to-DOM boundary visually. [Three.js color management](https://threejs.org/manual/pages/color-management.html)
- Container-based resize and a measured pixel-ratio cap; start conservatively rather than rendering at unrestricted device density. [Responsive rendering](https://threejs.org/manual/pages/responsive.html)
- Resource ownership and teardown: stop animation, release textures/materials/geometries and temporary bitmaps, remove observers/listeners, preserve shared resources still in use. [Three.js cleanup](https://threejs.org/manual/pages/cleanup.html)
- A static poster and ordinary HTML controls when initialization fails, the context is lost, motion is reduced or the device cannot sustain the scene. Reserve layout before loading.
- A version-specific check of the installed renderer API. The skill targets r186; its examples are not a project dependency decision. Do not copy `preserveDrawingBuffer`, high-performance preferences, lighting or perpetual rendering merely because they appear in a sample.

There is no current evidence that a freestanding Three.js globe improves the India–Singapore planning workflow. Revisit when a concrete multi-stop task benefits from it. That does not prevent an excellent local map or cinematic destination imagery.

## 6. Fable's Flow additions: keep the scene concept, fix the contract

The additions create useful roles: master plate, fly-in, landing still, cut-out, atmosphere and thumbnails. They also correctly separate illustrative art from actual hotel/venue evidence. The exporter change adds still-image roles and placements; it does not add scene validation or video processing.

| Finding in the prior pack | Consequence | Revision in this work |
|---|---|---|
| Claims all scene assets line up pixel-for-pixel, including generated frame recreations | A plausible image can still jump at a transition | Actual video boundary frames become continuity truth; enhanced stills are separate candidates |
| 2688×1520 described as exact 16:9 | Crop/scale assumptions can diverge | Record measured dimensions and one explicit common transform; output size is an observed capability |
| A 400 m aerial descent to eye level in 5–8 seconds is the pilot | Large unseen areas and architecture must be invented consistently | Default pilot uses one modest view-preserving move; larger travel is an optional later experiment |
| Average of bottom 4% promises a seamless page | A flat average cannot reproduce a varied edge across crops | Review the rendered boundary; use a controlled fade or an intentional boundary |
| Wrong landmark details may be hidden with haze | Accuracy defects survive as a vague skyline | Correct, reject, or choose a clearly illustrative/non-landmark subject; do not conceal a known defect |
| Three thumbnails and atmosphere are required regardless of UI | Produces unused art and repeats template anatomy | Commission only assets named in the chosen storyboard |
| Generation skill updated; research/review/package guidance remains flat-image focused | Temporal, registration and derivative errors lack a consistent reviewer | Add scene-aware instructions to all stages and a manual scene review record |
| Scene JSON looks like a tool contract | A future agent may assume automatic enforcement | Label it an operator planning record; image manifest is separate; video remains manual |
| Fixed aspect/frame-rate/duration commands | A prompt may ask for settings the account does not expose | Record current UI capabilities and actual export metadata; use supported settings |

The revised [Flow workflow](../../tools/travel-artwork/WORKFLOW.md) is the production reference. No new media-processing implementation is included.

## 7. Workflow for the next designer or agent

Use the local [trip frontend art-direction skill](../../tools/frontend-art-direction/SKILL.md). It is a planning entrypoint, not an installed Gemini skill or a runtime agent.

1. **Choose a real task and surface.** Example: open a saved trip, select a stop, inspect how to pay. Determine the checkout's actual supported contracts. Do not infer current behavior from old report dates.
2. **Extract principles from a reference.** Record what the visitor notices, the mechanism, why it helps this task and how our composition differs. A screenshot description alone is not technical evidence.
3. **Storyboard the real content without motion.** Show the opening state, selected-stop state and failure/reduced-motion state. Include evidence labels and payment guidance before decorative art. Use the same supported content for comparisons.
4. **Compare two static compositions.** One expands the light destination cover into the working trip; the other keeps the cover compact and lets the route lead. Compare desktop and phone. Keep function and content identical so the choice concerns design. No new full implementation is needed to decide hierarchy.
5. **Choose the smallest complete asset set.** One strong plate and a viable phone composition first. Add a cut-out only if the storyboard uses occlusion. Commission a clip only after the still composition works.
6. **Produce a bounded Flow pilot.** Confirm account-visible cost/settings once for the authorized batch. Inspect the first result before spending the remaining allowance. Reuse valid authorization; do not create ceremonial approvals for routine steps.
7. **Make one motion study in the separately assigned implementation task.** Test cover continuity and stop/map/payment selection before adding ambient effects. Inspect actual rendered output at desktop, tablet and phone sizes.
8. **Review with evidence.** Evaluate typography, hierarchy, focus, motion interruption, crop registration, fallback, memory and loading. State what actually ran. A source review cannot establish smoothness.
9. **Hand off one chosen direction.** Include states, assets and versions, allowed interactions, contract dependencies and unresolved spec conflicts. Do not blend both alternatives into an average.

Project gates remain authoritative: spec 13's LCP ≤2.5 s, CLS ≤0.1 and INP ≤200 ms are targets to verify, not claims this documentation has passed. Add no mandatory test quota or new framework. Stage media after usable content; avoid loading a decorative scene and real map simultaneously by default.

## 8. Originality and acceptance

A successful adaptation should still make sense with its animation paused. The first useful action is visible; the trip feels specific; payment guidance is discoverable; evidence remains readable. The image has a deliberate role and the transition has a clear beginning, end and interruption behavior.

Reject a composition if it is recognizable mainly by Krung's orbiting rail, mist-wipe title hybrids, Mossline's floating island, lime HUD or their exact section sequence. Reject generic replacements too: a large unrelated travel image above banking KPI cards does not solve the problem.

No source assets, brands, fabricated ratings, prices or copied layouts are carried into our pack. Supplied URLs are analysis references, not licensed production inputs. Direction and asset acceptance remain pending actual visual work.

### Source record

- User-supplied Krung prompt: attachment `72dfa519-894f-4b07-8ce3-818afa5b29b8/Pasted text.txt`; sections 1–9 analyzed as instructions, not executed.
- User-supplied Mossline prompt: attachment `4a69d829-5152-467a-a1b4-0cbd7c0ba267/Pasted text.txt`; sections 1–14 analyzed as instructions, not executed.
- Local skills: Design Taste 2.5, Impeccable 4.8.2, Three.js Fundamentals (r186 target), Emil Design Engineering; Skill Creator for the reusable entrypoint.
- Impeccable workflow/planning guidance was applied. Its context launcher returned permission denied; no PRODUCT.md or DESIGN.md was found in the scoped project search. This is not a completed `impeccable critique` detector/browser run. No detector scores or rendered acceptance are claimed.
- Inspected checkout: `claude/primary-checkout-snapshot`, HEAD `998bf32`, with existing user/Fable changes. Local additions were reviewed as working files, not attributed to a new commit.
