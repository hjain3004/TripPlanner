import { GLOBE_OVERLAY_FRAGMENT } from "../globe-shader";
import { GlobeScene, clamp } from "../globe-scene";
import { createShotProgram } from "../shot-program";
import { FUJI_PLACES, framing, fujiAt, inPicture, screensAtFall } from "./fuji-path";

const FILM = "/journey/fuji/film.bin";
const MAX_WIDTH = 2560;
const AHEAD = 10;
const BEHIND = 4;
const DECODES_AT_ONCE = 6;
const ON_CARD = 10;
/** The fall may not leave the closed cloud bank before the first pictures are there. */
const WAIT_AT = 0.45;
const PETALS = 34;
/** Loading makes the first seconds slow. That says nothing about the machine. */
const SETTLE_IN_MS = 4000;
const HOPELESS_FRAME_MS = 60;

const FILM_FRAGMENT = `#version 300 es
precision highp float; out vec4 o; uniform sampler2D f0, f1; uniform vec2 res; uniform vec4 part; uniform float t;
void main(){ vec2 u=part.xy+vec2(gl_FragCoord.x,res.y-gl_FragCoord.y)/res*part.zw;
  o=vec4(mix(texture(f0,u).rgb,texture(f1,u).rgb,smoothstep(.2,.8,t)),1.); }`;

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
  private readonly film: WebGLProgram;
  private readonly globe: GlobeScene;
  private readonly at: Record<"res" | "part" | "t", WebGLUniformLocation | null>;
  private readonly petalColour: string;
  private readonly abort = new AbortController();
  private blobs: Blob[] = [];
  private count = 0;
  private readonly decoded = new Map<number, ImageBitmap>();
  private readonly decoding = new Set<number>();
  private readonly onCard = new Map<number, WebGLTexture>();
  private asked = false;
  private ready = false;
  private visible = false;
  private held = false;
  private target = 0;
  private shown = 0;
  private picture = 0;
  private heading = 1;
  private movedAt = 0;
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
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive: boolean,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    gl.bindVertexArray(gl.createVertexArray());
    this.film = createShotProgram(gl, FILM_FRAGMENT);
    const at = (name: string) => gl.getUniformLocation(this.film, name);
    this.at = { res: at("res"), part: at("part"), t: at("t") };
    gl.uniform1i(at("f0"), 0);
    gl.uniform1i(at("f1"), 1);
    this.globe = new GlobeScene(gl, overlay, globePins, GLOBE_OVERLAY_FRAGMENT);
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
    if (screens !== this.target) this.movedAt = performance.now();
    this.target = screens;
    // Nobody downloads the film before picking Japan.
    if (this.ready && screens > 0 && !this.asked) {
      this.asked = true;
      this.stream().catch((error: unknown) => this.fail(error instanceof Error ? error.message : "film unavailable"));
    }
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
    this.decoded.forEach((bitmap) => bitmap.close());
    this.decoded.clear();
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
    this.canvas.remove();
  }

  private fail(reason: string): void {
    if (!this.abort.signal.aborted) this.events.onFail(reason);
  }

  // ---- the film ----

  /** The file lists its own pictures: "BLOSSOM1", how many, their sizes, then the pictures in scroll order. */
  private async stream(): Promise<void> {
    const response = await fetch(FILM, { signal: this.abort.signal });
    const reader = response.ok ? response.body?.getReader() : undefined;
    if (!reader) throw new Error("film missing");
    let bytes = new Uint8Array(0), parts: Uint8Array<ArrayBuffer>[] = [], held = 0, sizes: number[] | null = null;
    const join = async () => {
      bytes = new Uint8Array(await new Blob(parts).arrayBuffer());
      parts = [bytes];
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done || this.abort.signal.aborted) break;
      parts.push(value);
      held += value.byteLength;
      if (!sizes) {
        if (held < 12) continue;
        await join();
        const head = new DataView(bytes.buffer), count = head.getUint32(8, true);
        if (new TextDecoder().decode(bytes.subarray(0, 8)) !== "BLOSSOM1") throw new Error("not a film");
        if (held < 12 + 4 * count) continue;
        sizes = Array.from({ length: count }, (_, i) => head.getUint32(12 + 4 * i, true));
        this.count = count;
        bytes = bytes.slice(12 + 4 * count);
        parts = [bytes];
        held = bytes.byteLength;
      }
      let size = sizes[this.blobs.length];
      if (size === undefined || held < size) continue;
      await join();
      while (size !== undefined && bytes.byteLength >= size) {
        this.blobs.push(new Blob([bytes.slice(0, size)], { type: "image/avif" }));
        bytes = bytes.slice(size);
        size = sizes[this.blobs.length];
      }
      parts = [bytes];
      held = bytes.byteLength;
      this.wake();
    }
    if (!this.abort.signal.aborted && (!sizes || this.blobs.length < sizes.length)) throw new Error(`film ended after ${this.blobs.length} pictures`);
  }

  /** Decodes the pictures around the camera, upcoming ones first, and drops the rest. */
  private prefetch(): void {
    const centre = Math.round(this.picture), wanted: number[] = [];
    for (let step = 0; step <= AHEAD; step++) {
      wanted.push(centre + step * this.heading);
      if (step > 0 && step <= BEHIND) wanted.push(centre - step * this.heading);
    }
    for (const index of wanted) {
      if (this.decoding.size >= DECODES_AT_ONCE) break;
      if (this.blobs[index] && !this.has(index) && !this.decoding.has(index)) void this.decode(index);
    }
    for (const [index, bitmap] of this.decoded) {
      if (Math.abs(index - centre) <= AHEAD + 4) continue;
      bitmap.close();
      this.decoded.delete(index);
    }
  }

  private async decode(index: number): Promise<void> {
    const blob = this.blobs[index];
    if (!blob) return;
    this.decoding.add(index);
    try {
      const bitmap = await createImageBitmap(blob, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
      if (this.abort.signal.aborted) return bitmap.close();
      this.decoded.set(index, bitmap);
    } catch (error) {
      this.fail(error instanceof Error ? error.message : "picture failed");
    } finally {
      this.decoding.delete(index);
      this.wake();
    }
  }

  private has(index: number): boolean {
    return this.onCard.has(index) || this.decoded.has(index);
  }

  private closest(index: number): number | null {
    for (let step = 0; step < this.count; step++)
      for (const candidate of [index - step * this.heading, index + step * this.heading]) if (this.has(candidate)) return candidate;
    return null;
  }

  private bind(unit: number, index: number): void {
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE0 + unit);
    let texture = this.onCard.get(index);
    if (texture) {
      this.onCard.delete(index);
      gl.bindTexture(gl.TEXTURE_2D, texture);
    } else {
      const bitmap = this.decoded.get(index);
      if (!bitmap) return;
      texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      bitmap.close();
      this.decoded.delete(index);
    }
    this.onCard.set(index, texture); // newest last
    if (this.onCard.size <= ON_CARD) return;
    const oldest = this.onCard.entries().next().value;
    if (!oldest) return;
    gl.deleteTexture(oldest[1]);
    this.onCard.delete(oldest[0]);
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
    const waiting = fall > WAIT_AT && !(this.has(0) || this.onCard.size > 0);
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
    const wanted = glide * Math.max(0, this.count - 1);
    // At rest the camera settles on a whole picture, which is sharper than a mix of two.
    const goal = performance.now() - this.movedAt > 160 && this.shown === this.target ? Math.round(wanted) : wanted;
    const before = this.picture;
    this.picture += (goal - this.picture) * (dt ? 1 - Math.exp(-dt * 26) : 1);
    if (Math.abs(this.picture - goal) < 0.004) this.picture = goal;
    if (this.picture !== before) this.heading = this.picture > before ? 1 : -1;
    if (this.asked) this.prefetch();

    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.BLEND);
    const clouds = fall < 1;
    if (fall > 0.4) this.drawFilm();
    if (clouds) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      this.globe.draw(turn, fall, dt);
    }
    this.drawPetals(clamp((fall - 0.62) / 0.2), !clouds);
    this.placeNames(clamp((fall - 0.78) / 0.12), glide);
    this.events.onScreens(this.shown);
  }

  private drawFilm(): void {
    const { gl, canvas } = this;
    let a = Math.floor(this.picture), b = Math.min(this.count - 1, a + 1), t = this.picture - a;
    if (t === 0) b = a;
    if (!this.has(a) || !this.has(b)) {
      // Not decoded yet: hold the closest picture. The right one follows as soon as it arrives.
      const closest = this.closest(Math.round(this.picture));
      if (closest === null) return;
      a = b = closest;
      t = 0;
    }
    gl.useProgram(this.film);
    this.bind(0, a);
    this.bind(1, b);
    const part = framing(canvas.width, canvas.height);
    gl.uniform2f(this.at.res, canvas.width, canvas.height);
    gl.uniform4f(this.at.part, part.left, part.top, part.width, part.height);
    gl.uniform1f(this.at.t, t);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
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
    const real = this.count > 1 ? this.picture / (this.count - 1) : glide;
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
