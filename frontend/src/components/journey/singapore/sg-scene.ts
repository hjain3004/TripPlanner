import { freeContext } from "../free-context";
import type { FilmCutName } from "../shot-film";
import { createShotProgram } from "../shot-program";
import { SingaporeDescent } from "./sg-descent";
import { FILM_CUTS, FILM_HEADER, FILM_SIZES, FLIGHT_TRAVEL, FLOW, FLOW_RANGE, LIFE, SKY, TO_OPENING, TO_TITLE } from "./sg-film";
import { FILM_FRAGMENT } from "./sg-shader";
import { descentAt, GLOBE_START, travelAt } from "./sg-timeline";

const BASE = "/journey/singapore/";
const MAX_WIDTH = 2560;
/** Loading and decoding make the first seconds slow. That says nothing about the machine. */
const SETTLE_IN_MS = 4000;
const HOPELESS_FRAME_MS = 60;
const FRAMES = FLIGHT_TRAVEL.length;
const LAST = FRAMES - 1;
const AHEAD = 10;
const BEHIND = 4;
const DECODES_AT_ONCE = 6;
const FRAMES_ON_CARD = 10;
const DROPS = 8;
const DROP_SECONDS = 3.4;
const WATER_SPEED = 2.2;
/** The fall may not leave the closed cloud bank before the city pictures are there. */
const CITY_FROM = 0.4;

const SAMPLERS = ["f0", "f1", "flow", "mask", "title", "sky"] as const;
const UPLOAD_UNIT = SAMPLERS.length;

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const smooth = (from: number, to: number, v: number) => {
  const t = clamp01((v - from) / (to - from));
  return t * t * (3 - 2 * t);
};

export type SingaporeEvents = {
  onReady: () => void;
  /** Where the camera really is. It can trail the scrollbar while pictures are loading. */
  onMove: (progress: number) => void;
  onFail: (reason: string) => void;
};

/** The word in the sky, drawn once in the page's own typeface. */
async function titlePicture(family: string): Promise<ImageBitmap> {
  const font = (size: number) => `600 ${size}px ${family}`;
  await document.fonts.load(font(300), "SINGAPORE").catch(() => []);
  const canvas = document.createElement("canvas");
  canvas.width = 2400;
  canvas.height = 409;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("no title");
  const letters = [..."SINGAPORE"], track = -6;
  context.font = font(300);
  const wide = letters.reduce((sum, letter) => sum + context.measureText(letter).width + track, -track);
  const scale = 2350 / wide;
  context.font = font(300 * scale);
  context.fillStyle = "white";
  let x = 25;
  for (const letter of letters) {
    context.fillText(letter, x, 400);
    x += context.measureText(letter).width + track * scale;
  }
  return createImageBitmap(canvas, { premultiplyAlpha: "none" });
}

/** Globe to the Supertree walkway as one camera move. The camera depends only on scroll; only the water moves by itself. */
export class SingaporeScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  private readonly film: WebGLProgram;
  private readonly descent: SingaporeDescent;
  private readonly uniforms = new Map<string, WebGLUniformLocation | null>();
  private readonly abort = new AbortController();
  /** Compressed pictures, filled in scroll order while the film downloads. Picture 0 is shared with the descent. */
  private readonly blobs: (Blob | undefined)[] = new Array<Blob | undefined>(FRAMES);
  private readonly decoded = new Map<number, ImageBitmap>();
  private readonly decoding = new Set<number>();
  private readonly onCard = new Map<number, WebGLTexture>();
  private readonly fixed = new Map<number, WebGLTexture>();
  private opening: WebGLTexture | null = null;
  private filmStarted = false;
  private filmReady = false;
  private downloaded = 0;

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
  private clock = 0;
  private slowSum = 0;
  private slowCount = 0;
  private place = { index: 0, t: 0 };
  private readonly drops: { x: number; y: number; born: number; force: number }[] = [];
  private lastDrop = { x: 0, y: 0, at: 0 };

  constructor(
    private readonly host: HTMLElement,
    overlay: HTMLCanvasElement,
    pins: HTMLButtonElement[],
    private readonly events: SingaporeEvents,
    private readonly cut: FilmCutName,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive: boolean,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    this.film = createShotProgram(gl, FILM_FRAGMENT);
    gl.bindVertexArray(gl.createVertexArray());
    SAMPLERS.forEach((name, unit) => gl.uniform1i(this.at(name), unit));
    gl.uniform3f(this.at("lifeGrid"), LIFE.columns, LIFE.rows, LIFE.count);
    gl.uniform3f(this.at("skyGrid"), SKY.columns, SKY.rows, SKY.count);
    this.descent = new SingaporeDescent(gl, overlay, pins);
    this.descent.bindDrag(this.canvas, () => this.shown === GLOBE_START);
    const options = { signal: this.abort.signal, passive: true };
    host.addEventListener("pointermove", this.touchWater, options);
    host.addEventListener("pointerdown", this.touchWater, options);
    this.canvas.addEventListener("webglcontextlost", this.onContextLost);
    document.addEventListener("visibilitychange", this.resetSpeed);
    host.append(this.canvas);
    this.resize();
  }

  async load(): Promise<void> {
    try {
      const city = this.descent.loadCity();
      await Promise.race([this.descent.loadGlobe(), city.then(() => new Promise<never>(() => {}))]);
      if (this.disposed) return;
      this.ready = true;
      this.readyAt = performance.now();
      this.draw(0);
      this.events.onReady();
      this.setProgress(this.target);
      this.opening = await city;
      this.dirty = true;
      this.wake();
    } catch (error) {
      if (!this.disposed) this.events.onFail(error instanceof Error ? error.message : "globe unavailable");
    }
  }

  /** GLOBE_START = the globe, 0 = the Merlion, 1 = the walkway. */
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
    const width = Math.min(MAX_WIDTH, Math.round(clientWidth * Math.min(window.devicePixelRatio || 1, 2)));
    this.canvas.width = width;
    this.canvas.height = Math.round((width * clientHeight) / clientWidth);
    if (this.ready) this.draw(0);
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.abort.abort();
    this.descent.dispose();
    cancelAnimationFrame(this.raf);
    this.canvas.removeEventListener("webglcontextlost", this.onContextLost);
    document.removeEventListener("visibilitychange", this.resetSpeed);
    this.decoded.forEach((bitmap) => bitmap.close());
    this.decoded.clear();
    freeContext(this.gl);
    this.canvas.remove();
  }

  // ---- loading ----

  private async fetch(file: string): Promise<Response> {
    const response = await fetch(BASE + file, { signal: this.abort.signal });
    if (!response.ok) throw new Error(`${file} returned ${response.status}`);
    return response;
  }

  private async picture(file: string): Promise<ImageBitmap> {
    return createImageBitmap(await (await this.fetch(file)).blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  }

  private async loadFilm(): Promise<void> {
    this.filmStarted = true;
    try {
      const rest = this.streamFilm();
      const start = this.prepare();
      await Promise.race([start, rest.then(() => start)]); // a failed download must not leave the page waiting
      if (this.disposed) return;
      this.filmReady = true;
      this.dirty = true;
      this.wake();
      await rest;
    } catch (error) {
      if (!this.disposed) this.events.onFail(error instanceof Error ? error.message : "film unavailable");
    }
  }

  private async prepare(): Promise<void> {
    const [flow, mask, title, sky] = await Promise.all([
      this.picture("flow.webp"), this.picture("life.webp"), titlePicture(getComputedStyle(this.host).fontFamily), this.picture("sky.webp"),
    ]);
    if (this.disposed) return;
    [flow, mask, title, sky].forEach((bitmap, i) => {
      this.fixed.set(i + 2, this.upload(i + 2, bitmap, bitmap === title));
      bitmap.close();
    });
    while (!this.disposed && !(this.decoded.has(1) && this.decoded.has(2))) {
      this.prefetch();
      await new Promise((resolve) => setTimeout(resolve, 30));
    }
  }

  /** Pictures become usable one by one, so the flight can start long before the download ends. */
  private async streamFilm(): Promise<void> {
    const cut = FILM_CUTS[this.cut];
    let sizes: readonly number[] | null = cut.listed ? null : FILM_SIZES;
    const reader = (await this.fetch(cut.file)).body?.getReader();
    if (!reader) throw new Error("no film stream");
    let parts: Uint8Array<ArrayBuffer>[] = [];
    let held = 0;
    let next = 0;
    let skip = FILM_HEADER;
    for (;;) {
      const { done, value } = await reader.read();
      if (done || this.disposed) break;
      const bytes = value.subarray(Math.min(skip, value.byteLength));
      skip -= value.byteLength - bytes.byteLength;
      parts.push(bytes);
      held += bytes.byteLength;
      if (!sizes) {
        const listEnd = 4 + 4 * FRAMES; // how many pictures there are, then the size of each
        if (held < listEnd) continue;
        const list = new DataView(await new Blob(parts).arrayBuffer());
        if (list.getUint32(0, true) !== FRAMES) throw new Error("another film");
        const [first = 0, ...others] = Array.from({ length: FRAMES }, (_, i) => list.getUint32(4 + 4 * i, true));
        if (held < listEnd + first) continue;
        // The first picture is not needed: the descent already has it.
        parts = [new Uint8Array(list.buffer).slice(listEnd + first)];
        held -= listEnd + first;
        sizes = others;
      }
      let size = sizes[next];
      if (size === undefined || held < size) continue;
      let rest = new Uint8Array(await new Blob(parts).arrayBuffer());
      while (size !== undefined && rest.byteLength >= size) {
        next += 1;
        this.blobs[next] = new Blob([rest.slice(0, size)], { type: "image/avif" });
        this.downloaded = next;
        rest = rest.subarray(size);
        size = sizes[next];
      }
      parts = [rest];
      held = rest.byteLength;
      this.prefetch();
      this.wake();
    }
    if (!this.disposed && next < FILM_SIZES.length) throw new Error(`film ended after ${next} pictures`);
  }

  /** Decodes the pictures around the camera, nearest and upcoming ones first, and drops the rest. */
  private prefetch(): void {
    const wanted: number[] = [];
    for (let step = 0; step <= AHEAD; step += 1) {
      wanted.push(this.centre + step * this.heading);
      if (step > 0 && step <= BEHIND) wanted.push(this.centre - step * this.heading);
    }
    for (const index of wanted) {
      if (this.decoding.size >= DECODES_AT_ONCE) break;
      if (this.blobs[index] && !this.has(index) && !this.decoding.has(index)) void this.decode(index);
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
      if (this.disposed) return bitmap.close();
      this.decoded.set(index, bitmap);
      this.dirty = true;
      this.wake();
    } catch (error) {
      if (!this.disposed) this.events.onFail(error instanceof Error ? error.message : "picture failed");
    } finally {
      this.decoding.delete(index);
      if (!this.disposed) this.prefetch();
    }
  }

  /** How far the camera may go with what has been downloaded. */
  private allowed(progress: number): number {
    if (!this.opening) return Math.min(GLOBE_START * (1 - CITY_FROM), progress);
    if (!this.filmReady) return Math.min(0, progress);
    if (this.downloaded >= LAST) return progress;
    let limit = progress;
    while (limit > 0 && this.pairAt(travelAt(limit)).index + 1 > this.downloaded) limit = Math.max(0, limit - 0.0025);
    return limit;
  }

  // ---- drawing ----

  private at(name: string): WebGLUniformLocation | null {
    if (!this.uniforms.has(name)) this.uniforms.set(name, this.gl.getUniformLocation(this.film, name));
    return this.uniforms.get(name) ?? null;
  }

  private upload(unit: number, bitmap: ImageBitmap, mipmaps: boolean): WebGLTexture {
    const gl = this.gl;
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
    if (mipmaps) gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mipmaps ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.MIRRORED_REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.MIRRORED_REPEAT);
    return texture;
  }

  private has(index: number): boolean {
    return index === 0 ? this.opening !== null : this.onCard.has(index) || this.decoded.has(index);
  }

  private bindFrame(unit: number, index: number): void {
    const gl = this.gl;
    let texture = index === 0 ? this.opening : this.onCard.get(index);
    if (index > 0) {
      if (texture) this.onCard.delete(index);
      else {
        const bitmap = this.decoded.get(index);
        if (!bitmap) return;
        texture = this.upload(UPLOAD_UNIT, bitmap, false);
        bitmap.close();
        this.decoded.delete(index);
      }
      this.onCard.set(index, texture); // newest last
      if (this.onCard.size > FRAMES_ON_CARD) {
        const oldest = this.onCard.entries().next().value;
        if (oldest) {
          gl.deleteTexture(oldest[1]);
          this.onCard.delete(oldest[0]);
        }
      }
    }
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture ?? null);
  }

  private wake(): void {
    if (this.disposed || !this.ready || !this.visible || this.raf) return;
    if (!this.dirty && this.target === this.shown && !this.animating()) return;
    this.lastFrame = 0;
    this.raf = requestAnimationFrame(this.tick);
  }

  /** The globe turns and the bay moves by themselves. */
  private animating(): boolean {
    if (this.shown === GLOBE_START) return true;
    if (this.shown <= 0) return descentAt(this.shown).fall > CITY_FROM;
    return this.pairAt(travelAt(this.shown)).index < LIFE.count;
  }

  private readonly tick = (now: number) => {
    this.raf = 0;
    if (this.disposed || !this.visible) return;
    const elapsed = this.lastFrame ? now - this.lastFrame : 0;
    this.lastFrame = now;
    const dt = Math.min(0.1, (elapsed || 16) / 1000);
    const target = this.allowed(this.target);
    const before = this.shown;
    this.shown += (target - this.shown) * (1 - Math.exp(-dt * 22)); // Lenis already smooths the wheel
    if (Math.abs(target - this.shown) < 0.00001) this.shown = target;
    if (this.shown !== before) this.heading = this.shown > before ? 1 : -1;
    this.clock += dt * WATER_SPEED;
    const moving = this.shown !== target || this.animating();
    if (moving || this.dirty || this.shown !== before) this.draw(dt);
    if (this.adaptive && elapsed) this.watchSpeed(elapsed);
    if (!this.disposed && !this.raf && (moving || this.dirty)) this.raf = requestAnimationFrame(this.tick);
  };

  private draw(dt: number): void {
    const gl = this.gl;
    this.dirty = false;
    const drops = this.dropList();
    if (this.shown <= 0) {
      this.centre = 0;
      const { turn, fall } = descentAt(this.shown);
      this.descent.draw(turn, fall, dt, { strength: 1, clock: this.clock, drops });
    } else {
      gl.useProgram(this.film);
      gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      gl.uniform2f(this.at("res"), this.canvas.width, this.canvas.height);
      gl.uniform1f(this.at("water"), 1);
      gl.uniform1f(this.at("clock"), this.clock);
      gl.uniform4fv(this.at("drops"), drops);
      if (this.setFlight(travelAt(this.shown))) gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    if (this.filmStarted) this.prefetch();
    this.events.onMove(this.shown);
  }

  private pairAt(travel: number): { index: number; t: number } {
    let low = 0;
    let high = LAST - 1;
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if ((FLIGHT_TRAVEL[middle] ?? 0) <= travel) low = middle;
      else high = middle - 1;
    }
    const from = FLIGHT_TRAVEL[low] ?? 0;
    const to = FLIGHT_TRAVEL[low + 1] ?? from;
    return { index: low, t: to > from ? clamp01((travel - from) / (to - from)) : 0 };
  }

  private setFlight(travel: number): boolean {
    const gl = this.gl;
    const { index, t } = this.pairAt(travel);
    this.centre = index + Math.round(t);
    let a = index, b = index + 1, between = t;
    if (!this.has(a) || !this.has(b)) {
      // Not decoded yet: hold the closest picture. It is redrawn as soon as the right one arrives.
      const closest = this.closest(this.centre);
      if (closest === null) return false;
      a = b = closest;
      between = 0;
    }
    this.place = { index: a, t: between };
    this.bindFrame(0, a);
    this.bindFrame(1, b);
    const { left, width } = FILM_CUTS[this.cut];
    gl.uniform4f(this.at("cuts"), a ? left : 0, a ? width : 1, b ? left : 0, b ? width : 1); // picture 0 is always the whole view
    this.fixed.forEach((texture, unit) => {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, texture);
    });
    const tile = Math.min(a, LAST - 1);
    gl.uniform4f(this.at("tile"), tile % FLOW.columns, Math.floor(tile / FLOW.columns), FLOW.columns, FLOW.rows);
    gl.uniform1f(this.at("range"), FLOW_RANGE[tile] ?? 0);
    gl.uniform1f(this.at("t"), between);
    gl.uniform1f(this.at("pic"), a);
    const toOpening = this.mapping(TO_OPENING), toTitle = this.mapping(TO_TITLE);
    if (toOpening) gl.uniformMatrix3fv(this.at("toOpening"), true, toOpening);
    if (toTitle) gl.uniformMatrix3fv(this.at("toTitle"), true, toTitle);
    // Tall windows would cut the word down to "GAP".
    const fits = this.canvas.width / this.canvas.height > 1.2 ? 1 : 0;
    gl.uniform1f(this.at("titleOn"), fits * smooth(0, 26, travel) * (1 - smooth(20, 28, index + t)));
    return true;
  }

  private mapping(list: readonly (readonly number[])[]): number[] | null {
    const { index, t } = this.place;
    const from = list[Math.min(index, list.length - 1)];
    const to = list[Math.min(index + 1, list.length - 1)] ?? from;
    return from && to ? from.map((value, i) => mix(value, to[i] ?? value, t)) : null;
  }

  private closest(index: number): number | null {
    for (let step = 0; step < FRAMES; step += 1) {
      for (const candidate of [index - step * this.heading, index + step * this.heading]) {
        if (candidate >= 0 && candidate <= LAST && this.has(candidate)) return candidate;
      }
    }
    return null;
  }

  // ---- the visitor's hand on the water ----

  private readonly touchWater = (event: PointerEvent) => {
    if (this.shown < 0 || !this.animating()) return;
    const now = performance.now();
    const pressed = event.type === "pointerdown";
    const far = Math.hypot(event.clientX - this.lastDrop.x, event.clientY - this.lastDrop.y);
    if (!pressed && (now - this.lastDrop.at < 110 || far < 26)) return;
    this.lastDrop = { x: event.clientX, y: event.clientY, at: now };
    const box = this.canvas.getBoundingClientRect();
    const crop = box.width / box.height / (16 / 9);
    const u = 0.5 + ((event.clientX - box.left) / box.width - 0.5) * Math.min(1, crop);
    const v = 0.5 + ((event.clientY - box.top) / box.height - 0.5) * Math.min(1, 1 / crop);
    const m = this.shown > 0 ? this.mapping(TO_OPENING) : [1, 0, 0, 0, 1, 0, 0, 0, 1];
    if (!m) return;
    const [a = 1, b = 0, c = 0, d = 0, e = 1, f = 0, g = 0, h = 0, i = 1] = m;
    const w = g * u + h * v + i;
    this.drops.push({
      x: (a * u + b * v + c) / w, y: (d * u + e * v + f) / w, born: now,
      force: pressed ? 1.3 : Math.min(0.75, 0.3 + far / 260),
    });
    if (this.drops.length > DROPS) this.drops.shift();
  };

  private dropList(): Float32Array {
    const list = new Float32Array(DROPS * 4);
    this.drops.forEach((drop, i) => {
      const age = (performance.now() - drop.born) / 1000;
      if (age < DROP_SECONDS) list.set([drop.x, drop.y, age, drop.force], i * 4);
    });
    return list;
  }

  // ---- keeping up ----

  private watchSpeed(elapsed: number): void {
    if (elapsed > 400 || performance.now() - this.readyAt < SETTLE_IN_MS) return; // a pause, not a slow frame
    this.slowSum += elapsed;
    this.slowCount += 1;
    if (this.slowSum < 1200 || this.slowCount < 6) return;
    const average = this.slowSum / this.slowCount;
    this.slowSum = this.slowCount = 0;
    if (average > HOPELESS_FRAME_MS) this.events.onFail(`too slow (${Math.round(average)} ms per frame)`);
  }

  private readonly resetSpeed = () => {
    this.slowSum = this.slowCount = this.lastFrame = 0;
  };

  private readonly onContextLost = (event: Event) => {
    event.preventDefault();
    if (!this.disposed) this.events.onFail("graphics context lost");
  };
}
