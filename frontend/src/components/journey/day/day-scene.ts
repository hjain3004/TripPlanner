import { CabinScene, closeness, type Wall } from "../cabin/cabin-scene";
import { freeContext } from "../free-context";
import { PictureFilm } from "../picture-film";
import { folderOf, lengthOf, type Day } from "./days";
import { closestStop, follow, glide, restAfter, rollTo, seatAt, step, throughGlass, type Motion } from "./day-path";
import { AHEAD, pull, sightOf, turn, type Turn } from "./look";
import { WidePicture } from "./wide-picture";

/** Pictures that must be there before the shade opens, and those kept in hand while flying. */
const ENOUGH = 40;
const IN_HAND = 6;
const SHADE_SECONDS = 1.1;
const MOST_PIXELS = 3840;
/** Seconds of the film before a stop at which its wide picture is fetched, and the time to fade it in. */
const CLOSE = 3;
const FADE_SECONDS = 0.6;

export type DayState = { at: number; moving: boolean; waiting: boolean; push: number; home: boolean; wall: Wall; free: boolean; turned: boolean };

/** The film of one day under the plane cabin. Everything on screen follows from one number: the second of the film. */
export class DayScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  private readonly abort = new AbortController();
  private film: PictureFilm;
  /** Ends the download of the film on screen. */
  private filmAbort = new AbortController();
  /** The film of the next city, already on its way while the shade goes down. */
  private next: { film: PictureFilm; abort: AbortController } | null = null;
  private seat: Promise<void> = Promise.resolve();
  private readonly cabin: CabinScene;
  private readonly wide: WidePicture;
  private head: Turn = AHEAD;
  /** Where the hand wants the head, and where the head was when the hand came down. */
  private hand: { yaw: number; pitch: number } | null = null;
  private grip = { yaw: 0, pitch: 0 };
  private shown = 0;
  /** Asked to look ahead again, without leaving the stop. */
  private homing = false;
  private seconds: number;
  private motion: Motion = { at: 0, speed: 0 };
  private target = 0;
  /** The visitor holds the sun on the line. */
  private held = false;
  /** The visitor scrolls, and where the film was when this push began. */
  private rolling = false;
  private rolledFrom = 0;
  private shut = 1;
  private shade: { to: number; done: () => void } | null = null;
  private last = 0;
  private frame = 0;
  private drawn = "";
  private changed = true;

  constructor(outside: HTMLElement, frame: HTMLElement, public day: Day, private readonly reduced: boolean, private begin: number,
    private readonly on: { state: (state: DayState) => void; progress: (share: number) => void; fail: (reason: string) => void }) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("no WebGL2");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    this.canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.fail("graphics context lost"); }, { signal: this.abort.signal });
    outside.append(this.canvas);
    this.seconds = lengthOf(day);
    if (begin > 0) { this.motion = { at: begin, speed: 0 }; this.target = begin; this.shut = 0; }
    this.film = this.filmOf(day, this.filmAbort.signal);
    this.wide = new WidePicture(gl, () => { this.changed = true; });
    this.cabin = new CabinScene(frame, (reason) => this.fail(reason));
    this.resize();
  }

  /** Ready when the cabin and the first pictures are there. The rest of the film goes on loading. */
  async load(): Promise<void> {
    this.film.ask();
    this.last = performance.now();
    this.frame = requestAnimationFrame(this.tick);
    let cabin = 0;
    this.seat = this.cabin.load().then(() => { cabin = 1; });
    await Promise.all([this.seat, this.enough(() => cabin)]);
  }

  /** In the seat and at rest: the shade can hide the change to another city. */
  get seated(): boolean { return this.motion.at === this.target && !this.held && seatAt(this.motion.at, this.seconds).push < 0.001; }

  /**
   * Another city outside the same window. The shade goes down, the films change behind it, and the first pictures arrive; the caller
   * opens it again. From the middle of a flight there is no shade, so the caller covers the picture first. `swapped`: the old city is gone.
   */
  async change(day: Day, swapped: () => void): Promise<void> {
    this.next?.abort.abort();
    this.next?.film.dispose();
    const abort = new AbortController(), film = this.filmOf(day, abort.signal);
    this.next = { film, abort };
    film.ask();
    if (this.seated) await this.setShade(true);
    if (this.next?.film !== film || this.abort.signal.aborted) return;
    this.next = null;
    this.filmAbort.abort();
    this.film.dispose();
    this.film = film;
    this.filmAbort = abort;
    this.day = day;
    this.seconds = lengthOf(day);
    this.wide.hold("");
    this.shade?.done();
    this.shade = this.hand = null;
    this.head = AHEAD;
    this.held = this.rolling = this.homing = false;
    this.motion = { at: 0, speed: 0 };
    this.begin = this.target = this.shown = 0;
    this.shut = 1;
    this.changed = true;
    swapped();
    await Promise.all([this.seat, this.enough(() => 1)]);
  }

  private filmOf(day: Day, signal: AbortSignal): PictureFilm {
    return new PictureFilm(this.gl, { src: `${folderOf(day.id)}/film.bin`, name: "TWDAYS01", ...(day.motion && { motion: `${folderOf(day.id)}/motion.bin` }) }, signal, () => { this.changed = true; }, (reason) => this.fail(reason));
  }

  /** The first pictures of the film on screen are there, or another film has taken its place. */
  private enough(cabin: () => number): Promise<void> {
    const { film } = this;
    return new Promise<void>((resolve) => {
      const look = () => {
        if (this.abort.signal.aborted) return;
        if (this.film !== film) return resolve();
        const { loaded, count, started } = film.progress, enough = Math.min(count, ENOUGH + Math.ceil((this.begin / this.seconds) * count)), share = count ? Math.min(1, loaded / enough) : 0;
        this.on.progress(0.35 * cabin() + 0.65 * share);
        if (share >= 1 && started) resolve(); else setTimeout(look, 60);
      };
      look();
    });
  }

  goTo(second: number): void {
    this.held = this.rolling = false;
    this.target = second;
    if (this.reduced) this.motion = { at: second, speed: 0 };
  }

  /** Goes straight to the hand, forwards or back. `goTo` lets go. */
  drag(second: number): void {
    this.held = true;
    this.rolling = false;
    this.target = second;
  }

  /** The film moves as far as the page is scrolled. `fresh` is the first turn of a new push. */
  roll(pixels: number, fresh: boolean): void {
    const { at } = this.motion;
    if (fresh) this.rolledFrom = at;
    this.target = rollTo(this.rolling ? this.target : at, at, pixels, this.seconds);
    this.held = false;
    this.rolling = true;
  }

  /** The hand has left the wheel. Close to a sight the film goes on to it; elsewhere it stays. */
  settle(): void {
    if (!this.rolling) return;
    const rest = restAfter(this.rolledFrom, this.target, this.day.stops.map(({ at }) => at));
    if (rest !== null) this.goTo(rest);
  }

  /** The hand takes the picture, moves it by parts of the window, and lets go. Only at a stop with a wide picture. */
  take(): boolean {
    if (!this.free) return false;
    this.homing = false;
    this.grip = this.hand = { yaw: this.head.yaw, pitch: this.head.pitch };
    return true;
  }
  look(across: number, down: number): void {
    const { stop } = this;
    if (this.hand && stop.look) this.hand = pull(this.grip, sightOf(stop.look, this.film.aspect, this.framing(1, 0)), across, down);
  }
  release(): void { this.hand = null; }
  lookAhead(): void { this.hand = null; this.homing = true; }
  /** For the keyboard: turns by degrees. */
  nudge(yaw: number, pitch: number): void {
    this.homing = false;
    if (this.free) this.head = { ...this.head, yawSpeed: yaw * 4.2, pitchSpeed: pitch * 4.2 };
  }

  get heading(): number { return this.target; }

  setShade(closed: boolean): Promise<void> {
    this.shade?.done();
    if (this.reduced) { this.shut = closed ? 1 : 0; return Promise.resolve(); }
    return new Promise((done) => { this.shade = { to: closed ? 1 : 0, done }; });
  }

  resize(): void {
    const { clientWidth, clientHeight } = this.canvas.parentElement ?? this.canvas;
    if (!clientWidth || !clientHeight) return;
    const ratio = Math.min(devicePixelRatio || 1, 2, MOST_PIXELS / clientWidth);
    this.canvas.width = Math.round(clientWidth * ratio);
    this.canvas.height = Math.round(clientHeight * ratio);
    this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    this.cabin.resize();
    this.changed = true;
  }

  dispose(): void {
    this.abort.abort();
    cancelAnimationFrame(this.frame);
    this.shade?.done();
    this.filmAbort.abort();
    this.film.dispose();
    this.next?.abort.abort();
    this.next?.film.dispose();
    this.wide.dispose();
    this.cabin.dispose();
    freeContext(this.gl);
    this.canvas.remove();
  }

  private readonly tick = (now: number) => {
    this.frame = requestAnimationFrame(this.tick);
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    const { film, seconds } = this, { loaded, count } = film.progress;
    const limit = count > 0 && loaded >= count ? seconds : Math.max(0, ((loaded - IN_HAND) / Math.max(1, count - 1)) * seconds);
    const before = this.motion.at, { stop } = this, leaving = this.held || this.target !== stop.at;
    // The film goes on from its own view, so the head turns back first.
    if (leaving) this.hand = null;
    if (stop.look && (this.hand || this.head !== AHEAD)) this.head = turn(this.head, this.hand, leaving || this.homing, stop.look, sightOf(stop.look, film.aspect, this.framing(1, 0)), this.reduced && (leaving || this.homing) ? 1 : dt);
    const turned = this.head !== AHEAD;
    if (!turned) this.homing = false;
    if (turned && leaving) this.motion = { at: before, speed: 0 };
    else if (this.held) this.motion = { at: this.reduced ? Math.min(limit, this.target) : follow(before, this.target, limit, dt), speed: 0 };
    else if (this.rolling) this.motion = this.reduced ? { at: this.target > before ? Math.max(before, Math.min(limit, this.target)) : this.target, speed: 0 } : glide(this.motion, this.target, limit, dt);
    else if (!this.reduced) this.motion = step(this.motion, this.target, limit, dt);
    const { at, speed } = this.motion, moving = this.held || at !== this.target;
    if (this.shade) {
      const { to, done } = this.shade, way = dt / SHADE_SECONDS;
      this.shut = to > this.shut ? Math.min(to, this.shut + way) : Math.max(to, this.shut - way);
      if (this.shut === to) { this.shade = null; done(); }
    }
    if (at !== before) film.moved();
    film.seek(at / seconds, !moving, this.reduced ? 0 : dt);
    this.next?.film.seek(0, true, 0);
    const close = Math.abs(stop.at - at) < CLOSE && Math.abs(stop.at - this.target) < CLOSE;
    this.wide.hold(stop.look && (turned || close) ? stop.src : "");
    // At rest the wide picture lies over the film: the same view, only sharper. It goes when the film goes on.
    const over = this.wide.has(stop.src) && (turned || !leaving && at === stop.at);
    this.shown = this.wide.has(stop.src) ? Math.max(0, Math.min(1, this.shown + (over ? dt : -dt) / FADE_SECONDS)) : 0;
    const { push, home } = seatAt(at, seconds), { zoom, lift } = throughGlass(closeness(push));
    const key = `${film.picture.toFixed(3)} ${zoom.toFixed(4)} ${this.shown} ${this.head.yaw} ${this.head.pitch}`;
    if (this.changed || key !== this.drawn) {
      this.changed = false;
      this.drawn = key;
      const part = this.framing(zoom, lift);
      if (film.started && this.shown < 1) film.draw(part);
      if (stop.look && this.shown > 0) this.wide.draw(stop.look, this.head, film.aspect, part, this.shown);
    }
    const shut = this.shut * this.shut * (3 - 2 * this.shut);
    const wall = this.cabin.draw({ push, shut, home: home ? 1 : 0 }, dt);
    this.on.state({ at, moving, waiting: moving && speed === 0 && limit < seconds && this.target > at && at >= limit - 0.01, push, home, wall, free: this.free, turned });
  };

  /** The stop the camera is at or closest to, with the address of its wide picture. */
  private get stop(): { at: number; src: string; look: Day["stops"][number]["look"] } {
    const { stops, id } = this.day, i = closestStop(this.motion.at, stops.map(({ at }) => at)), stop = stops[i];
    return { at: stop?.at ?? 0, look: stop?.look, src: `${folderOf(id)}/look-${i + 1}.avif` };
  }

  /** At rest at a stop whose wide picture is there. */
  private get free(): boolean {
    const { stop, motion } = this;
    return !this.held && motion.at === stop.at && this.target === stop.at && stop.look !== undefined && this.wide.has(stop.src);
  }

  /** The part of the picture that fills the window. */
  private framing(zoom: number, lift: number) {
    const { aspect } = this.film, view = this.canvas.width / this.canvas.height, wide = view > aspect;
    const width = zoom * (wide ? 1 : view / aspect), height = zoom * (wide ? aspect / view : 1);
    return { left: (1 - width) / 2, top: (1 - height) / 2 - lift, width, height };
  }

  private fail(reason: string): void {
    if (!this.abort.signal.aborted) this.on.fail(reason);
  }
}
