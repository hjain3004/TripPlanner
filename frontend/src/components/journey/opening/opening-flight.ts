import { CITY_FROM, REST, TURN_SCREENS, WAIT_AT, filmStart, screensAtFall, totalScreens, type Ends } from "./opening-path";

/** What the flight needs to know about a film that is still arriving. */
export type FilmProgress = {
  /** Pictures that have arrived, in order, and how many there will be; 0 until the file has said so. */
  loaded: number;
  count: number;
  /** The picture on screen. */
  picture: number;
  /** Whether the first pictures can be drawn. */
  started: boolean;
  /** Seconds since the download began. */
  seconds: number;
};

/** Seconds to turn the globe: longer for a place on the other side, or the ground races past. */
const turnSeconds = (degrees: number) => 2.6 + degrees / 55;
const FALL_SECONDS = 5.2;
/** Down to where a city's flight begins, and until the page has settled to the pace of that flight. */
const TO_CITY_SECONDS = 3.7;
const SETTLE_SECONDS = 2;
const filmSeconds = (screens: number) => 5.5 + screens * 0.55;
/** Seconds of the fall when it ends among the clouds. */
const CLOUD_SECONDS = 4.6;
/** The flight brakes over this many seconds before it has to wait. */
const BRAKE = 0.9;
/** Pictures that must be there ahead of the camera before it may go at full speed. */
const LEAD = 16;
/** Downloads slow down, so the estimate gets this much room. */
const MARGIN = 1.25;

/** Where the camera is after so many seconds, in screens. It starts and ends at rest and never goes back. `ends` adds a part before and after. */
export function flightPlan(film: number | null, degrees = 0, ownSeconds?: number, ends?: Ends) {
  const turned = turnSeconds(degrees), landed = totalScreens(film) - REST;
  const flown: [number, number][] = film === null
    ? [[0, 0], [turned, TURN_SCREENS], [turned + CLOUD_SECONDS, landed]]
    : [[0, 0], [turned, TURN_SCREENS], [turned + FALL_SECONDS, filmStart], [turned + FALL_SECONDS + (ownSeconds ?? filmSeconds(film)), landed]];
  const [early, late] = [ends?.before ?? [0, 0], ends?.after ?? [0, 0]];
  // A city from the window: one even pace, so that a second of the page is a second of the city's own clock.
  const steady = ends !== undefined && !ends.after && film !== null && ownSeconds !== undefined;
  if (steady) {
    const start = turned + TO_CITY_SECONDS, from = screensAtFall(CITY_FROM), pace = (landed - from) / ownSeconds;
    flown.splice(2, 2, [start, from], [start + SETTLE_SECONDS, from + SETTLE_SECONDS * pace], [start + ownSeconds, landed]);
  }
  const points = flown.map(([time, at]): [number, number] => [time + early[1], at + early[0]]);
  const last = points.length - 1, [lastTime, lastAt] = points[last] ?? [0, 0];
  if (ends) points.unshift([0, 0]);
  if (ends?.after) {
    // The last sight is where the climb begins, so the camera does not linger there as it does where a flight ends.
    const [start, startAt] = points[last] ?? [0, 0], own = lastTime - start;
    const landing = start + own * 0.9;
    points.splice(last + 1, 1, [start + own * 0.73, startAt + (lastAt - startAt) * 0.9], [landing, lastAt], [landing + late[1], lastAt + late[0]]);
  }
  const end = landed + early[0] + late[0];
  const [, ...later] = points;
  const spans = later.map(([time, at], i) => {
    const [from, start] = points[i] ?? [0, 0];
    return { from, start, long: time - from, far: at - start };
  });
  // The harmonic mean keeps the curve between its points, so the camera never overshoots.
  const speeds = points.map((_, i) => {
    const before = spans[i - 1], after = spans[i];
    if (steady && before && !after) return before.far / before.long; // the camera comes to rest by itself
    if (!before || !after || (ends?.after && i === last + 2)) return 0; // and at rest at the last sight, before the climb
    const a = before.far / before.long, b = after.far / after.long;
    return (2 * a * b) / (a + b);
  });
  const seconds = points.at(-1)?.[0] ?? 0;
  const at = (time: number) => {
    if (time <= 0) return 0;
    if (time >= seconds) return end;
    const i = spans.findIndex(({ from, long }) => time <= from + long), span = spans[i];
    if (!span) return end;
    const t = (time - span.from) / span.long, t2 = t * t, t3 = t2 * t;
    return span.start + span.far * (3 * t2 - 2 * t3) + span.long * ((speeds[i] ?? 0) * (t3 - 2 * t2 + t) + (speeds[i + 1] ?? 0) * (t3 - t2));
  };
  return { seconds, at };
}

/** Flies the whole opening by itself. It waits in the closed cloud for the film, and slows down rather than skip pictures. */
export class Flight {
  private readonly plan: ReturnType<typeof flightPlan>;
  /** When the camera is as deep in the clouds as it may go without the film. */
  private readonly gate: number;
  private clock = 0;
  private rate = 1;
  private open: boolean;
  /** On the way to another part of the flight, faster than the plan. */
  private hop: { from: number; to: number; at: number; seconds: number } | null = null;

  /** `ownSeconds` replaces the usual time for a film of this length. `ends` adds a part before and after the flight. */
  constructor(film: number | null, private readonly degrees = 0, ownSeconds?: number, private readonly ends?: Ends) {
    this.plan = flightPlan(film, degrees, ownSeconds, ends);
    this.open = film === null;
    this.gate = this.when((ends?.before[0] ?? 0) + screensAtFall(WAIT_AT));
  }

  /** The same flight, already this far on. */
  from(screens: number): this {
    this.clock = this.when(screens);
    this.open ||= this.clock > this.gate; // past the clouds there is nothing left to wait for
    return this;
  }

  /** Where a hop is going, while it lasts. */
  get heading(): number | null {
    return this.hop?.to ?? null;
  }

  /** Goes quickly along the path to another point, forwards or back, and flies on from there. Only with the city or film open. */
  hopTo(screens: number): void {
    const from = this.plan.at(this.clock);
    this.open = true;
    this.hop = { from, to: screens, at: 0, seconds: Math.min(4, 1.4 + Math.abs(screens - from) * 0.24) };
  }

  /** The moment the camera gets to this point. */
  private when(screens: number): number {
    let low = 0, high = this.plan.seconds;
    for (let i = 0; i < 40; i++) {
      const middle = (low + high) / 2;
      if (this.plan.at(middle) < screens) low = middle;
      else high = middle;
    }
    return low;
  }

  /** Hanging in the clouds until enough of the film is there. */
  get waiting(): boolean {
    return !this.open && this.gate - this.clock < BRAKE / 2;
  }

  /** The same flight with another film at its end. Only before the clouds part. */
  with(film: number | null, ends = this.ends): Flight {
    const next = new Flight(film, this.degrees, undefined, ends);
    next.clock = Math.min(next.when(this.plan.at(this.clock)), next.gate); // the same spot, not the same moment
    next.rate = this.rate;
    return next;
  }

  get done(): boolean {
    return this.clock >= this.plan.seconds;
  }

  /** Moves on by `dt` seconds and says where the camera is, in screens. */
  step(dt: number, film: FilmProgress | null): number {
    const { hop } = this;
    if (hop) {
      hop.at = Math.min(1, hop.at + dt / hop.seconds);
      const screens = hop.from + (hop.to - hop.from) * hop.at * hop.at * (3 - 2 * hop.at);
      this.clock = this.when(screens);
      this.rate = 0;
      if (hop.at >= 1) this.hop = null;
      return screens;
    }
    this.open ||= film !== null && this.enough(film);
    let wanted = 1;
    if (!this.open) wanted = (this.gate - this.clock) / BRAKE;
    else if (film && film.loaded < film.count) wanted = (film.loaded - film.picture - 2) / LEAD;
    this.rate += (Math.min(1, Math.max(0, wanted)) - this.rate) * (1 - Math.exp(-dt * 5));
    this.clock = Math.min(this.clock + dt * this.rate, this.open ? this.plan.seconds : this.gate);
    return this.plan.at(this.clock);
  }

  /** The rest will arrive before the camera gets to it, as far as the download so far can tell. */
  private enough({ loaded, count, started, seconds }: FilmProgress): boolean {
    if (!started || !count || loaded < Math.min(count, LEAD)) return false;
    return ((count - loaded) / loaded) * seconds * MARGIN <= this.plan.seconds - this.gate;
  }
}
