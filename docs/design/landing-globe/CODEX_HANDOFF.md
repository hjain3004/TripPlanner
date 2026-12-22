# Codex handoff: TripWise landing page, globe opening and Japan descent

Written 2026-12-20 by Claude for Codex. You have no earlier context, so this file tries to give you all of it. Read the whole file once before changing anything.

The owner is **Himanshu**. He directs and judges taste; agents implement. He wants directness: "Be direct and tell me when an idea won't work." He reviews on a MacBook (M4 Pro, laptop only, no phone layout needed). He uses zsh, so never put `#` comments inside a command you give him to paste.

---

## 1. What he asked for, in his words, and what is still wrong

**The goal.** The landing page of TripWise (a student, non-commercial trip planner that "knows your credit cards") should open on a 3D globe. The user drags it to look around, clicks a destination (Japan, Singapore, later Dubai) and is carried, by scrolling, from space down into that destination's scene in **one continuous camera move**. For Japan the scene is the already-approved flight from Lake Kawaguchiko to a traditional tea room. His words: "i want the opening scene to be like a 3-D globe which the user can move and choose any of the given locations, click on it and then the japan/singapore etc scenes come."

**Status:** a working prototype exists (globe → click Japan → scroll down through clouds → village → lake frame). It is NOT yet what he wants. His feedback on it, verbatim:

> "note exactly what i wanted. the change of the camera angle from the new houses image to the old lakeshore image is so unecessary, and it wont let me scroll all the way to the tea room."

So there are exactly two things to fix, in this order:

1. **Remove the camera tilt at the end of the descent.** Today the camera drops straight down onto the rooftops, then pitches up ~96° until it lands on the lake view with Mount Fuji. He finds that rotation unnecessary. See §6 for why it exists and the recommended replacement.
2. **Let the scroll continue into the Japan film, all the way to the tea room.** Today the descent stops on the lake frame. The lake frame is the first frame of the approved Japan film (`/journey` in the repo), so the descent must hand over to that film seamlessly and keep scrolling. See §7.

Do these two before anything else. Show him each one working before moving on.

---

## 2. His standing rules (do not break any of these)

Taste rules, collected over many rounds of feedback. Each one was a rejection of something that had been built:

- One continuous shot. Smooth, and reversible when scrolling back up.
- No cuts, no black frames, no dissolves or cross-fades between different pictures, no wipes (he rejected a maple-leaf wipe), no separate sections.
- No colour-grading jumps, no quality drops or blur during a move. Sharpness must stay consistent.
- Nothing may change on the first scroll (trees turning green, mist disappearing, etc. were all rejected).
- Look: daytime, light page, stylised photoreal. Not cartoonish.
- Do not raise the SHARP licence or the season again; he said both are non-issues.
- Laptops only.
- He is sensitive to time spent. Build the smallest thing that shows the result, show it, then iterate.
- He does not want to run commands between steps if it can be avoided. When he must generate images (Google Flow), give him all prompts at once and do the canvas preparation yourself.

Repo rules (from `CLAUDE.md`/`AGENTS.md` and from him):

- The frontend never computes money; it renders fields only.
- No localStorage/sessionStorage.
- No secrets in git. USD 0 out-of-pocket; no paid software or services.
- Any out-of-spec work gets a `DEVIATIONS.md` row (`date | doc§ | question | decision | rationale | files`).
- "Keep the model weights out of git." **Pictures never go into the repo**: "no no why would i add pictures to the repo lol. they stay on local." `frontend/public/journey/` is listed in `.git/info/exclude` for that reason.
- Never push. Commit only when he says so. Keep `AGENTS.md` and `CLAUDE.md` identical.
- Before writing Next.js code, read the guides in `frontend/node_modules/next/dist/docs/` (this Next version differs from what you may know).
- Report working behaviour, not test or line counts.

---

## 3. Where everything is

### Repo: `~/TripPlanner` (branch `landing/cinematic-japan`)
- `/journey` route: `frontend/src/app/journey/page.tsx` → `frontend/src/components/journey/`. This is the **approved Japan film**: `JourneyShot.tsx` (React wrapper), `shot-scene.ts` (WebGL2 player, ~500 lines), `shot-shader.ts`, `shot-film.ts` (loads the film), `shot-timeline.ts`, `shot-life.ts` (moving water/mist masks), `journey-scroll.ts`, `stops.ts` (asset paths), `SplatStop.tsx`/`splat-*.ts` (older splat stop, live 3D), `use-journey-mode.ts`, `journey.module.css`.
- Film assets (local only, git-excluded): `frontend/public/journey/shot/` — `aerial-2560.webp` (**first frame of the film; the globe descent must end exactly on it**), `aerial-1440.webp`, `aerial-portrait.webp`, `film.bin` / `film-light.bin` / `film-portrait.bin` (three cuts), `flow.webp`, `life-mask.png`, `door.webp`, `corridor.webp`, `tea-room.webp`.
- How the film works (see the 2026-12-20 row in `DEVIATIONS.md`): ~121 pictures baked offline from his own stills (depth estimate + camera per still, graded to one look, re-rendered along a single camera path). The player shows the picture for the current scroll position and synthesises in-between frames with motion tiles (`flow.webp`) in a shader. It ends in a simple live 3D tea room.
- The repo has many unrelated uncommitted changes from other work. Do not revert, reformat or commit them.

### Local folders (not in the repo)
- `~/Apple_Splat/walk-bake/globe-descent/` — **the globe prototype** (this handoff lives here):
  - `src/main.ts` (state, camera, input, overlay), `src/shader.ts` (one fragment shader that renders everything).
  - `pub/` — built page: `index.html`, `app.js`, `ui.css`, fonts, and the pictures (see §5).
  - `scripts/` — `build_levels.py` (rebuilds every descent picture from the raw Flow results, verified), `seams.py` (invisible joins), `rotate_canvas.py` (makes "camera pitched down" canvases), `climb_canvas.py` (makes "four times higher" canvases).
  - `tests/` — Playwright scripts (see §9).
- `~/Apple_Splat/assets/globe/` — raw Google Flow results and the canvases given to Flow (§5).
- `~/Apple_Splat/walk-bake/*.zip` — earlier work: `singapore-player.zip` (Singapore flight, Merlion to Supertrees, with Blender bake scripts), `singapore-interactive.zip` (interactive Singapore version: card hand, wallet, rewards painted on towers; has a `README.txt`), `shot2-*.zip` (the Japan tea-room flight bake and player), `journey-before-full-shot.zip` (older `/journey`).
- `~/Apple_Splat/assets/singapore/`, `assets/tea-room/` — source stills.

### Build and run the prototype
```
cd ~/Apple_Splat/walk-bake/globe-descent
npx --yes esbuild src/main.ts --bundle --format=esm --minify --outfile=pub/app.js
cd pub
python3 -m http.server 8798
```
Open http://127.0.0.1:8798/ . There is no framework: one canvas, one shader, a 2D overlay canvas for the route line, DOM buttons for pins.

---

## 4. How the prototype works

### User flow
1. **Globe** (`mode = 'globe'`): Earth spins slowly; drag to turn it (momentum, tilt clamped to −55°…70°). Pins: Japan (live, pulsing amber), Singapore ("Coming next", grey), Dubai ("Coming later", grey). Headline "Where to next?".
2. **Click Japan** (`'flying'`, 1.8 s): the globe turns until Japan faces the camera; a golden great-circle route draws from Delhi (DEL) to Japan (the product's corridor starts in India).
3. **Descent** (`'descent'`): wheel, trackpad, touch or keys (↓, Space, PageDown, Home/End) move a progress value `q` from 0 to 1. `q` is smoothed every frame (`1 - exp(-dt*7)`).
   - Important lesson: the first version used page scrolling and **did not work for him** (`html{overflow:hidden}` blocked the wheel; the test passed only because it scrolled in code). Input is now read directly from wheel/touch/key events. Always test with real input events.
4. **Back to globe** button or Esc (`'rewind'`): plays the descent backwards quickly, then returns to the globe.

### Camera model (shared by everything)
- World units are kilometres. Earth radius `R = 6371`, centred at the origin. Direction for latitude/longitude: `nAt(lat, lon) = (cos lat cos lon, sin lat, −cos lat sin lon)`. The equirectangular texture uses `lon = atan2(−z, x)`.
- The camera always looks **straight down at the point below it** (towards Earth's centre). State: sub-point `n`, altitude `h`, heading `head` (screen-up direction, clockwise from north).
- Target point `P` = lat 35.505, lon 138.76 (Lake Kawaguchiko). `HEAD = 200°` is the heading at which "screen up" points the way the opening frame looks (towards Fuji). The heading turns from north-up to `HEAD` while the altitude goes from 3000 km to 150 km.
- Vertical field of view: `tan(half) = 720/1668` (≈46.4°) everywhere above the ground. That is exactly the field of view of the 2560×1440 top-down pictures (focal 1668 px). Wider-than-16:9 windows are cropped (`min(1, (16/9)/aspect)`).
- Altitude against progress (`KEYS` in `main.ts`, log-interpolated): `q 0 → 15,290 km` (globe distance), `0.30 → 30 km`, `0.38 → 3 km`, `0.445 → 0.78 km`, `0.62 → 0.2 km`, `0.78 → 0.05 km`; then `0.78…1.0` is the tilt (to be removed, §6).
- Precision: everything is ray-cast in the fragment shader. To avoid float32 cancellation near the ground, sphere hits use the stable form `t = c / (−b + sqrt(b² − c))` with `c = (h − a)(2R + h + a)`, and camera-minus-anchor offsets are computed in float64 in JS and sent as `uOff[]`.

### What the shader draws (`src/shader.ts`)
- **Earth:** NASA Blue Marble 4096×2048 (`earth.webp`) plus a cloud layer (`clouds.webp`, from the alpha of the three-globe example's `clouds.png`). Both come from the npm package `three-globe`'s example images (NASA imagery, public domain). Simple Lambert lighting, blue rim and halo on the light page.
- **Cloud deck** (only after clicking Japan, faded in between 1,400 and 320 km): 7 procedural layers (`LAYERS` = 0.62, 0.9, 1.35, 1.9, 2.6, 3.5, 4.6 km). Each layer is a sphere shell sampled with value-noise fbm. Its detail level follows the pixel footprint, so it stays sharp at every height, and you fly through it with real parallax. Each layer fades as the camera reaches it. Coverage is modulated by large-scale "bands" so it is not uniform from orbit.
- **Ground pictures:** three top-down pictures pinned to the ground plane at P. `c2` covers 1.23 km at 0.8 km altitude, `c1` 0.31 km at 0.2 km, `nad` 0.077 km at 0.05 km; width = `2·h·(1280/1668)`. The finer picture always draws over the coarser, with a 2% feathered edge. Around them, cloud-like haze until the camera is low enough that `c2` fills the screen.
- **Tilt (`uTilt`, to be removed):** a panorama renderer. Every picture taken from the 50 m camera point (`nad`, `t70`, `t50`, `l2`, `l1`, `orig`) has a pitch and a focal length. Each screen ray is rotated into each picture and the sharpest one that covers it is used. Pitch convention as built: `orig/l1/l2 = +5.7°` (0.09948 rad), `t50 = −50°`, `t70 = −70°`, `nad = −90°`. Focal lengths at 2560 width: `orig 2217`, `l1 1108.5`, `l2 554.2`, `t50/t70/nad 1668`. The mapping is `d2 = Rx(p_img)ᵀ · Rx(p_cam) · d`. The sign convention is internally consistent, not physically meaningful; keep it if you reuse these pictures.

### Known weak spots (he has not commented on these yet)
- Between about 2,000 and 500 km, Japan is blurry, because the free NASA texture is only 4096 px wide.
- From high up, the cloud tops look a bit like a repeating speckle pattern rather than real weather.
- About 10% of the scroll is spent inside fairly uniform white cloud.

---

## 5. The pictures and how they were made

All are 2560×1440. Generated in **Google Flow** (he has credits there; he ran out of credits elsewhere) by outpainting canvases I prepared: the previous picture placed in the middle of a grey canvas, with a prompt that says to fill only the grey.

| Page file | Raw Flow result in `~/Apple_Splat/assets/globe/` | What it is |
|---|---|---|
| `orig` | `lake-original.png` (approved film frame) | Opening frame: lake, bridge, village, Fuji |
| `l1` | `Expanding_Mount_Fuji_photo_canvas_8845ff73.jpg` | Same camera point, lens 2× wider (orig in the middle half) |
| `l2` | `Expanding_aerial_photo_Mount_Fuji_3380c0f7.jpg` | Same point, 4× wider (sky seam smoothed in code) |
| `t50` | `Filling_aerial_photo_of_village_dd7e6c02.jpg` | Same point, pitched 50° down |
| `t70` | `Editing_aerial_Japanese_village_…_0953947e.jpg` | Same point, 70° down |
| `nad` | `Editing_aerial_photo_of_village_91eb8c74.jpg` | Same point, straight down (~50 m) |
| `c1` | `Expanding_aerial_village_photo_b053ced8.jpg` | Straight down from ~200 m (nad in the middle quarter) |
| `c2` | `Expanding_lakeside_village_photo_dc9887e0.jpg` | Straight down from ~800 m (slightly oblique, accepted) |
| — | `Expanding_Mount_Fuji_landscape_p…_0988a083.jpg` | FAILED: 3× zoom-out, Flow redrew Fuji bigger |
| — | `Expanding_aerial_photo_shore_lan…_08eb59c5.jpg` | FAILED: climb to 3 km, Flow ignored the middle |

`step-*-canvas.png` and `climb-*-canvas.png` are the canvases. `prompts.txt` holds the prompt texts.

Rebuild everything with `python3 scripts/build_levels.py ~/Apple_Splat/assets/globe <opening-frame> <out>`. **Use `~/TripPlanner/frontend/public/journey/shot/aerial-2560.webp` as the opening frame from now on.** The prototype used an earlier export of the same frame; they differ slightly (PSNR ≈ 39.5 dB, a later grade), and the descent must end on the exact pixels the film starts on.

What we learned about Flow (it decides what is feasible):
- 2× steps (middle half) are reliable; Flow keeps the middle almost exactly (34–42 dB). 3×–4× steps work only for straight-down views, and failed at the 3 km step.
- Flow drifts toward oblique views with horizons; prompts must say "flat like a satellite map, no horizon".
- Attach the opening frame as a second image "only as a reference for style, colour and light; do not copy it into the frame". This kept the look consistent.
- Always paste the sharper inner picture back over Flow's version (Flow softens and slightly shifts colours), then colour-correct the outer picture so the join is invisible (`seams.py`, a push-pull smooth correction field). Without this you get visible rectangles.
- A pure zoom-out from a camera looking at the horizon is a **wider lens from the same spot**. Front houses get bigger and the camera never climbs. Only straight-down chains climb correctly.

---

## 6. Fix 1: remove the tilt

**Why the tilt exists:** the zoom chain only works looking straight down (a 2D zoom of a straight-down picture is a true climb). The opening frame looks almost horizontally towards Fuji. Rotating in place was the only exact, parallax-free way to get from one to the other, so the camera arrives at the rooftops and then pitches up by about 96°. He does not want that.

**Recommended replacement: rotate while hidden in the clouds, then glide in along the opening frame's own view direction.**
- Above the cloud base the camera may look straight down, as now. **Inside the white part of the cloud pass**, pitch the camera from straight down to the opening frame's pitch and heading. That rotation is invisible because there is nothing to see.
- Exit the cloud base already looking at Fuji, high and far behind the opening camera position on the same view line. Then move forward and down along that line until the camera reaches the opening pose, with no change of angle. A clean, scroll-reversible dolly.
- Pictures needed for that dolly: views from points behind the opening camera along its view ray (for example 2×, 4×, 8×, 16× the distance), all with the same direction and focal length. Make them in **3D, not as 2D zooms**: estimate depth for `aerial-2560.webp` (the bake scripts in `shot2-bake-*.zip` and `singapore-player.zip` already do depth estimates and re-rendering, see `depth.py`, `rend.py`, `fin.py`), re-render from the farther camera, and give the empty areas (sky and wider landscape) to Flow to fill in grey-canvas style. Then build the next step back from that result. Play the dolly the way the Japan film does (baked pictures plus motion-tile in-betweens), or with depth-mesh rendering.
- Retire `t50`, `t70`, `nad`, `c1` and `c2` if they are no longer on the path. Keep `l1`/`l2` if they help fill the edges.
- Before generating many pictures, prototype the camera path with what exists (even a rough depth re-render of the opening frame) and **show him the motion first**. Ask him only if the result raises a real taste question.

An alternative if the 3D route fails: approach at a fixed, moderate oblique angle (for example 30–35° down, the same angle all the way) from the cloud exit to the opening frame. This still needs one gentle pitch change at the end. Since he called the angle change unnecessary, try the recommended route first.

---

## 7. Fix 2: continue into the Japan film

- The descent's last frame and the film's first frame (`aerial-2560.webp`) must be identical: same pixels, same crop (the film's crop logic for 16:10 windows; check `shot-scene.ts`), same colour. Then switch players on that frame with no visible change. Simplest options: (a) render both in one page and canvas, with the descent player handing the canvas to the film player at the seam; or (b) bring the globe and descent into `/journey` as a first stage before `JourneyShot`, with one shared scroll progress. Read `journey-scroll.ts` and `shot-timeline.ts` first; the film already maps scroll to time.
- Scrolling must work in both directions across the seam: up from the film returns into the descent, and further up returns to the globe.
- Preload the film's first resources while the user is in the cloud pass, so there is no wait at the seam.
- Keep the film's existing fallbacks (`full`/`light`/`portrait` cuts) and add a `DEVIATIONS.md` row for the globe stage (date, the landing doc section, question, decision, rationale, files). Keep `public/journey` git-excluded. Do not commit unless he asks.

---

## 8. Bigger plan (for after the two fixes; do not start without his go-ahead)

- Singapore gets the same globe → descent → flight treatment (the Singapore flight already exists in `singapore-player.zip`, starting at the Merlion). The pin becomes live.
- The page becomes a hub: pick one place at a time and return to the globe. The wallet and choices persist, and the trip summary lives in the wallet.
- Interaction design agreed in principle: scroll = travel, drag = look around, click = use. Inside rooms (tea room first), clamped look-around (~50° each way) and a few objects. The core game is **"tap a card on a bill"** (boarding pass, inn key, dinner bill): it shows the cost, points and perks, with the best card highlighted. Every number comes from the repo's optimizer (`core.optimizer.optimize`) via precomputed lookups; the frontend only formats them. The "suitcase" idea was dropped.
- Avoid "dead scroll": always show a way forward (for example "Fly to Singapore ↓") and a stop rail.
- Free tools only: Blender (baked lighting for rooms), three.js where useful, GSAP/Lenis already in `frontend/package.json`, Poly Haven assets, Quixel Megascans on Fab (made free in November 2026). FLiTo (Apple's image-to-3D) only for small background props, and only after he frees disk space (his Mac is about 98% full).

---

## 9. Testing

- There is no GPU in a typical agent sandbox. Headless Chrome with SwiftShader works for screenshots: `--use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist`. Smoothness can only be judged on his Mac; say so when you report.
- `tests/shots-by-progress.mjs` sets the state directly (`window.__setQ(q)`, `window.__freeze = 1` stops the loop, `window.__draw()` renders) and screenshots any list of progress values. `tests/run-shots.sh '["__setQ(0.2)","__setQ(0.5)"]'` builds, serves on port 8798 and tiles the screenshots. Edit the paths at the top for your machine.
- `tests/real-wheel.mjs` clicks Japan and sends **real mouse-wheel events**. Run this kind of test before telling him anything works.
- Check frames forwards and backwards across every join, and especially the seam into the film (pixel-compare the descent's last frame with the film's first frame).

---

## 10. History, briefly (so you don't repeat dead ends)

- Japan film: a leaf wipe, black transitions, clip-based approaches, quality drops and tree swaps were all rejected. The approved result is the baked-picture film now in `/journey` ("perfecto!").
- Singapore flight: approved as "this is fine". The interactive Singapore version (cards change every number) has no verdict yet.
- An external review (Gemini deep research) agreed with: flights between playable rooms, Blender-baked rooms rather than splats, plain three.js rather than React Three Fiber or WebGPU, and the "tap a card on a bill" idea.
- Globe descent: I first proposed a cloud pass. He preferred generating in-between pictures in Flow. The zoom-out chain failed at the horizon (wider lens, not a climb), so I switched to a straight-down climb plus a tilt. Flow failed at 3 km, and the NASA texture is too blurry below about 1,000 km, so I built the cloud pass after all, with the Flow pictures below it. He then asked for the tilt to go and for the scroll to reach the tea room. That is where you start.
