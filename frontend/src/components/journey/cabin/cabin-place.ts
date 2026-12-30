/**
 * Where the plane window stands on screen. `wide`: in the middle, with words on both sides. `tall`: smaller and higher, with the words
 * below. `small`: at the right, with the words at the left. `x` and `y` are its middle in shares of the screen, `scale` its size.
 */
export type Place = { fit: "wide" | "tall" | "small"; scale: number; x: number; y: number };

export const WIDE: Place = { fit: "wide", scale: 1, x: 0.5, y: 0.472 };
const TALL: Place = { fit: "tall", scale: 0.52, x: 0.5, y: 0.3 };
/** Half the width of the window with its frame, in screen heights. */
const HALF = 0.34;
/** The words need this many pixels beside the window, or below it. */
const BESIDE = 200;
const BELOW = 280;

export function placeFor(width: number, height: number): Place {
  const margin = 56 * Math.max(0.8, Math.min(width / 1440, height / 900, 1.7)); // as --u in cabin.module.css
  if (width / 2 - HALF * height - margin >= BESIDE) return WIDE;
  if (height * 0.43 >= BELOW) return TALL;
  const scale = Math.min(0.8, (width * 0.42) / (2 * HALF * height));
  return { fit: "small", scale, x: 1 - (HALF * scale * height + 20) / width, y: 0.472 };
}
