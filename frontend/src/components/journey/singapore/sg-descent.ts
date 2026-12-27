import { earthFile } from "../globe-scene";
import { createShotProgram } from "../shot-program";
import { PLACES } from "../stops";
import { DESCENT_FRAGMENT } from "./sg-shader";

/* The opening camera is the same as on /journey (globe-scene.ts), so both share one poster, orbit.webp. */
const R = 6371;
const D2R = Math.PI / 180;
const H_GLOBE = 8 * R;
const LENS_GLOBE = 0.0585;
const LENS_FALL = 0.43;
const HOME = { lat: 19, lon: 98 };
const SWAY = 7;
const LAYERS = [0, 0.62, 0.9, 1.35, 1.9, 2.6, 3.5, 4.6];
const DELHI = { lat: 28.61, lon: 77.21 };
const SINGAPORE = { lat: 1.283, lon: 103.86 };

/** Shares of the fall: down to the cloud tops, down into the closed bank, then the camera looks ahead. */
const TOPS = 0.36;
const BANK = 0.46;
const LOOK = 0.045;
/** The first view of the city: three times as wide as the film's first picture, with more sky in it. */
const WIDE = 3;
const RISE = -0.5;
const CLOUD_DEPTH = 3.75;

const BASE = "/journey/singapore/";
const GLOBE = "/journey/globe/";
/** Units 0 to 6 belong to the film. */
const FIRST_UNIT = 8;
const CITY = [
  ["tStart", "start.webp"],
  ["tNear", "near.webp"],
  ["tWide", "wide.webp"],
  ["tBay", "water.webp"],
  ["tLife", "life.webp"],
] as const;

type V3 = [number, number, number];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const mul = (a: V3, k: number): V3 => [a[0] * k, a[1] * k, a[2] * k];
const add = (a: V3, b: V3, k = 1): V3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const nrm = (a: V3): V3 => mul(a, 1 / Math.hypot(...a));
const cross = (a: V3, b: V3): V3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const nAt = ({ lat, lon }: { lat: number; lon: number }): V3 => [
  Math.cos(lat * D2R) * Math.cos(lon * D2R),
  Math.sin(lat * D2R),
  -Math.cos(lat * D2R) * Math.sin(lon * D2R),
];
function frameAt(n: V3) {
  const up = nrm(add([0, 1, 0], n, -n[1]));
  const f = mul(n, -1);
  return { up, f, r: cross(f, up) };
}
function slerp(a: V3, b: V3, t: number): V3 {
  const om = Math.acos(Math.max(-1, Math.min(1, dot(a, b))));
  if (om < 1e-6) return b;
  return nrm(add(mul(a, Math.sin((1 - t) * om)), b, Math.sin(t * om)));
}
const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const soft = (t: number) => t * t * (3 - 2 * t);

const target = nAt(SINGAPORE);
const delhi = nAt(DELHI);
const targetFrame = frameAt(target);
const places = PLACES.map(nAt);

/** Log altitude keeps the ground coming at an even speed. */
const altitude = (q: number) =>
  q < TOPS
    ? H_GLOBE * Math.pow(260 / H_GLOBE, q / TOPS)
    : 260 * Math.pow(1.25 / 260, clamp((q - TOPS) / (BANK - TOPS)));

export type Water = { strength: number; clock: number; drops: Float32Array };

/** The globe, the fall through the clouds and the approach to Marina Bay. */
export class SingaporeDescent {
  private readonly program: WebGLProgram;
  private readonly uniforms = new Map<string, WebGLUniformLocation | null>();
  private readonly textures: WebGLTexture[] = [];
  private readonly abort = new AbortController();
  private readonly view = { ...HOME };
  private readonly velocity = { lat: 0, lon: 0 };
  private sway = 1;
  private dragging: number | null = null;
  private lastInput = performance.now();
  private readonly ink: { route: string; label: string; shadow: string; font: string };

  constructor(
    private readonly gl: WebGL2RenderingContext,
    private readonly overlay: HTMLCanvasElement,
    private readonly pins: HTMLButtonElement[],
  ) {
    const style = getComputedStyle(overlay);
    this.ink = {
      route: style.getPropertyValue("--jr-track"),
      label: style.getPropertyValue("--jr-paper"),
      shadow: style.getPropertyValue("--jr-label-shadow"),
      font: style.fontFamily,
    };
    this.program = createShotProgram(gl, DESCENT_FRAGMENT);
  }

  private at(name: string) {
    if (!this.uniforms.has(name)) this.uniforms.set(name, this.gl.getUniformLocation(this.program, name));
    return this.uniforms.get(name) ?? null;
  }

  private async picture(name: string, url: string, unit: number, wrap: number): Promise<WebGLTexture | null> {
    const gl = this.gl;
    const response = await fetch(url, { signal: this.abort.signal });
    if (!response.ok) throw new Error(`Missing ${url}`);
    const bitmap = await createImageBitmap(await response.blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
    if (this.abort.signal.aborted) {
      bitmap.close();
      return null;
    }
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
    bitmap.close();
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    this.textures.push(texture);
    gl.useProgram(this.program);
    gl.uniform1i(this.at(name), unit);
    return texture;
  }

  async loadGlobe(): Promise<void> {
    const gl = this.gl;
    // Two samplers of different kinds never share a unit, even before their picture is there.
    gl.useProgram(this.program);
    ["tEarth", "tClouds", ...CITY.map(([name]) => name)].forEach((name, i) => gl.uniform1i(this.at(name), FIRST_UNIT + i));
    await Promise.all([
      this.picture("tEarth", GLOBE + earthFile(gl), FIRST_UNIT, gl.REPEAT),
      this.picture("tClouds", GLOBE + "clouds.webp", FIRST_UNIT + 1, gl.REPEAT),
    ]);
  }

  /** Returns the film's first picture. Both programs draw the very same texture where they meet. */
  async loadCity(): Promise<WebGLTexture | null> {
    const [start] = await Promise.all(
      CITY.map(([name, file], i) => this.picture(name, BASE + file, FIRST_UNIT + 2 + i, this.gl.CLAMP_TO_EDGE)),
    );
    return start ?? null;
  }

  dispose(): void {
    this.abort.abort();
    this.textures.forEach((texture) => this.gl.deleteTexture(texture));
    this.gl.deleteProgram(this.program);
  }

  bindDrag(canvas: HTMLCanvasElement, canTurn: () => boolean): void {
    const options = { signal: this.abort.signal };
    canvas.addEventListener("pointerdown", (event) => {
      if (!canTurn() || !event.isPrimary) return;
      this.dragging = event.pointerId;
      this.velocity.lat = this.velocity.lon = 0;
      canvas.setPointerCapture(event.pointerId);
    }, options);
    canvas.addEventListener("pointermove", (event) => {
      if (this.dragging !== event.pointerId || !canTurn()) return;
      // The ground under the pointer stays under the pointer.
      const wide = Math.min(1, 16 / 9 / (canvas.clientWidth / canvas.clientHeight));
      const scale = (2 * LENS_GLOBE * wide * H_GLOBE) / R / D2R / canvas.clientHeight;
      this.velocity.lon = -event.movementX * scale;
      this.velocity.lat = event.movementY * scale;
      this.view.lon += this.velocity.lon;
      this.view.lat = clamp(this.view.lat + this.velocity.lat, -55, 70);
    }, options);
    canvas.addEventListener("lostpointercapture", () => {
      this.dragging = null;
      this.lastInput = performance.now();
    }, options);
  }

  private turnGlobe(turn: number, dt: number): void {
    const { view, velocity } = this;
    if (turn > 0) {
      velocity.lon = velocity.lat = 0;
      this.lastInput = performance.now();
      return;
    }
    if (this.dragging !== null || this.pins.some((pin) => pin.matches(":hover, :focus-visible"))) return;
    const damping = Math.pow(0.93, dt * 60);
    view.lon += (velocity.lon * (1 - damping)) / 0.07;
    view.lat = clamp(view.lat + (velocity.lat * (1 - damping)) / 0.07, -55, 70);
    velocity.lon *= damping;
    velocity.lat *= damping;
    if (performance.now() - this.lastInput <= 2500) return;
    const off = ((((view.lon - HOME.lon + 180) % 360) + 360) % 360) - 180;
    const wanted = off > SWAY ? -1 : off < -SWAY ? 1 : Math.sign(this.sway) || 1;
    this.sway += (wanted - this.sway) * Math.min(1, dt * 0.8);
    view.lon += dt * 0.9 * this.sway;
  }

  draw(turn: number, fall: number, dt: number, water: Water): void {
    const { gl, overlay } = this;
    const w = gl.drawingBufferWidth, h = gl.drawingBufferHeight;
    if (!w || !h) return;
    if (overlay.width !== w || overlay.height !== h) {
      overlay.width = w;
      overlay.height = h;
    }
    this.turnGlobe(turn, dt);
    const n = slerp(nAt(this.view), target, ease(turn));
    const frame = frameAt(n);
    const height = altitude(fall);
    const lens = LENS_GLOBE * Math.pow(LENS_FALL / LENS_GLOBE, clamp(fall / TOPS));
    const forward = clamp((fall - BANK) / (1 - BANK));
    const left = 1 - Math.pow(forward, 1.5); // the wide view holds while the clouds part

    gl.useProgram(this.program);
    gl.viewport(0, 0, w, h);
    gl.uniform2f(this.at("res"), w, h);
    gl.uniform1f(this.at("uT"), lens);
    gl.uniform1f(this.at("uH"), height);
    gl.uniform1f(this.at("uDeck"), ease(clamp(Math.log(3600 / height) / Math.log(3600 / 560))));
    gl.uniform3fv(this.at("uF"), frame.f);
    gl.uniform3fv(this.at("uU"), frame.up);
    gl.uniform3fv(this.at("uR"), frame.r);
    gl.uniform3fv(this.at("uEP"), targetFrame.r);
    gl.uniform3fv(this.at("uNorthP"), targetFrame.up);
    gl.uniform3fv(this.at("uSun"), nrm(add(n, add(frame.up, frame.r, -0.4), 0.55)));
    gl.uniform1fv(this.at("uAlt"), LAYERS);
    // Both views are closed cloud while the camera looks up, so nothing is seen to change.
    gl.uniform1f(this.at("uAhead"), soft(clamp((fall - BANK + LOOK) / LOOK)));
    gl.uniform1f(this.at("uTravel"), CLOUD_DEPTH * clamp(forward / 0.4));
    gl.uniform1f(this.at("uZoom"), Math.pow(WIDE, left * left));
    gl.uniform1f(this.at("uRise"), RISE * left * left);
    gl.uniform1f(this.at("water"), water.strength);
    gl.uniform1f(this.at("clock"), water.clock);
    gl.uniform4fv(this.at("drops"), water.drops);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    this.drawOverlay(turn, fall, n, height, lens);
  }

  /** Pins and the route from Delhi, over the globe. */
  private drawOverlay(turn: number, fall: number, n: V3, height: number, lens: number): void {
    const { overlay, ink } = this;
    const context = overlay.getContext("2d");
    if (!context) return;
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.clearRect(0, 0, overlay.width, overlay.height);
    if (fall >= 0.1) return;
    const width = overlay.clientWidth, tall = overlay.clientHeight, asp = width / tall;
    const T = lens * Math.min(1, 16 / 9 / asp);
    const { f, r, up } = frameAt(n);
    const eye = mul(n, R + height);
    const project = (X: V3) => {
      const v = add(X, eye, -1), z = dot(v, f);
      if (z <= 0 || dot(X, v) >= 0) return null;
      return { x: ((dot(v, r) / (z * T * asp)) * 0.5 + 0.5) * width, y: (0.5 - (dot(v, up) / (z * T)) * 0.5) * tall };
    };
    places.forEach((place, i) => {
      const pin = this.pins[i];
      if (!pin) return;
      const point = project(mul(place, R));
      pin.hidden = turn > 0 || !point;
      if (point) pin.style.transform = `translate(${point.x}px,${point.y}px)`;
    });
    const shown = clamp(turn * 5) * clamp(1 - fall * 10);
    if (shown <= 0) return;
    context.scale(overlay.width / width, overlay.width / width);
    context.globalAlpha = shown;
    context.lineWidth = 2.5;
    context.lineCap = "round";
    context.strokeStyle = ink.route;
    context.beginPath();
    let drawing = false;
    const until = 80 * ease(clamp(turn * 1.4));
    for (let i = 0; i <= until; i++) {
      const point = project(mul(slerp(delhi, target, i / 80), R * (1 + 0.06 * Math.sin((Math.PI * i) / 80))));
      if (!point) drawing = false;
      else if (drawing) context.lineTo(point.x, point.y);
      else {
        context.moveTo(point.x, point.y);
        drawing = true;
      }
    }
    context.stroke();
    const home = project(mul(delhi, R));
    if (!home) return;
    context.fillStyle = ink.label;
    context.beginPath();
    context.arc(home.x, home.y, 4.5, 0, 7);
    context.fill();
    context.font = `600 17px ${ink.font}`;
    context.shadowColor = ink.shadow;
    context.shadowBlur = 6;
    context.fillText("Delhi", home.x + 11, home.y + 6);
    context.shadowBlur = 0;
  }
}
