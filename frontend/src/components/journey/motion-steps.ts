const NAME = "TWMOVE01";
const KEEP = 14;

/** Where every part of a picture goes on its way to the next one. `scale` is the largest move, as a part of the picture. */
export type MotionStep = { scale: number; blob: Blob };

/**
 * Reads the file that `move.py` writes: 8 bytes of name, how many steps, a size and a scale for each, then one small grey
 * picture per step. Its left half holds the moves across, its right half the moves down; middle grey is no move.
 */
export function readSteps(bytes: ArrayBuffer): MotionStep[] {
  const head = new DataView(bytes);
  if (bytes.byteLength < 12 || new TextDecoder().decode(new Uint8Array(bytes, 0, 8)) !== NAME) throw new Error("not a motion file");
  const count = head.getUint32(8, true);
  let at = 12 + 8 * count;
  if (bytes.byteLength < at) throw new Error("motion file cut off");
  const steps = Array.from({ length: count }, (_, i) => {
    const size = head.getUint32(12 + 8 * i, true), scale = head.getFloat32(16 + 8 * i, true);
    const blob = new Blob([new Uint8Array(bytes, at, Math.max(0, Math.min(size, bytes.byteLength - at)))], { type: "image/avif" });
    at += size;
    return { scale, blob };
  });
  if (at !== bytes.byteLength) throw new Error("motion file cut off");
  return steps;
}

/** The steps close to the camera, ready on the graphics card. Without them the film still plays, only less crisp. */
export class MotionSteps {
  private steps: MotionStep[] = [];
  private readonly ready = new Map<number, WebGLTexture>();
  private readonly busy = new Set<number>();
  private asked = false;

  constructor(private readonly gl: WebGL2RenderingContext, private readonly src: string, private readonly signal: AbortSignal, private readonly onChange: () => void) {}

  ask(): void {
    if (this.asked) return;
    this.asked = true;
    this.read().catch((error: unknown) => {
      if (!this.signal.aborted) console.warn("film plays without its motion file:", error);
    });
  }

  at(index: number): { texture: WebGLTexture; scale: number } | null {
    const texture = this.ready.get(index), step = this.steps[index];
    return texture && step ? { texture, scale: step.scale } : null;
  }

  prefetch(centre: number): void {
    for (let i = centre - KEEP; i <= centre + KEEP; i++) if (this.steps[i] && !this.ready.has(i) && !this.busy.has(i)) void this.open(i);
    for (const [index, texture] of this.ready) {
      if (Math.abs(index - centre) <= KEEP + 6) continue;
      this.gl.deleteTexture(texture);
      this.ready.delete(index);
    }
  }

  dispose(): void {
    this.ready.forEach((texture) => this.gl.deleteTexture(texture));
    this.ready.clear();
    this.steps = [];
  }

  private async read(): Promise<void> {
    const response = await fetch(this.src, { signal: this.signal });
    if (!response.ok) throw new Error(`motion file missing (${response.status})`);
    this.steps = readSteps(await response.arrayBuffer());
    this.onChange();
  }

  private async open(index: number): Promise<void> {
    const step = this.steps[index];
    if (!step) return;
    this.busy.add(index);
    try {
      const bitmap = await createImageBitmap(step.blob, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
      const { gl } = this, texture = this.signal.aborted ? null : gl.createTexture();
      if (texture) {
        gl.activeTexture(gl.TEXTURE2);
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
        for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        this.ready.set(index, texture);
        this.onChange();
      }
      bitmap.close();
    } catch (error) {
      if (!this.signal.aborted) console.warn("motion step", index, error);
      delete this.steps[index]; // never asked for again
    } finally {
      this.busy.delete(index);
    }
  }
}
