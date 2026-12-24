import { readJapanSample } from "@/lib/japan-sample";

export type Camera = { center: [number, number]; zoom: number; pitch: number; bearing: number };

export type PlannerItem = {
  id: string;
  name: string;
  area: string;
  lat: number;
  lon: number;
  image: string | null;
  /** Dated bookings keep their day; walks and added places are the guest's to move. */
  origin: "sample" | "added";
  fixed: boolean;
  camera: Camera;
};

export type PlannerDay = { date: string; title: string; itemIds: string[]; camera: Camera };

type Spot = { area: string; lat: number; lon: number; image: string; fixed: boolean; camera: Camera };

const PICTURES = "/journey/plan/";
const FUJI_BEARING = 188;
export const city = (lon: number, lat: number, bearing = -20): Camera => ({ center: [lon, lat], zoom: 15.1, pitch: 48, bearing });
const FLIGHT: Camera = { center: [111, 31], zoom: 2.95, pitch: 0, bearing: 0 };

export const DELHI: [number, number] = [77.1, 28.56];
export const HANEDA: [number, number] = [139.78, 35.549];

/**
 * Where each sample stop is drawn. The sample trip names no hotel or restaurant, so these are example areas for
 * the map, not venues, and the page says so.
 */
const SPOTS: Record<string, Spot> = {
  "japan-flight": { area: "Delhi to Haneda", lat: HANEDA[1], lon: HANEDA[0], image: "flight", fixed: true, camera: FLIGHT },
  "tokyo-stay": { area: "Nihonbashi", lat: 35.684, lon: 139.774, image: "stay", fixed: true, camera: city(139.774, 35.684) },
  "tokyo-dining": { area: "Shinjuku", lat: 35.6938, lon: 139.7034, image: "dinner", fixed: false, camera: city(139.7005, 35.6925, -62) },
  "kawaguchiko-transit": {
    area: "Shinjuku to Kawaguchiko", lat: 35.4984, lon: 138.7689, image: "train", fixed: true,
    camera: { center: [139.24, 35.58], zoom: 9.7, pitch: 38, bearing: -8 },
  },
  "kawaguchiko-lakeshore": {
    area: "North shore", lat: 35.5236, lon: 138.7453, image: "lakeshore", fixed: false,
    camera: { center: [138.746, 35.5], zoom: 12.5, pitch: 60, bearing: FUJI_BEARING },
  },
  "kawaguchiko-dining": {
    area: "Lake Kawaguchiko", lat: 35.506, lon: 138.762, image: "tea-room", fixed: false,
    camera: { center: [138.758, 35.488], zoom: 12.6, pitch: 60, bearing: FUJI_BEARING + 8 },
  },
  "tokyo-final-walk": { area: "Asakusa", lat: 35.7148, lon: 139.7967, image: "walk", fixed: false, camera: city(139.7985, 35.7135, 38) },
  "japan-return": { area: "Haneda to Delhi", lat: HANEDA[1], lon: HANEDA[0], image: "flight", fixed: true, camera: FLIGHT },
};

const DAYS: Record<string, { title: string; camera: Camera }> = {
  "2027-04-04": { title: "Delhi to Tokyo", camera: FLIGHT },
  "2027-04-05": { title: "Tokyo", camera: { center: [139.703, 35.692], zoom: 15, pitch: 48, bearing: -62 } },
  "2027-04-06": { title: "Lake Kawaguchiko", camera: { center: [138.752, 35.445], zoom: 11.35, pitch: 58, bearing: FUJI_BEARING } },
  "2027-04-07": { title: "Tokyo on foot", camera: { center: [139.796, 35.7125], zoom: 15, pitch: 48, bearing: 28 } },
  "2027-04-08": { title: "Home to Delhi", camera: FLIGHT },
};

/** Snow on Fuji in early April starts here, metres. Other destinations can leave this out. */
export const SNOW_FROM = 2700;

export const LAKE_DAY = "2027-04-06";

/** Shinjuku to Kawaguchiko, sketched along the railway through Takao and Otsuki. */
export const RAIL: [number, number][] = [
  [139.7005, 35.6896], [139.5607, 35.7027], [139.4137, 35.6979], [139.339, 35.6555], [139.2823, 35.642], [139.13, 35.617],
  [138.942, 35.6107], [138.9056, 35.5516], [138.84, 35.507], [138.7958, 35.4836], [138.7689, 35.4984],
];

/** Places a guest can add. Position only: no price is claimed for any of them. */
export const SUGGESTIONS = [
  { id: "sensoji", name: "Sensō-ji temple", area: "Asakusa, Tokyo", lat: 35.7148, lon: 139.7967 },
  { id: "meiji", name: "Meiji Jingū shrine", area: "Harajuku, Tokyo", lat: 35.6764, lon: 139.6993 },
  { id: "shibuya", name: "Shibuya Crossing", area: "Shibuya, Tokyo", lat: 35.6595, lon: 139.7005 },
  { id: "skytree", name: "Tokyo Skytree", area: "Oshiage, Tokyo", lat: 35.7101, lon: 139.8107 },
  { id: "tsukiji", name: "Tsukiji Outer Market", area: "Tsukiji, Tokyo", lat: 35.6655, lon: 139.7707 },
  { id: "ueno", name: "Ueno Park", area: "Ueno, Tokyo", lat: 35.7148, lon: 139.7734 },
  { id: "gyoen", name: "Shinjuku Gyoen", area: "Shinjuku, Tokyo", lat: 35.6852, lon: 139.71 },
  { id: "tower", name: "Tokyo Tower", area: "Shiba Park, Tokyo", lat: 35.6586, lon: 139.7454 },
  { id: "chureito", name: "Chureito Pagoda", area: "Fujiyoshida, near the lake", lat: 35.5013, lon: 138.8014 },
  { id: "ropeway", name: "Mt. Fuji Panoramic Ropeway", area: "Lake Kawaguchiko", lat: 35.5006, lon: 138.7717 },
  { id: "music-forest", name: "Kawaguchiko Music Forest", area: "Lake Kawaguchiko", lat: 35.5208, lon: 138.7707 },
] as const;

export type Suggestion = (typeof SUGGESTIONS)[number];

export function addedItem(place: Suggestion): PlannerItem {
  const lake = place.lon < 139;
  return {
    id: `added-${place.id}`, name: place.name, area: place.area, lat: place.lat, lon: place.lon, image: null, origin: "added", fixed: false,
    camera: lake
      ? { center: [place.lon, place.lat - 0.008], zoom: 12.6, pitch: 60, bearing: FUJI_BEARING }
      : city(place.lon, place.lat),
  };
}

/** The sample report, joined to the map. Money stays in the report and is only ever displayed. */
export function loadTrip() {
  const report = readJapanSample();
  const items: Record<string, PlannerItem> = {};
  const days: PlannerDay[] = (report.itinerary?.days ?? []).map(day => {
    const known = DAYS[day.date];
    if (!known) throw new Error(`No map view for ${day.date}`);
    const itemIds = (day.items ?? []).map(item => {
      const spot = SPOTS[item.poi_id];
      if (!spot) throw new Error(`No map position for ${item.poi_id}`);
      items[item.poi_id] = {
        id: item.poi_id, name: item.name ?? item.poi_id, area: spot.area, lat: spot.lat, lon: spot.lon,
        image: `${PICTURES}${spot.image}.webp`, origin: "sample", fixed: spot.fixed, camera: spot.camera,
      };
      return item.poi_id;
    });
    return { date: day.date, ...known, itemIds };
  });
  return { report, items, days };
}
