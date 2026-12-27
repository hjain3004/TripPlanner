import { describe, expect, it } from "vitest";
import { AHEAD, keepInside, pull, sightOf, turn, type Look, type Turn } from "../src/components/journey/day/look";

const LOOK: Look = { lens: 36, pitch: 0.4, sides: 100, down: -38, up: 45 };
const SIGHT = sightOf(LOOK, 16 / 9, { width: 1, height: 1 });
const FRAME = 1 / 60;
const run = (from: Turn, steps: number, hand: { yaw: number; pitch: number } | null, home = false) => {
  let now = from;
  for (let i = 0; i < steps; i++) now = turn(now, hand, home, LOOK, SIGHT, FRAME);
  return now;
};
/** How far from the middle the outermost corner of the window looks, in degrees. */
const corners = (yaw: number, pitch: number) => [-1, 1].flatMap((sx) => [-1, 1].map((sy) => {
  const tilt = ((LOOK.pitch + pitch) * Math.PI) / 180, x = SIGHT.x * sx, y = SIGHT.y * sy;
  const up = y * Math.cos(tilt) + Math.sin(tilt), ahead = Math.cos(tilt) - y * Math.sin(tilt);
  return { lon: yaw + (Math.atan2(x, ahead) * 180) / Math.PI, lat: (Math.atan2(up, Math.hypot(x, ahead)) * 180) / Math.PI };
}));

describe("looking around at a stop", () => {
  it("knows how much a 36 mm lens shows", () => {
    expect((2 * Math.atan(SIGHT.x) * 180) / Math.PI).toBeCloseTo(53.13, 1);
    expect(sightOf(LOOK, 16 / 9, { width: 0.5, height: 1 }).x).toBeCloseTo(0.25);
  });

  it("never shows anything beyond the edge of the wide picture", () => {
    for (let yaw = -200; yaw <= 200; yaw += 20) for (let pitch = -90; pitch <= 90; pitch += 10) {
      const held = keepInside(LOOK, SIGHT, yaw, pitch);
      for (const { lon, lat } of corners(held.yaw, held.pitch)) {
        expect(Math.abs(lon)).toBeLessThanOrEqual(LOOK.sides + 1e-6);
        expect(lat).toBeLessThanOrEqual(LOOK.up + 1e-6);
        expect(lat).toBeGreaterThanOrEqual(LOOK.down - 1e-6);
      }
    }
  });

  it("lets the head turn far to both sides", () => {
    expect(keepInside(LOOK, SIGHT, 999, 0).yaw).toBeGreaterThan(65);
    expect(keepInside(LOOK, SIGHT, -999, 0).yaw).toBeLessThan(-65);
  });

  it("moves the picture with the hand: right shows what is on the left, down shows the sky", () => {
    const pulled = pull({ yaw: 0, pitch: 0 }, SIGHT, 0.2, 0.2);
    expect(pulled.yaw).toBeLessThan(0);
    expect(pulled.pitch).toBeGreaterThan(0);
  });

  it("follows the hand, glides on a little and comes to rest", () => {
    const held = run(AHEAD, 12, { yaw: 30, pitch: 5 });
    expect(held.yaw).toBeGreaterThan(25);
    const resting = run(held, 300, null);
    expect(resting.yawSpeed).toBe(0);
    expect(resting.yaw).toBeGreaterThanOrEqual(held.yaw);
    expect(run(resting, 60, null)).toEqual(resting);
  });

  it("turns back to exactly the film's own view, soon and without a jump", () => {
    let now: Turn = { yaw: 60, pitch: -10, yawSpeed: 0, pitchSpeed: 0 }, steps = 0;
    while (now !== AHEAD && steps < 200) {
      const next = turn(now, null, true, LOOK, SIGHT, FRAME);
      expect(Math.abs(next.yaw - now.yaw)).toBeLessThan(8);
      now = next;
      steps++;
    }
    expect(now).toBe(AHEAD);
    expect(steps * FRAME).toBeLessThan(1.3);
  });
});
