import { ASIA, LAKE, PLACES } from "./stops";
import { GLOBE_FRAGMENT } from "./globe-shader";
import { createShotProgram } from "./shot-program";
import type { FilmCut } from "./shot-film";

const R = 6371;
const D2R = Math.PI / 180;
const H_GLOBE = 8 * R;
/** Half-height of the view, as a tangent. The film's own lens is the wide one, and the descent must end on it. */
const LENS_FILM = 720 / 1668;
/** A long lens at the start: the Earth fills the screen, only its curve shows in the corners, and Dubai to Japan fit. */
const LENS_GLOBE = 0.0585;
/** The idle globe sways around its home, so there is always somewhere to fly to in view. */
const SWAY = 7;

/** Shares of the fall: down to the cloud tops, down into the closed bank, then the camera looks ahead. */
const TOPS = 0.36;
export const BANK = 0.46;
export const LOOK = 0.045;
export const CLOUD_DEPTH = 3.75;
/** The globe settles when the pointer comes this close to a pin, in pixels, so the pin can be clicked. */
const REACH = 180;

export const LAYERS = [0, 0.62, 0.9, 1.35, 1.9, 2.6, 3.5, 4.6];
const DELHI = { lat: 28.61, lon: 77.21 };

/** The map of the Earth. `earth-5k` is the large one made smaller for phones; `earth` has other colours and is only for old machines. */
export const earthFile = (gl: WebGL2RenderingContext) => {
  const most = gl.getParameter(gl.MAX_TEXTURE_SIZE);
  if (most >= 5120 && Math.min(innerWidth, innerHeight) <= 500) return "earth-5k.webp";
  return most >= 8192 ? "earth-8k.webp" : "earth.webp";
};

export type V3 = [number, number, number];
export const nrm = (a: V3): V3 => {
  const l = Math.hypot(...a);
  return [a[0] / l, a[1] / l, a[2] / l];
};
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: V3, b: V3): V3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
export const add = (a: V3, b: V3, k = 1): V3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
export const mul = (a: V3, k: number): V3 => [a[0] * k, a[1] * k, a[2] * k];
export const nAt = (lat: number, lon: number): V3 => {
  const la = lat * D2R,
    lo = lon * D2R;
  return [Math.cos(la) * Math.cos(lo), Math.sin(la), -Math.cos(la) * Math.sin(lo)];
};
export function frameAt(n: V3) {
  const north = nrm(add([0, 1, 0], n, -n[1]));
  const east = cross(north, n);
  const up = north;
  const f = mul(n, -1) as V3;
  const r = cross(f, up);
  return { north, east, up, f, r };
}
export function slerp(a: V3, b: V3, t: number): V3 {
  const c = Math.max(-1, Math.min(1, dot(a, b)));
  const om = Math.acos(c);
  if (om < 1e-6) return b;
  const s = Math.sin(om);
  return nrm(add(mul(a, Math.sin((1 - t) * om) / s), b, Math.sin(t * om) / s));
}
export const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));

/** From the plane window: one Earth radius up, a little south of the place, looking at it, so the curve of the Earth shows. */
const LEAN_HEIGHT = R;
const LEAN_LENS = 0.7;
const LEAN_SOUTH = 20 * D2R;
/** The place sits a little above the middle of the screen, as the window does. In half screen heights. */
const LEAN_UP = 0.06;
/** It comes this share closer while it turns, before the fall begins. */
const LEAN_CLOSER = 0.38;
/** The camera straightens over the turn and this much of the fall. */
const LEAN_UNTIL = 0.2;

type Orbit = { lat: number; lon: number };
type Camera = { n: V3; h: number };

function project(
  X: V3,
  cam: Camera,
  fr: ReturnType<typeof frameAt>,
  T: number,
  asp: number,
  width: number,
  height: number,
) {
  const C = mul(cam.n, R + cam.h);
  const v = add(X, C, -1);
  const z = dot(v, fr.f);
  if (z <= 0) return null;
  const front = dot(nrm(X), add(C, X, -1)) > 0;
  const sx = dot(v, fr.r) / (z * T * asp),
    sy = dot(v, fr.up) / (z * T);
  return { x: (sx * 0.5 + 0.5) * width, y: (0.5 - sy * 0.5) * height, front };
}

export const soft = (t: number) => t * t * (3 - 2 * t);

/** Log altitude keeps apparent ground speed even. It ends inside the closed bank of cloud. */
export function altitude(q: number) {
  if (q < TOPS) return H_GLOBE * Math.pow(260 / H_GLOBE, q / TOPS);
  return 260 * Math.pow(1.25 / 260, clamp((q - TOPS) / (BANK - TOPS)));
}

/** The lens opens at an even rate while the camera falls, so the ground keeps coming at one speed. */
export function lens(q: number) {
  return LENS_GLOBE * Math.pow(LENS_FILM / LENS_GLOBE, clamp(q / TOPS));
}

export class GlobeScene {
  private readonly orbit: Orbit;
  private sway = 1;
  private readonly velocity: Orbit = { lat: 0, lon: 0 };
  private dragging: number | null = null;
  private pointer: { x: number; y: number } | null = null;
  private words: { size: string; boxes: DOMRect[] } = { size: "", boxes: [] };
  private readonly spots: ({ x: number; y: number } | null)[] = [];
  private calm = 0;
  private lastInput = performance.now();
  private readonly uniforms = new Map<string, WebGLUniformLocation | null>();
  private readonly abort = new AbortController();
  private readonly program: WebGLProgram;
  private readonly routeColor: string;
  private readonly labelColor: string;
  private readonly labelShadow: string;
  private readonly labelFont: string;
  private readonly aerialTexture: WebGLTexture;
  private target: V3;
  private targetFrame: ReturnType<typeof frameAt>;
  private readonly positions: V3[];
  private leaning = false;
  /** How fast the leaning globe turns to a place it was asked to show, 0 to 1. */
  private pace = 1;

  constructor(
    private readonly gl: WebGL2RenderingContext,
    private readonly overlay: HTMLCanvasElement,
    private readonly pins: HTMLElement[],
    /** `GLOBE_OVERLAY_FRAGMENT` draws only the globe and clouds, to go over another scene. */
    fragment = GLOBE_FRAGMENT,
    /** Where the camera comes down. */
    target: Orbit = LAKE,
    /** One for each pin, in the same order. */
    places: readonly Orbit[] = PLACES,
    /** What the globe shows before the flight. The first still must show the same. */
    private home: Orbit = ASIA,
  ) {
    this.orbit = { ...home };
    this.target = nAt(target.lat, target.lon);
    this.targetFrame = frameAt(this.target);
    this.positions = places.map((place) => nAt(place.lat, place.lon));
    const style = getComputedStyle(overlay);
    this.routeColor = style.getPropertyValue("--jr-track");
    this.labelColor = style.getPropertyValue("--jr-paper");
    this.labelShadow = style.getPropertyValue("--jr-label-shadow");
    this.labelFont = style.fontFamily;
    this.program = createShotProgram(gl, fragment);
    this.aerialTexture = gl.createTexture();
  }

  private at(name: string) {
    if (!this.uniforms.has(name)) this.uniforms.set(name, this.gl.getUniformLocation(this.program, name));
    return this.uniforms.get(name) ?? null;
  }

  /** Without an aerial picture only the globe and the clouds are loaded, for use as an overlay. */
  async load(aerial?: string, cut?: FilmCut) {
    const gl = this.gl;
    gl.useProgram(this.program);
    const base = "/journey/globe/";
    const files: Record<string, string> = {
      tEarth: base + earthFile(gl),
      tClouds: base + "clouds.webp",
    };
    if (aerial && cut) {
      Object.assign(files, { tAerial: aerial, tWide: base + "l1.webp", tDepth: base + "lake-depth.bin" });
      gl.uniform2f(this.at("uCut"), cut.left, cut.width);
    }
    await Promise.all(
      Object.entries(files).map(async ([name, url], i) => {
        const response = await fetch(url, { signal: this.abort.signal });
        if (!response.ok) throw new Error("Missing " + url);
        const data =
          name === "tDepth"
            ? new Uint8Array(await response.arrayBuffer())
            : await createImageBitmap(await response.blob(), {
                colorSpaceConversion: "none",
                premultiplyAlpha: "none",
              });
        if (this.abort.signal.aborted) {
          if (data instanceof ImageBitmap) data.close();
          return;
        }
        // Units 0 through 7 belong to the film.
        gl.activeTexture(gl.TEXTURE8 + i);
        gl.bindTexture(gl.TEXTURE_2D, name === "tAerial" ? this.aerialTexture : gl.createTexture());
        if (data instanceof Uint8Array) {
          if (data.length !== 1280 * 720) throw new Error("Invalid opening depth field");
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, 1280, 720, 0, gl.RED, gl.UNSIGNED_BYTE, data);
        } else {
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, data);
          data.close();
        }
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, i < 2 ? gl.REPEAT : gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.uniform1i(this.at(name), 8 + i);
      }),
    );
    return this.aerialTexture;
  }
  dispose() {
    this.abort.abort();
    this.gl.deleteProgram(this.program);
  }

  /** The camera will come down here from now on. */
  aim({ lat, lon }: Orbit) {
    this.target = nAt(lat, lon);
    this.targetFrame = frameAt(this.target);
  }

  /** What the globe will show when the camera comes back up. Call it only while the camera is down. */
  settle({ lat, lon }: Orbit) {
    this.home = { lat, lon };
    this.orbit.lat = lat;
    this.orbit.lon = lon;
  }

  /** For the plane window: the Earth from the side, without pins and route. */
  lean() {
    this.leaning = true;
  }

  /** Turns the leaning globe to a place, while it waits. */
  look({ lat, lon }: Orbit) {
    if (lat === this.home.lat && lon === this.home.lon) return;
    this.home = { lat, lon };
    this.pace = 0;
  }

  /** The leaning camera: the same place in the middle, seen from the south, until the fall has straightened it. */
  private leaned(n: V3, turn: number, q: number) {
    const k = 1 - ease(clamp((turn * 0.6 + (q / LEAN_UNTIL) * 0.4)));
    const { north } = frameAt(n), angle = LEAN_SOUTH * k;
    const from = nrm(add(mul(n, Math.cos(angle)), north, -Math.sin(angle)));
    const down = Math.min(1, q / TOPS);
    const h = q < TOPS ? LEAN_HEIGHT * Math.pow(260 / LEAN_HEIGHT, down) * (1 - LEAN_CLOSER * ease(turn) * (1 - down)) : altitude(q), T = LEAN_LENS * Math.pow(LENS_FILM / LEAN_LENS, down);
    const camera = mul(from, R + h);
    const straight = nrm(add(mul(n, R), camera, -1)), r = nrm(cross(straight, frameAt(from).north)), up = cross(r, straight);
    const f = nrm(add(straight, up, -LEAN_UP * T * k));
    return { cam: { n: from, h }, fr: { ...frameAt(from), f, r, up: cross(r, f) }, T, k };
  }

  /** How far the globe has to turn to the target, in degrees. */
  away(): number {
    return Math.acos(clamp(dot(nAt(this.orbit.lat, this.orbit.lon), this.target), -1)) / D2R;
  }

  bindDrag(canvas: HTMLCanvasElement, canTurn: () => boolean) {
    const options = { signal: this.abort.signal };
    canvas.addEventListener(
      "pointerdown",
      (event) => {
        if (!canTurn() || !event.isPrimary) return;
        this.dragging = event.pointerId;
        this.velocity.lat = this.velocity.lon = 0;
        canvas.setPointerCapture(event.pointerId);
      },
      options,
    );
    canvas.addEventListener(
      "pointermove",
      (event) => {
        this.pointer = { x: event.offsetX, y: event.offsetY };
        if (this.dragging !== event.pointerId || !canTurn()) return;
        // The ground under the pointer stays under the pointer.
        const wide = Math.min(1, 16 / 9 / (canvas.clientWidth / canvas.clientHeight));
        const scale = (2 * LENS_GLOBE * wide * H_GLOBE) / R / D2R / canvas.clientHeight;
        this.velocity.lon = -event.movementX * scale;
        this.velocity.lat = event.movementY * scale;
        this.orbit.lon += this.velocity.lon;
        this.orbit.lat = clamp(this.orbit.lat + this.velocity.lat, -55, 70);
      },
      options,
    );
    canvas.addEventListener("pointerleave", () => { this.pointer = null; }, options);
    canvas.addEventListener(
      "lostpointercapture",
      () => {
        this.dragging = null;
        this.lastInput = performance.now();
      },
      options,
    );
  }

  /** Where the headline and the list are written. A pin that would land on them steps aside; the list names its place anyway. */
  private wordsOver(width: number, height: number): DOMRect[] {
    const size = `${width}x${height}`;
    if (this.words.size !== size) {
      const stage = this.pins[0]?.parentElement?.parentElement;
      const corner = stage?.getBoundingClientRect();
      const boxes = Array.from(stage?.querySelectorAll("[data-gone] h1, [data-gone] p, [data-gone] li") ?? [], (el) => el.getBoundingClientRect());
      this.words = { size, boxes: corner ? boxes.map((box) => new DOMRect(box.x - corner.x, box.y - corner.y, box.width, box.height)) : [] };
    }
    return this.words.boxes;
  }

  draw(turn: number, q: number, dt: number) {
    const { overlay: ov, gl, orbit: view } = this;
    const width = ov.clientWidth,
      height = ov.clientHeight;
    if (!width || !height) return;
    const w = gl.drawingBufferWidth,
      h = gl.drawingBufferHeight;
    if (ov.width !== w || ov.height !== h) {
      ov.width = w;
      ov.height = h;
    }
    if (turn > 0) {
      this.velocity.lon = this.velocity.lat = 0;
      this.lastInput = performance.now();
    } else if (this.leaning) {
      this.pace += (1 - this.pace) * (1 - Math.exp(-dt * 2.6));
      const n = slerp(nAt(view.lat, view.lon), nAt(this.home.lat, this.home.lon), 1 - Math.exp(-dt * 2.8 * this.pace));
      view.lat = Math.asin(clamp(n[1], -1)) / D2R;
      view.lon = Math.atan2(-n[2], n[0]) / D2R;
    } else if (this.dragging === null) {
      const at = this.pointer;
      const near =
        this.pins.some((pin) => pin.matches(":hover, :focus-visible")) ||
        (at !== null && this.spots.some((spot) => spot !== null && Math.hypot(spot.x - at.x, spot.y - at.y) < REACH));
      this.calm += ((near ? 1 : 0) - this.calm) * Math.min(1, dt * 7);
      const damping = Math.pow(0.93, dt * 60);
      view.lon += (this.velocity.lon * (1 - damping)) / 0.07;
      view.lat = clamp(view.lat + (this.velocity.lat * (1 - damping)) / 0.07, -55, 70);
      this.velocity.lon *= damping;
      this.velocity.lat *= damping;
      if (performance.now() - this.lastInput > 2500) {
        const off = ((((view.lon - this.home.lon + 180) % 360) + 360) % 360) - 180;
        const wanted = off > SWAY ? -1 : off < -SWAY ? 1 : Math.sign(this.sway) || 1;
        this.sway += (wanted - this.sway) * Math.min(1, dt * 0.8);
        view.lon += dt * 0.9 * this.sway * (1 - this.calm);
      }
    }
    gl.useProgram(this.program);
    const n = slerp(nAt(view.lat, view.lon), this.target, ease(turn));
    const lean = this.leaning ? this.leaned(n, turn, q) : null;
    const cam = lean?.cam ?? { n, h: altitude(q) };
    const fr = lean?.fr ?? frameAt(n);
    const asp = w / h;
    const Tbase = lean?.T ?? lens(q);
    gl.viewport(0, 0, w, h);
    gl.uniform2f(this.at("uRes"), w, h);
    gl.uniform1f(this.at("uAspect"), asp);
    gl.uniform1f(this.at("uT"), Tbase);
    gl.uniform1f(this.at("uH"), cam.h);
    // Both views are closed cloud while the camera looks up, so nothing is seen to change.
    gl.uniform1f(this.at("uAhead"), soft(clamp((q - BANK + LOOK) / LOOK)));
    gl.uniform1f(this.at("uTravel"), CLOUD_DEPTH * clamp((q - BANK) / (1 - BANK) / 0.4));
    const remaining = clamp((1 - q) / 0.46);
    gl.uniform1f(this.at("uRetreat"), 0.21 * remaining * remaining);
    gl.uniform3fv(this.at("uF"), fr.f);
    gl.uniform3fv(this.at("uU"), fr.up);
    gl.uniform3fv(this.at("uN"), cam.n);
    gl.uniform1f(this.at("uSpace"), lean ? soft(clamp(lean.k * 1.5)) : 0);
    gl.uniform3fv(this.at("uR"), fr.r);
    gl.uniform3fv(this.at("uEP"), this.targetFrame.east);
    gl.uniform3fv(this.at("uNorthP"), this.targetFrame.north);
    gl.uniform1fv(this.at("uAlt"), LAYERS);
    gl.uniform1f(this.at("uDeck"), ease(clamp(Math.log(3600 / cam.h) / Math.log(3600 / 560))));
    gl.uniform3fv(this.at("uSun"), nrm(add(cam.n, add(fr.up, fr.r, -0.4), 0.55)));
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    const octx = ov.getContext("2d")!;
    const T = Tbase * Math.min(1, 16 / 9 / asp);
    octx.setTransform(1, 0, 0, 1, 0, 0);
    octx.clearRect(0, 0, w, h);
    if (q >= 0.1 || this.leaning) return;
    const words = this.wordsOver(width, height);
    this.positions.forEach((pos, i) => {
      const el = this.pins[i];
      if (!el) return;
      const point = project(mul(pos, R), cam, fr, T, asp, width, height);
      this.spots[i] = point?.front ? { x: point.x, y: point.y } : null;
      const covers = !!point && words.some((box) => point.x + 130 > box.left && point.x - 14 < box.right && point.y + 17 > box.top && point.y - 17 < box.bottom);
      el.hidden = turn > 0 || !point?.front || covers;
      if (point?.front) el.style.transform = "translate(" + point.x + "px," + point.y + "px)";
    });
    const routeA = clamp(turn * 5) * clamp(1 - q * 10);
    if (routeA > 0) {
      const k = ov.width / width;
      octx.scale(k, k);
      const a = nAt(DELHI.lat, DELHI.lon),
        b = this.target;
      const prog = ease(clamp(turn * 1.4));
      octx.lineWidth = 2.5;
      octx.lineCap = "round";
      octx.globalAlpha = routeA;
      octx.strokeStyle = this.routeColor;
      octx.beginPath();
      let started = false;
      for (let i = 0; i <= 80 * prog; i++) {
        const t = i / 80;
        const pt = mul(slerp(a, b, t), R * (1 + 0.06 * Math.sin(Math.PI * t)));
        const s = project(pt, cam, fr, T, asp, width, height);
        if (!s?.front) {
          started = false;
          continue;
        }
        if (!started) {
          octx.moveTo(s.x, s.y);
          started = true;
        } else octx.lineTo(s.x, s.y);
      }
      octx.stroke();
      const sd = project(mul(a, R), cam, fr, T, asp, width, height);
      if (sd && sd.front) {
        octx.fillStyle = this.labelColor;
        octx.beginPath();
        octx.arc(sd.x, sd.y, 4.5, 0, 7);
        octx.fill();
        octx.font = `600 17px ${this.labelFont}`;
        octx.shadowColor = this.labelShadow;
        octx.shadowBlur = 6;
        octx.fillText("Delhi", sd.x + 11, sd.y + 6);
        octx.shadowBlur = 0;
      }
    }
  }
}
