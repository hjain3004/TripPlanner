import { describe, expect, it } from "vitest";
import { cover, openingAt, totalScreens } from "../src/components/journey/opening/opening-path";
// @ts-expect-error -- a plain script without types
import { cutsFor, pace, pack, pushIn } from "../scripts/import-film.mjs";
import { FUJI_CUTS, framing, framingIn } from "../src/components/journey/fuji/fuji-path";
import { OPENINGS, globeStill, homeOf, importedCuts } from "../src/components/journey/opening/openings";

describe("journey opening", () => {
  it("runs every part from start to end over the page", () => {
    for (const { screens } of OPENINGS.filter(({ cuts }) => cuts)) {
      expect(openingAt(0, screens)).toEqual({ turn: 0, fall: 0, film: 0 });
      expect(openingAt(totalScreens(screens), screens)).toEqual({ turn: 1, fall: 1, film: 1 });
    }
  });

  it("stops among the clouds when there is no film yet", () => {
    const end = openingAt(totalScreens(null), null);
    expect(end).toMatchObject({ turn: 1, film: 0 });
    expect(end.fall).toBeGreaterThan(0.5);
    expect(end.fall).toBeLessThan(0.6);
    expect(totalScreens(null)).toBeLessThan(totalScreens(1));
  });

  it("never shows a film from another place, and says when a film is missing", () => {
    for (const { id, cuts, alt } of OPENINGS) {
      if (!cuts) expect(alt).toContain("still to come");
      for (const cut of Object.values(cuts ?? {})) {
        expect(cut.film.src).toContain(`/journey/${id}/`);
        expect(cut.poster).toContain(`/journey/${id}/`);
      }
    }
  });

  it.each(["new-york", "london", "dubai", "paris"])("does not promise a budget for %s, which has no prices", (id) => {
    expect(OPENINGS.find((opening) => opening.id === id)?.end.text).toContain("no prices");
  });

  it("does not send anyone to a planner that cannot plan the place", () => {
    const planned = ["singapore", "singapore-sunrise", "new-york", "london", "dubai", "paris"], sample = "fuji-rise";
    for (const { id, end } of OPENINGS.filter((opening) => opening.id !== sample && !planned.includes(opening.id))) {
      expect(end.href, id).not.toMatch(/^\/plan/);
      expect(end.action, id).not.toMatch(/plan/i);
      expect(end.title, id).toContain("not in the planner yet");
    }
  });

  it("starts the globe where the place can be seen, also on a phone", () => {
    for (const opening of OPENINGS.filter(({ id }) => id !== "singapore")) {
      const home = homeOf(opening);
      expect(Math.abs(home.lon - opening.lon)).toBeLessThan(6);
      expect(Math.abs(home.lat - opening.lat)).toBeLessThan(20);
      expect(globeStill(opening)).toContain(opening.id);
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

  it("packs a film the way the player reads it", () => {
    const film: Buffer = pack([Buffer.from("ab"), Buffer.from("cde")]);
    expect(film.toString("latin1", 0, 8)).toBe("TWFILM2\0");
    expect([film.readUInt32LE(8), film.readUInt32LE(12), film.readUInt32LE(16)]).toEqual([2, 2, 3]);
    expect(film.toString("latin1", 20)).toBe("abcde");
  });

  it("never enlarges a video, and keeps the tall cut inside it", () => {
    expect(cutsFor(3840, 2160, 0.5)).toEqual({
      full: { width: 2560, height: 1440 }, light: { width: 1440, height: 810 }, portrait: { width: 960, height: 1440, left: 800 },
    });
    expect(cutsFor(1280, 720, 1).full).toEqual({ width: 1280, height: 720 });
    expect(cutsFor(1280, 720, 1).portrait).toEqual({ width: 480, height: 720, left: 800 });
  });

  it("takes pictures from a video at an even pace", () => {
    expect(pace(347, 240)).toEqual({ step: 2, count: 173 });
    expect(pace(200, 240)).toEqual({ step: 1, count: 200 });
  });

  it("pushes in towards the chosen point and stays inside the video, also backwards", () => {
    const corners = (filter: string, picture: number) => Object.fromEntries([...filter.matchAll(/([xy]\d)='([^']+)'/g)].map(([, name, sum]) =>
      [name, new Function("W", "H", "n", "pow", "min", "max", `return ${sum?.replace(/\bin\b/g, "n")}`)(3840, 2160, picture, Math.pow, Math.min, Math.max)]));
    const whole = { x0: 0, y0: 0, x3: 3840, y3: 2160 };
    for (const [backwards, first, last] of [[false, 0, 99], [true, 99, 0]] as const) {
      const filter = pushIn(1.5, [1, 0], 100, backwards);
      expect(corners(filter, first)).toMatchObject(whole);
      const end = corners(filter, last);
      expect(end.x0).toBeCloseTo(1280);
      expect(end.x1).toBeCloseTo(3840);
      expect(end.y0).toBeCloseTo(0);
      expect(end.y3).toBeCloseTo(1440);
    }
  });

  it.each([[390, 844], [360, 800], [620, 1000]])("shows a %d x %d phone the same part of the blossom film from the portrait cut", (width, height) => {
    const part = framingIn("portrait", width, height), cut = FUJI_CUTS.portrait, whole = framing(width, height);
    expect(part.left).toBeGreaterThanOrEqual(0);
    expect(part.left + part.width).toBeLessThanOrEqual(1);
    expect(cut.left + part.left * cut.width).toBeCloseTo(whole.left);
    expect(part.width * cut.width).toBeCloseTo(whole.width);
  });
});
