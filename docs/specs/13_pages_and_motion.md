# 13 — Pages, UX & Motion Spec

Routes: `/` (landing), `/plan` (intake wizard), `/plan/[jobId]` (loading → results, same route, state-driven). Motion division of labor (Tier F): Motion for component/enter/hover/layout; GSAP+ScrollTrigger only inside the results scroll story, SVG route drawing and the landing journey (§1a); Lenis mounted on results and on the landing journey only.

**Cinematic garnish allowance (post-F4 only, each item individually gated on the F4 budget):** SplitText character-stagger on the landing H1 and verdict header; the landing journey defined in §1a (owner decision, 2026-12-17; replaces the earlier limit of one scrubbed sequence or one pinned parallax scene); Magic UI/Aceternity registry components per Doc 10's rules. Hard exclusions regardless of gates: cursor-follower effects, scroll-jacking beyond ScrollTrigger pinning and the landing's bounded GSAP Observer chapter gestures (approved 2026-12-17). **Three.js/WebGL is allowed for the destination scene (owner decision, 2026-11-16; replaces the earlier blanket exclusion):** one scene per page, except the landing, which follows §1a; a scene covers the destination model or depth-mapped still, its lighting, camera movement and hotspots, including any shader that scene needs. Conditions: the scene is lazy-loaded and never in the initial bundle; a static image of the same composition renders first and remains the fallback when WebGL is unavailable, the device cannot hold a steady frame rate, or reduced motion is on; all text, figures and controls stay in ordinary HTML outside the canvas; the scene stops rendering when off-screen and releases its resources on unmount; it does not run at the same time as the MapLibre map by default; the F4 budget still applies. WebGL used only as decoration elsewhere (background shaders, particle fields) stays out. Every motion respects `prefers-reduced-motion` via a shared `useReducedMotionSafe` — reduced mode swaps movement for opacity fades and disables parallax/pinning/count-up (numbers render final values instantly), confetti, and smooth scroll. This is a Gate F3 test, not an aspiration.

## 1. Landing `/`

**Superseded in part (owner decision, 2026-12-17).** The landing is now the scroll-driven Japan journey in §1a. Its scenes replace the hero imagery and scene order below, and the "No GSAP on landing" rule no longer applies. Still in force: the purpose, the "Plan my trip" route into the wizard, the trust positioning and the footer disclaimers.

Purpose: sell the one differentiating sentence and route to the wizard. Structure (scenes, not sections):
1. **Hero** — full-bleed Singapore dawn imagery under a frosted headline card. H1: "A travel planner that knows your credit cards." Sub: one sentence on effective cost. Primary CTA "Plan my trip". Motion: single staggered fade-up on load (≤ 650ms total); subtle slow Ken-Burns on the image (disabled reduced). LCP element = the hero image: preloaded, priority, AVIF.
2. **How it works** — three steps (trip → cards → strategy) as `whileInView` staggered cards.
3. **Proof strip** — a real (fixture) savings example: "₹153,000 trip → ₹144,223 effective," with the count-up teased on scroll into view.
4. **Trust scene** — provenance/verified-dates/no-credentials positioning ("we never ask for your bank or loyalty logins").
5. Footer with disclaimers.
~~No GSAP on landing; it must be light and load instantly.~~ Replaced by §1a. The first still must load fast; everything heavier loads after it.

### 1a. Landing journey (owner decision, 2026-12-17)

A scroll-driven trip: plane window above the clouds → Tokyo → hotel window → dinner → train to Kawaguchiko → Fuji lakeshore → return. Each stop shows a ticket with the card recommendation from `frontend/src/lib/japan-sample`.

Allowed together on this page:
- **Scroll-scrubbed video** for the moves between stops, including AI-generated clips. Encode every frame as a keyframe.
- **Several WebGL scenes**, one per resting stop: Gaussian splats rendered in three.js with Spark (`@sparkjsdev/spark`), depth-mapped stills, or glTF scenes such as the globe, plane window and cloud layers.
- **Pinned ScrollTrigger chapters, GSAP Observer chapter gestures and Lenis.**

Seams: join big scene jumps with clouds, train-tunnel darkness or a whip-pan. Never use a flash, haze dissolve, crossfade between unrelated stills, or morph.

Conditions:
- The stop's still renders first and is the fallback for no WebGL, context loss, an unsteady frame rate or reduced motion.
- three.js, Spark, splats and video stay out of the initial bundle. Load them after the first still is showing; preload only the next stop.
- Keep one WebGL renderer and at most one splat in GPU memory. Release a stop's resources after leaving it. Stop rendering off-screen. Do not run MapLibre at the same time.
- Each splat stop has tested camera limits. The camera must not go past the point where gaps or smears show.
- Ship compressed splats (`.sog`), never a raw `.ply`. Raw `.ply` files and model weights stay out of git.
- Text, figures, tickets and controls stay in HTML outside the canvas. Figures are rendered from report fields, never computed here.
- The journey can be skipped, and every stop is reachable by keyboard.

Sizes (starting values, adjust from measurements on the demo laptop): Spark 2.4.0 is about 1 MB gzipped, so the earlier 500 KB cap on deferred 3D code does not apply here. The first compressed splat is 12 MB for 1.18 million splats; treat 15 MB per splat as the ceiling.

## 2. Intake wizard `/plan`

Five steps, one theme each (Tier F order): 1 Trip (origin/destination/dates/travelers) → 2 Style & budget (style select, budget slider, pace) → 3 Interests (tag picker, dietary) → 4 Cards & points (card-select grid + optional balances) → 5 Preferences & review (objective select, review summary, submit).

Rules: 3–5 inputs per step max; progress indicator with step names; Back never loses state (single client store, e.g. zustand — Tier C); Next disabled until step-valid (Zod per-step schemas derived from TripIntakeRequest); free-text "anything else?" box on step 5 feeds intake's LLM. Card selection renders abstract gradient card tiles with issuer/name text (no logos — 11 §4); selecting flips a subtle 3D tilt (Motion, `whileHover`/`whileTap`). Unknown card names get a "we don't know this card yet" chip → submitted in free-text → may return as `unresolved`.

Accessibility (Tier F, tested at F2): on step change, focus moves to the step `<h2>`; an `aria-live=polite` region announces "Step N of 5, {name}"; all inputs labeled; error summary links focus the field; tag/card pickers are keyboard-operable listboxes; step transition is a 180ms slide (fade in reduced mode).

`needs_clarification` return path: wizard reopens on a dedicated variant of step 5 listing `unresolved[]` as targeted questions above the review; answers merge into the free-text field on resubmit.

## 3. Loading experience `/plan/[jobId]` (status ≠ terminal)

Anatomy (top to bottom): destination hero strip (theme imagery, quiet) → **stage tracker** → **quip rotator** (Doc 15) → skeleton of the results page dimly visible below the fold (sets the mental model of what's coming).

Stage tracker: renders the 7 backend stages as a horizontal step line using `stage_index/stages_total` from PlanJobStatus — real progress only, never a timer (12 §2). Stage labels (display copy, Tier C): Understanding your trip → Designing your days → Pricing it out → Optimizing your cards → Checking your points → Double-checking → Writing it up. Current stage pulses gently; completed stages get a draw-on check (150ms). If `stage` is null: indeterminate shimmer on the tracker, quips carry the wait.

Quip rotator: one quip visible, crossfade every 6s (Doc 15 rules; pauses on hover/focus; `aria-live=off` — decorative). Skeletons use shimmer at `--dur-slow`; reduced-motion: static skeletons, no pulse/shimmer.

On `complete`: the tracker collapses upward, skeleton cross-dissolves into content top-down (900ms staged; instant in reduced mode). On `needs_clarification`/`failed`/timeout: per 12 §4.

## 4. Results scroll story `/plan/[jobId]` (status = complete)

Lenis active; GSAP ScrollTrigger scenes; every number rendered from FinalReport fields only (12 §3).

1. **Verdict header (pinned briefly)** — "Your {N}-day {destination} plan" + the three-number strip: gross → effective cost → savings. Count-ups trigger once on entry (800ms, tabular-nums); savings uses `--color-savings`. A single confetti burst (canvas-confetti, ≤ 80 particles, `disableForReducedMotion`) fires **only if** `savings_pct_bp ≥ 300`.
2. **Itinerary timeline** — vertical day-by-day; each day a card with POI rows (name, area chip, duration, price). Scroll: days fade-up staggered; a thin timeline line draws via ScrollTrigger scrub. Fallback badge here when `itinerary_quality="fallback"`.
3. **Trip map** — MapLibre, theme-tinted style, lazy-mounted on approach (never in initial bundle). Markers per POI grouped by day; hotel area highlighted; flight route as an animated great-circle SVG overlay drawn on scene entry. Static fallback image if WebGL unavailable.
4. **Payment strategy** — the star scene. One card per spend line: recommended card tile (tilt on hover), channel + offers applied, benefit breakdown rows, and a "why not {runner_up}?" expandable rendering the runner-up delta. Section header shows discounts/rewards/forex/fees rollup with mini count-ups. Cap-pool explanations render the optimizer's `explanation` atoms verbatim as a compact "how we got here" list.
5. **Points & transfers** — only when `transfer_advice` present. REDEEM: the plan as a step diagram (transfer arrows with ratios/times), the **VERIFY-first checkpoint visually dominant** (warning-colored, checkbox-gated: transfer steps stay visually locked until the verify item is checked — persuasion via UI, not enforcement), leftover-miles note, vs-cash sentence. PAY_CASH: the numeric reason rendered plainly. NO_DATA: honest one-liner.
6. **Booking checklist** — ordered interactive checklist from `booking_checklist`; checking items animates a progress ring; completing all fires the *other* (single) confetti moment. State is in-memory only.
7. **Assumptions & provenance footer** — assumptions list, min-last-verified date, disclaimers verbatim, "start a new plan" CTA.

## 5. Trust-signal system (used across 4–7)

- **Verified chip**: `✓ verified {date}` quiet chip on facts with fresh provenance.
- **Warning chip**: `--color-warning` dot + "verify before booking" on any `needs_verification`/stale-flagged fact; tooltip carries the provenance note.
- **Confidence**: single report-level indicator in the verdict header (Low/Med/High from `confidence` — thresholds 0.5/0.8, Tier C), tooltip explains it reflects data freshness.
- Badges are calm (caption size, muted) — visible integrity, zero alarm. They may never be styled away (12 §3).

## 6. Performance budget (Gate F4, measured via Chrome DevTools MCP mobile emulation)

LCP ≤ 2.5s (landing & results), CLS ≤ 0.1 (skeleton→content swap must be dimension-stable — skeletons reserve exact layout), INP ≤ 200ms (count-ups and confetti must not block input; confetti uses `useWorker`). Initial JS excludes GSAP, Lenis, MapLibre, canvas-confetti, three.js and Spark (all dynamic imports). On the landing the LCP element is the first still, and the deferred journey media in §1a is measured separately from these limits. Transform/opacity-only animation for DOM elements (canvas and video content is exempt); no layout-property animation anywhere (lint rule if feasible, else grep audit at F4).
