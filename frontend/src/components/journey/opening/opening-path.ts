import type { Framing } from "../picture-film";

/** Screen heights of scrolling: turn the globe, fall through the clouds, play the film, rest. */
export const TURN_SCREENS = 1.25;
const FALL_SCREENS = 6;
/** The film is already moving when the clouds part. */
const OVERLAP = 1.6;
export const REST = 0.5;
/** The fall may not leave the closed cloud bank before the first pictures are there. */
export const WAIT_AT = 0.45;
/** Where the film starts, in screens. */
export const filmStart = TURN_SCREENS + FALL_SCREENS - OVERLAP;
/** Without a film the fall stops here, with cloud still around the camera and open sky ahead. */
const CLOUDS = 0.56;

const unit = (x: number) => Math.min(1, Math.max(0, x));

/** `film` is the film's own length in screens, or null when there is none. */
export const totalScreens = (film: number | null) =>
  TURN_SCREENS + (film === null ? FALL_SCREENS * CLOUDS : FALL_SCREENS - OVERLAP + film) + REST;

/** Every part runs 0 to 1. Without a film, the fall ends early and `film` stays 0. */
export function openingAt(screens: number, film: number | null) {
  const fall = unit((screens - TURN_SCREENS) / FALL_SCREENS);
  return {
    turn: unit(screens / TURN_SCREENS),
    fall: film === null ? Math.min(CLOUDS, fall) : fall,
    film: film === null ? 0 : unit((screens - filmStart) / film),
  };
}

/** A live city already moves while the clouds part, and is seen from their first gap. */
export const CITY_FROM = 0.5;
export function cityAt(screens: number, length: number) {
  const from = screensAtFall(CITY_FROM);
  return { flight: unit((screens - from) / (filmStart + length - from)), clear: unit((screens - screensAtFall(0.455)) / 0.3) };
}

export const screensAtFall = (fall: number) => TURN_SCREENS + FALL_SCREENS * fall;
/** Where the page has to be for this point of a live city's flight. */
export const screensAtFlight = (flight: number, length: number) => screensAtFall(CITY_FROM) + flight * (filmStart + length - screensAtFall(CITY_FROM));

/** With the plane cabin: out through its window first, and back into the seat at the end. */
export const WINDOW_SCREENS = 2;
export const CLIMB_SCREENS = 3;
type Part = readonly [screens: number, seconds: number];
/** Added when the page flies by itself. Without `after` the flight stops over the city, where the visitor takes over. */
export type Ends = { before: Part; after?: Part };
export const CABIN = { before: [WINDOW_SCREENS, 3], after: [CLIMB_SCREENS, 8] } satisfies Ends;
export const CABIN_CITY = { before: CABIN.before } satisfies Ends;
/** The window frame comes into view when this much of the climb is done. */
const FRAME_FROM = 0.4;

export const windowScreens = (film: number | null) => WINDOW_SCREENS + totalScreens(film) + CLIMB_SCREENS;

/**
 * `inner` is the place in the flight between the two seats, for `openingAt` and `cityAt`. `push` is 0 in the seat and 1 outside.
 * `home` says which seat: the light and the words of the last one, once the first is out of sight.
 */
export function cabinAt(screens: number, film: number | null) {
  const flown = totalScreens(film) - REST;
  const climb = unit((screens - WINDOW_SCREENS - flown) / CLIMB_SCREENS);
  const home = screens > WINDOW_SCREENS + flown / 2;
  return { inner: Math.min(flown, Math.max(0, screens - WINDOW_SCREENS)), push: home ? frameAway(climb) : unit(screens / WINDOW_SCREENS), climb, home };
}
/** How far the camera still is outside the window during the climb. */
export const frameAway = (climb: number) => 1 - unit((climb - FRAME_FROM) / (1 - FRAME_FROM));

/** A part of the picture to keep, 0 (left) to 1 (right). Two numbers when what matters moves: at the start and at the end of the film. */
export type Focus = number | readonly [start: number, end: number];

export function focusAt(focus: Focus, film: number): number {
  if (typeof focus === "number") return focus;
  const [start, end] = focus;
  return start + (end - start) * film * film * (3 - 2 * film);
}

/** Fills the window with the picture and cuts off what is left over, around `focus`. */
export function cover(windowAspect: number, pictureAspect: number, focus: number): Framing {
  const crop = windowAspect / pictureAspect;
  const width = Math.min(1, crop), height = Math.min(1, 1 / crop);
  return { left: Math.min(1 - width, Math.max(0, focus - width / 2)), top: (1 - height) / 2, width, height };
}
