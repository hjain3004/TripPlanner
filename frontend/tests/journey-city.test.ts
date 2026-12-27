import { Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { cityFlight, metres } from "../src/components/journey/city/city-path";
import { LONDON, TOKYO } from "../src/components/journey/city/cities";
import { Flight, type FilmProgress } from "../src/components/journey/opening/opening-flight";
import { REST, WAIT_AT, cityAt, screensAtFall, totalScreens } from "../src/components/journey/opening/opening-path";
import { OPENINGS } from "../src/components/journey/opening/openings";

const CITIES = [["London", LONDON], ["Tokyo", TOKYO]] as const;
const STEPS = 600;
const progress = (loaded: number, started = true): FilmProgress => ({ loaded, count: 100, picture: 0, started, seconds: 0 });

describe("3D cities", () => {
  it("measures a city in metres: x is west, y is up, z is north", () => {
    const at = metres(LONDON), { lat, lon } = LONDON.centre;
    expect(at([lat, lon, 12]).toArray()).toEqual([expect.closeTo(0), 12, expect.closeTo(0)]);
    expect(at([lat + 0.01, lon]).z).toBeGreaterThan(1100);
    expect(at([lat + 0.01, lon]).z).toBeLessThan(1125);
    expect(at([lat, lon + 0.01]).x).toBeLessThan(-680);
    expect(at([lat, lon + 0.01]).x).toBeGreaterThan(-705);
  });

  it.each(CITIES)("flies through %s from the first to the last point, without a jump or a sudden turn", (_, city) => {
    const at = metres(city), fly = cityFlight(city), eye = new Vector3(), aim = new Vector3(), last = new Vector3(), looked = new Vector3(), look = new Vector3();
    fly(0, eye, aim);
    expect(eye.distanceTo(at(city.flight[0]!.eye))).toBeLessThan(1);
    last.copy(eye);
    looked.subVectors(aim, eye);
    for (let i = 1; i <= STEPS; i++) {
      fly(i / STEPS, eye, aim);
      look.subVectors(aim, eye);
      expect(eye.y).toBeGreaterThan(20);
      expect(eye.distanceTo(last)).toBeLessThan(60);
      expect(look.length()).toBeGreaterThan(5);
      expect((look.angleTo(looked) * STEPS) / city.seconds).toBeLessThan(0.6); // radians a second
      last.copy(eye);
      looked.copy(look);
    }
    expect(eye.distanceTo(at(city.flight.at(-1)!.eye))).toBeLessThan(1);
  });

  it.each(CITIES)("goes slower near the streets of %s than high above them", (_, city) => {
    const fly = cityFlight(city), a = new Vector3(), b = new Vector3(), aim = new Vector3();
    const steps = Array.from({ length: STEPS }, (_, i) => {
      fly(i / STEPS, a, aim);
      fly((i + 1) / STEPS, b, aim);
      return { up: a.y, far: a.distanceTo(b) };
    }).sort((x, y) => x.up - y.up);
    const mean = (some: typeof steps) => some.reduce((sum, { far }) => sum + far, 0) / some.length;
    expect(mean(steps.slice(0, 60))).toBeLessThan(mean(steps.slice(-60)) / 2);
  });

  it.each(CITIES)("keeps the places of %s close by, each with its own name", (_, city) => {
    const at = metres(city);
    expect(new Set(city.places.map(({ id }) => id)).size).toBe(city.places.length);
    for (const { id, at: spot, view } of city.places) {
      expect(at(view).length(), id).toBeLessThan(4200);
      expect(at(view).distanceTo(at(spot)), id).toBeGreaterThan(60);
      expect(at(view).distanceTo(at(spot)), id).toBeLessThan(1500);
    }
  });

  it("shows nothing of the city before the clouds part, and ends at the end of the flight", () => {
    expect(cityAt(0, LONDON.screens)).toMatchObject({ flight: 0, clear: 0 });
    expect(cityAt(screensAtFall(WAIT_AT), LONDON.screens)).toMatchObject({ flight: 0, clear: 0 });
    const end = cityAt(totalScreens(LONDON.screens) - REST, LONDON.screens);
    expect(end.clear).toBe(1);
    expect(end.flight).toBeGreaterThan(0.9995);
  });

  it("waits in the clouds for the city, then takes the city's own time", () => {
    const flight = new Flight(LONDON.screens, 20, LONDON.seconds);
    let screens = 0;
    for (let i = 0; i < 1200; i++) screens = flight.step(1 / 60, progress(40, false));
    expect(flight.waiting).toBe(true);
    expect(screens).toBeLessThanOrEqual(screensAtFall(WAIT_AT));
    let seconds = 0;
    for (; !flight.done && seconds < 200; seconds += 1 / 60) screens = flight.step(1 / 60, progress(100));
    expect(screens).toBeCloseTo(totalScreens(LONDON.screens) - REST);
    expect(seconds).toBeGreaterThan(LONDON.seconds);
    expect(seconds).toBeLessThan(LONDON.seconds + 6);
  });

  it("goes on to the film from the same spot in the clouds when Google's city fails", () => {
    const flight = new Flight(LONDON.screens, 20, LONDON.seconds);
    let before = 0;
    for (let i = 0; i < 1200; i++) before = flight.step(1 / 60, progress(0, false));
    const film = flight.with(8);
    expect(Math.abs(film.step(1 / 60, progress(0, false)) - before)).toBeLessThan(0.02);
    for (let i = 0; i < 3000 && !film.done; i++) film.step(1 / 60, { ...progress(100), seconds: 1 });
    expect(film.done).toBe(true);
  });

  it("gives every live city places to visit and a way into the site", () => {
    for (const { id, city, end } of OPENINGS.filter((opening) => opening.city)) {
      expect(city!.places.length, id).toBeGreaterThan(2);
      expect(end.href, id).toMatch(/^\//);
    }
  });
});
