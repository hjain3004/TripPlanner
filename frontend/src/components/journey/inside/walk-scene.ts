import { WIDE } from "../cabin/cabin-place";
import { glide, OUTSIDE, partOf, restAfter, rollTo, step, type Motion } from "../day/day-path";
import { AHEAD, pull, sightOf, turn, type Turn } from "../day/look";
import { WidePicture } from "../day/wide-picture";
import { freeContext } from "../free-context";
import { PictureFilm } from "../picture-film";
import { roomFolder, type Room } from "./rooms";

/** Seconds from the door to where the visitor stands. */
export const WALK = 4;
/** Pictures that must be there before the door opens, and those kept in hand on the way. */
const ENOUGH = 14;
const IN_HAND = 4;
const FADE_SECONDS = 0.6;
const MOST_PIXELS = 3840;

export type WalkState = { at: number; moving: boolean; free: boolean; turned: boolean };

/** A few steps into one room, then a look around. The same film and the same wide picture as at a stop of the flight. */
export class WalkScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  private readonly abort = new AbortController();
  private readonly film: PictureFilm;
  private readonly wide: WidePicture;
  private readonly src: string;
  private head: Turn = AHEAD;
  private hand: { yaw: number; pitch: number } | null = null;
  private grip = { yaw: 0, pitch: 0 };
  private homing = false;
  private shown = 0;
  private motion: Motion = { at: 0, speed: 0 };
  private target = 0;
  private rolling = false;
  private rolledFrom = 0;
  private last = 0;
  private frame = 0;
  private drawn = "";
  private changed = true;

  constructor(private readonly parent: HTMLElement, private readonly room: Room, private readonly reduced: boolean,
    private readonly on: { state: (state: WalkState) => void; fail: (reason: string) => void }) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("no WebGL2");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    this.canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.fail("graphics context lost"); }, { signal: this.abort.signal });
    parent.append(this.canvas);
    const folder = roomFolder(room.id);
    this.src = `${folder}/look.avif`;
    this.film = new PictureFilm(gl, { src: `${folder}/film.bin`, name: "TWDAYS01", motion: `${folder}/motion.bin` }, this.abort.signal, () => { this.changed = true; }, (reason) => this.fail(reason));
    this.wide = new WidePicture(gl, () => { this.changed = true; });
    this.resize();
  }

  /** Ready when the door can open. The rest of the film goes on loading. */
  load(): Promise<void> {
    this.film.ask();
    this.last = performance.now();
    this.frame = requestAnimationFrame(this.tick);
    return new Promise((resolve) => {
      const look = () => {
        if (this.abort.signal.aborted) return;
        const { loaded, count, started } = this.film.progress;
        if (count && started && loaded >= Math.min(count, this.reduced ? count : ENOUGH)) resolve(); else setTimeout(look, 40);
      };
      look();
    });
  }

  goTo(second: number): void {
    this.rolling = false;
    this.target = second;
    if (this.reduced) this.motion = { at: second, speed: 0 };
  }
  /** The walk goes as far as the page is scrolled, like the flight. */
  roll(pixels: number, fresh: boolean): void {
    const { at } = this.motion;
    if (fresh) this.rolledFrom = at;
    this.target = rollTo(this.rolling ? this.target : at, at, pixels, WALK);
    this.rolling = true;
  }
  settle(): void {
    if (!this.rolling) return;
    const rest = restAfter(this.rolledFrom, this.target, [WALK]);
    if (rest !== null) this.goTo(rest);
  }

  take(): boolean {
    if (!this.free) return false;
    this.homing = false;
    this.grip = this.hand = { yaw: this.head.yaw, pitch: this.head.pitch };
    return true;
  }
  look(across: number, down: number): void {
    if (this.hand) this.hand = pull(this.grip, sightOf(this.room.look, this.film.aspect, this.framing()), across, down);
  }
  release(): void { this.hand = null; }
  lookAhead(): void { this.hand = null; this.homing = true; }
  nudge(yaw: number, pitch: number): void {
    this.homing = false;
    if (this.free) this.head = { ...this.head, yawSpeed: yaw * 4.2, pitchSpeed: pitch * 4.2 };
  }

  resize(): void {
    const { clientWidth, clientHeight } = this.parent;
    if (!clientWidth || !clientHeight) return;
    const ratio = Math.min(devicePixelRatio || 1, 2, MOST_PIXELS / clientWidth);
    this.canvas.width = Math.round(clientWidth * ratio);
    this.canvas.height = Math.round(clientHeight * ratio);
    this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    this.changed = true;
  }

  dispose(): void {
    this.abort.abort();
    cancelAnimationFrame(this.frame);
    this.film.dispose();
    this.wide.dispose();
    freeContext(this.gl);
    this.canvas.remove();
  }

  private readonly tick = (now: number) => {
    this.frame = requestAnimationFrame(this.tick);
    const dt = Math.min(0.05, (now - this.last) / 1000), { film, wide, room } = this, { loaded, count } = film.progress;
    this.last = now;
    const limit = count > 0 && loaded >= count ? WALK : Math.max(0, ((loaded - IN_HAND) / Math.max(1, count - 1)) * WALK);
    const before = this.motion.at, leaving = this.target !== WALK, part = this.framing();
    // The film goes on from its own view, so the head turns back first.
    if (leaving) this.hand = null;
    if (this.hand || this.head !== AHEAD) this.head = turn(this.head, this.hand, leaving || this.homing, room.look, sightOf(room.look, film.aspect, part), this.reduced && (leaving || this.homing) ? 1 : dt);
    const turned = this.head !== AHEAD;
    if (!turned) this.homing = false;
    if (turned && leaving) this.motion = { at: before, speed: 0 };
    else if (this.reduced) this.motion = { at: Math.min(Math.max(before, limit), this.target), speed: 0 };
    else this.motion = (this.rolling ? glide : step)(this.motion, this.target, limit, dt);
    const { at } = this.motion, moving = at !== this.target;
    if (at !== before) film.moved();
    film.seek(at / WALK, !moving, this.reduced ? 0 : dt);
    // The wide picture waits until the film is in, so that the walk is not held up.
    if (count > 0 && loaded >= count) wide.hold(this.src);
    const there = wide.has(this.src), over = there && (turned || (!leaving && at === WALK));
    this.shown = there ? Math.max(0, Math.min(1, this.shown + (over ? dt : -dt) / FADE_SECONDS)) : 0;
    const key = `${film.picture.toFixed(3)} ${this.shown} ${this.head.yaw} ${this.head.pitch}`;
    if (this.changed || key !== this.drawn) {
      this.changed = false;
      this.drawn = key;
      if (film.started && this.shown < 1) film.draw(part);
      if (this.shown > 0) wide.draw(room.look, this.head, film.aspect, part, this.shown);
    }
    this.on.state({ at, moving, free: this.free, turned });
  };

  private get free(): boolean { return this.motion.at === WALK && this.target === WALK && this.wide.has(this.src); }
  private framing() { return partOf(OUTSIDE, this.film.aspect, this.canvas.width / this.canvas.height, WIDE); }
  private fail(reason: string): void { if (!this.abort.signal.aborted) this.on.fail(reason); }
}
