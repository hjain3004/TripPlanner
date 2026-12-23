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

export const screensAtFall = (fall: number) => TURN_SCREENS + FALL_SCREENS * fall;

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
