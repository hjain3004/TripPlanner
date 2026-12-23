import type { Framing } from "../picture-film";
import type { FilmCutName } from "../shot-film";

/** Screen heights of scrolling: turn the globe, fall through the clouds, glide past the pagoda, rest. */
export const TURN_SCREENS = 1.25;
const FALL_SCREENS = 6;
const GLIDE_SCREENS = 4.6;
/** The camera is already gliding when the clouds part. */
const OVERLAP = 1.6;
const REST = 0.5;
export const TOTAL_SCREENS = TURN_SCREENS + FALL_SCREENS + GLIDE_SCREENS - OVERLAP + REST;

const unit = (x: number) => Math.min(1, Math.max(0, x));
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** Every part runs 0 to 1. */
export function fujiAt(screens: number) {
  return {
    turn: unit(screens / TURN_SCREENS),
    fall: unit((screens - TURN_SCREENS) / FALL_SCREENS),
    glide: unit((screens - TURN_SCREENS - FALL_SCREENS + OVERLAP) / GLIDE_SCREENS),
  };
}

export const screensAtFall = (fall: number) => TURN_SCREENS + FALL_SCREENS * fall;

type Point = readonly [number, number, number];

/** Places in the scene, in its own metres: right, towards Fuji, up. The pagoda stands at 9.5, 0. */
export const FUJI_PLACES = [
  { id: "fuji", at: [-1995, 20927, 4070] },
  { id: "pagoda", at: [9.5, 0, 24.7] },
] as const satisfies readonly { id: string; at: Point }[];

const HALF_WIDTH = 18 / 41; // the scene's lens: 41 mm on a 36 mm picture

/** Where a place is in the film's picture, 0 to 1. The same camera move as `pose` in walk-bake/japan-blossom/scene.py. */
export function inPicture([x, y, z]: Point, glide: number): { x: number; y: number } {
  const e = glide * glide * (3 - 2 * glide) * 0.75 + glide * 0.25;
  const eye = [mix(-1.6, 2.6, e), mix(-61.5, -49, e), mix(16.9, 20, e)] as const;
  const aim = [mix(-0.6, 1.9, e), 0, mix(17.4, 20.2, e)] as const;
  const fx = aim[0] - eye[0], fy = aim[1] - eye[1], fz = aim[2] - eye[2];
  const flat = Math.hypot(fx, fy), long = Math.hypot(flat, fz);
  const dx = x - eye[0], dy = y - eye[1], dz = z - eye[2];
  const right = (dx * fy - dy * fx) / flat;
  const ahead = (dx * fx + dy * fy) / flat;
  const depth = (ahead * flat + dz * fz) / long;
  const up = (dz * flat - ahead * fz) / long;
  return { x: 0.5 + right / depth / HALF_WIDTH / 2, y: 0.5 - (up / depth / HALF_WIDTH / 2) * (16 / 9) };
}

/** Which part of the 16:9 picture fills the window. Tall windows look towards the pagoda, or it would be cut off. */
export function framing(width: number, height: number): Framing {
  const crop = width / height / (16 / 9);
  const w = Math.min(1, crop), h = Math.min(1, 1 / crop);
  const centre = Math.min(1 - w / 2, Math.max(w / 2, 0.5 + 0.12 * unit((1 - w) / 0.5)));
  return { left: centre - w / 2, top: (1 - h) / 2, width: w, height: h };
}

/** The film files, with the part of the picture's width each one holds. Portrait is cut around where tall windows look. */
export const FUJI_CUTS: Record<FilmCutName, { src: string; name: string; left: number; width: number }> = {
  full: { src: "/journey/fuji/film.bin", name: "BLOSSOM1", left: 0, width: 1 },
  light: { src: "/journey/fuji/film-light.bin", name: "TWFILM2", left: 0, width: 1 },
  portrait: { src: "/journey/fuji/film-portrait.bin", name: "TWFILM2", left: 830 / 1920, width: 720 / 1920 },
};

/** The same framing, measured in the cut's own picture. */
export function framingIn(cut: FilmCutName, width: number, height: number): Framing {
  const part = framing(width, height), held = FUJI_CUTS[cut];
  return { ...part, left: (part.left - held.left) / held.width, width: part.width / held.width };
}
