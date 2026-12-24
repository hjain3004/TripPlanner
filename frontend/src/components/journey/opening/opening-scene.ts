import { freeContext } from "../free-context";
import { GLOBE_OVERLAY_FRAGMENT } from "../globe-shader";
import { GlobeScene } from "../globe-scene";
import { PictureFilm } from "../picture-film";
import { Flight } from "./opening-flight";
import { WAIT_AT, cover, focusAt, openingAt, screensAtFall } from "./opening-path";
import { homeOf, type Opening, type OpeningCut } from "./openings";

const MAX_WIDTH = 2560;
/** Hides the steps in smooth skies. In shades out of 255, too fine to see as grain. */
const GRAIN = 1.6;
/** Loading makes the first seconds slow. That says nothing about the machine. */
const SETTLE_IN_MS = 4000;
const HOPELESS_FRAME_MS = 60;

type Events = {
  onReady: () => void;
  onScreens: (screens: number) => void;
  /** How much of the film is there, 0 to 1, while the clouds wait for it. Null when nothing waits. */
  onHold: (loaded: number | null) => void;
  /** The flight by itself wants to be here. The page scrolls there, so scrolling by hand can take over at any point. */
  onFlight: (screens: number, done: boolean) => void;
  onFail: (reason: string) => void;
};

/** The globe and the clouds over a destination's film. Everything depends only on scroll, except the globe at the start. */
export class OpeningScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  /** Null while the destination has no film: only sky lies behind the clouds. */
  private film: PictureFilm | null = null;
  private filmAbort = new AbortController();
  private screens: number | null = null;
  private readonly sky: readonly number[];
  private readonly globe: GlobeScene;
  private readonly abort = new AbortController();
  private ready = false;
  private visible = false;
  private held: number | null = null;
  private flight: Flight | null = null;
  private target = 0;
  private shown = 0;
  private raf = 0;
  private last = 0;
  private readyAt = 0;
  private slowSum = 0;
  private slowCount = 0;

  constructor(
    private readonly host: HTMLElement,
    private readonly overlay: HTMLCanvasElement,
    pins: HTMLElement[],
    places: readonly { lat: number; lon: number }[],
    private opening: Opening,
    private cut: OpeningCut | null,
    /** What the globe shows first. */
    home: { lat: number; lon: number },
    /** More than one destination: the globe then comes back above the last one. */
    private readonly many: boolean,
    private readonly events: Events,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive: boolean,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    gl.bindVertexArray(gl.createVertexArray());
    this.useFilm();
    const sky = getComputedStyle(overlay).getPropertyValue("--jr-stage").trim();
    this.sky = [1, 3, 5].map((at) => parseInt(sky.slice(at, at + 2), 16) / 255);
    this.globe = new GlobeScene(gl, overlay, pins, GLOBE_OVERLAY_FRAGMENT, opening, places, home);
    this.globe.bindDrag(this.canvas, () => this.shown === 0);
    this.canvas.addEventListener("webglcontextlost", (event) => {
      event.preventDefault();
      this.fail("graphics context lost");
    }, { signal: this.abort.signal });
    document.addEventListener("visibilitychange", this.resetSpeed, { signal: this.abort.signal });
    host.append(this.canvas);
    this.resize();
  }

  async load(): Promise<void> {
    await this.globe.load();
    if (this.abort.signal.aborted) return;
    this.ready = true;
    this.readyAt = performance.now();
    this.draw(0);
    this.events.onReady();
    this.setScreens(this.target);
  }

  /** Another destination, while the globe is shown. The film of the last one is let go. */
  choose(opening: Opening, cut: OpeningCut | null): void {
    if (opening === this.opening) return;
    this.opening = opening;
    this.cut = cut;
    this.useFilm();
    this.globe.aim(opening);
  }

  setScreens(screens: number): void {
    if (screens !== this.target) this.film?.moved();
    this.target = screens;
    // Nobody downloads the film before setting off.
    if (this.ready && screens > 0) this.film?.ask();
    this.wake();
  }

  /** Plays the whole opening by itself, from the globe. */
  fly(): void {
    this.flight = new Flight(this.screens, this.globe.away());
    this.wake();
  }

  /** The visitor takes over. */
  stopFlight(): void {
    this.flight = null;
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.resetSpeed();
    this.wake();
  }

  resize(): void {
    const { clientWidth, clientHeight } = this.host;
    if (!clientWidth || !clientHeight) return;
    const width = Math.min(MAX_WIDTH, Math.round(clientWidth * Math.min(devicePixelRatio || 1, 2)));
    this.canvas.width = width;
    this.canvas.height = Math.round((width * clientHeight) / clientWidth);
    if (this.ready) this.draw(0);
  }

  dispose(): void {
    this.abort.abort();
    cancelAnimationFrame(this.raf);
    this.globe.dispose();
    this.filmAbort.abort();
    this.film?.dispose();
    freeContext(this.gl);
    this.canvas.remove();
  }

  private useFilm(): void {
    this.filmAbort.abort();
    this.film?.dispose();
    const { signal } = (this.filmAbort = new AbortController()), { cut } = this;
    this.film = cut && new PictureFilm(this.gl, cut.film, signal, () => this.wake(), (reason) => this.fail(reason), GRAIN);
    this.screens = cut && this.opening.screens;
  }

  private fail(reason: string): void {
    if (!this.abort.signal.aborted) this.events.onFail(reason);
  }

  private wake(): void {
    if (this.abort.signal.aborted || !this.ready || !this.visible || this.raf) return;
    this.last = 0;
    this.raf = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    this.raf = 0;
    if (this.abort.signal.aborted || !this.visible) return;
    const elapsed = this.last ? now - this.last : 0, dt = Math.min(0.1, (elapsed || 16) / 1000);
    this.last = now;
    const progress = this.film?.progress ?? null, flight = this.flight;
    const { fall } = openingAt(this.target, this.screens);
    const waiting = this.film !== null && fall > WAIT_AT && !this.film.started;
    // Steps of five percent, so the words do not flicker.
    const held = waiting || flight?.waiting ? Math.floor((20 * (progress?.loaded ?? 0)) / (progress?.count || 1)) / 20 : null;
    if (held !== this.held) this.events.onHold((this.held = held));
    // While it waits, the camera hangs in the closed cloud.
    const goal = waiting ? Math.min(this.target, screensAtFall(WAIT_AT)) : this.target;
    this.shown += (goal - this.shown) * (1 - Math.exp(-dt * 22)); // Lenis already smooths the wheel
    if (Math.abs(goal - this.shown) < 0.0002) this.shown = goal;
    this.draw(dt);
    if (this.adaptive && elapsed) this.watchSpeed(elapsed);
    if (!this.raf && !this.abort.signal.aborted) this.raf = requestAnimationFrame(this.tick);
    // Last, because moving the page wakes the scene, and that must not restart the clock of this frame.
    if (!flight || flight !== this.flight || !elapsed) return;
    const screens = flight.step(dt, progress), { done } = flight;
    if (done) this.flight = null;
    this.events.onFlight(screens, done);
  };

  private draw(dt: number): void {
    const { gl, canvas, overlay, film } = this, at = openingAt(this.shown, this.screens);
    if (this.many && at.fall > 0.3) this.globe.settle(homeOf(this.opening));
    film?.seek(at.film, this.shown === this.target, dt);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.BLEND);
    if (!film) {
      const [red = 0, green = 0, blue = 0] = this.sky;
      gl.clearColor(red, green, blue, 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
    } else if (at.fall > 0.4) film.draw(cover(canvas.width / canvas.height, film.aspect, focusAt(this.cut?.focus ?? this.opening.focus, at.film)));
    if (at.fall < 1) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      this.globe.draw(at.turn, at.fall, dt);
    } else overlay.getContext("2d")?.clearRect(0, 0, overlay.width, overlay.height);
    this.events.onScreens(this.shown);
  }

  private watchSpeed(elapsed: number): void {
    if (elapsed > 400 || performance.now() - this.readyAt < SETTLE_IN_MS) return; // a pause, not a slow frame
    this.slowSum += elapsed;
    this.slowCount += 1;
    if (this.slowSum < 1200 || this.slowCount < 6) return;
    const average = this.slowSum / this.slowCount;
    this.slowSum = this.slowCount = 0;
    if (average > HOPELESS_FRAME_MS) this.fail(`too slow (${Math.round(average)} ms per frame)`);
  }

  private readonly resetSpeed = () => {
    this.slowSum = this.slowCount = this.last = 0;
  };
}
