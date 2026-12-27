import { freeContext } from "../free-context";
import { GLOBE_OVERLAY_FRAGMENT } from "../globe-shader";
import { GlobeScene, clamp } from "../globe-scene";
import { PictureFilm } from "../picture-film";
import { japanHome } from "../stops";
import type { FilmCutName } from "../shot-film";
import { FUJI_CUTS, FUJI_PLACES, framing, framingIn, fujiAt, inPicture, screensAtFall } from "./fuji-path";

const MAX_WIDTH = 2560;
/** The fall may not leave the closed cloud bank before the first pictures are there. */
const WAIT_AT = 0.45;
const PETALS = 34;
/** Loading makes the first seconds slow. That says nothing about the machine. */
const SETTLE_IN_MS = 4000;
const HOPELESS_FRAME_MS = 60;

type Events = {
  onReady: () => void;
  onScreens: (screens: number) => void;
  /** True while the clouds wait for the film. */
  onHold: (held: boolean) => void;
  onFail: (reason: string) => void;
};

/** The globe and the clouds over a film of the blossom hill. The camera depends only on scroll; only the petals move by themselves. */
export class FujiScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  private readonly film: PictureFilm;
  private readonly globe: GlobeScene;
  private readonly petalColour: string;
  private readonly abort = new AbortController();
  private ready = false;
  private visible = false;
  private held = false;
  private target = 0;
  private shown = 0;
  private raf = 0;
  private last = 0;
  private clock = 0;
  private readyAt = 0;
  private slowSum = 0;
  private slowCount = 0;

  constructor(
    private readonly host: HTMLElement,
    private readonly overlay: HTMLCanvasElement,
    globePins: HTMLButtonElement[],
    private readonly places: HTMLElement[],
    private readonly events: Events,
    private readonly cut: FilmCutName,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive: boolean,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    gl.bindVertexArray(gl.createVertexArray());
    this.film = new PictureFilm(gl, FUJI_CUTS[cut], this.abort.signal, () => this.wake(), (reason) => this.fail(reason));
    this.globe = new GlobeScene(gl, overlay, globePins, GLOBE_OVERLAY_FRAGMENT, undefined, undefined, japanHome());
    this.globe.bindDrag(this.canvas, () => this.shown === 0);
    this.petalColour = getComputedStyle(overlay).getPropertyValue("--jr-petal");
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
    if (screens !== this.target) this.film.moved();
    this.target = screens;
    // Nobody downloads the film before picking Japan.
    if (this.ready && screens > 0) this.film.ask();
    this.wake();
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
    this.film.dispose();
    freeContext(this.gl);
    this.canvas.remove();
  }

  private fail(reason: string): void {
    if (!this.abort.signal.aborted) this.events.onFail(reason);
  }

  // ---- drawing ----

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
    this.clock += dt;
    const { fall } = fujiAt(this.target);
    const waiting = fall > WAIT_AT && !this.film.started;
    if (waiting !== this.held) this.events.onHold((this.held = waiting));
    // While it waits, the camera hangs in the closed cloud.
    const goal = waiting ? Math.min(this.target, screensAtFall(WAIT_AT)) : this.target;
    this.shown += (goal - this.shown) * (1 - Math.exp(-dt * 22)); // Lenis already smooths the wheel
    if (Math.abs(goal - this.shown) < 0.0002) this.shown = goal;
    this.draw(dt);
    if (this.adaptive && elapsed) this.watchSpeed(elapsed);
    // The globe turns and the petals fall, so something always moves while the section is on screen.
    if (!this.raf && !this.abort.signal.aborted) this.raf = requestAnimationFrame(this.tick);
  };

  private draw(dt: number): void {
    const { gl, canvas } = this, { turn, fall, glide } = fujiAt(this.shown);
    this.film.seek(glide, this.shown === this.target, dt);

    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.BLEND);
    const clouds = fall < 1;
    if (fall > 0.4) this.film.draw(framingIn(this.cut, canvas.width, canvas.height));
    if (clouds) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      this.globe.draw(turn, fall, dt);
    }
    this.drawPetals(clamp((fall - 0.62) / 0.2), !clouds);
    this.placeNames(clamp((fall - 0.78) / 0.12), glide);
    this.events.onScreens(this.shown);
  }

  /** A few petals close to the lens. They keep falling while the page stands still. */
  private drawPetals(shown: number, clear: boolean): void {
    const { overlay, canvas } = this, context = overlay.getContext("2d");
    if (!context) return;
    if (overlay.width !== canvas.width || overlay.height !== canvas.height) {
      overlay.width = canvas.width;
      overlay.height = canvas.height;
    }
    context.setTransform(1, 0, 0, 1, 0, 0);
    if (clear) context.clearRect(0, 0, overlay.width, overlay.height);
    if (shown <= 0) return;
    const w = overlay.width, h = overlay.height, wrap = (x: number) => x - Math.floor(x);
    context.fillStyle = this.petalColour;
    for (let i = 0; i < PETALS; i++) {
      const a = wrap(i * 0.618034), b = wrap(i * 0.754878 + 0.31), near = 0.35 + 0.65 * wrap(i * 0.569841);
      const x = wrap(a + this.clock * 0.022 * near + 0.012 * Math.sin(this.clock * 0.9 + i));
      const y = wrap(b + this.clock * 0.05 * near - this.shown * 0.05 * near);
      const spin = this.clock * (0.5 + a) + i;
      const size = h * 0.0062 * near;
      context.setTransform(1, 0, 0, 1, (x * 1.1 - 0.05) * w, (y * 1.1 - 0.05) * h);
      context.rotate(spin);
      context.scale(1, 0.35 + 0.65 * Math.abs(Math.sin(spin * 1.3)));
      context.globalAlpha = shown * (0.45 + 0.4 * near);
      context.beginPath();
      context.moveTo(size, 0);
      context.bezierCurveTo(size * 0.6, size * 0.9, -size * 0.8, size * 0.7, -size, 0);
      context.bezierCurveTo(-size * 0.8, -size * 0.7, size * 0.6, -size * 0.9, size, 0);
      context.fill();
    }
    context.globalAlpha = 1;
  }

  private placeNames(shown: number, glide: number): void {
    const { clientWidth: w, clientHeight: h } = this.host, part = framing(w, h);
    // The film can trail the scrollbar for a moment. The names stay with the film.
    const real = this.film.count > 1 ? this.film.picture / (this.film.count - 1) : glide;
    FUJI_PLACES.forEach((place, i) => {
      const element = this.places[i];
      if (!element) return;
      const at = inPicture(place.at, real), x = (at.x - part.left) / part.width, y = (at.y - part.top) / part.height;
      const inside = x > 0.02 && x < 0.98 && y > 0.02 && y < 0.98;
      element.style.visibility = shown > 0 && inside ? "visible" : "hidden";
      element.style.opacity = String(shown);
      element.style.transform = `translate(${x * w}px,${y * h}px)`;
    });
  }

  // ---- keeping up ----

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
