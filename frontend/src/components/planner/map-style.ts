import type { ExpressionSpecification, FilterSpecification, LayerSpecification, LineLayerSpecification, StyleSpecification, SymbolLayerSpecification } from "maplibre-gl";

const VECTOR = "https://tiles.openfreemap.org/planet";
const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
const ELEVATION = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp";
/** Where mountains turn white, metres. High enough that the Tibetan plateau stays land when seen from space. */
const WORLD_SNOW = 5600;

export type MapColors = {
  route: string; routeCasing: string; low: string; green: string; high: string; rock: string; snow: string;
  wood: string; park: string; sea: string; water: string; road: string; roadMain: string; roadEdge: string; rail: string;
  building: string; buildingTall: string; border: string; label: string; labelWater: string; halo: string;
  shade: string; light: string; sky: string; horizon: string;
};

type Lines = [number, number][];
const line = (coordinates: Lines) => ({ type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates } });

const kind = (...values: string[]): FilterSpecification => ["match", ["get", "class"], values, true, false];
const byZoom = (...stops: [number, number][]): ExpressionSpecification =>
  ["interpolate", ["exponential", 1.4], ["zoom"], ...stops.flat()] as unknown as ExpressionSpecification;
const name: ExpressionSpecification = ["coalesce", ["get", "name_en"], ["get", "name:en"], ["get", "name:latin"], ["get", "name"]];

/** Atlas colours by height, from the shore to the snow. */
const heights = (c: MapColors, snow: number): ExpressionSpecification => ["interpolate", ["linear"], ["elevation"],
  0, c.low, snow * 0.22, c.green, snow * 0.55, c.high, snow * 0.86, c.rock, snow, c.snow];

/**
 * Cardinerary's own map: drawn, not photographed, so it is equally finished everywhere on Earth and needs no
 * picture per destination. Streets and names from OpenFreeMap, heights from Mapterhorn; both keyless and free.
 */
export function drawnMap(c: MapColors, localSnow: number | null, routes: { flight: Lines; rail: Lines }): StyleSpecification {
  const road = (id: string, classes: string[], minzoom: number, width: ExpressionSpecification, color: string, edge = false): LineLayerSpecification => ({
    id, type: "line", source: "world", "source-layer": "transportation", minzoom, filter: kind(...classes),
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": color, "line-width": width, "line-opacity": ["interpolate", ["linear"], ["zoom"], minzoom, 0, minzoom + 0.8, 1], ...(edge ? { "line-gap-width": width, "line-width": 1 } : {}) },
  });
  const place = (id: string, filter: FilterSpecification, minzoom: number, maxzoom: number, size: ExpressionSpecification, extra: SymbolLayerSpecification["layout"] = {}): SymbolLayerSpecification => ({
    id, type: "symbol", source: "world", "source-layer": "place", minzoom, maxzoom, filter,
    layout: { "text-field": name, "text-font": ["Noto Sans Bold"], "text-size": size, "text-max-width": 8, "text-padding": 6, "symbol-sort-key": ["coalesce", ["get", "rank"], 99], ...extra },
    paint: { "text-color": c.label, "text-halo-color": c.halo, "text-halo-width": 1.6, "text-halo-blur": 0.4 },
  });
  const main = byZoom([6, 0.6], [10, 1.8], [14, 5], [17, 18]);
  const second = byZoom([9, 0.5], [13, 2.4], [17, 13]);
  const small = byZoom([13, 0.6], [15, 2.6], [17, 9]);

  const layers: LayerSpecification[] = [
    { id: "land", type: "background", paint: { "background-color": c.low } },
    { id: "heights", type: "color-relief", source: "heights", paint: { "color-relief-color": heights(c, WORLD_SNOW) } },
    ...(localSnow === null ? [] : [{
      id: "heights-near", type: "color-relief" as const, source: "heights", minzoom: 7.5,
      paint: { "color-relief-color": heights(c, localSnow), "color-relief-opacity": ["interpolate", ["linear"], ["zoom"], 7.5, 0, 9, 1] as ExpressionSpecification },
    }]),
    { id: "ice", type: "fill", source: "world", "source-layer": "landcover", filter: kind("ice"), paint: { "fill-color": c.snow, "fill-antialias": false } },
    { id: "wood", type: "fill", source: "world", "source-layer": "landcover", minzoom: 7, filter: kind("wood"), paint: { "fill-color": c.wood, "fill-antialias": false, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 7, 0, 9, 0.5] } },
    { id: "parks", type: "fill", source: "world", "source-layer": "landcover", minzoom: 10, filter: kind("grass"), paint: { "fill-color": c.park, "fill-antialias": false, "fill-opacity": 0.7 } },
    { id: "hills", type: "hillshade", source: "heights", paint: {
      "hillshade-method": "igor", "hillshade-shadow-color": c.shade, "hillshade-highlight-color": c.light, "hillshade-illumination-direction": 300, "hillshade-illumination-anchor": "map",
      "hillshade-exaggeration": ["interpolate", ["linear"], ["zoom"], 2, 0.35, 7, 0.45, 12, 0.5, 15, 0.15],
    } },
    { id: "rivers", type: "line", source: "world", "source-layer": "waterway", minzoom: 7, layout: { "line-cap": "round" }, paint: { "line-color": c.water, "line-width": byZoom([7, 0.5], [12, 1.6], [16, 6]) } },
    { id: "water", type: "fill", source: "world", "source-layer": "water", filter: ["!=", ["get", "brunnel"], "tunnel"], paint: { "fill-color": ["interpolate", ["linear"], ["zoom"], 3, c.sea, 9, c.water] } },
    { id: "borders", type: "line", source: "world", "source-layer": "boundary", maxzoom: 9, filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1]], paint: { "line-color": c.border, "line-width": byZoom([2, 0.6], [8, 1.6]) } },
    road("road-small", ["minor", "service"], 13, small, c.road),
    road("road-second-edge", ["secondary", "tertiary"], 11, second, c.roadEdge, true),
    road("road-main-edge", ["motorway", "trunk", "primary"], 9, main, c.roadEdge, true),
    road("road-second", ["secondary", "tertiary"], 10, second, c.road),
    road("road-main", ["motorway", "trunk", "primary"], 6.5, main, c.roadMain),
    road("railway", ["rail", "transit"], 11.5, byZoom([11.5, 0.8], [16, 2.2]), c.rail),
    // Buildings grow out of the ground as the camera comes down.
    { id: "buildings", type: "fill-extrusion", source: "world", "source-layer": "building", minzoom: 14, filter: ["!", ["has", "hide_3d"]], paint: {
      "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], 6], 0, c.building, 160, c.buildingTall],
      "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, ["coalesce", ["get", "render_height"], 6]],
      "fill-extrusion-base": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, ["coalesce", ["get", "render_min_height"], 0]],
      "fill-extrusion-opacity": 0.95, "fill-extrusion-vertical-gradient": true,
    } },
    ...(["flight", "rail", "day"] as const).flatMap((source): LayerSpecification[] => [
      { id: `${source}-casing`, type: "line", source, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": c.routeCasing, "line-width": 8, "line-opacity": 0 } },
      { id: `${source}-line`, type: "line", source, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": c.route, "line-width": 4.5, "line-opacity": 0, ...(source === "day" ? { "line-dasharray": [0.2, 1.9] } : {}) } },
    ]),
    { id: "street-names", type: "symbol", source: "world", "source-layer": "transportation_name", minzoom: 14.5, filter: kind("primary", "secondary", "tertiary", "trunk"), layout: { "symbol-placement": "line", "text-field": ["coalesce", ["get", "name_en"], ["get", "name:latin"], ""], "text-font": ["Noto Sans Regular"], "text-size": 12 }, paint: { "text-color": c.label, "text-halo-color": c.halo, "text-halo-width": 1.4 } },
    { id: "water-names", type: "symbol", source: "world", "source-layer": "water_name", minzoom: 2, maxzoom: 14.5, layout: { "text-field": name, "text-font": ["Noto Sans Italic"], "text-size": 14, "text-letter-spacing": 0.08, "text-max-width": 7 }, paint: { "text-color": c.labelWater, "text-halo-color": c.water, "text-halo-width": 1 } },
    place("towns", kind("town", "village"), 10, 14.5, byZoom([10, 12], [14, 15]), { "text-font": ["Noto Sans Regular"] }),
    place("quarters", kind("suburb", "quarter"), 13, 16.5, byZoom([13, 12], [16, 15])),
    place("cities", ["all", ["==", ["get", "class"], "city"], ["<=", ["coalesce", ["get", "rank"], 99], ["step", ["zoom"], 2, 4, 4, 5.5, 7, 7, 99]]], 3.6, 13, byZoom([3.6, 12], [10, 19])),
    place("countries", ["all", ["==", ["get", "class"], "country"], ["<=", ["coalesce", ["get", "rank"], 99], ["step", ["zoom"], 2, 4, 4, 5, 9]]], 1.5, 6.5, byZoom([2, 12], [6, 19]), { "text-letter-spacing": 0.04 }),
  ];

  return {
    version: 8,
    projection: { type: "globe" },
    glyphs: GLYPHS,
    light: { anchor: "map", position: [1.3, 300, 40], intensity: 0.12 },
    sky: { "sky-color": c.sky, "horizon-color": c.horizon, "fog-color": c.horizon, "sky-horizon-blend": 0.7, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.6, "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 0.3, 5, 0.16, 7, 0] },
    sources: {
      world: { type: "vector", url: VECTOR },
      heights: { type: "raster-dem", tiles: [ELEVATION], tileSize: 512, maxzoom: 12, encoding: "terrarium", attribution: 'Terrain © <a href="https://mapterhorn.com/attribution">Mapterhorn</a>' },
      relief: { type: "raster-dem", tiles: [ELEVATION], tileSize: 512, maxzoom: 12, encoding: "terrarium" },
      flight: { type: "geojson", data: line(routes.flight) },
      rail: { type: "geojson", data: line(routes.rail) },
      day: { type: "geojson", data: line([]) },
    },
    layers,
  };
}
