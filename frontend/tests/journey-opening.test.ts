import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import { Flight, flightPlan, type FilmProgress } from "../src/components/journey/opening/opening-flight";
import { REST, WAIT_AT, cover, focusAt, filmStart, openingAt, screensAtFall, totalScreens } from "../src/components/journey/opening/opening-path";
// @ts-expect-error -- a plain script without types
import { cutsFor, pace, pack, pushIn } from "../scripts/import-film.mjs";
import { FUJI_CUTS, framing, framingIn } from "../src/components/journey/fuji/fuji-path";
import { openingFilesExist } from "../src/components/journey/opening/films-on-disk";
import { EXPLORE, OPENINGS, arrivalFrom, globeStill, homeOf, importedCuts } from "../src/components/journey/opening/openings";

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

  it("flies the whole opening by itself in 16 to 20 seconds, calm at both ends and never backwards", () => {
    for (const { screens } of OPENINGS.filter(({ cuts }) => cuts)) for (const degrees of [15, 40]) {
      const { seconds, at } = flightPlan(screens, degrees);
      expect(seconds).toBeGreaterThan(16);
      expect(seconds).toBeLessThan(20);
      expect(at(0)).toBe(0);
      expect(at(seconds)).toBeCloseTo(totalScreens(screens) - REST);
      const speeds = Array.from({ length: Math.floor(seconds * 60) }, (_, i) => (at((i + 1) / 60) - at(i / 60)) * 60);
      expect(Math.min(...speeds)).toBeGreaterThanOrEqual(0);
      expect(Math.max(...speeds)).toBeLessThan(1.6);
      expect(speeds[0]).toBeLessThan(0.05);
      expect(speeds.at(-1)).toBeLessThan(0.05);
      for (let i = 1; i < speeds.length; i++) expect(Math.abs((speeds[i] ?? 0) - (speeds[i - 1] ?? 0))).toBeLessThan(0.05); // no jerk
    }
  });

  it.each([[2, "fast"], [20, "slow"], [90, "very slow"]])("a film that needs %d seconds to arrive (%s) is waited for, and none of it is skipped", (length) => {
    const film = 8, count = 240, flight = new Flight(film);
    let asked = -1, time = 0, screens = 0, waited = false;
    while (!flight.done && time < 200) {
      if (asked < 0 && screens > 0) asked = time;
      const seconds = asked < 0 ? 0 : time - asked, loaded = Math.min(count, Math.floor((seconds / length) * count));
      const picture = openingAt(screens, film).film * (count - 1);
      const progress: FilmProgress = { loaded, count: loaded ? count : 0, picture, started: loaded > 0, seconds };
      screens = flight.step(1 / 60, progress);
      waited ||= flight.waiting;
      if (screens > filmStart) expect(openingAt(screens, film).film * (count - 1)).toBeLessThan(loaded);
      time += 1 / 60;
    }
    expect(flight.done).toBe(true);
    expect(waited).toBe(length > 2);
    expect(time).toBeLessThan(Math.max(20, length * 1.4 + 12));
  });

  it("stays in the closed cloud while there is no film at all", () => {
    const flight = new Flight(8);
    let screens = 0;
    for (let i = 0; i < 6000; i++) screens = flight.step(1 / 60, { loaded: 0, count: 0, picture: 0, started: false, seconds: i / 60 });
    expect(screens).toBeLessThanOrEqual(screensAtFall(WAIT_AT));
    expect(flight.waiting).toBe(true);
    expect(flight.done).toBe(false);
  });

  it("never shows a film from another place, and says when a film is missing", () => {
    for (const { id: own, cuts, city, alt } of OPENINGS) {
      if (!cuts && !city) expect(alt).toContain("still to come");
      const id = own.replace(/-live$/, ""); // a live city falls back to the film of the same place
      for (const cut of Object.values(cuts ?? {})) {
        expect(cut.film.src).toContain(`/journey/${id}/`);
        expect(cut.poster).toContain(`/journey/${id}/`);
      }
    }
  });

  it.each(["london", "london-live", "paris", "vienna", "milan", "lake-como", "lauterbrunnen"])("does not promise a budget for %s, which has no prices", (id) => {
    expect(OPENINGS.find((opening) => opening.id === id)?.end.text).toContain("no prices");
  });

  it("keeps a film's last picture behind the planner only for the openings that have one", () => {
    expect(arrivalFrom("singapore-sunrise")?.cuts?.full.last).toBe("/journey/singapore-sunrise/last-full.webp");
    for (const id of [null, "", "new-york", "dubai", "munich", "https://example.com/a.webp"]) expect(arrivalFrom(id), String(id)).toBeNull();
    for (const { id, end, cuts } of OPENINGS) expect(end.href.includes("&from="), id).toBe(Boolean(cuts?.full.last));
  });

  it("does not send anyone to a planner that cannot plan the place", () => {
    const planned = ["singapore", "singapore-sunrise", "london", "london-live", "paris", "vienna", "milan", "lake-como", "lauterbrunnen"], sample = "fuji-rise";
    for (const { id, end } of OPENINGS.filter((opening) => opening.id !== sample && !planned.includes(opening.id))) {
      expect(end.href, id).not.toMatch(/^\/plan/);
      expect(end.action, id).not.toMatch(/plan/i);
      expect(end.title, id).toContain("not in the planner yet");
    }
  });

  it("offers only places with a film on the globe with many places", () => {
    expect(EXPLORE.ids.length).toBeGreaterThan(0);
    for (const id of EXPLORE.ids) expect(OPENINGS.find((opening) => opening.id === id)?.cuts, id).toBeTruthy();
    for (const { href } of EXPLORE.elsewhere) expect(href).toBe("/journey?fly=1");
  });

  it("puts the globe on the home page only when every film it offers is there", () => {
    const folder = mkdtempSync(join(tmpdir(), "openings-"));
    try {
      expect(openingFilesExist(folder)).toBe(false);
      const films = OPENINGS.filter(({ id }) => EXPLORE.ids.includes(id)).flatMap(({ cuts }) => Object.values(cuts ?? {}).map(({ film }) => film.src));
      for (const file of ["/journey/globe/orbit.webp", ...films]) {
        mkdirSync(dirname(join(folder, file)), { recursive: true });
        writeFileSync(join(folder, file), "");
      }
      expect(openingFilesExist(folder)).toBe(true);
      rmSync(join(folder, films[0] ?? ""));
      expect(openingFilesExist(folder)).toBe(false);
    } finally {
      rmSync(folder, { recursive: true });
    }
  });

  it("starts the globe where the place can be seen, also on a phone", () => {
    for (const opening of OPENINGS.filter(({ id }) => id !== "singapore" && id !== "tokyo")) {
      const home = homeOf(opening);
      expect(Math.abs(home.lon - opening.lon)).toBeLessThan(6);
      expect(Math.abs(home.lat - opening.lat)).toBeLessThan(20);
      expect(globeStill(opening)).toContain(opening.id.replace(/-live$/, ""));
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

  it("lets the view follow what matters, from the first to the last picture", () => {
    expect([0, 0.5, 1].map((film) => focusAt(0.3, film))).toEqual([0.3, 0.3, 0.3]);
    expect(focusAt([0.46, 0.65], 0)).toBeCloseTo(0.46);
    expect(focusAt([0.46, 0.65], 0.5)).toBeCloseTo(0.555);
    expect(focusAt([0.46, 0.65], 1)).toBeCloseTo(0.65);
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
