import type { Framing } from "../picture-film";

/** Screen heights of scrolling: turn the globe, fall through the clouds, play the film, rest. */
export const TURN_SCREENS = 1.25;
const FALL_SCREENS = 6;
/** The film is already moving when the clouds part. */
const OVERLAP = 1.6;
const REST = 0.5;

const unit = (x: number) => Math.min(1, Math.max(0, x));

export const totalScreens = (film: number) => TURN_SCREENS + FALL_SCREENS - OVERLAP + film + REST;

/** Every part runs 0 to 1. */
export function openingAt(screens: number, film: number) {
  return {
    turn: unit(screens / TURN_SCREENS),
    fall: unit((screens - TURN_SCREENS) / FALL_SCREENS),
    film: unit((screens - TURN_SCREENS - FALL_SCREENS + OVERLAP) / film),
  };
}

export const screensAtFall = (fall: number) => TURN_SCREENS + FALL_SCREENS * fall;

/** Fills the window with the picture and cuts off what is left over, around `focus`. */
export function cover(windowAspect: number, pictureAspect: number, focus: number): Framing {
  const crop = windowAspect / pictureAspect;
  const width = Math.min(1, crop), height = Math.min(1, 1 / crop);
  return { left: Math.min(1 - width, Math.max(0, focus - width / 2)), top: (1 - height) / 2, width, height };
}
