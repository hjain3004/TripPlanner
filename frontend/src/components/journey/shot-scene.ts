import { freeContext } from "./free-context";
import { FILM_HEADER, FLIGHT_TRAVEL, FLOW, FLOW_RANGE, type FilmCut } from "./shot-film";
import { LIFE, TO_FAR, TO_LAKE } from "./shot-life";
import { SHOT_FRAGMENT } from "./shot-shader";
import { createShotProgram } from "./shot-program";
import { GlobeScene } from "./globe-scene";
import { japanHome } from "./stops";
import { DOOR, LIVE_FROM, shotAt, GLOBE_START, globeAt } from "./shot-timeline";

const MAX_WIDTH = 2560;

/** Loading and decoding make the first seconds slow. That says nothing about the machine. */
const SETTLE_IN_MS = 4000;

const HOPELESS_FRAME_MS = 60;
const FLIGHT_LAST = FLIGHT_TRAVEL.length - 1;
const FRAMES = FLIGHT_TRAVEL.length;
const AHEAD = 10;
const BEHIND = 4;
const DECODES_AT_ONCE = 6;
const FRAMES_ON_CARD = 10;

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const smooth = (from: number, to: number, v: number) => {
  const t = clamp01((v - from) / (to - from));
  return t * t * (3 - 2 * t);
};
/** Starts with the upward drift the clip ends with, so the hand-over from clip to 3D has no kink. */
const drift = (t: number) => {
  if (t <= 0) return 1.21 * t;
  if (t >= 1) return 1;
  return 1.21 * (t ** 3 - 2 * t ** 2 + t) + 3 * t ** 2 - 2 * t ** 3;
};

const SAMPLERS = ["tB", "tD", "tC", "f0", "f1", "flow", "mask"] as const;
const UPLOAD_UNIT = SAMPLERS.length;
const UNIFORMS = [...SAMPLERS, "res", "cz", "cy", "vy", "door", "flight", "t", "range", "tile", "life", "lifeGrid", "pic", "toLake", "toFar", "cut"] as const;
type UniformName = (typeof UNIFORMS)[number];

export type ShotAssets = {
  aerial: string; film: string; flow: string; lifeMask: string;
  door: string; corridor: string; room: string;
};
export type ShotLife = { water: number; mist: number; waterSpeed: number; mistSpeed: number };
export type ShotSceneEvents = {
  onReady: () => void;
  /** Where the camera really is. It can trail the scrollbar while pictures are loading. */
  onMove: (progress: number) => void;
  onFail: (reason: string) => void;
};

/** Aerial view to tea room as one camera move. The camera depends only on scroll; only the lake moves by itself. */
export class ShotScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  private readonly uniforms = new Map<UniformName, WebGLUniformLocation | null>();
  private readonly abort = new AbortController();
  /** The streamed frames start at 1. Frame zero is shared with the globe. */
  private readonly blobs: (Blob | undefined)[] = new Array<Blob | undefined>(FRAMES);
  private readonly decoded = new Map<number, ImageBitmap>();
  private readonly decoding = new Set<number>();
  private readonly onCard = new Map<number, WebGLTexture>();
  private flowTexture: WebGLTexture | null = null;
  private maskTexture: WebGLTexture | null = null;
  private setReady = false;
  private downloaded = 0;

  private readonly globe: GlobeScene;
  private opening: WebGLTexture | null = null;
  private readonly filmProgram: WebGLProgram;
  private filmStarted = false;
  private filmReady = false;
  private target = GLOBE_START;
  private shown = GLOBE_START;
  private centre = 0;
  private heading = 1;
  private dirty = true;
  private visible = false;
  private ready = false;
  private disposed = false;
  private raf = 0;
  private lastFrame = 0;
  private readyAt = 0;
  private waterClock = 0;
  private mistClock = 0;
  private slowSum = 0;
  private slowCount = 0;

  constructor(
    private readonly host: HTMLElement,
    overlay: HTMLCanvasElement,
    pins: HTMLButtonElement[],
    private readonly assets: ShotAssets,
    private readonly life: ShotLife,
    private readonly events: ShotSceneEvents,
    /** Which film `assets.film` is. */
    private readonly cut: FilmCut,
    private readonly touch: boolean,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive = true,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    this.filmProgram = this.buildProgram();
    this.globe = new GlobeScene(gl, overlay, pins, undefined, undefined, undefined, japanHome());
    this.globe.bindDrag(this.canvas, () => this.shown === GLOBE_START);
    this.canvas.addEventListener("webglcontextlost", this.onContextLost);
    document.addEventListener("visibilitychange", this.resetSpeed);
    host.append(this.canvas);
    this.resize();
  }

  async load(): Promise<void> {
    try {
      this.opening = await this.globe.load(this.assets.aerial, this.cut);
      if (this.disposed) return;
      this.ready = true;
      this.readyAt = performance.now();
      this.draw();
      this.events.onReady();
      this.setProgress(this.target);
    } catch (error) {
      if (!this.disposed) this.events.onFail(error instanceof Error ? error.message : "globe unavailable");
    }
  }

  private async loadFilm(): Promise<void> {
    this.filmStarted = true;
    try {
      const rest = Promise.all([this.streamFilm(), this.loadSet()]);
      const start = this.prepare();
      await Promise.race([start, rest.then(() => start)]); // a failed download must not leave the page waiting
      if (this.disposed) return;
      this.filmReady = true;
      this.dirty = true;
      this.wake();
      await rest;
    } catch (error) {
      if (!this.disposed) this.events.onFail(error instanceof Error ? error.message : "load failed");
    }
  }

  /** Load motion data and the first pictures during the globe turn. */
  private async prepare(): Promise<void> {
    const [flow, mask] = await Promise.all([
      this.picture(this.assets.flow), this.picture(this.assets.lifeMask),
    ]);
    if (this.disposed) return;
    this.flowTexture = this.upload(5, flow, false);
    this.maskTexture = this.upload(6, mask, false);
    await this.firstFrames();
  }

  /** GLOBE_START = orbit, 0 = the aerial still, 1 = the tea room. */
  setProgress(progress: number): void {
    this.target = Math.max(GLOBE_START, Math.min(1, progress));
    if (this.ready && this.target > GLOBE_START && !this.filmStarted) void this.loadFilm();
    this.wake();
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.resetSpeed();
    this.wake();
  }

  resize(): void {
    const { clientWidth, clientHeight } = this.host;
    if (clientWidth === 0 || clientHeight === 0) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.min(MAX_WIDTH, Math.round(clientWidth * ratio));
    this.canvas.width = width;
    this.canvas.height = Math.round((width * clientHeight) / clientWidth);
    if (this.ready) this.draw();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.abort.abort();
    this.globe.dispose();
    cancelAnimationFrame(this.raf);
    this.canvas.removeEventListener("webglcontextlost", this.onContextLost);
    document.removeEventListener("visibilitychange", this.resetSpeed);
    this.decoded.forEach(bitmap => bitmap.close());
    this.decoded.clear();
    freeContext(this.gl);
    this.canvas.remove();
  }

  // ---- loading ----

  private async fetch(url: string): Promise<Response> {
    const response = await fetch(url, { signal: this.abort.signal });
    if (!response.ok) throw new Error(`${url} returned ${response.status}`);
    return response;
  }

  private async blob(url: string): Promise<Blob> { return (await this.fetch(url)).blob(); }

  private async picture(url: string): Promise<ImageBitmap> {
    return createImageBitmap(await this.blob(url), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  }

  /** Porch, corridor and tea room stills for the live 3D. */
  private async loadSet(): Promise<void> {
    const pictures = await Promise.all([this.picture(this.assets.door), this.picture(this.assets.corridor), this.picture(this.assets.room)]);
    if (this.disposed) return;
    pictures.forEach((bitmap, unit) => { this.upload(unit, bitmap, true); bitmap.close(); });
    this.setReady = true;
    this.dirty = true;
    this.wake();
  }

  /** Pictures become usable one by one, so the flight can start long before the download ends. */
  private async streamFilm(): Promise<void> {
    const response = await this.fetch(this.assets.film);
    const reader = response.body?.getReader();
    if (!reader) throw new Error("no film stream");
    let parts: Uint8Array<ArrayBuffer>[] = [];
    let held = 0;
    let next = 0;
    let skip = FILM_HEADER;
    for (;;) {
      const { done, value } = await reader.read();
      if (done || this.disposed) break;
      const bytes = skip > 0 ? value.subarray(Math.min(skip, value.byteLength)) : value;
      skip -= value.byteLength - bytes.byteLength;
      parts.push(bytes);
      held += bytes.byteLength;
      let size = this.cut.sizes[next];
      if (size === undefined || held < size) continue;
      let rest = new Uint8Array(await new Blob(parts).arrayBuffer());
      while (size !== undefined && rest.byteLength >= size) {
        next += 1;
        this.blobs[next] = new Blob([rest.slice(0, size)], { type: "image/avif" });
        this.downloaded = next;
        rest = rest.subarray(size);
        size = this.cut.sizes[next];
      }
      parts = [rest];
      held = rest.byteLength;
      this.prefetch();
      this.wake();
    }
    if (!this.disposed && next < this.cut.sizes.length) throw new Error(`film ended after ${next} pictures`);
  }

  private async firstFrames(): Promise<void> {
    while (!this.disposed && !(this.decoded.has(1) && this.decoded.has(2))) {
      this.prefetch();
      await new Promise(resolve => setTimeout(resolve, 30));
    }
  }

  /** Decodes the pictures around the camera, nearest and upcoming ones first, and drops the rest. */
  private prefetch(): void {
    const wanted: number[] = [];
    for (let step = 0; step <= AHEAD; step += 1) {
      const ahead = this.centre + step * this.heading;
      wanted.push(ahead);
      if (step > 0 && step <= BEHIND) wanted.push(this.centre - step * this.heading);
    }
    for (const index of wanted) {
      if (this.decoding.size >= DECODES_AT_ONCE) break;
      if (!this.blobs[index] || this.decoded.has(index) || this.onCard.has(index) || this.decoding.has(index)) continue;
      void this.decode(index);
    }
    for (const [index, bitmap] of this.decoded) {
      if (Math.abs(index - this.centre) <= AHEAD + 4) continue;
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
      if (this.disposed) { bitmap.close(); return; }
      this.decoded.set(index, bitmap);
      this.dirty = true;
      this.wake();
    } catch (error) {
      if (!this.disposed) this.events.onFail(error instanceof Error ? error.message : "picture failed");
    } finally {
      this.decoding.delete(index);
      if (!this.disposed && this.ready) this.prefetch();
    }
  }

  /** How far the camera may go with what has been downloaded. */
  private allowed(progress: number): number {
    if (!this.filmReady) return Math.min(0, progress);
    if (this.setReady && this.downloaded >= this.cut.sizes.length) return progress;
    let limit = progress;
    for (let guard = 0; guard < 400 && limit > 0; guard += 1) {
      const at = shotAt(limit);
      const needs = at.part === "flight" ? this.flightPair(at.travel)[0] + 1 : FRAMES - 1;
      if (needs <= this.downloaded && (at.part === "flight" || this.setReady)) break;
      limit = Math.max(0, limit - 0.0025);
    }
    return limit;
  }

  // ---- drawing ----

  private buildProgram(): WebGLProgram {
    const gl = this.gl;
    const program = createShotProgram(gl, SHOT_FRAGMENT);
    gl.bindVertexArray(gl.createVertexArray());
    for (const name of UNIFORMS) this.uniforms.set(name, gl.getUniformLocation(program, name));
    gl.uniform2f(this.at("cut"), this.cut.left, this.cut.width);
    SAMPLERS.forEach((name, unit) => gl.uniform1i(this.at(name), unit));
    return program;
  }

  private at(name: UniformName): WebGLUniformLocation | null { return this.uniforms.get(name) ?? null; }

  private upload(unit: number, bitmap: ImageBitmap, mipmaps: boolean): WebGLTexture {
    const gl = this.gl;
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
    if (mipmaps) gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mipmaps ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.MIRRORED_REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.MIRRORED_REPEAT);
    return texture;
  }

  private has(index: number): boolean { return index === 0 ? !!this.opening : this.onCard.has(index) || this.decoded.has(index); }

  private bindFrame(unit: number, index: number): void {
    const gl = this.gl;
    // Keep frame zero resident. Both programs use the exact same texture, including on rewind.
    if (index === 0) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, this.opening);
      return;
    }
    let texture = this.onCard.get(index);
    if (texture) {
      this.onCard.delete(index);
    } else {
      const bitmap = this.decoded.get(index);
      if (!bitmap) return;
      texture = this.upload(UPLOAD_UNIT, bitmap, false);
      bitmap.close();
      this.decoded.delete(index);
    }
    this.onCard.set(index, texture); // newest last
    if (this.onCard.size > FRAMES_ON_CARD) {
      const oldest = this.onCard.entries().next().value;
      if (oldest) { gl.deleteTexture(oldest[1]); this.onCard.delete(oldest[0]); }
    }
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
  }

  private wake(): void {
    if (this.disposed || !this.ready || !this.visible || this.raf) return;
    if (!this.dirty && this.target === this.shown && !this.animating()) return;
    this.lastFrame = 0;
    this.raf = requestAnimationFrame(this.tick);
  }

  private animating(): boolean {
    if (this.shown <= 0) return this.shown === GLOBE_START;
    const at = shotAt(this.shown);
    return at.part === "flight" && this.flightPair(at.travel)[0] < LIFE.count;
  }

  private readonly tick = (now: number) => {
    this.raf = 0;
    if (this.disposed || !this.visible) return;
    const elapsed = this.lastFrame ? now - this.lastFrame : 0;
    this.lastFrame = now;
    const dt = Math.min(0.1, (elapsed || 16) / 1000);
    const target = this.allowed(this.target);
    // Lenis already smooths the wheel. Touch scrolling is raw, so smooth it here. Glide if loading finished mid-scroll.
    const rate = this.touch ? 6.5 : 22;
    const before = this.shown;
    this.shown += (target - this.shown) * (1 - Math.exp(-dt * rate));
    if (Math.abs(target - this.shown) < 0.00001) this.shown = target;
    if (this.shown !== before) this.heading = this.shown > before ? 1 : -1;
    this.waterClock += dt * this.life.waterSpeed;
    this.mistClock += dt * this.life.mistSpeed;
    const moving = this.shown !== target || this.animating();
    if (moving || this.dirty || this.shown !== before) this.draw(dt);
    if (this.adaptive && elapsed) this.watchSpeed(elapsed);
    if (this.disposed || this.raf) return;
    if (moving || this.dirty) this.raf = requestAnimationFrame(this.tick);
  };

  private draw(dt = 0): void {
    const gl = this.gl;
    if (this.shown <= 0) {
      this.centre = 0;
      const { turn, descent } = globeAt(this.shown);
      this.globe.draw(turn, descent, dt);
      this.dirty = false;
      this.events.onMove(this.shown);
      return;
    }
    gl.useProgram(this.filmProgram);
    const at = shotAt(this.shown);
    this.dirty = false;
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.uniform2f(this.at("res"), this.canvas.width, this.canvas.height);
    gl.uniform1f(this.at("flight"), at.part === "flight" ? 1 : 0);
    let drawn = true;
    if (at.part === "flight") drawn = this.setFlight(at.travel);
    else this.setWalk(at.toDoor);
    if (drawn) gl.drawArrays(gl.TRIANGLES, 0, 3);
    this.events.onMove(this.shown);
    this.prefetch();
  }

  private flightPair(travel: number): [index: number, t: number] {
    let low = 0;
    let high = FLIGHT_LAST - 1;
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if ((FLIGHT_TRAVEL[middle] ?? 0) <= travel) low = middle; else high = middle - 1;
    }
    const from = FLIGHT_TRAVEL[low] ?? 0;
    const to = FLIGHT_TRAVEL[low + 1] ?? from;
    return [low, to > from ? clamp01((travel - from) / (to - from)) : 0];
  }

  private setFlight(travel: number): boolean {
    const gl = this.gl;
    const [index, t] = this.flightPair(travel);
    this.centre = index + Math.round(t);
    let a = index;
    let b = index + 1;
    let between = t;
    if (!this.has(a) || !this.has(b)) {
      // Not decoded yet: hold the closest picture. It is redrawn as soon as the right one arrives.
      const closest = this.closest(this.centre);
      if (closest === null) return false;
      a = closest;
      b = closest;
      between = 0;
    }
    this.bindFrame(3, a);
    this.bindFrame(4, b);
    gl.activeTexture(gl.TEXTURE6);
    gl.bindTexture(gl.TEXTURE_2D, this.maskTexture);
    this.setMotion(Math.min(a, FLIGHT_LAST - 1));
    gl.uniform1f(this.at("t"), between);
    const life = smooth(0, 2, travel);
    gl.uniform4f(this.at("life"), this.life.water * life, this.life.mist * life, this.waterClock, this.mistClock);
    gl.uniform3f(this.at("lifeGrid"), LIFE.columns, LIFE.rows, LIFE.count);
    gl.uniform1f(this.at("pic"), between === t ? index : a);
    this.setView("toLake", TO_LAKE, index, t);
    this.setView("toFar", TO_FAR, index, t);
    return true;
  }

  /** How this picture's screen maps onto the opening view. Keeps water and mist in place while the camera moves. */
  private setView(name: "toLake" | "toFar", views: readonly (readonly number[])[], index: number, t: number): void {
    const from = views[Math.min(index, views.length - 1)];
    const to = views[Math.min(index + 1, views.length - 1)] ?? from;
    if (!from || !to) return;
    this.gl.uniformMatrix3fv(this.at(name), true, from.map((value, i) => mix(value, to[i] ?? value, t)));
  }

  private setMotion(index: number): void {
    const tile = index;
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE5);
    gl.bindTexture(gl.TEXTURE_2D, this.flowTexture);
    gl.uniform4f(this.at("tile"), tile % FLOW.columns, Math.floor(tile / FLOW.columns), FLOW.columns, FLOW.rows);
    gl.uniform1f(this.at("range"), FLOW_RANGE[tile] ?? 0);
  }

  private closest(index: number): number | null {
    for (let step = 0; step < FRAMES; step += 1) {
      for (const candidate of [index - step * this.heading, index + step * this.heading]) {
        if (candidate >= 0 && candidate <= FLIGHT_LAST && this.has(candidate)) return candidate;
      }
    }
    return null;
  }

  private setWalk(toDoor: number): void {
    const gl = this.gl;
    const depth = DOOR - toDoor;
    const fromDoorStill = DOOR - LIVE_FROM;
    this.centre = FRAMES - 1;
    gl.uniform1f(this.at("cz"), depth);
    gl.uniform1f(this.at("cy"), 20 * (1 - smooth(fromDoorStill, 0.35, depth)));
    gl.uniform1f(this.at("vy"), 955 - 163 * drift((depth - fromDoorStill) / 1.885) - 72 * smooth(-0.1, 0.6833, depth));
    gl.uniform1f(this.at("door"), smooth(1.4, 0.62, toDoor));
  }

  private watchSpeed(elapsed: number): void {
    if (elapsed > 400 || performance.now() - this.readyAt < SETTLE_IN_MS) return; // a pause, not a slow frame
    this.slowSum += elapsed;
    this.slowCount += 1;
    if (this.slowSum < 1200 || this.slowCount < 6) return;
    const average = this.slowSum / this.slowCount;
    this.resetSpeed();
    if (average > HOPELESS_FRAME_MS) {
      this.events.onFail(`too slow (${Math.round(average)} ms per frame)`);
    }
  }

  private readonly resetSpeed = () => { this.slowSum = 0; this.slowCount = 0; this.lastFrame = 0; };

  private readonly onContextLost = (event: Event) => {
    event.preventDefault();
    if (!this.disposed) this.events.onFail("graphics context lost");
  };
}
