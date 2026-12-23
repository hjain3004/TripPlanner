import * as THREE from "three";
import { SparkRenderer, SplatMesh } from "@sparkjsdev/spark";
import { addLife, createLifeUniforms, type LifeUniforms } from "./splat-life";
import type { SplatStopConfig } from "./stops";

/** Ease with zero speed and zero acceleration at both ends. */
const ease = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

const PIXEL_RATIOS = [2, 1.5, 1];
/** Below 50 fps, draw fewer pixels. Below 24 fps at the lowest setting, give up and show the still. */
const SLOW_FRAME_MS = 20;
const HOPELESS_FRAME_MS = 42;
/** So slow that drawing fewer pixels cannot help. */
const STUCK_FRAME_MS = 150;
const SPEED_WINDOW_MS = 1500;

export type SplatSceneEvents = {
  /** The first sorted frame is on the canvas and matches the still. */
  onReady: () => void;
  /** Loading failed, the context was lost, or the device cannot keep up. */
  onFail: (reason: string) => void;
};

/**
 * Draws one splat stop. At progress 0 the view is identical to the still, so swapping the still
 * for the canvas is invisible; scroll progress then moves the camera along a single eased path.
 */
export class SplatScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly spark: SparkRenderer;
  private readonly life: LifeUniforms = createLifeUniforms();
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(40, 16 / 9, 0.1, 2000);
  private readonly abort = new AbortController();
  private mesh: SplatMesh | null = null;

  private target = 0;
  private shown = 0;
  private visible = true;
  private ready = false;
  private disposed = false;
  private raf = 0;
  private lastFrame = 0;
  private readyAt = 0;
  private waterClock = 0;
  private mistClock = 0;
  private ratioStep = 0;
  private slowSum = 0;
  private slowCount = 0;

  constructor(
    private readonly host: HTMLElement,
    private readonly stop: SplatStopConfig,
    private readonly events: SplatSceneEvents,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive = true,
  ) {
    this.renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: "high-performance" });
    this.spark = new SparkRenderer({ renderer: this.renderer, extraUniforms: this.life });
    addLife(this.spark);
    this.scene.add(this.spark);
    this.renderer.domElement.setAttribute("aria-hidden", "true");
    this.renderer.domElement.addEventListener("webglcontextlost", this.onContextLost);
    document.addEventListener("visibilitychange", this.onTabChange);
    host.append(this.renderer.domElement);
    this.resize();
  }

  async load(): Promise<void> {
    try {
      const [bytes, mask] = await Promise.all([this.fetchSplat(), this.loadMask()]);
      if (this.disposed) { mask?.dispose(); return; }
      if (mask) {
        this.life.uMask.value.dispose();
        this.life.uMask.value = mask;
      }
      const mesh = new SplatMesh({ fileBytes: bytes, fileName: this.stop.splat });
      // SHARP is x right, y down, z forward. Half a turn about x gives three.js axes.
      mesh.quaternion.set(1, 0, 0, 0);
      await mesh.initialized;
      if (this.disposed) { mesh.dispose(); return; }
      this.mesh = mesh;
      this.scene.add(mesh);
      await this.warmUp();
      if (this.disposed) return;
      this.ready = true;
      this.readyAt = performance.now();
      this.lastFrame = this.readyAt;
      this.events.onReady();
      this.wake();
    } catch (error) {
      if (this.disposed) return;
      this.events.onFail(error instanceof Error ? error.message : "load failed");
    }
  }

  /** 0 = the still, 1 = arrived. */
  setProgress(progress: number): void {
    this.target = clamp01(progress);
  }

  setVisible(visible: boolean): void {
    if (this.visible === visible) return;
    this.visible = visible;
    this.lastFrame = performance.now();
    if (visible) this.wake();
  }

  /** Time spent in a background tab is not a slow frame. */
  private readonly onTabChange = () => {
    this.lastFrame = performance.now();
    this.slowSum = 0;
    this.slowCount = 0;
  };

  resize(): void {
    const { clientWidth: width, clientHeight: height } = this.host;
    if (width === 0 || height === 0) return;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, PIXEL_RATIOS[this.ratioStep] ?? 1));
    this.renderer.setSize(width, height, false);
    if (this.ready) this.draw();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.abort.abort();
    cancelAnimationFrame(this.raf);
    this.renderer.domElement.removeEventListener("webglcontextlost", this.onContextLost);
    document.removeEventListener("visibilitychange", this.onTabChange);
    this.mesh?.dispose();
    this.life.uMask.value.dispose();
    this.spark.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }

  private async fetchSplat(): Promise<ArrayBuffer> {
    const response = await fetch(this.stop.splat, { signal: this.abort.signal });
    if (!response.ok) throw new Error(`${this.stop.splat} returned ${response.status}`);
    return response.arrayBuffer();
  }

  private async loadMask(): Promise<THREE.Texture | null> {
    if (!this.stop.mask) return null;
    const mask = await new THREE.TextureLoader().loadAsync(this.stop.mask);
    mask.flipY = false;
    mask.generateMipmaps = false;
    mask.minFilter = THREE.LinearFilter;
    mask.colorSpace = THREE.NoColorSpace;
    mask.needsUpdate = true;
    return mask;
  }

  /** Spark sorts splats in a worker, so the first frames can be empty. Draw until one is complete. */
  private async warmUp(): Promise<void> {
    for (let i = 0; i < 6 && !this.disposed; i += 1) {
      this.draw();
      await new Promise(resolve => setTimeout(resolve, 60));
    }
  }

  private wake(): void {
    if (this.disposed || !this.ready || !this.visible || this.raf) return;
    this.raf = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    this.raf = 0;
    if (this.disposed || !this.visible) return;
    const elapsed = Math.max(0, now - this.lastFrame);
    this.lastFrame = now;
    const dt = Math.min(0.1, elapsed / 1000);

    // Follow the scroll closely, but glide there if the splat finished loading mid-scroll.
    const sinceReady = now - this.readyAt;
    const follow = sinceReady < 2500 ? 0.45 : 0.08;
    this.shown += (this.target - this.shown) * (1 - Math.exp(-dt / follow));
    if (Math.abs(this.target - this.shown) < 0.00005) this.shown = this.target;

    this.waterClock += dt * this.stop.life.waterSpeed;
    this.mistClock += dt * this.stop.life.mistSpeed;
    this.draw(clamp01(sinceReady / 1800));
    if (this.adaptive) this.watchSpeed(elapsed);
    this.wake();
  };

  private draw(lifeAmount = 0): void {
    const { aim, focal, still, arrive, life } = this.stop;
    const width = this.host.clientWidth;
    const height = this.host.clientHeight;
    if (width === 0 || height === 0) return;

    // Same crop as CSS `object-fit: cover`, so canvas and still line up at any window shape.
    const aspect = width / height;
    const halfHeight = 0.5 / focal;
    const tan = aspect > still.aspect ? (halfHeight * still.aspect) / aspect : halfHeight;
    const t = ease(this.shown);
    this.camera.aspect = aspect;
    this.camera.fov = (2 * Math.atan(tan) * 180) / Math.PI;
    this.camera.position.set(arrive.x * t, arrive.y * t, -arrive.z * t);
    this.camera.lookAt(0, 0, -aim);
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld();

    const fade = ease(lifeAmount);
    const uniforms = this.life;
    uniforms.uToWorld.value.copy(this.camera.matrixWorld);
    uniforms.uLens.value.set(focal / still.aspect, focal);
    uniforms.uLife.value.set(life.water * fade, life.mist * fade, this.waterClock, this.mistClock);
    this.renderer.render(this.scene, this.camera);
  }

  private watchSpeed(elapsed: number): void {
    this.slowSum += elapsed;
    this.slowCount += 1;
    if (this.slowSum < SPEED_WINDOW_MS || this.slowCount < 4) return;
    const average = this.slowSum / this.slowCount;
    this.slowSum = 0;
    this.slowCount = 0;
    if (average < STUCK_FRAME_MS && average > SLOW_FRAME_MS && this.ratioStep < PIXEL_RATIOS.length - 1) {
      this.ratioStep += 1;
      this.resize();
    } else if (average > HOPELESS_FRAME_MS) {
      this.events.onFail(`too slow (${Math.round(average)} ms per frame)`);
    }
  }

  private readonly onContextLost = (event: Event) => {
    event.preventDefault();
    if (!this.disposed) this.events.onFail("graphics context lost");
  };
}
