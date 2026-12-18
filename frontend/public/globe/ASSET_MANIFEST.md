# TripWise Landing Scene Asset Manifest (Phases 1 & 2)

## 1. Simplified Land & Japan Coastline Polygons
- **File:** `public/globe/ne-land-50m.json`
- **Source:** Natural Earth 1:50m Physical Land & Admin-0 Countries via `world-atlas@2` (`https://cdn.jsdelivr.net/npm/world-atlas@2/land-50m.json` and `countries-50m.json`)
- **Author / Origin:** Natural Earth (public domain cartographic dataset)
- **Licence:** Public Domain (`https://www.naturalearthdata.com/about/terms-of-use/`)
- **Voluntary Attribution:** Made with Natural Earth
- **Transformations:** Decoded TopoJSON arcs offline into quantized integer lon/lat rings; simplified global landmasses with Douglas-Peucker (`0.42°` outside East Asia, `0.14°` in East Asia) while retaining high-resolution 1:50m Japan archipelago polygons (`ISO 392`, `0.035°` tolerance, 28 island rings).
- **Size:** 45,994 bytes raw / 19,143 bytes gzipped. Zero runtime external network requests.

## 2. Opening Globe, Blender Kawaguchiko GLB & Static Plates
- **Opening Globe Plate:** `public/globe/japan-globe-desktop.webp` (43.9 KB)
- **Approved Blender Cycles Arrival Plate:** `public/globe/japan-fuji-desktop.webp` (85.4 KB, rendered from `assets/blender/kawaguchiko_arrival.blend` at `1672×1404` Cycles `192` samples)
- **Blender-Exported Three.js Scene Asset:** `public/globe/kawaguchiko-arrival.glb` (661 KB raw / 335 KB gzipped) + `public/globe/kawaguchiko-camera.json`
- **Visual References Studied (Rights-Cleared):**
  - Mount Fuji & Lake Kawaguchiko: Wikimedia Commons `File:Fuji_Kawaguchi_452.JPG` (Marion & Christoph Aistleitner, CC0)
  - Yoshino cherry (*Prunus × yedoensis*): Wikimedia Commons `File:2024-04-09_18_19_48_A_Yoshino_Cherry_flower...jpg` (Famartin, CC BY-SA 4.0)
  - Japanese waterfront timber eave: Wikimedia Commons `File:Boathouse_Ōhori_Park...jpg` (Hirho, CC BY 4.0) and `File:Closeup_of_the_eaves_of_a_building_of_Shiogama-jinja_01.jpg` (Dquai, CC BY-SA 4.0)
- **Delivery:** Desktop laptop-only (`1440×900`) composition used for live first-paint, WebGL arrival, and reduced-motion static fallback.

## 3. Typography
- **Families:** Manrope variable (`src/fonts/manrope-latin-var.woff2`, 24.4 KB) and IBM Plex Mono Regular 400 / Medium 500 (`src/fonts/ibm-plex-mono-400.woff2`, `src/fonts/ibm-plex-mono-500.woff2`, 20.0 KB total)
- **Source:** Self-hosted Latin subsets loaded strictly via `next/font/local` in `src/app/page.tsx` (scoped exclusively to the landing route).
- **Licence:** SIL Open Font License 1.1 (`src/fonts/MANROPE-OFL.txt`, `src/fonts/IBM-PLEX-MONO-OFL.txt`).
