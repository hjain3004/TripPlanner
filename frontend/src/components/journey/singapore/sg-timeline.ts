import { pace } from "../scroll-pace";
import { FLIGHT_TRAVEL } from "./sg-film";

/** Everything below is in screen heights of scrolling. */
const PACE = 172; // picture movement per screen, the same all the way
const TAKE_OFF = 0.7;
const LANDING = 1.1;
const LENGTH = FLIGHT_TRAVEL[FLIGHT_TRAVEL.length - 1] ?? 0;

export const TURN_SCREENS = 1.25;
const DESCENT_SCREENS = 5.6;
export const OPENING_SCREENS = TURN_SCREENS + DESCENT_SCREENS;
const EVEN = LENGTH / PACE + (TAKE_OFF + LANDING) / 2;
/** The Merlion stays a little longer. The bare walls between the hotel towers go by faster. */
const PACED = pace(EVEN, [{ from: 0, to: 0.9, by: 0.5 }, { from: 3.9, to: 6.5, by: -0.8 }]);
export const SHOT_SCREENS = PACED.length;
/** Below zero is the globe and the fall through the clouds. Zero is the first picture of the film. */
export const GLOBE_START = -OPENING_SCREENS / SHOT_SCREENS;

/** Area under a smoothstep that rises over `width`. */
const ramp = (x: number, width: number) => {
  const q = x / width;
  return width * (q ** 3 - q ** 4 / 2);
};

/** Distance travelled for a given progress, 0 to 1. Soft start, soft stop, one even speed between them, except where `PACED` says otherwise. */
export function travelAt(progress: number): number {
  const s = PACED.at(Math.min(1, Math.max(0, progress)) * SHOT_SCREENS);
  const left = EVEN - s;
  if (s < TAKE_OFF) return PACE * ramp(s, TAKE_OFF);
  if (left < LANDING) return LENGTH - PACE * ramp(left, LANDING);
  return PACE * (s - TAKE_OFF / 2);
}

export function descentAt(progress: number) {
  const screens = (progress - GLOBE_START) * SHOT_SCREENS;
  return {
    turn: Math.min(1, screens / TURN_SCREENS),
    fall: Math.min(1, Math.max(0, (screens - TURN_SCREENS) / DESCENT_SCREENS)),
  };
}
