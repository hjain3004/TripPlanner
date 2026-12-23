import { GLOBE_OVERLAY_FRAGMENT } from "../globe-shader";
import { GlobeScene } from "../globe-scene";
import { PictureFilm } from "../picture-film";
import { Flight } from "./opening-flight";
import { WAIT_AT, cover, openingAt, screensAtFall } from "./opening-path";
import { homeOf, type Opening, type OpeningCut } from "./openings";

const MAX_WIDTH = 2560;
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
  private readonly film: PictureFilm | null;
  private readonly screens: number | null;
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
    pins: HTMLButtonElement[],
    places: readonly { lat: number; lon: number }[],
    private readonly opening: Opening,
    private readonly cut: OpeningCut | null,
    private readonly events: Events,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive: boolean,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    gl.bindVertexArray(gl.createVertexArray());
    this.film = cut && new PictureFilm(gl, cut.film, this.abort.signal, () => this.wake(), (reason) => this.fail(reason));
    this.screens = cut && opening.screens;
    const sky = getComputedStyle(overlay).getPropertyValue("--jr-stage").trim();
    this.sky = [1, 3, 5].map((at) => parseInt(sky.slice(at, at + 2), 16) / 255);
    this.globe = new GlobeScene(gl, overlay, pins, GLOBE_OVERLAY_FRAGMENT, opening, places, homeOf(opening));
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
    this.film?.dispose();
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
    this.canvas.remove();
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
    film?.seek(at.film, this.shown === this.target, dt);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.BLEND);
    if (!film) {
      const [red = 0, green = 0, blue = 0] = this.sky;
      gl.clearColor(red, green, blue, 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
    } else if (at.fall > 0.4) film.draw(cover(canvas.width / canvas.height, film.aspect, this.cut?.focus ?? this.opening.focus));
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
