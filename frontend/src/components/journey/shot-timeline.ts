import { pace } from "./scroll-pace";
import { FLIGHT_TRAVEL, TRAVEL_PER_LENGTH } from "./shot-film";

/** Distances on foot are in corridor lengths. The front door is at depth -0.3; the tea room still is at 0.6833. */
export const DOOR = -0.3;
const ARRIVED = 0.6833;
/** Distance to the door in the last baked picture. From here on the live 3D takes over. */
export const LIVE_FROM = 1.385;
const WALK_LENGTH = LIVE_FROM - (DOOR - ARRIVED);

/** Everything below is in screen heights of scrolling. */
const PACE = 172; // picture movement per screen, the same all the way to the door and through it
const WALK_STOP = 0.2526; // share of the walk spent slowing down
const TOP = 1 / (1 - WALK_STOP / 2);
const WALK = (TRAVEL_PER_LENGTH * TOP * WALK_LENGTH) / PACE;
const TAKE_OFF = 0.7;
const FLIGHT_LENGTH = FLIGHT_TRAVEL[FLIGHT_TRAVEL.length - 1] ?? 0;
const FLIGHT = TAKE_OFF / 2 + FLIGHT_LENGTH / PACE;

/** Between the front door and the tea room there is only dark timber, so that part takes a third less scrolling. */
const PACED = pace(FLIGHT + WALK, [{ from: 6.2, to: 8.2, by: -0.65 }]);
export const SHOT_SCREENS = PACED.length;

/** Area under a smoothstep that rises over `width`. */
const ramp = (x: number, width: number) => { const q = x / width; return width * (q ** 3 - q ** 4 / 2); };

export type ShotPosition = { part: "flight"; travel: number } | { part: "walk"; toDoor: number };

/** Where the camera is for a given progress, 0 to 1. Soft start, soft stop, one even speed between them. */
export function shotAt(progress: number): ShotPosition {
  const s = PACED.at(Math.min(1, Math.max(0, progress)) * SHOT_SCREENS);
  if (s < FLIGHT) {
    const travel = PACE * (s < TAKE_OFF ? ramp(s, TAKE_OFF) : s - TAKE_OFF / 2);
    return { part: "flight", travel: Math.min(FLIGHT_LENGTH, travel) };
  }
  const w = (s - FLIGHT) / WALK;
  const walked = w < 1 - WALK_STOP ? TOP * w : 1 - TOP * ramp(1 - w, WALK_STOP);
  return { part: "walk", toDoor: LIVE_FROM - WALK_LENGTH * walked };
}

/** Progress at which the live 3D takes over. */
export const COURTYARD_AT = FLIGHT / SHOT_SCREENS;

/** Negative flight progress runs from the globe through the clouds to frame zero. */
export const TURN_SCREENS = 1.25;
export const DESCENT_SCREENS = 6;
export const OPENING_SCREENS = TURN_SCREENS + DESCENT_SCREENS;
export const GLOBE_START = -OPENING_SCREENS / SHOT_SCREENS;

export function globeAt(progress: number) {
  const screens = (progress - GLOBE_START) * SHOT_SCREENS;
  return {
    turn: Math.min(1, screens / TURN_SCREENS),
    descent: Math.max(0, (screens - TURN_SCREENS) / DESCENT_SCREENS),
  };
}
