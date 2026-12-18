# Landing assets

Prepared on 2026-12-17. All frames are 16:9-ish and meant for full-bleed `object-fit: cover`.

| File | What it is | Use |
|---|---|---|
| `train-window-loop-2560.mp4` / `-1600.mp4` | 6.42 s seamless loop, 24 fps, no audio. Sharp carriage taken from the original still; moving sunflower field (Flow clip) composited inside the glass only. | Opening chapter background. `autoplay muted loop playsinline`. Serve 1600 on viewports up to 1600 CSS px wide at DPR 1, else 2560. |
| `train-window-poster-2560.webp` / `-1600.webp` | The original still, pixel-aligned with the video. | `poster`, reduced-motion and no-video fallback. Swap is seamless. |
| `tokyo-miniature-1536.webp` | Tokyo as a warm tilt-shift miniature (overview). Hotel tower just left of centre. | Japan overview chapter. **Temporary size:** replace with the Firefly-upscaled master (≥3000 px wide) when available. |
| `tokyo-window-arrival-1536.webp` | Hotel-window view west over Tokyo, Fuji just right of centre, calm sky upper-left for the ticket. | Arrival chapter; the first ticket sits in the calm upper-left sky. **Temporary size:** replace with upscaled master. |

## Geometry

- Train window glass, as a fraction of the poster/video frame (same in both):
  left 0.1265, top 0.1094, right 0.8743, bottom 0.8620, corner radius ≈ 0.033 of width.
  Use this as the transform origin / target rect for the "step through the window" move.
- Tokyo miniature, hotel tower (dive target) ≈ x 0.36, y 0.47 of the frame (centre of the glowing tower).
- Tokyo arrival, calm overlay area ≈ x 0.06–0.45, y 0.06–0.50.

## Still to come

- `tokyo-dive.mp4` (+ reversed copy): Flow Frames-to-Video from miniature to window arrival. Until it exists, hold the miniature and cut to the arrival still behind full cloud cover. Do not dissolve or fade through haze (spec 13 §1a).

## Japan stops (added 2026-12-17)

- `japan/stops.json` maps every itinerary stop (`poi_id` from the sample report) to its scene picture, the calm area where its ticket sits, and which miniature map it belongs to. Both miniatures have hotspot coordinates for their stops.
- `japan/01…05-*.webp` are the stop scenes (2560 px wide). `tokyo-miniature-1536.webp` and `tokyo-window-arrival-1536.webp` have been colour-graded to match the newer, more stylized look; replace them with upscaled masters (re-graded) when available.
- Three stops reuse another picture for now (`placeholder: true`): dinner near the lake, explore Tokyo on foot, flight home.
- Known fix pending in `02-tokyo-dinner`: a pink cherry-blossom tree at the end of the lane is out of season for a December trip.
