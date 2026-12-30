import { describe, expect, it } from "vitest";
import { DAYS, lengthOf } from "../src/components/journey/day/days";
import { OPENING, LEAD, SCROLL_PER_SECOND, closestStop, follow, glide, lineAt, restAfter, rollTo, nextStop, seatAt, secondAt, step, partOf, throughGlass, type Motion } from "../src/components/journey/day/day-path";
import { placeFor, WIDE } from "@/components/journey/cabin/cabin-place";

const STOPS = [6, 13, 20, 25, 30];
const fly = (from: Motion, target: number, limit = 30, most = 40) => {
  let motion = from, seconds = 0;
  const seen = [motion.at];
  while (motion.at !== target && seconds < most) { motion = step(motion, target, limit, 1 / 60); seconds += 1 / 60; seen.push(motion.at); }
  return { motion, seconds, seen };
};

describe("one day over a city", () => {
  it.each(DAYS.map((day) => [day.id, day] as const))("%s has five stops in order, each long enough to look at", (_, day) => {
    expect(day.stops.map(({ time }) => time)).toEqual(["Dawn", "Morning", "Afternoon", "Dusk", "Night"]);
    day.stops.forEach(({ at }, i) => expect(at - (day.stops[i - 1]?.at ?? 0)).toBeGreaterThanOrEqual(5));
    expect(lengthOf(day)).toBe(day.stops[4]?.at);
  });

  it("flies one leg at about the speed of the film and rests exactly on the stop", () => {
    const { motion, seconds, seen } = fly({ at: 6, speed: 0 }, 13);
    expect(motion).toEqual({ at: 13, speed: 0 });
    expect(seconds).toBeGreaterThan(7);
    expect(seconds).toBeLessThan(8.5);
    seen.forEach((at, i) => { if (i) expect(at).toBeGreaterThanOrEqual(seen[i - 1] ?? 0); });
  });

  it("does not make anyone wait for a long way, forwards or back", () => {
    expect(fly({ at: 0, speed: 0 }, 30).seconds).toBeLessThan(17);
    expect(fly({ at: 30, speed: 0 }, 0).seconds).toBeLessThan(17);
  });

  it("turns round without a jump", () => {
    let motion: Motion = { at: 9, speed: 1 };
    for (let i = 0; i < 120; i++) {
      const next = step(motion, 6, 30, 1 / 60);
      expect(Math.abs(next.speed - motion.speed)).toBeLessThan(0.15);
      motion = next;
    }
    expect(motion.at).toBeLessThan(9);
  });

  it("waits for pictures that have not arrived, then goes on", () => {
    const held = fly({ at: 0, speed: 0 }, 6, 2, 5).motion;
    expect(held).toEqual({ at: 2, speed: 0 });
    expect(fly(held, 6).motion.at).toBe(6);
  });

  it("is in the seat at both ends and outside at every sight", () => {
    for (const day of DAYS) {
      const seconds = lengthOf(day);
      expect(seatAt(0, seconds)).toEqual({ push: 0, home: false });
      expect(seatAt(seconds, seconds)).toEqual({ push: 0, home: true });
      day.stops.slice(0, 4).forEach(({ at }) => expect(seatAt(at, seconds).push).toBe(1));
      // The light in the cabin changes only while nobody sees it.
      expect(seatAt(seconds / 2, seconds).push).toBe(1);
    }
  });

  it("knows the next stop in both directions, with the seat before the first", () => {
    expect(nextStop(0, 1, STOPS)).toBe(6);
    expect(nextStop(6, 1, STOPS)).toBe(13);
    expect(nextStop(8, -1, STOPS)).toBe(6);
    expect(nextStop(6, -1, STOPS)).toBe(0);
    expect(nextStop(30, 1, STOPS)).toBe(30);
    expect(closestStop(12, STOPS)).toBe(1);
  });

  it("gives every stop the same width on the line", () => {
    expect(lineAt(0, STOPS)).toBe(0);
    STOPS.forEach((at, i) => expect(lineAt(at, STOPS)).toBeCloseTo((i + 1) / 5));
    expect(lineAt(9.5, STOPS)).toBeCloseTo(0.3);
  });

  it("finds the second under a hand on the line, and the way back", () => {
    for (const day of DAYS) {
      const seconds = day.stops.map(({ at }) => at);
      for (let at = 0; at <= lengthOf(day); at += 0.37) expect(secondAt(lineAt(at, seconds), seconds)).toBeCloseTo(at);
      expect(secondAt(-1, seconds)).toBe(0);
      expect(secondAt(2, seconds)).toBe(lengthOf(day));
    }
  });

  it("follows the hand without a jump and stops where the download ends", () => {
    expect(follow(5, 25, 30, 1 / 60)).toBeLessThan(8);
    let at = 0;
    for (let i = 0; i < 200; i++) at = follow(at, 25, 10, 1 / 60);
    expect(at).toBe(10);
    // Already past the end of the download (a slower second visit): it stays, and can still go back.
    expect(follow(12, 25, 10, 1 / 60)).toBe(12);
    expect(follow(12, 3, 10, 1 / 60)).toBeLessThan(12);
  });

  it("moves only as far as the scroll goes, not a whole leg", () => {
    expect(rollTo(6, 6, SCROLL_PER_SECOND / 2, 30)).toBeCloseTo(6.5);
    expect(rollTo(6.5, 6.2, SCROLL_PER_SECOND / 2, 30)).toBeCloseTo(7);
    // A wild push does not run away from the camera, nor past either seat.
    expect(rollTo(6, 6, 90000, 30)).toBe(6 + LEAD);
    expect(rollTo(29.5, 29, 90000, 30)).toBe(30);
    expect(rollTo(0.5, 1, -90000, 30)).toBe(0);
    // The other way starts from what is on screen, not from what was still to come.
    expect(rollTo(8, 7, -SCROLL_PER_SECOND / 2, 30)).toBeCloseTo(6.5);
  });

  it("glides after the scroll without a jump, and waits for the download", () => {
    let motion: Motion = { at: 6, speed: 0 };
    for (let i = 0; i < 240; i++) {
      const next = glide(motion, 8, 30, 1 / 60);
      expect(next.at).toBeGreaterThanOrEqual(motion.at);
      expect(next.at - motion.at).toBeLessThan(0.06);
      motion = next;
    }
    expect(motion).toEqual({ at: 8, speed: 0 });
    for (let i = 0; i < 240; i++) motion = glide(motion, 10, 9, 1 / 60);
    expect(motion).toEqual({ at: 9, speed: 0 });
    expect(glide({ at: 12, speed: 0 }, 13, 10, 1 / 60)).toEqual({ at: 12, speed: 0 });
    expect(glide({ at: 12, speed: 0 }, 9, 10, 1 / 60).at).toBeLessThan(12);
  });

  it("comes to rest on a sight that is close, and never pulls back someone who is leaving", () => {
    expect(restAfter(11, 12.5, STOPS)).toBe(13); // nearly there
    expect(restAfter(12, 13.2, STOPS)).toBe(13); // a little too far
    expect(restAfter(15, 13.5, STOPS)).toBe(13); // the same on the way back
    expect(restAfter(1.5, 0.4, STOPS)).toBe(0); // the seat
    expect(restAfter(13, 13.25, STOPS)).toBeNull(); // one small turn of a mouse wheel away from a sight
    expect(restAfter(13.25, 13.5, STOPS)).toBeNull();
    expect(restAfter(7, 9, STOPS)).toBeNull(); // on the way: it stays where the visitor left it
  });

  it("never shows the edge of the picture through the glass", () => {
    let last = Infinity;
    for (let closer = 1; closer < 40; closer *= 1.02) {
      const { zoom, lift } = throughGlass(closer), half = Math.min(0.5, OPENING * closer);
      expect(half * zoom + lift).toBeLessThanOrEqual(0.5001);
      expect(zoom).toBeLessThanOrEqual(last);
      last = zoom;
    }
    expect(last).toBe(1);
  });

  const SIZES = [[1512, 860], [1280, 720], [1100, 860], [960, 860], [760, 900], [500, 1000], [900, 600], [700, 500], [480, 420], [1700, 600], [2560, 1080]] as const;

  it("fills the plane window with the city wherever it stands, at any size of the browser", () => {
    for (const [width, height] of SIZES) {
      const place = placeFor(width, height), view = width / height;
      if (place === WIDE) continue; // the test above
      let before = 0;
      for (let closer = 1; closer < 40; closer *= 1.02) {
        const glass = throughGlass(closer, place.scale), part = partOf(glass, 16 / 9, view, place), high = glass.open, wide = (high * 0.67) / view;
        const inside = (from: number, length: number, middle: number, half: number) => {
          expect(from + length * Math.max(0, middle - half)).toBeGreaterThanOrEqual(-0.0001);
          expect(from + length * Math.min(1, middle + half)).toBeLessThanOrEqual(1.0001);
        };
        inside(part.left, part.width, place.x, wide);
        inside(part.top, part.height, place.y, high);
        if (closer > 1) expect(Math.abs(part.top - before)).toBeLessThan(0.03); // no jump on the way
        before = part.top;
      }
    }
  });

  it("keeps the plane window on screen, and leaves wide windows as they were", () => {
    for (const [width, height] of SIZES) {
      const { x, y, scale } = placeFor(width, height), half = (0.34 * scale * height) / width;
      expect(x - half).toBeGreaterThanOrEqual(0);
      expect(x + half).toBeLessThanOrEqual(1);
      expect(y - 0.44 * scale).toBeGreaterThanOrEqual(0);
    }
    for (const [width, height] of [[1512, 860], [1280, 720], [1440, 900], [1728, 1117], [2560, 1080]] as const) expect(placeFor(width, height)).toBe(WIDE);
    expect(partOf(throughGlass(1), 16 / 9, 16 / 10, WIDE).top).toBeCloseTo((1 - 1.44) / 2 - 0.06);
    expect(placeFor(960, 860).fit).toBe("tall");
    expect(placeFor(700, 500).fit).toBe("small");
  });
});
