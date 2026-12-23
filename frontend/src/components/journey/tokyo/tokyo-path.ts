import { CatmullRomCurve3, Vector3 } from "three";

/** Screen heights of scrolling: turn the globe, fall through the clouds, fly over the city. */
export const TURN_SCREENS = 1.25;
export const FALL_SCREENS = 4.6;
export const CITY_SCREENS = 5.4;
export const TOTAL_SCREENS = TURN_SCREENS + FALL_SCREENS + CITY_SCREENS;

/** The middle of the map: Shinjuku Station, at street level (metres above the ellipsoid Google measures from). */
export const CENTRE = { lat: 35.6903, lon: 139.6995, height: 77 };
const LAT_M = 110950;
const LON_M = 111320 * Math.cos((CENTRE.lat * Math.PI) / 180);

/** Metres east, north and up of the station, as the 3D city is turned: x is west, y is up, z is north. */
const metres = (east: number, north: number, up: number) => new Vector3(-east, up, north);
const spot = (lat: number, lon: number, up: number) =>
  metres((lon - CENTRE.lon) * LON_M, (lat - CENTRE.lat) * LAT_M, up);

/** `up` is where the label hangs, in metres above the street. */
export const TOKYO_PLACES = [
  { id: "gyoen", name: "Shinjuku Gyoen", sub: "Garden", at: spot(35.6852, 139.71, 45) },
  { id: "kabukicho", name: "Kabukicho", sub: "Food and nightlife", at: spot(35.6951, 139.702, 150) },
  { id: "omoide", name: "Omoide Yokocho", sub: "Alley of small grills", at: spot(35.6931, 139.6995, 60) },
  { id: "tocho", name: "Tokyo Metropolitan Government Building", sub: "Observation deck", at: spot(35.6896, 139.6921, 262) },
] as const;

/** From high in the east, down past the garden, round the towers. */
const eyes = new CatmullRomCurve3(
  [metres(2900, 1150, 980), metres(1750, 380, 640), metres(760, -620, 440), metres(-150, -960, 380), metres(-1080, -820, 400)],
  false,
  "centripetal",
);
const aims = new CatmullRomCurve3(
  [metres(-700, -250, 60), metres(-640, -140, 90), metres(-520, 20, 110), metres(-480, 60, 120), metres(-330, 40, 110)],
  false,
  "centripetal",
);

const TAKE_OFF = 0.12;
const LANDING = 0.24;
const TOP = 1 / (1 - (TAKE_OFF + LANDING) / 2);
/** Soft start, soft stop, one even speed between them. */
function eased(p: number): number {
  const ramp = (x: number, width: number) => { const q = x / width; return width * (q ** 3 - q ** 4 / 2); };
  if (p < TAKE_OFF) return TOP * ramp(p, TAKE_OFF);
  if (p > 1 - LANDING) return 1 - TOP * ramp(1 - p, LANDING);
  return TOP * (p - TAKE_OFF / 2);
}

export function cityCamera(progress: number, eye: Vector3, aim: Vector3): void {
  const t = eased(Math.min(1, Math.max(0, progress)));
  eyes.getPointAt(t, eye);
  aims.getPointAt(t, aim);
}

/** Turn and fall run 0 to 1. The city starts moving while the last clouds part. */
export function tokyoAt(screens: number) {
  const unit = (x: number) => Math.min(1, Math.max(0, x));
  const part = 0.9;
  return {
    turn: unit(screens / TURN_SCREENS),
    fall: unit((screens - TURN_SCREENS) / FALL_SCREENS),
    city: unit((screens - TURN_SCREENS - FALL_SCREENS + part) / (CITY_SCREENS + part)),
  };
}
