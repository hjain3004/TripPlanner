import { PerspectiveCamera, Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { cityFlight, looks, metres } from "../src/components/journey/city/city-path";
import { LONDON as LONDON_BEFORE } from "../src/components/journey/city/cities";
import { LONDON_FROM_WINDOW as LONDON } from "../src/components/journey/city/london-window";
import { Flight, flightPlan, type FilmProgress } from "../src/components/journey/opening/opening-flight";
import { CABIN, CABIN_CITY, CLIMB_SCREENS, REST, WAIT_AT, WINDOW_SCREENS, cabinAt, cityAt, screensAtFall, screensAtFlight, totalScreens, windowScreens } from "../src/components/journey/opening/opening-path";

const all = windowScreens(LONDON.screens), end = all - REST, landed = end - CLIMB_SCREENS;
const progress = (loaded: number, started = true): FilmProgress => ({ loaded, count: 100, picture: 0, started, seconds: 0 });
const ready = progress(100);

describe("plane window", () => {
  it("adds the way through the glass before the flight and the climb after it", () => {
    expect(all).toBeCloseTo(WINDOW_SCREENS + totalScreens(LONDON.screens) + CLIMB_SCREENS);
    expect(cabinAt(0, LONDON.screens)).toEqual({ inner: 0, push: 0, climb: 0, home: false });
    expect(cabinAt(WINDOW_SCREENS, LONDON.screens)).toMatchObject({ inner: 0, push: 1, climb: 0 });
    expect(cabinAt(end, LONDON.screens)).toMatchObject({ push: 0, climb: 1, home: true });
    expect(cabinAt(end, LONDON.screens).inner).toBeCloseTo(totalScreens(LONDON.screens) - REST);
  });

  it("changes the light of the cabin only while nobody can see it", () => {
    let last = cabinAt(0, LONDON.screens).home, changes = 0;
    for (let screens = 0; screens <= all; screens += 0.01) {
      const { home, push } = cabinAt(screens, LONDON.screens);
      if (home !== last) {
        changes += 1;
        expect(push).toBe(1);
      }
      last = home;
    }
    expect(changes).toBe(1);
  });

  it("does not start the climb before the flight over the city has ended", () => {
    for (let screens = 0; screens <= all; screens += 0.05) {
      const { inner, climb } = cabinAt(screens, LONDON.screens);
      if (climb > 0) expect(cityAt(inner, LONDON.screens).flight).toBeGreaterThan(0.9995);
    }
  });

  it("finds the spot of the page for a point of the city's flight", () => {
    for (const at of [0.07, 0.3, 0.86]) expect(cityAt(screensAtFlight(at, LONDON.screens), LONDON.screens).flight).toBeCloseTo(at);
  });

  it("leaves the flight without a cabin as it was", () => {
    const plain = flightPlan(LONDON.screens, 20, LONDON.seconds);
    expect(plain.at(plain.seconds)).toBeCloseTo(totalScreens(LONDON.screens) - REST);
    expect(plain.seconds).toBeCloseTo(2.6 + 20 / 55 + 5.2 + LONDON.seconds);
  });

  it.each([["over London, where the visitor takes over", CABIN_CITY, landed, 50, 56], ["with a film, back in the seat", CABIN, end, 50, 70]] as const)("flies by itself without a jerk and never backwards, and stops %s", (_, ends, stop, least, most) => {
    const { seconds, at } = flightPlan(LONDON.screens, 0, LONDON.seconds, ends);
    expect(seconds).toBeGreaterThan(least);
    expect(seconds).toBeLessThan(most);
    expect(at(seconds)).toBeCloseTo(stop);
    const speeds = Array.from({ length: Math.floor(seconds * 60) }, (_, i) => (at((i + 1) / 60) - at(i / 60)) * 60);
    expect(Math.min(...speeds)).toBeGreaterThanOrEqual(0);
    expect(speeds[0]).toBeLessThan(0.05);
    for (let i = 1; i < speeds.length; i++) expect(Math.abs((speeds[i] ?? 0) - (speeds[i - 1] ?? 0))).toBeLessThan(0.05);
  });

  it("waits for the city in the closed cloud, with the cabin out of sight", () => {
    const flight = new Flight(LONDON.screens, 0, LONDON.seconds, CABIN_CITY);
    let screens = 0;
    for (let i = 0; i < 1800; i++) screens = flight.step(1 / 60, progress(40, false));
    expect(flight.waiting).toBe(true);
    expect(screens).toBeLessThanOrEqual(WINDOW_SCREENS + screensAtFall(WAIT_AT) + 1e-6);
    expect(cabinAt(screens, LONDON.screens).push).toBe(1);
    for (let i = 0; i < 6000 && !flight.done; i++) screens = flight.step(1 / 60, ready);
    expect(screens).toBeCloseTo(landed);
  });

  it("goes on to the film, and back to the seat, when Google's city fails", () => {
    const flight = new Flight(LONDON.screens, 0, LONDON.seconds, CABIN_CITY);
    let before = 0;
    for (let i = 0; i < 1200; i++) before = flight.step(1 / 60, progress(0, false));
    const film = flight.with(8, CABIN);
    let screens = film.step(1 / 60, progress(0, false));
    expect(Math.abs(screens - before)).toBeLessThan(0.02);
    for (let i = 0; i < 4000 && !film.done; i++) screens = film.step(1 / 60, { ...ready, seconds: 1 });
    expect(screens).toBeCloseTo(windowScreens(8) - REST);
  });

  it.each([[0.86, "on"], [0.07, "back"]])("goes to the chapter at %f along the flight path (%s) and flies on from there", (share) => {
    const from = WINDOW_SCREENS + screensAtFlight(0.4, LONDON.screens), to = WINDOW_SCREENS + screensAtFlight(share, LONDON.screens);
    const flight = new Flight(LONDON.screens, 0, LONDON.seconds, CABIN_CITY).from(from);
    flight.hopTo(to);
    let last = from, there = Infinity;
    for (let i = 0; i < 6000 && !flight.done; i++) {
      const screens = flight.step(1 / 60, ready);
      expect(Math.abs(screens - last)).toBeLessThan(0.2); // no jump
      if (Math.abs(screens - to) < 0.05) there = Math.min(there, i / 60);
      last = screens;
    }
    expect(there).toBeLessThan(4.5);
    expect(last).toBeCloseTo(landed);
  });
});

describe("after a look around", () => {
  it.each([0.02, 0.36, 0.9])("goes on from where the flight was left, at %f, and not from the clouds", (share) => {
    const left = WINDOW_SCREENS + screensAtFlight(share, LONDON.screens), flight = new Flight(LONDON.screens, 0, LONDON.seconds, CABIN_CITY).from(left);
    expect(flight.step(1 / 60, progress(8))).toBeCloseTo(left, 1); // the city is still loading
    for (let i = 0; i < 9000 && !flight.done; i++) expect(flight.step(1 / 60, progress(8))).toBeGreaterThanOrEqual(left - 1e-6);
    expect(flight.done).toBe(true);
  });
});

describe("the story of London", () => {
  const { chapters = [], seat } = LONDON, at = metres(LONDON);
  const camera = new PerspectiveCamera((2 * Math.atan(0.43) * 180) / Math.PI, 1.6, 3, 70000);
  const seen = (eye: Vector3, aim: Vector3, spot: Vector3) => {
    camera.position.copy(eye);
    camera.lookAt(aim);
    camera.updateMatrixWorld();
    return spot.clone().project(camera);
  };

  it("tells its chapters in order, each about a place of the city, and none at the same time", () => {
    expect(chapters.map(({ id }) => id)).toEqual(["tower-bridge", "st-pauls", "eye", "big-ben", "palace"]);
    let last = 0;
    for (const { id, from, to, line } of chapters) {
      expect(LONDON.places.some((place) => place.id === id)).toBe(true);
      expect(from).toBeGreaterThanOrEqual(last);
      expect(to).toBeGreaterThan(from);
      expect(line.length).toBeLessThan(70);
      last = to;
    }
    expect(last).toBeLessThanOrEqual(1);
  });

  it("gives every sight the same time, one straight after the other", () => {
    for (const [i, { from, to }] of chapters.entries()) {
      expect((to - from) * LONDON.seconds).toBeCloseTo(8);
      expect(to).toBeCloseTo(chapters[i + 1]?.from ?? 1);
    }
  });

  it("spends the same seconds on each title when the page flies by itself", () => {
    const { seconds, at: page } = flightPlan(LONDON.screens, 0, LONDON.seconds, CABIN_CITY), told = chapters.map(() => 0);
    for (let time = 0; time < seconds; time += 0.02) {
      const { flight } = cityAt(cabinAt(page(time), LONDON.screens).inner, LONDON.screens), i = chapters.findIndex(({ from, to }) => flight >= from && flight < to);
      if (i >= 0) told[i] = (told[i] ?? 0) + 0.02;
    }
    for (const time of told) expect(Math.abs(time - 8)).toBeLessThan(0.15);
  });

  it.each(chapters)("has $id in the picture, and in its middle for a good look, while it is told about", ({ id, from, to }) => {
    const eye = new Vector3(), aim = new Vector3(), spot = LONDON.places.find((place) => place.id === id)!.at, fly = cityFlight(LONDON);
    let seconds = 0, middle = 0;
    for (let share = from; share < to; share += 0.05 / LONDON.seconds) {
      fly(share, eye, aim);
      const on = seen(eye, aim, at([spot[0], spot[1], spot[2] * 0.6]));
      if (on.z < 1 && Math.abs(on.x) < 0.95 && Math.abs(on.y) < 0.95) seconds += 0.05;
      if (on.z < 1 && Math.abs(on.x) < 0.1 && Math.abs(on.y) < 0.6) middle += 0.05;
    }
    expect(seconds).toBeGreaterThan(6);
    expect(middle).toBeGreaterThan(4);
  });

  it("loads the next sight first: one look for every chapter", () => {
    const at = looks(LONDON);
    expect(at).toHaveLength(chapters.length);
    for (const [i, { from, to }] of chapters.entries()) {
      expect(at[i]).toBeGreaterThan(from);
      expect(at[i]).toBeLessThan(to);
    }
    expect(looks(LONDON_BEFORE)).toEqual([]);
  });

  it("never races or whips round", () => {
    const fly = cityFlight(LONDON), eye = new Vector3(), aim = new Vector3(), last = new Vector3(), gaze = new Vector3();
    fly(0, last, aim);
    gaze.subVectors(aim, last);
    for (let time = 0.1; time <= LONDON.seconds; time += 0.1) {
      fly(time / LONDON.seconds, eye, aim);
      const now = aim.clone().sub(eye);
      expect(eye.distanceTo(last) * 10).toBeLessThan(420);
      expect((now.angleTo(gaze) * 1800) / Math.PI).toBeLessThan(50);
      expect(eye.y).toBeGreaterThan(50);
      last.copy(eye);
      gaze.copy(now);
    }
  });

  it("leaves the London that opens without a window as it was", () => {
    expect(LONDON_BEFORE.seconds).toBe(44);
    expect(LONDON_BEFORE.flight.some(({ at }) => at !== undefined)).toBe(false);
  });

  it("has the Eye on the left and Big Ben on the right, inside the glass, from the seat", () => {
    const from = (id: string) => seen(at(seat!.eye), at(seat!.aim), at(LONDON.places.find((place) => place.id === id)!.at));
    const eye = from("eye"), ben = from("big-ben");
    for (const { x, y } of [eye, ben]) {
      expect(Math.abs(x)).toBeLessThan(0.2); // the glass is 0.23 of the screen to either side at 1440 x 900
      expect(Math.abs(y - 0.056)).toBeLessThan(0.45);
    }
    expect(eye.x).toBeLessThan(ben.x);
  });
});
