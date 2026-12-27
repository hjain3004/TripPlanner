import type { Framing } from "../picture-film";
import { createShotProgram } from "../shot-program";
import type { Look, Turn } from "./look";

/** Every direction round the camera, picked from one wide picture (degrees across and up, like a map). Turned to nothing, it is the film's own view. */
const FRAGMENT = `#version 300 es
precision highp float; out vec4 o; uniform sampler2D wide; uniform vec2 res, slope, head; uniform vec4 part; uniform vec3 edge; uniform float shown;
void main(){ vec2 u=part.xy+vec2(gl_FragCoord.x,res.y-gl_FragCoord.y)/res*part.zw, p=vec2(u.x*2.-1.,1.-u.y*2.)*slope;
  float c=cos(head.y), s=sin(head.y), y=p.y*c+s, z=c-p.y*s; vec2 a=vec2(cos(head.x),sin(head.x)), g=vec2(p.x*a.x+z*a.y,z*a.x-p.x*a.y);
  float lon=atan(g.x,g.y), lat=atan(y,length(g)); o=vec4(texture(wide,vec2(.5+lon/(2.*edge.x),(edge.z-lat)/(edge.z-edge.y))).rgb,shown); }`;
const NAMES = ["res", "slope", "head", "part", "edge", "shown"] as const;
const RADIANS = Math.PI / 180;
/** Texture units 0 and 1 belong to the film. */
const UNIT = 2;
/** The picture goes to the graphics card in bands of this many rows, one per frame, so that the flight does not stutter. */
const BAND = 512;
/** Wider than this many windows shows no more detail at any lens in use. */
const WINDOWS = 3.6;
const nextFrame = () => new Promise((resolve) => requestAnimationFrame(resolve));

/** The wide picture of one stop on the graphics card. Only one is held at a time. */
export class WidePicture {
  private readonly program: WebGLProgram;
  private readonly at: Record<(typeof NAMES)[number], WebGLUniformLocation | null>;
  private texture: WebGLTexture | null = null;
  private src = "";
  private asked: AbortController | null = null;

  constructor(private readonly gl: WebGL2RenderingContext, private readonly onChange: () => void) {
    this.program = createShotProgram(gl, FRAGMENT);
    this.at = Object.fromEntries(NAMES.map((name) => [name, gl.getUniformLocation(this.program, name)])) as typeof this.at;
    gl.uniform1i(gl.getUniformLocation(this.program, "wide"), UNIT);
  }

  has(src: string): boolean { return this.texture !== null && this.src === src; }

  /** Loads the picture of a stop and lets go of the one before. Without it the film still works, so a failure only means that there is nothing to drag. */
  hold(src: string): void {
    if (src === this.src) return;
    this.drop();
    this.src = src;
    if (!src) return;
    const asked = this.asked = new AbortController();
    this.load(src, asked.signal).catch((error: unknown) => {
      if (!asked.signal.aborted) console.warn(`[journey] day: no looking around here (${error instanceof Error ? error.message : "picture unavailable"})`);
    });
  }

  draw(look: Look, turn: Turn, aspect: number, part: Framing, shown: number): void {
    const { gl, at } = this, slope = 18 / look.lens;
    gl.useProgram(this.program);
    gl.activeTexture(gl.TEXTURE0 + UNIT);
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.uniform2f(at.res, gl.drawingBufferWidth, gl.drawingBufferHeight);
    gl.uniform2f(at.slope, slope, slope / aspect);
    gl.uniform2f(at.head, turn.yaw * RADIANS, (look.pitch + turn.pitch) * RADIANS);
    gl.uniform4f(at.part, part.left, part.top, part.width, part.height);
    gl.uniform3f(at.edge, look.sides * RADIANS, look.down * RADIANS, look.up * RADIANS);
    gl.uniform1f(at.shown, shown);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.disable(gl.BLEND);
  }

  drop(): void {
    this.asked?.abort();
    this.asked = null;
    this.gl.deleteTexture(this.texture);
    this.texture = null;
    this.src = "";
  }

  dispose(): void {
    this.drop();
    this.gl.deleteProgram(this.program);
  }

  private async load(src: string, signal: AbortSignal): Promise<void> {
    const { gl } = this, response = await fetch(src, { signal });
    if (!response.ok) throw new Error(`picture missing: ${response.status}`);
    let bitmap = await createImageBitmap(await response.blob());
    const most = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE) as number, Math.round(gl.drawingBufferWidth * WINDOWS));
    if (Math.max(bitmap.width, bitmap.height) > most) {
      const share = most / Math.max(bitmap.width, bitmap.height), full = bitmap;
      bitmap = await createImageBitmap(full, { resizeWidth: Math.floor(full.width * share), resizeHeight: Math.floor(full.height * share), resizeQuality: "high" });
      full.close();
    }
    if (signal.aborted) return bitmap.close();
    const { width, height } = bitmap, texture = gl.createTexture();
    const bind = () => { gl.activeTexture(gl.TEXTURE0 + UNIT); gl.bindTexture(gl.TEXTURE_2D, texture); };
    bind();
    gl.texStorage2D(gl.TEXTURE_2D, 1 + Math.floor(Math.log2(Math.max(width, height))), gl.RGBA8, width, height);
    for (let top = 0; top < height; top += BAND) {
      const band = await createImageBitmap(bitmap, 0, top, width, Math.min(BAND, height - top));
      await nextFrame();
      if (signal.aborted) { band.close(); bitmap.close(); gl.deleteTexture(texture); return; }
      bind();
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, top, gl.RGBA, gl.UNSIGNED_BYTE, band);
      band.close();
    }
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    bitmap.close();
    this.texture = texture;
    this.onChange();
  }
}
