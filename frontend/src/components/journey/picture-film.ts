import { MotionSteps } from "./motion-steps";
import { createShotProgram } from "./shot-program";

const AHEAD = 10;
const BEHIND = 4;
const DECODES_AT_ONCE = 6;
const ON_CARD = 10;
/** Every film file starts with 8 plain bytes that name its kind. */
const HEADER = 8;

const FRAGMENT = `#version 300 es
precision highp float; out vec4 o; uniform sampler2D f0, f1; uniform vec2 res; uniform vec4 part; uniform float t, grain;
float noise(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
void main(){ vec2 u=part.xy+vec2(gl_FragCoord.x,res.y-gl_FragCoord.y)/res*part.zw;
  o=vec4(mix(texture(f0,u).rgb,texture(f1,u).rgb,smoothstep(.2,.8,t))+(noise(gl_FragCoord.xy)-noise(gl_FragCoord.yx+71.))*grain/255.,1.); }`;

/**
 * With a motion file no two pictures are faded over each other, which doubles every edge while the camera moves. Both are
 * bent towards the moment between them. Where they still differ, something came out from behind something else: one wins.
 */
const MOVING = `#version 300 es
precision highp float; out vec4 o; uniform sampler2D f0, f1, m; uniform vec2 res; uniform vec4 part; uniform float t, scale;
vec2 way(vec2 u){ vec2 s=vec2(textureSize(m,0)); float x=clamp(u.x*.5,.5/s.x,.5-.5/s.x); return (vec2(texture(m,vec2(x,u.y)).r,texture(m,vec2(x+.5,u.y)).r)*255.-128.)/127.*scale; }
vec3 crisp(sampler2D f,vec2 u){ vec2 s=vec2(textureSize(f,0)),p=u*s,c=floor(p-.5)+.5,d=p-c,w0=d*(-.5+d*(1.-.5*d)),w1=1.+d*d*(-2.5+1.5*d),w2=d*(.5+d*(2.-1.5*d)),w3=d*d*(-.5+.5*d),w=w1+w2,q=(c+w2/w)/s,a=(c-1.)/s,b=(c+2.)/s;
  vec3 r=texture(f,vec2(q.x,a.y)).rgb*w.x*w0.y+texture(f,vec2(a.x,q.y)).rgb*w0.x*w.y+texture(f,q).rgb*w.x*w.y+texture(f,vec2(b.x,q.y)).rgb*w3.x*w.y+texture(f,vec2(q.x,b.y)).rgb*w.x*w3.y;
  return clamp(r/(w.x*w0.y+w0.x*w.y+w.x*w.y+w3.x*w.y+w.x*w3.y),0.,1.); }
void main(){ vec2 u=part.xy+vec2(gl_FragCoord.x,res.y-gl_FragCoord.y)/res*part.zw;
  if(t==0.){ o=vec4(crisp(f0,u),1.); return; }
  vec2 g=way(u-t*way(u)); g=way(u-t*g);
  vec3 a=crisp(f0,u-t*g),b=crisp(f1,u+(1.-t)*g),d=abs(a-b); float k=clamp((max(d.r,max(d.g,d.b))-.08)/.17,0.,1.);
  o=vec4(mix(a,b,mix(t,smoothstep(.42,.58,t),k)),1.); }`;

/** The file lists its own pictures: 8 bytes of name, how many, their sizes, then the pictures in scroll order. */
export type PictureFile = {
  src: string;
  name: string;
  /** How each picture moves into the next, for a crisp film while the camera flies. */
  motion?: string;
  /** Only for older films that do not list their pictures: the sizes, and the first picture, which is a file of its own. */
  unlisted?: { first: string; sizes: readonly number[] };
};

/** Which part of the picture fills the window, all 0 to 1. */
export type Framing = { left: number; top: number; width: number; height: number };

/** A film kept as separate pictures and shown by position, not by time. Uses texture units 0 to 2. */
export class PictureFilm {
  private readonly program: WebGLProgram;
  private readonly at: Record<"res" | "part" | "t", WebGLUniformLocation | null>;
  private readonly moving: { program: WebGLProgram; at: Record<"res" | "part" | "t" | "scale", WebGLUniformLocation | null>; steps: MotionSteps } | null = null;
  private readonly blobs: Blob[] = [];
  private readonly decoded = new Map<number, ImageBitmap>();
  private readonly decoding = new Set<number>();
  private readonly onCard = new Map<number, WebGLTexture>();
  private asked = false;
  private heading = 1;
  private movedAt = 0;
  private askedAt = 0;
  /** How many pictures there are; 0 until the file has said so. */
  count = 0;
  /** The picture on screen now, with a fraction between two of them. */
  picture = 0;
  /** Width over height, from the first picture that was opened. */
  aspect = 16 / 9;

  constructor(
    private readonly gl: WebGL2RenderingContext,
    private readonly file: PictureFile,
    private readonly signal: AbortSignal,
    /** Something new can be drawn. */
    private readonly onChange: () => void,
    private readonly onFail: (reason: string) => void,
    /** Fine noise over the picture, in shades out of 255. */
    grain = 0,
  ) {
    this.program = createShotProgram(gl, FRAGMENT);
    const at = (name: string) => gl.getUniformLocation(this.program, name);
    this.at = { res: at("res"), part: at("part"), t: at("t") };
    gl.uniform1i(at("f0"), 0);
    gl.uniform1i(at("f1"), 1);
    gl.uniform1f(at("grain"), grain);
    if (file.motion) {
      const program = createShotProgram(gl, MOVING), of = (name: string) => gl.getUniformLocation(program, name);
      ["f0", "f1", "m"].forEach((name, unit) => gl.uniform1i(of(name), unit));
      this.moving = { program, at: { res: of("res"), part: of("part"), t: of("t"), scale: of("scale") }, steps: new MotionSteps(gl, file.motion, signal, onChange) };
    }
  }

  /** Starts the download, once. */
  ask(): void {
    if (this.asked) return;
    this.asked = true;
    this.askedAt = performance.now();
    this.moving?.steps.ask();
    this.stream().catch((error: unknown) => this.fail(error instanceof Error ? error.message : "film unavailable"));
  }

  get started(): boolean {
    return this.has(0) || this.onCard.size > 0 || this.has(Math.round(this.picture)); // a flight may begin in the middle
  }

  /** How far the download has come. Pictures arrive in order. */
  get progress() {
    return {
      loaded: this.blobs.length, count: this.count, picture: this.picture, started: this.started,
      seconds: this.asked ? (performance.now() - this.askedAt) / 1000 : 0,
    };
  }

  /** The visitor is moving, so the film may rest between two pictures. */
  moved(): void {
    this.movedAt = performance.now();
  }

  dispose(): void {
    this.decoded.forEach((bitmap) => bitmap.close());
    this.decoded.clear();
    this.onCard.forEach((texture) => this.gl.deleteTexture(texture));
    this.onCard.clear();
    this.gl.deleteProgram(this.program);
    this.moving?.steps.dispose();
    if (this.moving) this.gl.deleteProgram(this.moving.program);
  }

  /** Goes towards a position, 0 to 1. A `dt` of 0 goes there at once. */
  seek(position: number, still: boolean, dt: number): void {
    const wanted = position * Math.max(0, this.count - 1);
    // At rest the camera settles on a whole picture, which is sharper than a mix of two.
    const goal = performance.now() - this.movedAt > 160 && still ? Math.round(wanted) : wanted;
    const before = this.picture;
    this.picture += (goal - this.picture) * (dt ? 1 - Math.exp(-dt * 26) : 1);
    if (Math.abs(this.picture - goal) < 0.004) this.picture = goal;
    if (this.picture !== before) this.heading = this.picture > before ? 1 : -1;
    if (this.asked) this.prefetch();
  }

  draw(part: Framing): void {
    const { gl } = this;
    let a = Math.floor(this.picture), b = Math.min(this.count - 1, a + 1), t = this.picture - a;
    if (t === 0) b = a;
    if (!this.has(a) || !this.has(b)) {
      // Not decoded yet: hold the closest picture. The right one follows as soon as it arrives.
      const closest = this.closest(Math.round(this.picture));
      if (closest === null) return;
      a = b = closest;
      t = 0;
    }
    const { moving } = this, step = moving && t > 0 ? moving.steps.at(a) : null;
    // Between two pictures the way from one to the other must be known. At rest on one picture it is not needed.
    const bent = moving && (t === 0 || step) ? moving : null, at = bent?.at ?? this.at;
    gl.useProgram(bent?.program ?? this.program);
    this.bind(0, a);
    this.bind(1, b);
    if (bent && step) {
      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, step.texture);
      gl.uniform1f(bent.at.scale, step.scale);
    }
    gl.uniform2f(at.res, gl.drawingBufferWidth, gl.drawingBufferHeight);
    gl.uniform4f(at.part, part.left, part.top, part.width, part.height);
    gl.uniform1f(at.t, t);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  private fail(reason: string): void {
    if (!this.signal.aborted) this.onFail(reason);
  }

  private async stream(): Promise<void> {
    const { src, name, unlisted } = this.file;
    let sizes: readonly number[] | null = null;
    if (unlisted) {
      const first = await fetch(unlisted.first, { signal: this.signal });
      if (!first.ok) throw new Error("first picture missing");
      const blob = await first.blob();
      sizes = [blob.size, ...unlisted.sizes];
      this.blobs.push(blob);
      this.count = sizes.length;
      this.onChange();
    }
    const response = await fetch(src, { signal: this.signal });
    const reader = response.ok ? response.body?.getReader() : undefined;
    if (!reader) throw new Error("film missing");
    let bytes = new Uint8Array(0), parts: Uint8Array<ArrayBuffer>[] = [], held = 0, named = false;
    const join = async () => {
      bytes = new Uint8Array(await new Blob(parts).arrayBuffer());
      parts = [bytes];
    };
    const drop = (length: number) => {
      bytes = bytes.slice(length);
      parts = [bytes];
      held = bytes.byteLength;
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done || this.signal.aborted) break;
      parts.push(value);
      held += value.byteLength;
      if (!named) {
        if (held < HEADER) continue;
        await join();
        // Some names end in a zero byte.
        if (new TextDecoder().decode(bytes.subarray(0, HEADER)).replace(/\0+$/, "") !== name) throw new Error("not a film");
        drop(HEADER);
        named = true;
      }
      if (!sizes) {
        if (held < 4) continue;
        await join();
        const head = new DataView(bytes.buffer), count = head.getUint32(0, true);
        if (held < 4 + 4 * count) continue;
        sizes = Array.from({ length: count }, (_, i) => head.getUint32(4 + 4 * i, true));
        this.count = count;
        drop(4 + 4 * count);
      }
      let size = sizes[this.blobs.length];
      if (size === undefined || held < size) continue;
      await join();
      while (size !== undefined && bytes.byteLength >= size) {
        this.blobs.push(new Blob([bytes.slice(0, size)], { type: "image/avif" }));
        bytes = bytes.slice(size);
        size = sizes[this.blobs.length];
      }
      drop(0);
      this.onChange();
    }
    if (!this.signal.aborted && (!sizes || this.blobs.length < sizes.length)) throw new Error(`film ended after ${this.blobs.length} pictures`);
  }

  /** Decodes the pictures around the camera, upcoming ones first, and drops the rest. */
  private prefetch(): void {
    const centre = Math.round(this.picture), wanted: number[] = [];
    this.moving?.steps.prefetch(centre);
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
      if (this.signal.aborted) return bitmap.close();
      this.aspect = bitmap.width / bitmap.height;
      this.decoded.set(index, bitmap);
    } catch (error) {
      this.fail(error instanceof Error ? error.message : "picture failed");
    } finally {
      this.decoding.delete(index);
      this.onChange();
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
}
