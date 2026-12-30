/** The wide picture round one stop, in degrees. The film's camera stands in its middle and looks `pitch` above the horizon. */
export type Look = {
  /** The film camera's lens in millimetres, on a sensor 36 mm wide. */
  lens: number;
  pitch: number;
  /** How far the picture goes to each side of the film camera, and down to and up to which height. */
  sides: number;
  down: number;
  up: number;
  /** Where the scenery stops before the picture does: to the left, to the right, and up to which height. No window may show beyond. */
  ends?: { left: number; right: number; up: number };
};
/** Where the head is turned, away from the film camera, and how fast it still turns. */
export type Turn = { yaw: number; pitch: number; yawSpeed: number; pitchSpeed: number };
/** Half of what the window shows, as slopes: 1 is 45 degrees. */
export type Sight = { x: number; y: number };

export const AHEAD: Turn = { yaw: 0, pitch: 0, yawSpeed: 0, pitchSpeed: 0 };
const DEGREE = Math.PI / 180;
const clamp = (x: number, low: number, high: number) => Math.min(Math.max(x, low), high);

/** What the window shows of a film picture: `width` and `height` are the parts of it that fit in the window. */
export function sightOf(look: Look, aspect: number, part: { width: number; height: number }): Sight {
  const slope = 18 / look.lens;
  return { x: slope * part.width, y: (slope / aspect) * part.height };
}

/** Keeps the whole window inside the wide picture. A head held up or down sees more to the sides, so it can turn less. */
export function keepInside(look: Look, sight: Sight, yaw: number, pitch: number): { yaw: number; pitch: number } {
  const half = Math.atan(sight.y) / DEGREE;
  const low = Math.min(0, look.down + half - look.pitch), high = Math.max(0, (look.ends?.up ?? look.up) - half - look.pitch);
  const held = clamp(pitch, low, high), tilt = (look.pitch + held) * DEGREE;
  const widest = Math.atan2(sight.x, Math.max(0.05, Math.cos(tilt) - Math.abs(sight.y * Math.sin(tilt)))) / DEGREE;
  const left = Math.max(0, (look.ends?.left ?? look.sides) - widest), right = Math.max(0, (look.ends?.right ?? look.sides) - widest);
  return { yaw: clamp(yaw, -left, right), pitch: held };
}

/** The hand holds the picture: what was under it stays under it. `across` and `down` are parts of the window's width and height. */
export function pull(from: { yaw: number; pitch: number }, sight: Sight, across: number, down: number): { yaw: number; pitch: number } {
  return { yaw: from.yaw - (2 * Math.atan(sight.x) / DEGREE) * across, pitch: from.pitch + (2 * Math.atan(sight.y) / DEGREE) * down };
}

/** One moment: towards the hand, or gliding on after it, or (`home`) back to where the film goes on. */
export function turn(now: Turn, hand: { yaw: number; pitch: number } | null, home: boolean, look: Look, sight: Sight, dt: number): Turn {
  if (dt <= 0) return now;
  if (home) {
    const left = Math.exp(-dt * 7), yaw = now.yaw * left, pitch = now.pitch * left;
    return Math.hypot(yaw, pitch) < 0.03 ? AHEAD : { yaw, pitch, yawSpeed: 0, pitchSpeed: 0 };
  }
  const near = 1 - Math.exp(-dt * 22), slow = Math.exp(-dt * 4.2);
  const wanted = hand
    ? { yaw: now.yaw + (hand.yaw - now.yaw) * near, pitch: now.pitch + (hand.pitch - now.pitch) * near }
    : { yaw: now.yaw + now.yawSpeed * dt, pitch: now.pitch + now.pitchSpeed * dt };
  const { yaw, pitch } = keepInside(look, sight, wanted.yaw, wanted.pitch);
  const rest = (speed: number) => (Math.abs(speed) < 0.05 ? 0 : speed);
  const speed = (at: number, before: number, old: number) => (hand ? (at - before) / dt : rest(old * slow));
  return {
    yaw, pitch,
    yawSpeed: yaw === wanted.yaw ? speed(yaw, now.yaw, now.yawSpeed) : 0,
    pitchSpeed: pitch === wanted.pitch ? speed(pitch, now.pitch, now.pitchSpeed) : 0,
  };
}
