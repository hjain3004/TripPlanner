# TripWise Japan · Claude handoff

**20–21 December 2026 · Mac local time (PST) · frontend only**

Himanshu is moving the project back to Claude. Start in the original local checkout at `/Users/himanshu_jain/TripPlanner`, branch `landing/cinematic-japan`, HEAD `2bf6c0a` at inspection. **The working tree contains the latest build.** A new clone, worktree or checkout of HEAD alone will miss the journey, the handoffs and the local media.

## Where to resume

**The continuous Japan flight works. The Three.js room preview has reached 4C.** The module loading race reported after 4B has a fix in the current checkout. Review the latest kettle steam with Himanshu before starting **5A**, the interactive bill. The ticket still opens automatically. There is no clickable bill, wallet or physical card comparison yet.

| Open on the Mac | What to look for |
|---|---|
| [Approved journey](http://localhost:3000/journey) | Draggable globe → select Japan → Delhi route → cloud descent → Fuji and Lake Kawaguchiko → inn → tea room → automatic dinner ticket. Scroll back to orbit. |
| [Development preview](http://localhost:3000/journey?room3d=1) | Same journey, plus the Blender tray, paper bill and subtle kettle steam after the camera settles. Continue slightly beyond the first appearance of the ticket. |
| [Alignment view](http://localhost:3000/journey?room3d=1&room3d_proxies=1) | Coloured wireframes and anchors for debugging only. |

Use the existing Next dev server. If stopped, run `npm run dev` from `frontend/` and follow the reported port. The room flags require development mode. The homepage `/` and the old standalone globe on port 8798 are different experiences. Avoid `?hold` for normal acceptance because it bypasses the slow-frame guard.

Read the repo instructions and [current prompt pack](ANTIGRAVITY_PROMPTS.md). Read [the original Claude-to-Codex brief](CODEX_HANDOFF.md) for history. Its §1 problems are resolved. The copy of the prompt pack in the original Prompt 0 backup predates the hybrid architecture. Use the working copy for stage definitions. This handoff authorizes no implementation, rollout or deployment.

## What changed on 20 December

- **Approved film.** The earlier stitched clips were replaced with an offline flight baked from the owner's stills. Depth and camera estimates, motion-guided intermediate frames and scene-aligned water and mist keep the shoreline and trees consistent. The inn uses a live, shader-rendered porch, sliding doors, corridor and room. Full, light and portrait cuts remain available.
- **Globe and descent.** The prototype's rooftop pitch was removed. The change of perspective is hidden inside an opaque cloud bank. The camera emerges already looking at Fuji and glides forward using the flight's depth field. The wider outpaint supplies peripheral detail. No visible rooftop tilt remains.
- **Flight integration.** Globe, descent and film now run on one reversible scroll timeline and one base WebGL2 canvas. Loading starts when leaving orbit. The last descent frame and first flight frame share the same opening texture and crop. Real wheel input reached the dinner ticket and returned to orbit. The two renderers produced identical pixels at the lake join in the tested cuts. Escape, reduced motion and unavailable WebGL were exercised.
- **Production workflow.** Codex wrote the Antigravity prompt pack and later revised it for Blender and Three.js. Antigravity captured a private Prompt 0 backup and fixed-pose references. The owner wants extensive real 3D interaction while protecting the approved film. Reuse of the workflow in another city remains unproven.
- **4A, Blender.** Antigravity authored a camera-matched chestnut tray, folded washi bill, contact shadow, floor, hearth, kettle and cushion occlusion meshes, plus named anchors. The lower-right placement leaves the window and left ticket area clear. The seated view was preferred over further macro material work. No new Flow generation is needed for these props.
- **4B, Three.js.** A separate transparent foreground loads the actual Blender GLB when stationary. It uses a matched perspective camera, depth-only proxies, warm lighting, environment reflections and a short grounded slide. The tray's front lip reads slightly darker than Cycles. Geometry and placement were accepted for the next preview pass. The bill is subtle at seated distance, so discoverability is a 5A priority.

## What changed on 21 December

- **Re-entry fix.** The first 4B version could create a hidden room and never request the model after an exit and return while the JavaScript module was downloading. This was independently reproduced. `JourneyShot.tsx` now caches the constructor and checks current settled state when loading finishes. The separate stale-GLB guard remains in `RoomScene`. Keep both cases in future tests.
- **4C, kettle steam.** The current checkout has `kettle-steam.ts`, a depth-tested shader ribbon anchored to `SteamOrigin`, with the kettle proxy providing occlusion. The existing GSAP ticker advances it with bounded time steps. Visibility, reduced motion and reversal stop the effect. Slow frames disable steam before sacrificing the tray. The foreground now draws during a visible stationary hold. The base flight should remain asleep. The 4B expectation of zero idle foreground draws no longer applies.

## What Claude can rely on

**Fresh handoff check, 21 December.** The steam source was newer than the first 4C recording. I reran the local 4C harness against the current dev server in a fresh directory. [Latest room recording](/private/tmp/tripwise-claude-4c-dE4BGH/kettle_steam_approach_hold_reverse_1440x900.webm) · [Seated view](/private/tmp/tripwise-claude-4c-dE4BGH/01_4c_seated_full_1440x900.png) · [Kettle detail](/private/tmp/tripwise-claude-4c-dE4BGH/03_4c_kettle_crop_t5s.png) · [Results](/private/tmp/tripwise-claude-4c-dE4BGH/verify_4c_report.json)

- Delaying the JavaScript import through exit and re-entry revealed the room on return. Leaving without re-entering created no foreground canvas and requested no GLB. Reduced motion used the quiet route without the model.
- The harness positioned the camera near the corridor, then used real wheel events for entry and reversal. During a ten-second hold the room drew and the flight did not. Simulated hidden-tab visibility paused both. On departure the foreground hid even while the ticket phase was still active. No journey warnings or browser errors were recorded.
- Plain `/journey` made no room asset request. Its captured final framebuffer matched the original Prompt 0 reference byte for byte. I also compared protected files with the original manifest. Among the original frontend files, only the expected `JourneyShot.tsx` and `journey.module.css` differed. The new room files and GLB are additions.
- The saved 4B JSON contradicts its written 404 claim. A separate browser retest with service workers blocked confirmed the missing GLB left the film live and ticket visible. Retain that test in 5A. The 4B evidence also covers foreground-only context loss.
- TypeScript, scoped ESLint on the current room files and the explicit ticket Vitest suite passed at handoff. Repository token lint still fails in `TicketPreviewView.tsx`, `landing/cinematic-stage.css` and `landing/ticket/ticket.module.css`. No full clean-tree gate was run for this documentation handoff.

**Still open.** The latest run was headless Chromium at 1440×900, DPR 1. In 4B the software renderer hit the base slow-frame fallback at DPR 2. The successful DPR 2 alignment capture used `?hold`. Check real, hardware-accelerated MacBook playback at normal settings before any default rollout. Full pose-by-pose parity across both URLs and the complete investor walkthrough remain Prompt 6 work. The earlier [globe-to-room walkthrough](/tmp/tripwise-japan-journey.mp4) predates the foreground.

## Architecture and files

All paths below are relative to `/Users/himanshu_jain/TripPlanner` unless absolute.

| Area | Where to look |
|---|---|
| Page and state | `frontend/src/app/journey/page.tsx` and `frontend/src/components/journey/JourneyShot.tsx`. The page also has a path to `/plan`. |
| Travel | Under `frontend/src/components/journey/`, read `globe-scene.ts`, `globe-shader.ts`, `shot-scene.ts`, `shot-shader.ts`, `shot-timeline.ts`, `shot-life.ts`, `shot-film.ts`, `shot-program.ts`, `journey-scroll.ts`, `use-journey-mode.ts` and `stops.ts`. Older Spark and splat modules are inactive here. |
| Foreground | `room-scene.ts`, `kettle-steam.ts`, `journey.module.css` and `frontend/src/themes/journey.module.css`. Three.js 0.187.0 uses a separate transparent WebGL context above the original player and below the controls. Keep the GSAP ticker and existing Lenis/ScrollTrigger integration. |
| Local runtime assets | `frontend/public/journey/{globe,shot}/` and `frontend/public/journey/room3d/kawaguchiko-dinner-set-v1.glb`. All are ignored locally. The GLB contains the tray and bill, camera, contact shadow, proxies and anchors. |
| Blender 5.3.1 | [Authoring folder](/Users/himanshu_jain/TripPlanner-room3d-authoring/4a) contains `kawaguchiko_dinner_set_v1.blend`, `build_dinner_set.py`, `calibrate_camera.py`, `calibration_notes.json`, bakes and [seated reference](/Users/himanshu_jain/TripPlanner-room3d-authoring/4a/renders/render_01_seated_composite_1440x900.png). Keep editable sources outside Git and the public web root. |
| Historical sources | `~/Apple_Splat/walk-bake/` holds the earlier prototype, Japan shot2 bake archives and Singapore film, player and interactive experiments. `~/Apple_Splat/assets/globe/` holds original Flow imagery. |

**Protect the flight.** For room work keep the globe and shot modules, travel controls, cuts, existing assets and camera path unchanged. Use the actual displayed `onMove(progress === 1)` for activation. `TICKET_IN = 0.958` and `data-arrived=true` occur earlier. Hide the room and disable picking immediately on exit. Keep the base WebGL canvas mounted. Never let a room failure trigger the flight fallback.

## What to do next, once Himanshu chooses the next stage

1. **Review 4C first.** Watch the latest clip and inspect the real laptop experience. The steam is intentionally faint. Decide whether the kettle reads naturally in motion. Preserve the quiet, warm, bright, photoreal look and the unobstructed Fuji sightline. No camera changes, black frames, wipes, stock footage, toy geometry, glossy plastic, heavy blur or extra accent colours.
2. **5A — make the physical bill useful.** Preview only. Use Three.js raycasting on `BillHit` and project `BillAnchor` to an accessible “View dinner bill” button. The current layer has `pointer-events: none` and the hit mesh is hidden. Verify picking deliberately without blocking wheel, ticket or keyboard actions. Keep one action for pointer, Enter and Space. Clicking opens the existing left-hand ticket. Preserve Compare and Sources. First Escape closes and restores focus, next Escape returns to the globe. Keep the direct ticket for plain, failed and reduced-motion paths. Test exit during opening, then re-entry.
3. **5B — wallet and comparison.** Use a new Blender version for a matte stitched sleeve and independent cards. Tie card motion and the accessible Compare control to one comparison state. Preserve current ticket callers. No new payment or booking action. This is the main product demonstration.
4. **6 — review.** Real wheel round trip, mid-move reversals, both laptop sizes, normal DPR 2 hardware, fallback and delayed resources, visual comparisons, repeated room entry, no leaked contexts and working planning link. Use the explicit suite `node_modules/.bin/vitest run --config src/components/landing/ticket/vitest.config.ts` from `frontend/`. **7 — local default only after explicit owner approval.** No deployment.
5. **Optional 1–3.** Separate from room work. Revisit the Pacific seam, soft regional imagery, moving Japan pin and duplicate accessible name, low-contrast DEL label, speckled and nearly blank cloud stretches, competing colour accents, unavailable pin labels and the dragged orientation on return. Keep full cloud coverage through the hidden view switch. Later, pilot reusable production with Singapore. Singapore and Dubai remain disabled on this globe. No destination automation or speed-up has been demonstrated yet.

## Product truth and scope

The investor should understand which card to use, why, and how reliable each fact is. The long-term demo needs the entire sample and a clear route into personal planning. The current journey surfaces **one dinner ticket**.

The offline deterministic [sample report](../../../frontend/src/lib/japan-sample/report.json) covers two travellers, Delhi–Tokyo, 20–24 December 2026, HDFC Infinia and Axis Atlas, with `max_savings`. **₹15,265 total estimated rewards value** is illustrative. It is not a live price, guaranteed savings or verified issuer guidance. The eight stops include the round trip, Tokyo hotel and dining, Kawaguchiko transit, walk and dinner, Tokyo walk and the included return. Never double-count the return or assign payments to free walks.

Use [the adapter notes](../../../frontend/src/lib/japan-sample/README.md), `readJapanSample()`, `getJapanTicket(report, "kawaguchiko-dining")` and [StopTicket](../../../frontend/src/components/landing/ticket/StopTicket.tsx). The existing dinner ticket shows Infinia via POS abroad, 165 points, ₹165 estimated value, ₹118 forex fee and ₹47 net benefit. Axis Atlas is the alternative. Use the artifact's exact `runner_up.delta_minor`, explanation and evidence. Keep source, date, confidence and the unverified warning visible. Never calculate money in the frontend or substitute model-generated figures.

## Local recovery and working agreements

- Use [AGENTS.md](../../../AGENTS.md), [the development workflow](../../DEVELOPMENT_WORKFLOW.md) and [DEVIATIONS.md](../../../DEVIATIONS.md). One editing agent at a time. Preserve unrelated work. No reset, clean, stash, branch switch, broad formatting, commits, pushes, installs or external spend. Do not run `make seed`. An earlier run overwrote local seed tables. No database work is needed here.
- Skills are in `~/.agents/skills/`, including the Three.js suite, GSAP performance, impeccable, taste-skill and emil-design-eng. Use the installed frontend Playwright package. No separate Playwright CLI or Blender MCP is necessary.
- Temporary evidence root on this Mac is `/private/var/folders/ty/w9p6kyt947d7qkgwpyhq55ww0000gn/T/`. The following directories existed at handoff. Temporary data can disappear. Verify before use, keep backups private, and make a small snapshot of affected files before edits. About 5.7 GiB was free at inspection.
  - `tripwise-journey-p0-backup-20261221T054610Z-fveg5xhu/` — original snapshot and SHA-256 manifests, predating 4A–4C.
  - `tripwise-journey-p0-baseline-w0w1mf4i/` and `tripwise-journey-p0-flight-ref-577vwhbb/` — walkthrough, six fixed poses, clean endpoint, harness and manifest.
  - `tripwise-4b-preedit-ghljwibx/`, `tripwise-4b-verify-eeztvjfx/`, `tripwise-4c-preedit-ocz9z3xc/` and `tripwise-4c-verify-4k43_nfh/` — snapshots and tests. The last directory contains `verify_4c.mjs`. Use a fresh `OUT_DIR` if rerunning. Latest results are in `/private/tmp/tripwise-claude-4c-dE4BGH/`.
- Show working visuals and flag limitations. Himanshu prefers direct design feedback, laptop-first previews and short prompts for the next agent. Keep future product changes separate from this handoff.
