import { DOOR, LIVE_FROM, shotAt } from "./shot-timeline";
import { FILM_ASPECT } from "./room-anchor";

/**
 * Keeps the 3D tray on the tatami while the camera is still walking in.
 *
 * During the walk the film draws the tea room as one flat picture that only grows and slides (`room()` in
 * shot-shader.ts). So the tray, drawn once for the resting camera, follows it exactly with the same scale and
 * offset, and is cut off by the same two doorways. The numbers mirror `setWalk` in shot-scene.ts and the
 * shader; if either changes, this file must change with it.
 */
export type RoomLock = {
  /** Size relative to the resting view. */
  scale: number;
  /** Vertical offset from the resting view, CSS px, applied after scaling about the stage's centre. */
  shiftY: number;
  /** What the doorways leave visible, in the unscaled layer's own CSS px. Null when nothing is cut off. */
  clip: { left: number; top: number; right: number; bottom: number } | null;
};

const REST = 0.6833;
const FRONT = -0.3;
const FRONT_CAMERA = -1.685;

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const smooth = (from: number, to: number, v: number) => {
  const t = clamp01((v - from) / (to - from));
  return t * t * (3 - 2 * t);
};
const drift = (t: number) => {
  if (t <= 0) return 1.21 * t;
  if (t >= 1) return 1;
  return 1.21 * (t ** 3 - 2 * t ** 2 + t) + 3 * t ** 2 - 2 * t ** 3;
};
const size = (cz: number) => (0.3167 * 1.06) / (1.06 - cz);

export function lockAt(progress: number, width: number, height: number): RoomLock | null {
  const at = shotAt(progress);
  if (at.part !== "walk" || width <= 0 || height <= 0) return null;
  const cz = DOOR - at.toDoor;
  const from = DOOR - LIVE_FROM;
  const cy = 20 * (1 - smooth(from, 0.35, cz));
  const vy = 955 - 163 * drift((cz - from) / 1.885) - 72 * smooth(-0.1, REST, cz);
  const u = clamp01(cz / REST);
  const scale = size(cz) / size(REST);
  const shift = vy - 720 - cy + 5 * (1 - u);

  // Film pixels, measured from the middle of the picture.
  const te = 1 - cz;
  const g = 1.06 / (1.06 - cz);
  const half = Math.min(311 + 112 * smooth(0.16, 0.6, Math.max(cz, 0)), (405 * g - 3) * te) / te;
  let left = -half;
  let right = half;
  let top = vy - 720 + (-257 - cy) / te;
  let bottom = vy - 720 + (208 - cy) / te;
  if (cz < FRONT) {
    const t = FRONT - cz;
    const reach = FRONT - FRONT_CAMERA;
    const door = smooth(1.4, 0.62, at.toDoor);
    left = Math.max(left, ((1281 - 219 * door - 1280) * reach) / t);
    right = Math.min(right, (217 * door * reach) / t);
    top = Math.max(top, vy - 720 + ((704 - 955) * reach + 20 - cy) / t);
    bottom = Math.min(bottom, vy - 720 + ((1108 - 955) * reach + 20 - cy) / t);
  }
  if (right <= left || bottom <= top) return null;

  const aspect = width / height;
  const film = (aspect > FILM_ASPECT ? 2560 : 1440 * aspect) / width; // film px per CSS px
  const local = (v: number, offset: number, middle: number) => (v - offset) / scale / film + middle;
  const clip = {
    left: local(left, 0, width / 2),
    right: local(right, 0, width / 2),
    top: local(top, shift, height / 2),
    bottom: local(bottom, shift, height / 2),
  };
  const open = clip.left <= 0 && clip.top <= 0 && clip.right >= width && clip.bottom >= height;
  return { scale, shiftY: shift / film, clip: open ? null : clip };
}

/** Where a point of the resting view is on screen for a given lock. */
export function throughLock(lock: RoomLock, x: number, y: number, width: number, height: number) {
  return { x: (x - width / 2) * lock.scale + width / 2, y: (y - height / 2) * lock.scale + height / 2 + lock.shiftY };
}
