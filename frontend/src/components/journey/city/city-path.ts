import { CatmullRomCurve3, MathUtils, Vector3 } from "three";
import type { City, Spot } from "./cities";

const STEPS = 900;
/** Metres a second at street level, and how much faster for each metre of height, before the whole is fitted to the flight's length. */
const LOW_SPEED = 38;
const SPEED_PER_METRE = 0.62;
/** The eye starts a turn early and ends it late, over this share of the flight to either side, so no corner whips round. */
const CALM = 0.1;
const GAZES = 400;
/** The same for a flight by the clock, whose poses already say when to look where. */
const CALM_BY_CLOCK = 0.02;
const unit = (x: number) => Math.min(1, Math.max(0, x));

/** Metres around the city's middle, the way the 3D city is turned: x is west, y is up, z is north. */
export function metres({ centre }: City) {
  const lat = MathUtils.degToRad(centre.lat);
  const north = 111132 - 560 * Math.cos(2 * lat), east = 111320 * Math.cos(lat);
  return (at: Spot | readonly [number, number], up = at[2] ?? 0) => new Vector3(-(at[1] - centre.lon) * east, up, (at[0] - centre.lat) * north);
}

/** A smooth line through points at their own times, without a jerk at any of them. It comes to rest at the last one. */
function byTheClock(times: readonly number[], points: readonly Vector3[]) {
  const last = times.length - 1, slope = (i: number) => points[i + 1]!.clone().sub(points[i]!).divideScalar(times[i + 1]! - times[i]!);
  const speeds = points.map((_, i) => {
    if (i === last) return new Vector3();
    if (i === 0) return slope(0);
    const before = times[i]! - times[i - 1]!, after = times[i + 1]! - times[i]!;
    if (!slope(i - 1).lengthSq() || !slope(i).lengthSq()) return new Vector3(); // it rests between two equal points
    return slope(i - 1).multiplyScalar(after).add(slope(i).multiplyScalar(before)).divideScalar(before + after);
  });
  return (progress: number, into = new Vector3()) => {
    const time = unit(progress) * times[last]!;
    let i = 0;
    while (i < last - 1 && time > times[i + 1]!) i++;
    const long = times[i + 1]! - times[i]!, t = (time - times[i]!) / long, t2 = t * t, t3 = t2 * t;
    return into.set(0, 0, 0).addScaledVector(points[i]!, 2 * t3 - 3 * t2 + 1).addScaledVector(points[i + 1]!, 3 * t2 - 2 * t3)
      .addScaledVector(speeds[i]!, long * (t3 - 2 * t2 + t)).addScaledVector(speeds[i + 1]!, long * (t3 - t2));
  };
}

/** The camera's way through a city, 0 to 1. By its poses' own times, or else at an even pace over the ground: slowly when low, faster when high. */
export function cityFlight(city: City) {
  const at = metres(city), times = city.flight.flatMap((pose) => pose.at ?? []);
  if (times.length === city.flight.length) {
    const eyeAt = byTheClock(times, city.flight.map(({ eye }) => at(eye))), aimAt = byTheClock(times, city.flight.map(({ aim }) => at(aim)));
    return gazing(eyeAt, (t) => aimAt(t).sub(eyeAt(t)), CALM_BY_CLOCK);
  }
  const eyes = new CatmullRomCurve3(city.flight.map(({ eye }) => at(eye)), false, "centripetal");
  const aims = new CatmullRomCurve3(city.flight.map(({ aim }) => at(aim)), false, "centripetal");
  const effort = [0], from = new Vector3(), to = eyes.getPoint(0);
  for (let i = 1; i <= STEPS; i++) {
    from.copy(to);
    eyes.getPoint(i / STEPS, to);
    effort.push((effort[i - 1] ?? 0) + from.distanceTo(to) / (LOW_SPEED + SPEED_PER_METRE * Math.max(0, (from.y + to.y) / 2)));
  }
  const whole = effort[STEPS] ?? 1;
  const along = (progress: number) => {
    const wanted = unit(progress) * whole;
    let low = 0, high = STEPS;
    while (high - low > 1) {
      const middle = (low + high) >> 1;
      if ((effort[middle] ?? 0) <= wanted) low = middle;
      else high = middle;
    }
    const start = effort[low] ?? 0, span = (effort[high] ?? 1) - start;
    return (low + (span > 0 ? (wanted - start) / span : 0)) / STEPS;
  };
  return gazing((progress, eye) => eyes.getPoint(along(progress), eye), (progress) => {
    const t = along(progress);
    return aims.getPoint(t).sub(eyes.getPoint(t));
  }, CALM);
}

/** For a flight by the clock: the middle of every look at a sight, in shares of the flight. */
export function looks({ flight, seconds }: City): number[] {
  return flight.flatMap(({ at, aim }, i) => {
    const next = flight[i + 1];
    return at !== undefined && next?.at !== undefined && next.aim === aim ? (at + next.at) / 2 / seconds : [];
  });
}

function gazing(eyeAt: (progress: number, eye: Vector3) => Vector3, gazeAt: (progress: number) => Vector3, calm: number) {
  const raw = Array.from({ length: GAZES + 1 }, (_, i) => gazeAt(i / GAZES));
  const gazes = raw.map((gaze, i) => {
    // The window closes towards both ends, which keep exactly the views they were given.
    const reach = Math.min(Math.round(calm * GAZES), i, GAZES - i), sum = new Vector3();
    let weight = 0, far = 0;
    for (let k = -reach; k <= reach; k++) {
      const near = raw[i + k] ?? gaze, w = 1 + Math.cos((Math.PI * k) / (reach + 1));
      sum.addScaledVector(near, w / near.length());
      far += w * near.length();
      weight += w;
    }
    return sum.setLength(far / weight);
  });
  return (progress: number, eye: Vector3, aim: Vector3) => {
    eyeAt(progress, eye);
    const at = unit(progress) * GAZES, i = Math.min(GAZES - 1, Math.floor(at));
    aim.copy(gazes[i] as Vector3).lerp(gazes[i + 1] as Vector3, at - i).add(eye);
  };
}
