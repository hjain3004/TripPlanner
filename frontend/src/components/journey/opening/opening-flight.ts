import { REST, TURN_SCREENS, WAIT_AT, filmStart, screensAtFall, totalScreens } from "./opening-path";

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
const filmSeconds = (screens: number) => 5.5 + screens * 0.55;
/** Seconds of the fall when it ends among the clouds. */
const CLOUD_SECONDS = 4.6;
/** The flight brakes over this many seconds before it has to wait. */
const BRAKE = 0.9;
/** Pictures that must be there ahead of the camera before it may go at full speed. */
const LEAD = 16;
/** Downloads slow down, so the estimate gets this much room. */
const MARGIN = 1.25;

/** Where the camera is after so many seconds, in screens. It starts and ends at rest and never goes back. */
export function flightPlan(film: number | null, degrees = 0) {
  const turned = turnSeconds(degrees), end = totalScreens(film) - REST;
  const points: [number, number][] = film === null
    ? [[0, 0], [turned, TURN_SCREENS], [turned + CLOUD_SECONDS, end]]
    : [[0, 0], [turned, TURN_SCREENS], [turned + FALL_SECONDS, filmStart], [turned + FALL_SECONDS + filmSeconds(film), end]];
  const [, ...later] = points;
  const spans = later.map(([time, at], i) => {
    const [from, start] = points[i] ?? [0, 0];
    return { from, start, long: time - from, far: at - start };
  });
  // The harmonic mean keeps the curve between its points, so the camera never overshoots.
  const speeds = points.map((_, i) => {
    const before = spans[i - 1], after = spans[i];
    if (!before || !after) return 0;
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

  constructor(film: number | null, degrees = 0) {
    this.plan = flightPlan(film, degrees);
    this.open = film === null;
    let low = 0, high = this.plan.seconds;
    for (let i = 0; i < 40; i++) {
      const middle = (low + high) / 2;
      if (this.plan.at(middle) < screensAtFall(WAIT_AT)) low = middle;
      else high = middle;
    }
    this.gate = low;
  }

  /** Hanging in the clouds until enough of the film is there. */
  get waiting(): boolean {
    return !this.open && this.gate - this.clock < BRAKE / 2;
  }

  get done(): boolean {
    return this.clock >= this.plan.seconds;
  }

  /** Moves on by `dt` seconds and says where the camera is, in screens. */
  step(dt: number, film: FilmProgress | null): number {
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
