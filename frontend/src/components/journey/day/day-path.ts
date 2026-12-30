import { WIDE, type Place } from "../cabin/cabin-place";
import type { Framing } from "../picture-film";

/** Where the film is, in seconds, and how fast it runs: 1 is its own speed, below 0 is backwards. */
export type Motion = { at: number; speed: number };

const unit = (x: number) => Math.max(0, Math.min(1, x));
const ease = (x: number) => { const t = unit(x); return t * t * (3 - 2 * t); };

/** Seconds the camera takes through the glass, out at the start and in at the end. */
export const OUT = 2.8;
export const IN = 3.2;
/** One leg runs at the film's own speed. Longer ways go faster, so that nobody waits long. */
const LONG = 8.5;
const FASTEST = 4;

/** One step towards a second of the film. It never runs past the target or past what has been loaded (`limit`). */
export function step({ at, speed }: Motion, target: number, limit: number, dt: number): Motion {
  const left = target - at, way = Math.abs(left);
  if (way < 0.004) return { at: target, speed: 0 };
  const rate = way > LONG ? Math.min(FASTEST, 1 + (way - LONG) / 4) : 1;
  // The film itself slows down at every stop, so the last bit only has to be gentle, not slow.
  const wanted = Math.sign(left) * Math.min(rate, 0.12 + way * 4);
  const now = speed + (wanted - speed) * (1 - Math.exp(-dt * 4));
  let next = at + now * dt;
  if (Math.sign(now) === Math.sign(left) && Math.abs(next - at) >= way) next = target;
  if (next > limit) return { at: Math.max(at, limit), speed: 0 }; // waits for the download
  return next === target ? { at: target, speed: 0 } : { at: next, speed: now };
}

/** The window round the picture: `push` is 0 in the seat and 1 outside, `home` says which of the two seats it is. */
export function seatAt(at: number, seconds: number): { push: number; home: boolean } {
  const home = at > seconds / 2;
  return { home, push: home ? 1 - ease((at - (seconds - IN)) / IN) : ease(at / OUT) };
}

/** The stop the camera is at or closest to. */
export function closestStop(at: number, stops: readonly number[]): number {
  let best = 0;
  stops.forEach((stop, i) => { if (Math.abs(stop - at) < Math.abs((stops[best] ?? 0) - at)) best = i; });
  return best;
}

/** The next stop in a direction, as a second of the film. Before the first stop is the seat, at 0. */
export function nextStop(from: number, direction: 1 | -1, stops: readonly number[]): number {
  if (direction > 0) return stops.find((stop) => stop > from + 0.05) ?? from;
  return stops.reduce((last, stop) => (stop < from - 0.05 ? stop : last), 0);
}

/** How far along the line of the day, 0 to 1. Every stop gets the same width, whatever its film takes. */
export function lineAt(at: number, stops: readonly number[]): number {
  for (let i = 0, from = 0; i < stops.length; i++) {
    const to = stops[i] ?? from;
    if (at <= to) return (i + unit((at - from) / (to - from))) / stops.length;
    from = to;
  }
  return 1;
}

/** The other way round: the second of the film at a place on the line. */
export function secondAt(share: number, stops: readonly number[]): number {
  const along = unit(share) * stops.length, i = Math.min(stops.length - 1, Math.floor(along));
  const from = stops[i - 1] ?? 0;
  return from + ((stops[i] ?? from) - from) * (along - i);
}

/** Follows a hand on the line: quick, but never a jump. */
export const follow = (at: number, hand: number, limit: number, dt: number) => Math.min(Math.max(at, limit), at + (hand - at) * (1 - Math.exp(-dt * 7)));

/** How far the page is scrolled for one second of the film, in pixels. A leg of six seconds is about two and a half screens. */
export const SCROLL_PER_SECOND = 400;
/** The film never owes more than this many seconds, so that one hard push does not fly past a sight. */
export const LEAD = 2.5;
const SWIFTEST = 3;

/** Where the film should go after scrolling by `pixels`. `target` is where it was still going, `at` where it is. */
export function rollTo(target: number, at: number, pixels: number, seconds: number): number {
  const from = (target - at) * pixels < 0 ? at : target;
  return Math.max(0, at - LEAD, Math.min(seconds, at + LEAD, from + pixels / SCROLL_PER_SECOND));
}

/** One moment behind the scroll: close, soft, and never faster than the pictures can follow. */
export function glide({ at, speed }: Motion, target: number, limit: number, dt: number): Motion {
  if (dt <= 0) return { at, speed };
  if (Math.abs(target - at) < 0.004) return { at: target, speed: 0 };
  const wanted = Math.max(-SWIFTEST, Math.min(SWIFTEST, (target - at) * 7));
  const now = speed + (wanted - speed) * (1 - Math.exp(-dt * 16)), next = at + now * dt;
  if (next > limit && now > 0) return { at: Math.max(at, limit), speed: 0 }; // waits for the download
  return (target - next) * (target - at) <= 0 ? { at: target, speed: 0 } : { at: next, speed: now };
}

/** After the hand has left the wheel: the sight (or the seat) to come to rest on, or null to stay on the way. */
export function restAfter(from: number, target: number, stops: readonly number[]): number | null {
  const way = Math.sign(target - from);
  for (const stop of [0, ...stops]) {
    const ahead = (stop - target) * way;
    // Just before it, or just past it if this push began on the other side.
    if ((ahead >= 0 && ahead < 0.8) || (ahead < 0 && ahead > -0.35 && (stop - from) * way > 0.05)) return stop;
  }
  return null;
}

/** Half the height of the window opening from the seat, as a part of the screen, with room for the sway of the camera. */
export const OPENING = 0.27;
const SEEN = 1.44;

/** What the plane window shows: `zoom` parts of the picture, moved up by `lift`; `seat` is 1 in the seat and 0 outside, `open` half the height of the opening. */
export type Glass = { zoom: number; lift: number; seat: number; open: number };
export const OUTSIDE: Glass = { zoom: 1, lift: 0, seat: 0, open: 1 };

/**
 * From the seat the wall hides most of the screen, so more of the picture fits behind the glass: `zoom` parts of it, moved
 * up by `lift` to keep the sky in view. Both are gone before the opening is as large as the picture. A smaller plane window
 * hides more, so it begins with more of the picture and gives it up faster.
 */
export function throughGlass(closer: number, scale = 1): Glass {
  const most = SEEN / scale, pace = scale === 1 ? 0.6 : 1.03 * Math.log(most) / -Math.log(2 * OPENING * scale);
  const zoom = Math.max(1, most * Math.pow(closer, -pace)), seat = (zoom - 1) / (most - 1);
  return { zoom, lift: 0.06 * seat, seat, open: OPENING * scale * closer };
}

/** Moves a stretch of the picture just so far that the opening, `half` to both sides of `middle`, shows no edge of it. */
const covering = (from: number, length: number, middle: number, half: number) =>
  Math.max(-length * Math.max(0, middle - half), Math.min(1 - length * Math.min(1, middle + half), from));

/**
 * The part of a picture of width over height `aspect` that fills a screen of `view`. From the seat the plane window shows the
 * same of it wherever it stands on screen.
 */
export function partOf({ zoom, lift, seat, open }: Glass, aspect: number, view: number, place: Place): Framing {
  const wide = view > aspect, width = zoom * (wide ? 1 : view / aspect), height = zoom * (wide ? aspect / view : 1);
  const left = (1 - width) / 2, top = (1 - height) / 2 - lift;
  if (place === WIDE) return { left, top, width, height };
  const { x, y, scale } = place, across = (x - WIDE.x) * width * seat, down = (y - 0.5 - (WIDE.y - 0.5) * scale) * height * seat;
  return { left: covering(left - across, width, x, (open * 0.7) / view), top: covering(top - down, height, y, open), width, height };
}
