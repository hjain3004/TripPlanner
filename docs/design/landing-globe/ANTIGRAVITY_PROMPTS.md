# TripWise Japan • Blender and Three.js prompts for Antigravity

Open `/Users/himanshu_jain/TripPlanner` in the original local checkout. Use **Request Review** and one editing agent. Paste one message at a time. The messages below select work. Reading this file alone grants no permission to execute every stage.

**Recommended path** — 0 → 4A → 4B → 4C → 5A → 5B → 6. Start with the room. Review the actual Blender composition before wiring it into the browser. If you already ran 0, refresh the flight captures and tool checks while retaining the original backup. Each step requires the relevant prior artifacts. Ask for the path if a fresh session cannot locate them.

**Optional and separate** — 1, 2 and 3 improve the globe, clouds and navigation. Skip them during the room work to keep the baseline stable. If run later, repeat 6 against the new opening. **7** is a separate owner decision after review. Until then the default URL keeps the approved journey.

## Messages to paste

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 0. No product edits. Verify Blender, Three.js, skills, the backup and the actual flight baseline.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 4A. Use Blender to match the final tea-room camera and build the physical dinner set. Show the seated view over the original still, a side view and the exported GLB. No frontend code edits.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 4B. Use the 4A export to prove the isolated Three.js foreground in the local preview. Compare against the normal route before adding interactions.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 4C. Bring the kettle to life in the Three.js preview. Show an approach, a ten-second hold and a reversal.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 5A. Connect the Blender bill to Three.js picking, keyboard access and the existing ticket. Show Compare, Sources and return to orbit.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 5B. Build the physical wallet and card comparison with Blender and Three.js using the existing sample. Keep every number in the report-backed ticket.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 6. Review the original and preview side by side, including actual wheel input, the return flight and failure cases. No product edits.
```

### Optional opening passes

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Follow the shared instructions and execute only Prompt 1. Improve geographic detail on the Japan approach. Show the same coastline before and after.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Follow the shared instructions and execute only Prompt 2. Sculpt the cloud passage. Show it at normal speed in both directions, including the Fuji reveal.
```

```text
Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Follow the shared instructions and execute only Prompt 3. Refine navigation, typography and the Japan selection. Show orbit, lake and tea room at laptop size.
```

## Hybrid architecture

The first view of Fuji, the passage through the inn and the view out of the tea room are the visual reference. The new story happens **after the camera comes to rest**. A guest notices a slip of washi on a chestnut tray. Opening it reveals how to pay for dinner. Comparing cards brings the wallet into play. The view of the mountain stays clear.

| Owner | Responsibility |
|---|---|
| Existing WebGL2 and GLSL | Globe, clouds, depth approach, shared lake frame, baked flight, door, corridor and final room image. Keep the original canvas mounted throughout. |
| Blender | Camera match, scale, floor and occlusion geometry, tray, paper, leather wallet, card meshes, pivots, UVs, materials, baked contact shadows and authoring files. |
| Three.js | A real 3D foreground with a matched camera, GLB scene hierarchy, depth occlusion, lighting, steam shader, raycasting, object animation and projected UI anchors. |
| Lenis, GSAP and React | Existing travel and rewind, local interruptible object motion, accessible ticket, focus and evidence. No changes to financial logic. |

**Protect the approved shot.** For room passes, treat `globe-*.ts`, `shot-*.ts`, `journey-scroll.ts`, `use-journey-mode.ts`, `stops.ts` and every existing public asset as read-only. Keep the existing 2D route overlay. Limit integration to a small hook in `JourneyShot.tsx`, new room modules inside the journey component folder, scoped styles, new local asset files and the required decision log. The optional controlled Compare props and tests described in 5B are the only shared ticket exception. No re-baking, sampling the live film into a new texture, full-frame postprocessing, camera replacement, extra scroll distance or rewriting the player. Prompts 1–3 have their own narrow file scopes below. They may never alter the baked flight.

**Isolate the preview.** Introduce a development-only opt-in `/journey?room3d=1` in 4B. Until 7, plain `/journey` retains its existing ticket and must issue no room GLB requests or initialize a room renderer. Use the same route and same underlying player in both. The only exception to the earlier single-canvas rule is a transparent Three.js foreground with its own WebGL context for the stationary room. Keep it separate from the film’s raw GL state. No second travel scene or independent animation loop. Test the extra GPU cost and abandon the foreground for that visit if it degrades playback.

**Arrival contract.** Follow the displayed progress reported by `ShotScene.onMove`. In this checkout `TICKET_IN = 0.958` means “nearly there”. The stable pose is the clamped endpoint `1`, reached inside the existing hold. Verify this against current code. Do not drive placement from wheel deltas, raw scroll, a timer or `data-arrived`. Preserve the existing handler, including its deduplication. Keep the room logically separate from its loading state.

- During travel, no foreground draw calls, hit targets or scrolling interception. Once settled, keep the original background visible, even while loading. From 5A onward, use a small accessible “View dinner bill” action immediately in the interactive preview. A late load must never replace an already open ticket.
- On the first displayed movement away from the endpoint, synchronously hide the foreground and disable picking before the next paint. Cancel pending gestures, tweens and stale async work. Do not await an exit animation, seek, change scroll or recenter the camera. Keep any object entrance restrained so reversal feels natural. Check this visually at the very first reverse frame.
- A missing tray model, foreground WebGL allocation failure, bad calibration or room context loss must leave the existing ticket usable in the moving journey. Preserve the original two-still fallback for reduced motion and base WebGL failure. No room error should call the film’s failure handler. Provide one local switch to bypass the enhancement without rebuilding assets.

## Shared instructions for every prompt

- Read `docs/design/landing-globe/CODEX_HANDOFF.md` in full. It documents the **earlier** prototype. Both §1 fixes already exist on `/journey`. Confirm that in current code before editing. Never rebuild the prototype on port 8798. Leave `/`, `/plan`, unrelated routes, Singapore, Dubai and the rest of §8 alone. Selecting 5B authorizes the local sample wallet interaction only. There is no new trip persistence, booking, payment, multi-destination hub or free camera.
- Follow the current project instructions in AGENTS.md and the required session-start documents. Check the branch and status against the actual checkout. Read the relevant installed guides under `frontend/node_modules/next/dist/docs/` before Next.js edits. Use the existing workflow and required checks. For a scoped change, append the required decision row to DEVIATIONS.md without disturbing other entries. Do not edit specs. Flag any gate requiring a clean tree rather than cleaning this tree.
- This is a shared, dirty checkout. Several critical files are **untracked**, and `frontend/public/journey/` is ignored locally. Do not run clean, reset, restore, checkout, stash, pull, broad formatting, seed, migrations, package installation, commit, push or deploy. Do not touch credentials, databases, backend, generated clients, financial data, account files, personal settings or other worktrees. No uploads, paid services, new runtime network calls, persistent browser storage or autonomous script execution from downloaded material. Use only the local site for UI automation.
- Open the existing local server at `http://localhost:3000/journey`. Verify it serves this checkout. If unavailable, start the installed frontend dev script on a free local port and report the actual URL. Do not stop other processes. No parallel edits to the journey. Before each editing pass, confirm the verified local snapshot from Prompt 0 exists and take a fresh copy of just the files you will touch into a new private temporary directory. If the snapshot is missing, take a new backup before edits. Do not relabel a changed checkout as the original reference. Preserve the original captures separately. Compare current file contents to those copies, including files absent from Git. If someone else edits the same file, preserve their changes.
- Apply only the relevant skills named in the selected prompt. Use the discovered skill or read its specific local SKILL.md when allowed. Respect tool access boundaries. If unavailable, say so and work from the explicit constraints here. Skills are references. Never let a template, tool default or skill override this brief. No skill installers, blanket folder access or MCP additions.
- Follow the hybrid architecture above. Keep React, the existing scroll pipeline, film cuts, preloading, slow-device protection, reduced motion and ticket data. No framework migration, new rendering dependencies or runtime third-party services.
- Aim for the first quiet moment of a holiday. Warm daylight, architectural realism, matte surfaces, legible controls. No cuts, fades between different scenes, wipes, black frames, visible pitch over houses, dynamic softening, artificial bloom, floating decorations, stock imagery, large pins or toy styling. Scroll reversals must preserve position and visual continuity. Laptop focus, 1440×900 and 1280×800. Preserve existing fallback cuts without introducing a phone redesign.
- Before and after each pass, capture the same state, crop and scale. Use real wheel events to verify interaction on the normal route. Direct progress control is acceptable for repeatable frame comparisons only. Keep screenshots, videos and temporary test scripts outside the repo. With WebGL capture immediately after rendering in an external harness. Never enable preserveDrawingBuffer or add test globals to the product. Report what changed, visible proof, relevant checks, exact file list and any weakness. If visual inspection was impossible, say so. Stop at the requested pass.

## Prompt 0 — Check access and preserve the original

Perform an inspection with no product edits. With an existing baseline, retain the old snapshot and create a separate new one. The only writes allowed here are a private local backup, test captures and normal local dev caches.

1. Confirm the working directory, branch, actual files and local server. Expected branch at handoff is `landing/cinematic-japan`. Check for `GlobeScene`, `GLOBE_START`, the opening texture shared by the two programs, and the current dinner ticket. If these are missing, identify the wrong checkout before continuing.
2. Inspect actual skill discovery. Distinguish native invocation, readable instructions only, and unavailable. Check these names and their corresponding files under `/Users/himanshu_jain/.agents/skills/<folder>/SKILL.md`. The folder for `design-taste-frontend` is `taste-skill`. All other names below match their folder. Confirm each file's frontmatter and report its real path where visible.
   - Graphics — threejs-fundamentals, threejs-asset-pipeline, threejs-loaders, threejs-materials, threejs-lighting, threejs-textures, threejs-shaders, threejs-performance, threejs-interaction and threejs-animation.
   - Visuals — impeccable, design-taste-frontend, emil-design-eng. Optional reference only — motionsites-web-builder.
   - Motion and testing — gsap-scrolltrigger, gsap-performance, playwright-cli. Check the installed Playwright package separately. A test skill and a functioning browser are different capabilities.
   - If discovery fails, request read access only for the specific missing guide if needed. Never change permission presets or install anything. Show which guides were actually loaded.
   - Check `/Applications/Blender.app/Contents/MacOS/Blender --version`, glTF export availability and the actual installed frontend Three.js and GLTFLoader. At authoring time this Mac had Blender 5.3.1 and Three.js 0.187.0. A Blender MCP is optional. Use only reviewed local authoring scripts. Do not install add-ons or open untrusted files.
3. Check free disk space. Create a new private, uniquely named local backup directory outside the repo, using the operating system's temporary directory. Report its full path and note that temporary storage may be cleared. Preserve relative paths and copy only these items: `frontend/src/app/journey/`, `frontend/src/components/journey/`, `frontend/src/themes/journey.module.css`, `frontend/public/journey/`, `frontend/src/components/landing/ticket/`, `frontend/src/lib/japan-sample/`, `docs/design/landing-globe/` and `DEVIATIONS.md`. Do not follow symlinks out of these locations. Compare source and copy file lists, sizes and SHA-256 digests. Keep the manifest beside the backup. Verify original media remain ignored by Git. Do not copy the entire repo or any private config.
4. Inspect the running laptop experience. Drag, select Japan, scroll through the cloud bank and lake, enter the tea room, open Compare and Sources, then reverse. Save matching baseline frames and a short local recording. Record browser, renderer and whether the normal fallback triggered. Report existing defects separately. Leave code untouched.
5. Preserve a repeatable comparison outside the repository. At a fixed clock, viewport, DPR and renderer, save raw film frames and the exact progress values at lake frame zero, mid-flight, the last baked frame, door, corridor and final room. Keep overlays out of the pixel captures. Save full browser screenshots separately for composition, including the endpoint with the ticket hidden for calibration. Record normal wheel playback and baseline timings. This is the reference for every room pass.

## Prompt 1 — Keep Japan sharp on the way down

Use threejs-textures and threejs-shaders as graphics references. Inspect `globe-scene.ts` and `globe-shader.ts` in `frontend/src/components/journey/`. The critical region is roughly 2,000 to 500 km above Japan. Compare the visibility of Tokyo Bay, the Bōsō Peninsula and the Izu Peninsula before deciding what to change.

- Inspect existing local imagery first. For genuine additional detail, use a correctly registered regional composite. The preferred public source is [NASA Blue Marble Next Generation with topography](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography/). Use its 500 m tiled product, check the exact bounds and resolution, and match the existing land and ocean treatment. Treat it as historical illustration. Check source credit and reuse terms. Use permitted, bounded offline acquisition only. Check size and free space before downloading. No global high-resolution bundle, scraping, AI-invented coastlines or token-based tile service. If access fails, provide the exact needed asset and leave the original map intact.
- Prepare only a regional crop covering the visible approach with a margin. Keep the new asset under a unique ignored path in `frontend/public/journey/globe/`. Never replace the existing Earth texture. Document source, bounds, orientation, crop, credit and local regeneration method. Avoid decoding a full global map at runtime.
- Map the detail by Earth coordinates using the existing longitude sign, latitude and texture orientation. Check shore alignment before adjusting contrast. Match low-frequency colour at the perimeter offline, use mipmaps and bounded spatial edge weighting on the same geography. No time-based dissolve, rectangular edges, ghost coastline, excessive sharpening or texture pop. Keep cloud and lighting treatment consistent. Ensure any added sampler respects the existing texture units.
- Load only what is needed. Missing optional detail must retain the original globe and film. Do not stall the first frame or replace visible terrain when an asset arrives late. Compare before and after at matched altitudes in both directions. Show the coastline at full crop, the unaltered opening, download impact and the missing-asset result.

## Prompt 2 — Pass through weather with a sense of scale

Use threejs-shaders and threejs-performance. Work primarily in `globe-shader.ts`. Inspect `globe-scene.ts` for altitude and `shot-timeline.ts` for pacing. Preserve the cloud-hidden reorientation and post-cloud camera.

- Start with a frame strip from orbit, high cloud, inside the cloud and first clear Fuji. The current deck uses seven layers. Identify speckling, patterns that repeat, flat white stretches and any horizon leak. Keep the successful geometry and modify the smallest part that causes the problem.
- Compose one broad weather front crossing the coastline, a quieter break over the sea and a few denser billows beneath. At altitude the eye should see weather systems. Near cloud base the eye should see volume. Vary coverage and erosion by layer, retain the physical depth ordering and a consistent sun direction. Warm upper edges and cool soft undersides are enough. Avoid cotton balls, grey noise and pure-white flashes.
- Anchor density in world space. Use pixel-footprint filtering to avoid shimmer. Preserve completely opaque coverage across the internal view switch near 1.2 km, including extreme laptop corners. Break up the cloud exit only after that switch. Make the bridge and shore emerge around a stable Fuji silhouette. Avoid extra blank scrolling and any change to the approved film.
- Keep the shader affordable. Measure warm frame times on the same renderer before and after. Prefer reducing redundant samples and early termination over new passes, reduced resolution or disabling performance protection. Check slow traversal, quick reversal inside cloud, a stationary hold and rewind across the exit. Provide normal-speed video and matched stills of the reveal.

## Prompt 3 — Make the controls belong to the journey

Use impeccable as the visual lead, design-taste-frontend for critique and emil-design-eng for interaction. Use gsap-scrolltrigger only if the scroll integration actually needs it. The optional motionsites-web-builder reference may inform pacing. Do not import a template.

- Work within `frontend/src/app/journey/page.tsx`, `JourneyShot.tsx`, the journey stylesheet and scoped journey theme. Only adjust globe input or label placement if necessary. Preserve the approved camera and film.
- Start with the full-size orbit frame. Replace the generic opening question with a short, specific invitation such as “Japan, from above.” Below it, try “Follow the flight from Delhi to a lakeside inn near Fuji.” Keep “Fly to Japan” as the single primary action, with a quieter drag hint. Use existing local type, deliberate spacing and a restrained editorial hierarchy. Keep both the physical pin and the keyboard-accessible action. Make future destinations clearly unavailable without relying on hover.
- Resolve the current competition between the amber route and red action. Use one accent family for active selection, route and primary action with appropriate lightness for contrast. Keep the other controls neutral. The globe remains the hero.
- Once in flight, move Back to globe beside the wordmark on the left, keep Skip to planning on the right and clear the centre above Fuji. Replace the separate floating white boxes with quiet edge-aligned controls. Use only enough local contrast treatment to read over sky, trees and dark beams. No full-width dimming layer. Keep text contrast, visible focus, Escape and click targets. Preserve the destination and the working path to /plan.
- After selecting Japan, make the first scroll obvious. If someone pauses at the lake, offer one discreet contextual cue such as “Scroll to enter the inn”. Suppress it on motion, reverse and ticket interaction. Avoid repeated prompts and a permanent HUD. Ensure input never steals focus and the globe never moves a focused pin out from under the pointer.
- Show before and after at orbit, selected Japan, Fuji and dinner. Demonstrate keyboard selection, rapid reversal, Escape, reduced motion and the planning link.

## Prompt 4A — Build and light the physical set in Blender

Use threejs-asset-pipeline, threejs-materials and threejs-lighting for the export contract. Use the actual installed Blender, interactively or with a small, locally authored and reviewed Blender Python script. If unavailable, report the missing prerequisite. This pass produces original editable 3D assets. A generated picture, a CSS shape or a software package import cannot prove this step.

1. Work in a fresh, private local authoring directory outside Git and the public web root. Keep the editable `.blend`, scripts, bakes, calibration notes and reference renders together. Report the full path for 4B and 5B. Export only the new, versioned, self-contained runtime GLB to a verified ignored subdirectory of `frontend/public/journey/room3d/`. Never overwrite prior exports. Avoid large caches and model downloads.
2. Match the **rendered endpoint** from 0. Use the reference still only for measurement. Inspect `setWalk`, `room()` and the final crop in the player. Recover a plausible fixed camera from tatami seams, hearth edges and window uprights. Record sensor fit, FOV, offsets, transforms, viewport and projected anchors. Model a floor, cushion edges, hearth rim and kettle silhouette as invisible depth proxies. Align a locator at the real steam source. Keep the existing kettle and room visible in the original image.
3. Model the tray and bill in metres. A shallow bevel should catch one narrow line of window light. Follow the wood grain around a thin chestnut rim. Give the uncoated washi a real edge, a slightly lifted corner and a few fine printed rules. Place the tray beside the right cushion, away from the hearth. Leave the left side open for evidence and the Fuji sightline free. No invented receipt amounts or lettering. Check contact and shadows at seated eye level and from the side.
4. Use clean UVs and glTF-compatible materials. Bake subtle occlusion and a separate contact shadow for the tray position, with directional light matching the room. Keep contact darkness out of moving objects' colour textures. Avoid double lighting. Export separate nodes with stable names, e.g. `RoomCamera`, `Tray`, `Bill`, `BillHit`, `BillAnchor`, `SteamOrigin`, `FloorProxy`, `KettleProxy`, `CushionProxy` and `TrayContact`. Keep pivots on physical hinge or contact points. Document any name changes. Helpers must never become visible surfaces.
5. Reopen the GLB in a clean scene. Verify metre scale, camera, axes after conversion, object parenting, normals, UVs, pivots, embedded textures and required extensions. Avoid external decoders and dependencies. Show a transparent foreground composited over the endpoint, a side view and wireframe, plus the asset paths and size. A Blender render is an art check. Browser approval still requires 4B.

## Prompt 4B — Prove the Three.js foreground in the actual journey

Use threejs-fundamentals, threejs-loaders and threejs-performance. Use the installed Three.js package directly. Implement only the development preview and register the 4A GLB against the final shot. Keep the existing dinner ticket functional in this pass. No wallet or steam yet.

- Add a small client-only room module under `frontend/src/components/journey/`. Isolate loading, drawing, resize, hit testing and disposal from the flight player. Load the local GLB with `GLTFLoader`. Use a real `Scene`, matched `PerspectiveCamera`, named meshes, physical materials and local lighting. Verify node names and units before drawing. Match the Blender reference using a soft directional key and gentle fill, preserving texture colour spaces. Do not tone-map the background.
- Use a transparent `WebGLRenderer` in its own layer between the existing film and the accessible controls. Leave the travel canvas, its texture bindings and 2D overlay alone. No visible scene background, black clear frame or pointer-blocking sheet. Use depth-only proxy materials with explicit ordering for occlusion. Give the contact shadow a local footprint. Keep steam and glass-like effects out of the first comparison.
- Fit the camera to the final rendered crop. Derive projection using the same aspect crop and offsets as the endpoint. Compare hearth corners, kettle and tray contact against the reference at both laptop sizes and device pixel ratios 1 and 2. Use a temporary alignment view with wireframe proxies. If anchors drift, fix projection or Blender calibration. Never move the original camera to compensate.
- Dynamic-import the enhancement only in preview. Keep initial travel free of Three.js startup costs. Start with loading at rest. Only prefetch local bytes earlier if measurement justifies it and the flight already has priority. Warm materials offscreen before revealing anything. Present the tray with a short grounded slide from the near edge, never a full-frame transition. Do not abruptly insert an object over an active ticket.
- For a still foreground render on demand. During local motion subscribe once to the existing GSAP ticker and detach when idle. Do not start another RAF, setAnimationLoop, ScrollTrigger or Lenis instance. Limit the layer's pixel area and effects before sacrificing fidelity. The underlying film must keep its original resolution and sleep behaviour.
- Invalidate late loads on exit. Reuse at most one lightweight room renderer for the mounted route, pause it on departure, and clean up on unmount or failure. Release owned geometry, materials, textures, bitmaps, renderer, listeners, observers and tweens. Test React remounts, several return trips, a delayed or broken GLB and loss of just the room context. Never dispose the flight context.
- Deliver both URLs, the camera-match overlay, a browser close-up, a real return to orbit and a comparison with the original journey. Record frame timing and memory behaviour. If the extra context harms the flight, leave the preview disabled and report the evidence. Do not migrate the film to solve a room problem.

## Prompt 4C — Animate the kettle in Three.js

Use threejs-shaders, threejs-performance and gsap-performance. Work only in the 4B room layer.

- At rest, let a fine strand of steam rise from the Blender `SteamOrigin`, catch the window light and disperse. Use a small, depth-tested Three.js mesh with a local shader, soft edges and slow variation. Match the kettle proxy so steam emerges from behind the rim. Avoid white smoke, uniform looping sprites or distortion of the room.
- Keep motion local. Leave the original light, architecture, water and sky unchanged. Use the existing room ticker only while the layer is settled, visible and active. Clamp elapsed time on resume and avoid per-frame React renders. Pause for hidden tabs, reduced motion, context loss and reverse travel. If expensive, disable steam first.
- Show the uninterrupted approach, a ten-second hold, a kettle crop and the first moments of rewind. Verify that ambient motion stops without waking the flight player.

## Prompt 5A — Make the dinner bill the way into the product

Use threejs-interaction for raycasting and projection, impeccable for hierarchy and emil-design-eng for feedback. Read `JourneyShot.tsx`, the room projection, `frontend/src/components/landing/ticket/StopTicket.tsx` and `frontend/src/lib/japan-sample/README.md`. Work inside the journey wrapper and its local styles. Preserve the shared ticket and offline report.

- Use the real 4A tray and bill in the 4B scene. Pick the bill with a Three.js Raycaster restricted to intended hit meshes. Convert pointer positions relative to the actual canvas bounds. Reject occluded or hidden targets and distinguish clicks from drag or wheel gestures. A hover or keyboard focus may lift the paper corner slightly. Keep the shadow and pivot grounded. No click handlers on the film, no global pointer capture and no invisible full-stage button.
- Make the physical object easy to discover. Provide a subtle adjacent “View dinner bill” label as an accessible DOM button with a generous target and visible focus. Project BillAnchor into CSS coordinates. Make the button available at rest even before the model resolves. The mesh and the DOM button call one action. Do not move a focused control if a late model arrives. Hide the affordance on departure. If the user does not notice the object, a restrained persistent text affordance is better than an unexplained hotspot.
- Click, Enter or Space opens the existing StopTicket for `kawaguchiko-dining` in the free left area. Keep the view of Fuji. Use a short, interruptible movement from the bill to the readable ticket. Keep sources, dates, unverified sample warning, card, payment channel, points, fees, comparison and missing-data states intact. Ensure the recommendation is visible immediately after opening. Include a clear close control. Avoid a modal takeover or page dimmer.
- No financial arithmetic, estimated numbers in code, modified sample terms, new provider calls, booking or simulated payment. Render the existing report through the existing ticket. Announce expanded state, manage focus, preserve Compare and Sources and allow the ticket contents to scroll. The first Escape closes the open ticket and returns focus to the bill. A subsequent Escape returns to orbit. Handle that priority in the existing key handler so one key cannot do both. Scrolling out of the room clears stale interaction state without dragging focus back. Keep page scroll usable outside the ticket.
- With reduced motion, failed projection, missing assets or unavailable WebGL, show the same readable ticket directly. Keep planning reachable. Demonstrate keyboard and mouse journeys, both disclosures open, close and reopen, reverse to lake and return, and fallback access. Verify the ticket displays the existing report values unchanged.

## Prompt 5B — Compare the cards from a physical wallet

Use Blender, threejs-asset-pipeline, threejs-animation, threejs-interaction and emil-design-eng. This is a local illustration of a recommendation in the existing sample. Work only in the preview. Leave the bill and recommendation usable if the wallet is unavailable.

1. In a new version of the Blender source, build a compact, stitched, matte leather card sleeve with a believable seam, pocket depth and two independently movable cards. Use understated original artwork with no real account identifiers, copied bank graphics, text or numbers. Match the seated scale and light from 4A. Export the sleeve, separate card meshes, pick proxies and label anchors in a second versioned GLB. Keep pivots and a clear insertion path. Test silhouette, clipping and contact shadows halfway through the move. Never rebuild the flight.
2. In the same Three.js foreground, opening the bill reveals the wallet near the tray, low and clear of Fuji. The assigned card slides forward. Selecting the other card brings it out for comparison, while the recommended card remains clearly identified. Selecting the recommended card restores the first view. Support an equivalent keyboard action and show card names in crisp DOM labels tied to the mesh anchors. No user must manipulate a 3D card to see the recommendation or evidence.
3. Resolve the stop with the existing sample adapter. Bind the front and alternative slots to actual `assignment.card_id`, `runner_up.card_id` and the comparison type. A second physical card is appropriate only for an actual distinct-card comparison. For a different channel on the same card, missing data, cash or included payments, preserve the existing ticket semantics and skip unsupported objects. Never compute, infer or reverse a financial delta. Do not change the optimizer choice, represent a purchase or imply that a card was charged.
4. Keep a single comparison state for mesh selection, keyboard and the ticket's Compare control. If needed, 5B alone may add optional controlled comparison props to `StopTicket.tsx` and focused ticket tests. Preserve the current uncontrolled default for all other callers, test both paths and keep Sources independent. No DOM scraping or synthetic clicks. Use one reversible timeline or Blender action per motion, with one driver per transform. Rapid selection must reverse from the current pose and never stack animations.
5. Show a seated view, a moving close-up, a keyboard comparison, closing and reversing, and a missing-wallet run. Verify the real displayed values and provenance against the sample. Record the GLB size and incremental frame cost. If the wallet occludes the view, simplify its staging or leave the 5B preview off.

## Prompt 6 — Independent release review

Use the installed Playwright package, with playwright-cli and gsap-performance guidance if available. No product edits. Inspect the actual local site in a fresh browser context. Save review artifacts locally outside the repo.

1. Confirm the running checkout and URL. Test both `/journey` and `/journey?room3d=1` at 1440×900 and 1280×800. Use each route’s actual ticket behaviour. Confirm the baseline bypasses the new room code. Capture an uninterrupted wheel-driven trip from a dragged globe through Japan, clouds, lake, inn, dinner, Compare and Sources, then back to orbit. Interrupt and reverse once inside the clouds and once at the film join. Test the alternate button, keyboard controls, both Escape behaviours and the planning link. Check for stuck scroll at ticket boundaries.
2. At a fixed clock, compare raw rendered pixels at the final descent pose and the first film pose with identical texture, viewport, crop and overlays excluded. Use temporary instrumentation outside the app. Report differing pixels and maximum channel difference. Zero difference is expected. Also inspect adjacent frames in both directions for a speed kink, exposure jump, black frame or edge distortion. Then compare the original canvas from both URLs against the Prompt 0 captures at each recorded pose, including after a round trip. Expect identical underlying pixels on the same GPU, browser, clock, crop and DPR. Report mismatches with a diff image. Exclude intentional foreground pixels only by reading the base canvas separately. Check full composites for stray objects on rewind.
3. Check reduced motion, WebGL unavailable, optional map missing and slow loading. Verify the existing full, light and portrait cuts still resolve. Confirm adaptive fallback is enabled during the normal run. If using `?hold` for diagnosis, label that run separately. Check console errors, failed requests, duplicate loops and offscreen idle behaviour. Distinguish software rendering from a real MacBook GPU. Never infer hardware smoothness from headless playback.
4. In the preview, separately delay and block the room GLB and the wallet. Lose the foreground WebGL context alone. Check that the original camera and usable ticket survive. Trigger departure during loading and during card motion. Repeat entry, comparison, reverse and tab hiding. Verify no foreground draw calls or active hit regions during travel, no accumulating contexts, textures, listeners or tweens, and no drop in film resolution. Compare cold entry, warm frame times and long frames with the original on the same laptop. Include a browser capture showing actual GLB meshes, successful raycasts and a working keyboard path.
5. From `frontend/`, run `node_modules/.bin/tsc --noEmit --incremental false`, scoped ESLint on changed source, `node scripts/token-lint.mjs` and `node_modules/.bin/vitest run --config src/components/landing/ticket/vitest.config.ts`. The default Vitest config misses the ticket suite. Compare against baseline. Existing token-lint issues were previously observed outside journey. Do not assume all failures are pre-existing. Follow required gates where safe, recording blockers. Never force a clean tree.
6. Compare the actual files, including untracked files, to the backup manifest. Verify original local assets are unchanged, any new images remain ignored, and no backend, report or dependency file changed. Report only observed findings, ordered by impact on the investor walkthrough. Link the normal-speed video, frame comparisons and the working local URL. Separate product defects, unverified items and aesthetic preferences.

## Prompt 7 — Enable the reviewed room locally

**Only paste this after reviewing Prompt 6 and deciding to make the enhancement the default.** This is a local change. No deployment.

```text
I approve enabling the reviewed room locally. Read docs/design/landing-globe/ANTIGRAVITY_PROMPTS.md. Apply its shared instructions and hybrid architecture. Execute only Prompt 7. Preserve a direct fallback to the original player and recheck the complete return flight.
```

Check which preview stages actually passed 6. Only enable reviewed stages, with no unrelated opening changes. If the base-frame comparisons, real laptop playback, fallback access or reverse controls failed or remain unverified, keep the preview opt-in and identify the exact missing proof. Otherwise make the reviewed path the default on local /journey. Preserve a development-only `?room3d=0` bypass, the original assets and player and automatic fallback. Recheck both paths with the same evidence as 6. On regression disable only the new foreground, preserve the user's work and report the bypass URL.

## Optional art reference for Prompt 4A

No image generation is required. Use this only if you want a standalone **visual reference** for the receipt tray before modelling the final geometry. Do not send the private room image to a service or spend credits automatically.

> A single Japanese inn bill tray viewed from seated eye height, shallow oblique angle, a slim dark chestnut tray with a low, delicately bevelled rim, fine matte open grain, one small warm-white washi receipt tucked into the tray, a narrow folded lip at the upper edge and three restrained charcoal ink rules. Low warm sunlight enters from the upper left. Simple architectural proportions, the visual restraint of a Japanese stationery catalogue. Entire silhouette visible, isolated object, transparent background, no floor, no room, no illustration outlines, no lettering, no prices, no branding, no hands, no coins, no glossy varnish, no surrounding scene, no checkerboard pattern.

A generated raster is a reference. Build the final interactive object in Blender and verify its exported geometry in Three.js.

## Reference links

Google documents [skill locations by Antigravity surface](https://antigravity.google/docs/skills/?tab=ide) and [the permission presets](https://antigravity.google/docs/agent-settings/). Request Review can still allow sandboxed workspace writes. The verified backup protects files outside Git history.

For model export use the [Blender glTF manual](https://docs.blender.org/manual/en/latest/addons/scene_gltf2.html). Check the installed Three.js release against [GLTFLoader](https://threejs.org/docs/pages/GLTFLoader.html), [WebGLRenderer](https://threejs.org/docs/pages/WebGLRenderer.html) and [Raycaster](https://threejs.org/docs/pages/Raycaster.html). Local package behaviour wins if an online example differs.
