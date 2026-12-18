# Artwork and destination assets

> **15 November update:** Read [the cinematic-direction review](../cinematic-direction-2026-11-15.md) first. It revises the proposed visual direction, primary payment placement, summonable post-plan chat, capability-based navigation and scene workflow. Older prescriptions below remain background where they conflict; authoritative project specifications are unchanged.

## 1. What the frontend needs

Art establishes the emotional identity; the UI supplies precise titles, dates, prices and actions. Do not ask an image generator to produce the whole functioning interface. Do not bake labels, borders, prices, trust badges, timestamps or product controls into a bitmap.

The existing [travel-artwork workflow](../../../tools/travel-artwork/WORKFLOW.md) is the production process. This document defines frontend needs; it does not replace its rights, review, hash, export or included-credit controls.

The user has Google AI Pro. Actual Flow/Spark availability, models, output dimensions and credit costs must be observed in the account when used. No live account pilot is claimed by this handoff. Do not assume Spark can operate Flow automatically; manual prompt/file transfer remains a valid workflow. No paid API fallback or extra spend is authorized.

## 2. First pilot

Recommended subject: Singapore, aligned with the existing India–Singapore demo. This is a working recommendation, not a claim that the user selected an artwork direction. Default mood: calm daylight, grounded place detail, refined print or observational editorial treatment. Research the location before selecting subjects and palette; do not rely only on landmark stereotypes or flag colors.

Produce a direction brief first, then a small authorized batch. Select one style anchor before generating related artwork. A layout prototype can proceed using existing correctly identified assets or a clean text-led cover while art is pending; do not create fake image placeholders that appear finished.

| Slot | Content | Composition target | Initial candidate export widths* |
|---|---|---|---|
| Trip collection cover | Destination illustration or editorial image | 3:2; identifiable subject inside a central crop-safe area | 480, 800, 1200 |
| Compact workspace cover | Same selected destination identity where crop permits | Wide crop, approximately 3:1; no essential detail at extreme edges | 640, 960, 1440 |
| Postcard proof | Portrait editorial composition | 4:5; deliberate foreground/background relationship | 480, 800, 1200 |
| Complementary detail | Material, food, botanical or architectural study grounded in place | 1:1; coherent with the selected style | 320, 640 |
| Place/property image | Real reviewed photograph of the specific subject | Usually 4:3 or 3:2; preserve recognizable geometry | Match actual display role |

*Widths are desired derivatives only when the original supports them without enlargement. A 3:2 master may not survive a 3:1 or 4:5 crop; use a separately composed version when needed instead of forcing the same image into every slot. Keep both originals and their reviews.

A small pilot validates the visual language; it does not waive spec 11's complete destination-pack release requirements, including its larger imagery manifest, token/contrast checks, content pack and viewport review.

## 3. Art direction brief

Every direction names:

- Actual destination/region and, where relevant, season.
- Specific subject and factual references for geometry, materials and environment.
- One coherent image family: observational editorial imagery OR a deliberate print illustration process. Related detail work can share that treatment.
- Composition and focal point, intended crop, quiet areas and scale at which it must still read.
- Palette roles derived from multiple references, separate from exact UI token values.
- Light/material/print treatment in concrete terms, not “8K luxury masterpiece.”
- Which details may be interpreted and which must remain faithful.
- Reference rights, intended use, known limitations and permitted uploads.

Avoid over-smoothing, implausible architecture, repeated windows/textures, malformed people, oversaturated sunsets, excessive faux aging, random pseudo-lettering and landmark collages without geographic logic. “No AI slop” is a visual craft standard, not a guarantee about detection. Preserve generation origin and SynthID; use only supported native export controls for visible-mark behavior. Never promise undetectability.

Do not put invented people, rooms or amenities into a factual listing. Generated artwork belongs to destination-editorial placements. A real venue image must be traceable to its licensed source and the correct subject.

## 4. Ready-to-use research task

Use [the Spark starter](../../../tools/travel-artwork/prompts/spark-start.md) and the uploaded research skill. Suggested filled task:

> Prepare a destination-artwork direction brief for the TripPlanner Singapore pilot. The interface is a light, premium neo-brutalist travel folio with square postcard framing and clear functional typography. Research a specific coherent visual treatment using credible subject references. Propose two or three directions that differ in image treatment and composition, not merely hue. The previously named color examples are not requirements. Evaluate each direction on a 3:2 trip cover, a compact wide header crop, a portrait postcard and a dense functional UI context. Do not generate images yet. Record reference rights, factual limitations and crop risks. Exact UI colors will be applied through semantic tokens outside the generated pixels.

After selection, use [the Flow generation template](../../../tools/travel-artwork/prompts/flow-generation.md) with an actual asset job. The generator must know which reference supplies subject truth and which supplies style. Do not hide contradictory references inside a long generic prompt.

## 5. Review and delivery

Review actual original files at full size and at their intended display sizes. Inspect geometry, place fidelity, materials, image edges, repetition, lighting, unwanted text/marks and consistency. Then inspect the real crops. A beautiful full image can fail in a small card.

Select an original by asset ID, revision and hash. Targeted edits produce a new original and invalidate its old approval. Export through the existing package script only after manifest requirements are satisfied. It preserves originals and makes AVIF/WebP derivatives; exported status still awaits derivative review.

Delivery to the frontend owner contains:

1. Accepted original and source hash.
2. Manifest with origin, model/surface if generated, prompt, reference rights, approval and allowed placements.
3. Exported derivatives with actual dimensions, byte sizes and hashes.
4. Crop/focal-point intent for each viewport/slot.
5. Alt text and required attribution.
6. Known restrictions, such as editorial-only use or unsupported crop.

Use the existing [manifest contract](../../../tools/travel-artwork/shared/asset-contract.md), [house standard](../../../tools/travel-artwork/shared/house-style.md), and [pilot checklist](../../../tools/travel-artwork/templates/pilot-checklist.md). The standalone [postcard proof](../../../tools/travel-artwork/templates/postcard-layout.html) helps review composition, but its temporary colors/fonts are not the production design system.

## 6. Frontend handling

Reserve image dimensions/aspect ratio to avoid layout shift. Use the existing framework image pipeline and responsive source selection. Only the actual above-the-fold image gets priority; do not preload all trip covers. Lazy-load secondary media. Do not upscale a small image to create a “retina” file.

Keep factual captions and required credits even if a marketing skill says no captions. Decorative art can have empty alt when adjacent text already communicates its full purpose; factual place images need appropriate alt without repeating every nearby label. Do not describe unseen details.

Place text outside busy imagery by default. If an editorial overlay is used, test the actual crop and contrast at every target size; do not rely on one transparent wash that only works on one image. Text and focus rings remain readable if the image fails.

Use a stable surface-color fallback and actual trip title when media is missing. No stock substitute silently passed off as the planned destination/property. Do not fetch remote media at runtime to fill a gap.

The existing exporter suggests 250KB per derivative as an initial target, not a universal product gate. The final asset choice must satisfy actual route performance budgets. A thumbnail, LCP cover and detailed photograph have different needs. Measure them in the built route.

## 7. Philately and other graphic elements

The current approved stamp artifact remains Japan-only and editorial-only. No generic stamp generation for Singapore or every country is authorized by this brief. Never use stamp graphics on finances, verification, credentials, warnings, bookings or transfer confirmations.

Postcard borders, dates, separators and captions are authored interface/template elements. Accurate geographic linework can be SVG; generated maps are not routing evidence. No fake postmarks implying an official document or completed trip. No militaristic or politically loaded symbols as decoration.

## 8. MotionSites media and future landing art

The MotionSites media shelf is an inspiration/source candidate, not a blanket licence. Verify rights and subject suitability before incorporation. Publicly accessible URLs and “free prompt” labels do not establish permission to redistribute every embedded image/font. Do not copy another brand's assets, testimonials or visual identity.

Video, layered cutouts and 3D models may be appropriate for the separate future landing brief. They are not prerequisites for the working itinerary screen. Do not spend the user's generation allowance on cinematic assets before a composition gives them a real slot.
