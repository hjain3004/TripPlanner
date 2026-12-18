# Cinematic scene standard

Revision 3 — 2026-11-15. Extends Fable's matched-scene approach with continuity, responsive and review rules. Applies to optional editorial destination scenes; it does not require a cinematic opening on every trip or approve a new product design.

## Commission assets for the composition

Begin with a still that works behind the actual headline and beside the real task. The selected storyboard determines the asset bill; clouds, thumbnails, cut-outs and video are optional. Keep generated scenery separate from factual map/venue evidence. Postcard framing remains an editorial option, not mandatory hard shadows.

| Asset | Purpose | Production rule |
|---|---|---|
| Master plate | Main composition and video reference | Native useful export; measured dimensions/profile; existing exporter never enlarges |
| Phone plate | Narrow viewport composition | Crop only if subject and text-safe space survive; otherwise a separate reviewed composition |
| Optional motion clip | One specific reveal | Supported account settings; record actual duration, dimensions, frame rate, codec, audio and cost |
| Opening/ending frame | Video boundary continuity | Extract actual boundary frames of the final edited delivery clip; record timestamp/frame identity and hash |
| Optional cut-out | Foreground occlusion/depth | Segment the accepted plate; preserve its entire canvas including transparent padding |
| Optional atmosphere | Scene-appropriate atmosphere | Same lighting; record alpha or screen blending; inspect over the final background |
| Optional detail/thumbnail | A named editorial or selection role | Produce only when the chosen interface uses it |

Desired aspect ratio is not measured dimensions. For example, 2688×1520 is not exactly 16:9. Record actual source sizes and a common crop/scale transform for linked layers. Do not stretch unlike ratios into alignment or infer resolution from prompt wording.

## Continuity and geometry

1. Use an accepted plate as a first-frame input when the selected model supports it. This guides generation; it does not prove identical output pixels.
2. Preserve the downloaded clip. Prepare its final trimmed/encoded derivative separately, then extract actual boundary frames. Review transitions against those exact derivatives. An AI recreation may be an independent editorial still but cannot serve as registration evidence.
3. A cut-out comes from its displayed parent plate. Keep transparent padding, canvas, crop, scale and anchor consistent. If foreground and background move at different speeds, newly exposed areas need a reviewed clean background or a strict movement bound; otherwise the subject doubles or leaves holes.
4. Dissolve plate-derived foreground before a moving clip diverges. Use an extracted actual frame at the video boundary. If the master differs visibly, use a deliberate transition or retain the still; do not promise an invisible swap.
5. Begin with a modest movement within one view. A dramatic aerial-to-street descent reveals unseen areas and makes temporal geometry harder to maintain. It is a separately bounded later experiment.
6. Correct or reject recognisable landmark defects. Do not conceal a known wrong building with haze. A clearly illustrative or independently researched everyday subject is a legitimate alternate brief.

**Landing journey exception (owner decision, 2026-12-17; spec 13 §1a).** The landing may use aerial dives and several linked clips, so rules 4 and 5 above do not apply there. Instead:

- Use first and last frames only when they share direction, light and geography. Make the end frame by editing the start frame, never from scratch.
- Describe only the motion in the prompt, with one camera move per clip.
- Join big jumps with clouds, tunnel darkness or a whip-pan. Never use a dissolve, flash, haze or morph.
- Reverse a clip only when nothing in it moves by itself (no steam, water or people).

## Color, light and typography

Maintain coherent light direction, weather, exposure and grading. Derive candidate art colors from references and the accepted image. Sample the intended boundary, not automatically the bottom 4% of the source. An average is a candidate, not proof of a seamless edge.

Inspect the eventual rendered boundary at desktop and phone crops. Use a controlled fade into a semantic surface token or an intentional edge. The accepted destination theme supplies UI colors; never dynamically recolor status, money or controls from image pixels.

Reserve calm zones for the real title length and wrapping. Use HTML text, not generated lettering, and test intended fonts. A local scrim is legitimate; record it. Decorative occlusion must not hide crucial words, controls or evidence.

## Review

Use the bundled scene review form. Inspect actual files, not thumbnails or generator claims. Watch the entire clip normally, then inspect suspicious spans slowly/by frame. Record exactly what was examined; a contact sheet cannot establish absence of flicker between samples.

Check actual first/final frames, layer registration, alpha halos, temporal rigidity, horizon, lighting, text-safe space and phone composition. Review compressed derivatives separately. Leave checks pending when tools cannot expose them. Accepted originals and accepted derivatives are distinct states.

Keep financial guidance, itinerary facts and provenance in accessible UI. Scene annotations are editorial; actual markers belong to the real map. Generated hotel interiors must not represent rooms being offered.

## Export and handoff

`scene-set.json` is a manual operator record, not an enforced schema or input to `package_assets.py`. Use the separate image manifest for stills. Existing role allowlists include plate, landing, cutout and atmosphere; they do not validate frame matching or linked transforms. A phone variant may be a distinct plate entry. Boundary frames may use plate/landing roles, with derivation recorded separately.

Export registered layers at matching sizes/crops. Preserve alpha and inspect encoded edges on the intended background. Choose role-appropriate byte budgets; do not flatten transparency or damage a hero to meet a thumbnail budget.

The exporter does not process video, extract frames, validate scenes or create browser frame caches. A separately scoped media-preparation task may create a compatible MP4 derivative, actual boundary posters and, if justified, a seek-friendly clip or bounded frame sequence. Preserve originals and record derivative tools/settings/hashes. Asking for silence does not prove absence of an audio track.

Initial planning target: optional clip under 6 MB where quality permits, no full sequence preload before usable content, and static phone/reduced-motion fallback. These are proposed budgets, not measured performance or replacements for project gates. Do not inherit runtime JPEG-frame harvesting without a justified, measured design.

## Subscription scope

Existing AI Pro allowance only; USD 0 additional spend. Observe cost, allowance and native export controls before the first batch. Reuse recorded authorization within its candidate/edit limits. Optional clip experiments have an explicit sub-budget. Stop at limits; no purchases, upgrades or paid APIs.

Read `flow-capabilities.md` for the dated official check. User-account support still needs observation. Use permitted native clean-export settings only; preserve original bytes and origin records. Do not remove required marks.
