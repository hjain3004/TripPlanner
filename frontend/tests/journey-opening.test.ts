import { describe, expect, it } from "vitest";
import { cover, openingAt, totalScreens } from "../src/components/journey/opening/opening-path";
import { OPENINGS, importedCuts } from "../src/components/journey/opening/openings";

describe("journey opening", () => {
  it("runs every part from start to end over the page", () => {
    for (const { screens } of OPENINGS) {
      expect(openingAt(0, screens)).toEqual({ turn: 0, fall: 0, film: 0 });
      expect(openingAt(totalScreens(screens), screens)).toEqual({ turn: 1, fall: 1, film: 1 });
    }
  });

  it.each([[1440 / 900, 0.5], [390 / 844, 0], [390 / 844, 1], [390 / 844, 0.5], [21 / 9, 0.5]])(
    "fills a window of %f around %f without leaving the picture or stretching it", (aspect, focus) => {
      const part = cover(aspect, 16 / 9, focus);
      for (const [start, size] of [[part.left, part.width], [part.top, part.height]] as const) {
        expect(start).toBeGreaterThanOrEqual(0);
        expect(start + size).toBeLessThanOrEqual(1 + 1e-9);
      }
      expect((part.width * (16 / 9)) / part.height).toBeCloseTo(aspect);
    });

  it("gives every destination its own id, which is also its address", () => {
    const ids = OPENINGS.map(({ id }) => id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z-]+$/);
    expect(importedCuts("paris").portrait.film.src).toBe("/journey/paris/film-portrait.bin");
  });
});
