import type { Map as MaplibreMap } from "maplibre-gl";

/** The same dusk colours as the drawn covers, so the live map in a plan belongs to the same place. */
const DUSK = {
  land: "#174a7c",
  sea: "#0a2747",
  park: "#1a5a78",
  building: "#2b6ba6",
  road: "#4d7fae",
  mainRoad: "#b98d55",
  rail: "#6f98bf",
  line: "#4b7dab",
  label: "#e6f0fa",
  labelEdge: "#0a2747",
} as const;

export const MAP_PIN = { fill: "#ffb547", text: "#142a3d", edge: "#ffffff" } as const;

const isWater = (id: string) => /water|ocean|river|sea/.test(id);
const isMain = (id: string) => /motorway|trunk|primary|major/.test(id);

/** Repaint a loaded OpenFreeMap style in place. Layers we have no use for are switched off. */
export function paintDusk(map: MaplibreMap) {
  for (const layer of map.getStyle().layers) {
    const { id, type } = layer;
    try {
      if (type === "background") map.setPaintProperty(id, "background-color", DUSK.land);
      else if (type === "raster" || /pattern|poi|shield|one_way|housenumber/.test(id)) map.setLayoutProperty(id, "visibility", "none");
      else if (type === "fill") {
        map.setPaintProperty(id, "fill-pattern", undefined);
        map.setPaintProperty(id, "fill-outline-color", undefined);
        map.setPaintProperty(id, "fill-color", isWater(id) ? DUSK.sea : /park|wood|grass|green|pitch|cemetery/.test(id) ? DUSK.park : /building/.test(id) ? DUSK.building : DUSK.land);
      } else if (type === "fill-extrusion") map.setPaintProperty(id, "fill-extrusion-color", DUSK.building);
      else if (type === "line") {
        const casing = /casing|outline/.test(id);
        map.setPaintProperty(id, "line-color", isWater(id) ? DUSK.sea : casing ? DUSK.land : /rail|transit/.test(id) ? DUSK.rail : isMain(id) ? DUSK.mainRoad : /road|street|path|bridge|tunnel|link|service|minor|secondary/.test(id) ? DUSK.road : DUSK.line);
      } else if (type === "symbol") {
        map.setPaintProperty(id, "text-color", DUSK.label);
        map.setPaintProperty(id, "text-halo-color", DUSK.labelEdge);
        map.setPaintProperty(id, "text-halo-width", 1.4);
      }
    } catch {
      // A layer this style version paints differently keeps its own colour.
    }
  }
}
