import type { GeoJSONSource, Map as MapLibre, Marker } from "maplibre-gl";
import { drawnMap, type MapColors } from "./map-style";
import { DELHI, HANEDA, RAIL, type Camera, type PlannerItem } from "./trip-data";

/** Seen from space the relief is invisible, and it would hide the flight line. */
const RELIEF_FROM = 7;
/** The bundler does not serve the library's worker, so it is copied from node_modules/maplibre-gl/dist (6.0.0). */
const WORKER = "/maplibre/maplibre-gl-worker.mjs";

/** The phone layout, as in planner.module.css: the map is a wide, low strip above the itinerary. */
const STACKED = "(max-width: 500px), (max-width: 820px) and (orientation: portrait)";
/** The cameras were set for a map about 900 wide and high. This much of it has to stay in view. */
const NEEDED = { width: 900, height: 650 };

/** Zooms out so that a view of several places, or one tilted towards the horizon, still fits the strip. */
function fitted(camera: Camera, host: HTMLElement) {
  const { clientWidth: width, clientHeight: height } = host;
  if (!width || !height || !window.matchMedia(STACKED).matches) return camera;
  const tilted = camera.pitch >= 55;
  // Tilted views keep their places in the lower half, where the strip has its credits.
  const padding = { top: 0, left: 0, right: 0, bottom: tilted ? height * 0.35 : 0 };
  if (camera.zoom >= 12 && !tilted) return { ...camera, padding };
  return { ...camera, padding, zoom: camera.zoom + Math.log2(Math.min(1, width / NEEDED.width, height / NEEDED.height)) };
}

type Handlers = { onSelect: (id: string) => void; onHover: (id: string | null) => void };
type View = { items: PlannerItem[]; numbers: Record<string, number>; dayIds: string[]; selected: string | null };

const rad = Math.PI / 180;

/** Points along the shortest way over the globe. */
function greatCircle(a: [number, number], b: [number, number], steps = 96): [number, number][] {
  const v = ([lon, lat]: [number, number]) => [Math.cos(lat * rad) * Math.cos(lon * rad), Math.cos(lat * rad) * Math.sin(lon * rad), Math.sin(lat * rad)] as const;
  const p = v(a), q = v(b);
  const angle = Math.acos(p[0] * q[0] + p[1] * q[1] + p[2] * q[2]);
  return Array.from({ length: steps + 1 }, (_, i) => {
    const t = i / steps, s = Math.sin((1 - t) * angle) / Math.sin(angle), e = Math.sin(t * angle) / Math.sin(angle);
    const x = p[0] * s + q[0] * e, y = p[1] * s + q[1] * e, z = p[2] * s + q[2] * e;
    return [Math.atan2(y, x) / rad, Math.asin(z) / rad];
  });
}

const line = (coordinates: [number, number][]) => ({
  type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates },
});

export class PlannerMap {
  private readonly markers = new Map<string, { marker: Marker; el: HTMLButtonElement }>();
  private view: View | null = null;

  private constructor(
    private readonly map: MapLibre,
    private readonly lib: typeof import("maplibre-gl"),
    private readonly handlers: Handlers,
    private readonly still: boolean,
  ) {}

  static async create(host: HTMLElement, start: Camera, colors: MapColors, handlers: Handlers, still: boolean, snow: number | null, signal: AbortSignal) {
    const lib = await import("maplibre-gl");
    lib.setWorkerUrl(WORKER);
    if (signal.aborted) return null;
    const style = drawnMap(colors, snow, { flight: greatCircle(DELHI, HANEDA), rail: RAIL });
    const map = new lib.Map({ container: host, style, ...fitted(start, host), maxPitch: 65, attributionControl: false });
    map.addControl(new lib.AttributionControl({ compact: true }), "bottom-right");
    map.addControl(new lib.NavigationControl({ visualizePitch: true }), "top-right");
    if (process.env.NODE_ENV === "development") (window as unknown as { __planner?: MapLibre }).__planner = map;
    let relief = false;
    map.on("zoom", () => {
      const wanted = map.getZoom() >= RELIEF_FROM;
      if (wanted === relief) return;
      relief = wanted;
      map.setTerrain(wanted ? { source: "relief", exaggeration: 1.25 } : null);
    });
    const self = new PlannerMap(map, lib, handlers, still);
    signal.addEventListener("abort", () => map.remove(), { once: true });
    // MapLibre reports "load" even when a source never answered; without streets and seas it is not a map.
    let drawn = false;
    map.on("sourcedata", event => { if (event.sourceId === "world" && event.tile) drawn = true; });
    await new Promise<void>((resolve, reject) => {
      map.once("load", () => (drawn ? resolve() : reject(new Error("The street data did not answer"))));
      window.setTimeout(() => (map.isStyleLoaded() ? resolve() : reject(new Error("The map took too long"))), 20000);
    });
    return signal.aborted ? null : self;
  }

  fly(camera: Camera) {
    const view = fitted(camera, this.map.getContainer());
    if (this.still) this.map.jumpTo(view);
    else this.map.flyTo({ ...view, curve: 1.35, speed: 0.9, maxDuration: 4200, essential: true });
  }

  show(view: View) {
    this.view = view;
    const onDay = new Set(view.dayIds);
    for (const [id, { marker }] of this.markers) {
      if (view.items.some(item => item.id === id)) continue;
      marker.remove();
      this.markers.delete(id);
    }
    for (const item of view.items) {
      const known = this.markers.get(item.id) ?? this.add(item);
      const { el } = known;
      el.dataset.day = String(onDay.has(item.id));
      el.dataset.selected = String(view.selected === item.id);
      const label = el.querySelector("[data-number]");
      if (label) label.textContent = String(view.numbers[item.id] ?? "");
    }
    const flying = view.dayIds.some(id => id === "japan-flight" || id === "japan-return");
    const train = view.dayIds.includes("kawaguchiko-transit");
    this.fade("flight", flying);
    this.fade("rail", train);
    // Walking order inside one day. Flights and the railway have lines of their own.
    const stops = view.dayIds
      .filter(id => !["japan-flight", "japan-return"].includes(id))
      .flatMap(id => { const item = view.items.find(i => i.id === id); return item ? [[item.lon, item.lat] as [number, number]] : []; });
    (this.map.getSource("day") as GeoJSONSource | undefined)?.setData(line(stops.length > 1 ? stops : []));
    this.fade("day", stops.length > 1);
  }

  hover(id: string | null) {
    for (const [key, { el }] of this.markers) el.dataset.hover = String(key === id);
  }

  private fade(source: string, on: boolean) {
    this.map.setPaintProperty(`${source}-line`, "line-opacity", on ? 1 : 0);
    this.map.setPaintProperty(`${source}-casing`, "line-opacity", on && source !== "day" ? 0.55 : 0);
  }

  private add(item: PlannerItem) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "planner-pin";
    el.setAttribute("aria-label", `${item.name}, show in itinerary`);
    const face = document.createElement("span");
    face.dataset.face = "";
    if (item.image) face.style.backgroundImage = `url("${item.image}")`;
    const number = document.createElement("span");
    number.dataset.number = "";
    const name = document.createElement("span");
    name.dataset.name = "";
    name.textContent = item.name;
    el.append(face, number, name);
    el.addEventListener("click", event => { event.stopPropagation(); this.handlers.onSelect(item.id); });
    el.addEventListener("pointerenter", () => this.handlers.onHover(item.id));
    el.addEventListener("pointerleave", () => this.handlers.onHover(null));
    const marker = new this.lib.Marker({ element: el, anchor: "center", opacityWhenCovered: "0" }).setLngLat([item.lon, item.lat]).addTo(this.map);
    const entry = { marker, el };
    this.markers.set(item.id, entry);
    return entry;
  }
}
