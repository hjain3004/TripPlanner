import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import type { GLTF } from "three/addons/loaders/GLTFLoader.js";
import { createKettleSteam, STEAM_H, STEAM_W, type KettleSteam } from "./kettle-steam";
import { FILM_ASPECT } from "./room-anchor";
import type { RoomLock } from "./room-lock";
import { LYING_Z, PaperSheet, SHEET_L, SHEET_W } from "./room-paper";

const GLB_URL = "/journey/room3d/kawaguchiko-dinner-set-v2.glb";
const PAPER_URL = "/journey/room3d/kawaguchiko-bill-paper-v3.webp";
const MAX_DPR = 2;
const SLOW_FRAME_MS = 65;
/** The paper's flight from tray to ticket, and back. */
const OPEN_S = 0.95;
const CLOSE_S = 0.7;
/** Where in the flight the readable ticket takes over from the blank sheet. */
const LAND_AT = 0.86;
/** A warm glint crosses the paper this often until the bill has been opened once. */
const GLINT_EVERY_S = 4;
const GLINT_S = 1.25;
const PAD_PX = 14;
/** A press counts as a click only if it stays this close, for this long, without a wheel turn. */
const CLICK_SLOP_PX = 8;
const CLICK_MAX_MS = 800;
const REQUIRED = ["RoomCamera", "Tray", "Bill", "BillHit", "SteamOrigin", "FloorProxy", "KettleProxy", "CushionProxy", "TrayContact"] as const;
const DEPTH_PROXIES = new Set(["FloorProxy", "HearthProxy", "KettleProxy", "CushionProxy"]);

export type Rect = { x: number; y: number; w: number; h: number };

export type RoomSceneOptions = {
  glbUrl?: string;
  paperUrl?: string;
  showProxies?: boolean;
  adaptiveGuard?: boolean;
  /** Device-pixel ratio the flight canvas is drawn at, so both layers are equally sharp. */
  getPixelRatio?: () => number;
  /** Where the readable ticket sits, CSS px from the stage's top-left. */
  getTicketRect?: () => Rect | null;
  onHover?: (hovering: boolean) => void;
  /** A real click on the bill: not a drag, a wheel turn, or something in front of it. */
  onActivate?: () => void;
  /** The sheet has reached the ticket's place (true) or is leaving it (false). */
  onLanded?: (landed: boolean) => void;
  /** The foreground gave up. The film is untouched. */
  onUnavailable?: () => void;
};

type Ticker = { add: (fn: (time: number, deltaMs: number) => void) => void; remove: (fn: (time: number, deltaMs: number) => void) => void };

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const smooth = (a: number, b: number, v: number) => { const t = clamp01((v - a) / (b - a)); return t * t * (3 - 2 * t); };

/**
 * The real objects in the tea room: the tray, the bill, and the kettle's steam, on a transparent canvas over
 * the film. They are there from the moment the doors show the room (`setLock`), and become usable once the
 * camera is all but still (`setNear`). Never touches the film's own WebGL.
 */
export class RoomScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly manager = new THREE.LoadingManager();
  private readonly resizer: ResizeObserver;
  private camera: THREE.PerspectiveCamera | null = null;
  private baseFovY = 43.6028;
  private hitMesh: THREE.Mesh | null = null;
  private pickables: THREE.Object3D[] = [];
  private paper: PaperSheet | null = null;
  private shadow: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial> | null = null;
  private readonly restPos = new THREE.Vector3();
  private readonly restQuat = new THREE.Quaternion();
  private readonly footprint = new THREE.Box3();
  private rect: Rect = { x: 0, y: 0, w: 0, h: 0 };
  private readonly raycaster = new THREE.Raycaster();
  private readonly pointerNdc = new THREE.Vector2();
  private hovering = false;
  private press: { x: number; y: number; at: number; id: number; wheeled: boolean } | null = null;
  private steam: KettleSteam | null = null;
  private steamDisabled = false;
  private envRenderTarget: THREE.WebGLRenderTarget | null = null;
  private rootGroup: THREE.Object3D | null = null;
  private readonly ownedMaterials = new Set<THREE.Material>();
  private ticker: Ticker | null = null;
  private ticking = false;
  private slowSum = 0;
  private slowFrames = 0;
  /** 0 = in the tray, 1 = handed over to the ticket. Moves at an even rate and may turn round at any time. */
  private open = 0;
  private wantOpen = false;
  private landed = false;
  private tip = 0;
  private lifted = false;
  private inviting = true;
  private glintClock = 0;
  private lock: RoomLock | null = null;
  private near = false;
  private visible = true;
  private tabHidden = document.visibilityState === "hidden";
  private readonly reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  private ready = false;
  private loading = false;
  private disposed = false;

  constructor(private readonly host: HTMLElement, private readonly options: RoomSceneOptions = {}) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: "high-performance" });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.AgXToneMapping;
    const canvas = this.renderer.domElement;
    canvas.setAttribute("aria-hidden", "true");
    // Only as large as the tray and the kettle, so it takes pointer events without covering the film.
    Object.assign(canvas.style, { position: "absolute", left: "0px", top: "0px", pointerEvents: "none" });
    canvas.addEventListener("pointermove", this.onPointerMove);
    canvas.addEventListener("pointerleave", this.onPointerLeave);
    canvas.addEventListener("pointerdown", this.onPointerDown);
    canvas.addEventListener("pointerup", this.onPointerUp);
    canvas.addEventListener("pointercancel", this.onPointerLeave);
    canvas.addEventListener("wheel", this.onWheel, { passive: true });
    canvas.addEventListener("webglcontextlost", this.onContextLost);
    document.addEventListener("visibilitychange", this.onVisibility);
    host.style.visibility = "hidden";
    host.append(canvas);
    this.buildLightingAndEnvironment();
    this.resizer = new ResizeObserver(() => this.resize());
    this.resizer.observe(host);
  }

  // ---- what the journey tells it ----

  /** Fetch and prepare everything while the flight is still far away. Shows nothing by itself. */
  async load(): Promise<void> {
    if (this.loading || this.disposed) return;
    this.loading = true;
    try {
      const [gltf, map, { gsap }] = await Promise.all([
        new GLTFLoader(this.manager).loadAsync(this.options.glbUrl ?? GLB_URL),
        new THREE.TextureLoader(this.manager).loadAsync(this.options.paperUrl ?? PAPER_URL),
        import("gsap"),
      ]);
      if (this.disposed) { map.dispose(); this.disposeSubtree(gltf.scene); return; }
      this.ticker = gsap.ticker;
      this.prepare(gltf, map);
      this.resize();
      if (this.camera) await this.renderer.compileAsync(this.scene, this.camera);
      if (this.disposed) return;
      this.ready = true;
      this.render();
      this.show();
      this.reconcile();
    } catch (error) {
      if (this.disposed) return;
      console.warn(`[journey:room3d] foreground disabled (${error instanceof Error ? error.message : "asset failed"})`);
      this.abandon();
    }
  }

  /** Follow the camera: null while the room is out of sight. */
  setLock(lock: RoomLock | null): void {
    if (this.disposed) return;
    this.lock = lock;
    this.show();
  }

  /** The camera is all but still: steam rises and the bill can be used. */
  setNear(near: boolean): void {
    if (this.disposed || this.near === near) return;
    this.near = near;
    this.glintClock = GLINT_EVERY_S - 1.4; // the first glint comes soon after arriving
    if (!near) {
      this.press = null;
      this.setHover(false);
      this.lifted = false;
      this.setOpen(false);
    }
    this.syncPointer();
    this.reconcile();
  }

  /** Loaded and drawing, so the bill can fly. */
  get usable(): boolean { return this.ready && !this.disposed; }

  setOpen(open: boolean): void {
    if (this.disposed || this.wantOpen === open) return;
    this.wantOpen = open;
    if (open) { this.inviting = false; this.setHover(false); }
    this.syncPointer();
    if (this.reduced.matches) { this.open = open ? 1 : 0; this.settle(); return; }
    this.reconcile();
  }

  /** Hover or keyboard focus: the bill tips up toward the guest. */
  setLift(on: boolean): void {
    this.lifted = on;
    this.reconcile();
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.reconcile();
  }

  // ---- set-up ----

  private prepare(gltf: GLTF, map: THREE.Texture): void {
    const root = gltf.scene;
    root.updateMatrixWorld(true);
    const nodes = new Map<string, THREE.Object3D>();
    for (const name of REQUIRED) {
      const node = root.getObjectByName(name);
      if (!node) throw new Error(`missing ${name}`);
      nodes.set(name, node);
    }
    const cam = gltf.cameras.find(c => c.name === "RoomCamera") ?? nodes.get("RoomCamera");
    if (!(cam instanceof THREE.PerspectiveCamera)) throw new Error("RoomCamera is not a perspective camera");
    const camera = new THREE.PerspectiveCamera(cam.fov, 1, 0.05, 50);
    cam.getWorldPosition(camera.position);
    cam.getWorldQuaternion(camera.quaternion);
    this.baseFovY = cam.fov;
    this.camera = camera;

    const depthOnly = new THREE.MeshBasicMaterial({ colorWrite: false });
    this.ownedMaterials.add(depthOnly);
    const sharp = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    root.traverse(obj => {
      if (!(obj instanceof THREE.Mesh)) return;
      if (DEPTH_PROXIES.has(obj.name) || obj.name === "BillHit") {
        this.disposeMeshMaterial(obj);
        const seen = Boolean(this.options.showProxies);
        const wire = seen ? new THREE.MeshBasicMaterial({ color: obj.name === "BillHit" ? 0xffdc00 : 0xff46dc, wireframe: true, transparent: true, opacity: 0.6, depthWrite: false }) : null;
        if (wire) this.ownedMaterials.add(wire);
        obj.material = wire ?? depthOnly;
        obj.renderOrder = seen ? 10 : 0;
        if (obj.name === "BillHit") obj.visible = seen;
        return;
      }
      const materials = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of materials) {
        if (obj.name === "TrayContact") { m.transparent = true; m.depthWrite = false; m.toneMapped = false; }
        if (m instanceof THREE.MeshStandardMaterial) {
          m.envMapIntensity = 0.95;
          for (const t of [m.map, m.normalMap, m.roughnessMap, m.aoMap]) if (t) t.anisotropy = sharp;
        }
      }
      obj.renderOrder = obj.name === "TrayContact" ? 1 : 2;
    });
    // The still, stiff sheet in the model is replaced by one that bends.
    nodes.get("Bill")!.visible = false;
    this.rootGroup = root;
    this.scene.add(root);

    map.colorSpace = THREE.NoColorSpace;
    map.anisotropy = sharp;
    const tray = nodes.get("Tray")!;
    const inTray = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), 0.045);
    this.restQuat.copy(tray.getWorldQuaternion(new THREE.Quaternion())).multiply(inTray);
    tray.localToWorld(this.restPos.set(0, 0.0068, -0.012));
    this.restPos.sub(new THREE.Vector3(0, 0, LYING_Z).applyQuaternion(this.restQuat));
    this.paper = new PaperSheet(map);
    this.scene.add(this.paper.mesh);

    // What the lifting sheet leaves behind on the wood.
    this.shadow = new THREE.Mesh(
      new THREE.PlaneGeometry(0.27, 0.15).rotateX(-Math.PI / 2),
      new THREE.ShaderMaterial({
        transparent: true, depthWrite: false, toneMapped: false,
        uniforms: { uA: { value: 0 }, uSoft: { value: 0.01 } },
        vertexShader: "varying vec2 p; void main(){ p=position.xz; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
        fragmentShader: "varying vec2 p; uniform float uA,uSoft; void main(){ vec2 d=abs(p)-vec2(.109,.046)+uSoft; float e=length(max(d,0.)); gl_FragColor=vec4(.07,.03,.01,uA*(1.-smoothstep(0.,uSoft*2.,e))); }",
      }),
    );
    tray.localToWorld(this.shadow.position.set(0.004, 0.0064, 0.003));
    this.shadow.quaternion.copy(this.restQuat);
    this.shadow.renderOrder = 3;
    this.scene.add(this.shadow);

    const origin = nodes.get("SteamOrigin")!.getWorldPosition(new THREE.Vector3());
    this.steam = createKettleSteam(origin);
    this.scene.add(this.steam.mesh);

    const hit = nodes.get("BillHit");
    if (!(hit instanceof THREE.Mesh)) throw new Error("BillHit is not a mesh");
    this.hitMesh = hit;
    this.pickables = [hit];
    root.traverse(obj => { if (obj instanceof THREE.Mesh && DEPTH_PROXIES.has(obj.name)) this.pickables.push(obj); });

    const part = new THREE.Box3();
    for (const name of ["Tray", "TrayContact", "KettleProxy"]) this.footprint.union(part.setFromObject(nodes.get(name)!));
    this.footprint.max.y += 0.05;
    part.min.set(origin.x - STEAM_W / 2, origin.y, origin.z);
    part.max.set(origin.x + STEAM_W / 2, origin.y + STEAM_H, origin.z);
    this.footprint.union(part);
    this.poseSheet();
  }

  resize(): void {
    const { camera } = this;
    const width = this.host.clientWidth;
    const height = this.host.clientHeight;
    if (this.disposed || !camera || width <= 0 || height <= 0) return;
    const flight = this.options.getPixelRatio?.() ?? 0;
    this.renderer.setPixelRatio(Math.min(flight > 0 ? flight : window.devicePixelRatio || 1, MAX_DPR));
    camera.clearViewOffset();
    this.applyMatchedProjection(camera, width, height);
    // In flight the sheet crosses the whole stage. At rest only the tray and the kettle are drawn.
    this.rect = this.flying() ? { x: 0, y: 0, w: width, h: height } : this.fit(camera, width, height);
    const { x, y, w, h } = this.rect;
    camera.setViewOffset(width, height, x, y, w, h);
    this.renderer.setSize(w, h, false);
    Object.assign(this.renderer.domElement.style, { left: `${x}px`, top: `${y}px`, width: `${w}px`, height: `${h}px` });
    this.poseSheet();
    this.render();
  }

  private fit(camera: THREE.PerspectiveCamera, width: number, height: number): Rect {
    camera.updateMatrixWorld(true);
    const { min, max } = this.footprint;
    const box = new THREE.Box2();
    const p = new THREE.Vector3();
    for (const x of [min.x, max.x]) for (const y of [min.y, max.y]) for (const z of [min.z, max.z]) {
      p.set(x, y, z).project(camera);
      box.expandByPoint(new THREE.Vector2((p.x * 0.5 + 0.5) * width, (-p.y * 0.5 + 0.5) * height));
    }
    const x = Math.max(0, Math.floor(box.min.x - PAD_PX));
    const y = Math.max(0, Math.floor(box.min.y - PAD_PX));
    return { x, y, w: Math.max(1, Math.min(width, Math.ceil(box.max.x + PAD_PX)) - x), h: Math.max(1, Math.min(height, Math.ceil(box.max.y + PAD_PX)) - y) };
  }

  /**
   * Match shot-shader.ts aspect crop:
   * - aspect <= 16/9 (1440x900, 1280x800, 16:9): vertical FOV stays fixed at Blender RoomCamera yfov.
   * - aspect > 16/9 (ultrawide): horizontal FOV stays fixed and vertical FOV narrows proportionally.
   */
  private applyMatchedProjection(camera: THREE.PerspectiveCamera, width: number, height: number): void {
    const aspect = width / height;
    if (aspect > FILM_ASPECT) {
      const halfTan = Math.tan(THREE.MathUtils.degToRad(this.baseFovY * 0.5)) * (FILM_ASPECT / aspect);
      camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(halfTan));
    } else {
      camera.fov = this.baseFovY;
    }
    camera.aspect = aspect;
    camera.updateProjectionMatrix();
  }

  // ---- Blender-matched tea-room lighting & lightweight procedural PMREM ----

  private buildLightingAndEnvironment(): void {
    // 1. Primary warm afternoon sunlight diffused through the left shoji screens
    //    Matches Blender Shoji_KeyLight + Shoji_SunGlint (upper-left-far, ~21° elevation)
    const keyLight = new THREE.DirectionalLight(0xffd7a4, 2.55);
    keyLight.position.set(-1.65, 1.05, -2.75);
    keyLight.target.position.set(0.655, 0.01, -2.385);
    this.scene.add(keyLight, keyLight.target);

    // 2. Cool winter sky daylight entering through the open Lake Kawaguchiko window (-Z)
    const skyFill = new THREE.DirectionalLight(0xc2dcff, 0.72);
    skyFill.position.set(0.0, 0.92, -4.95);
    skyFill.target.position.set(0.655, 0.01, -2.385);
    this.scene.add(skyFill, skyFill.target);

    // 3. Soft warm bounce from cedar ceiling & sunlit golden tatami mat
    const hemi = new THREE.HemisphereLight(0xd9c8b4, 0xb68552, 0.85);
    this.scene.add(hemi);

    // 4. Lightweight procedural tea-room PMREM environment for natural satin bevel catch on chestnut wood
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color(0x4f3b2c);

    const panels: Array<{ pos: [number, number, number]; rotY: number; size: [number, number]; color: number; intensity: number }> = [
      // Left glowing sunlit shoji wall (-X)
      { pos: [-3.2, 1.1, -2.4], rotY: Math.PI / 2, size: [4.2, 2.2], color: 0xffd39a, intensity: 3.4 },
      // Open winter sky window straight ahead (-Z)
      { pos: [0.0, 1.1, -4.8], rotY: 0, size: [3.2, 1.8], color: 0xbfd9ff, intensity: 1.9 },
      // Warm sunlit tatami floor bounce below
      { pos: [0.5, -0.5, -2.4], rotY: 0, size: [5.0, 5.0], color: 0xc4925e, intensity: 1.0 },
    ];
    const tmpGeos: THREE.BufferGeometry[] = [];
    const tmpMats: THREE.Material[] = [];

    for (const p of panels) {
      const g = new THREE.PlaneGeometry(p.size[0], p.size[1]);
      const c = new THREE.Color(p.color).multiplyScalar(p.intensity);
      const m = new THREE.MeshBasicMaterial({ color: c, side: THREE.DoubleSide });
      tmpGeos.push(g);
      tmpMats.push(m);
      const mesh = new THREE.Mesh(g, m);
      mesh.position.set(p.pos[0], p.pos[1], p.pos[2]);
      if (p.pos[1] < 0) mesh.rotation.x = -Math.PI / 2;
      else mesh.rotation.y = p.rotY;
      envScene.add(mesh);
    }

    this.envRenderTarget = pmrem.fromScene(envScene, 0.045);
    this.scene.environment = this.envRenderTarget.texture;
    this.scene.environmentIntensity = 0.48;

    for (const g of tmpGeos) g.dispose();
    for (const m of tmpMats) m.dispose();
    pmrem.dispose();
  }

  // ---- the bill ----

  private flying(): boolean { return this.open > 0 && this.open < 1; }

  /** Puts the sheet where `open` says: in the tray, in the air, or exactly over the ticket. */
  private poseSheet(): void {
    const { paper, camera, shadow } = this;
    if (!paper || !camera || !shadow) return;
    const t = this.open;
    const { mesh } = paper;
    const lift = smooth(0, 0.2, t);
    const travel = smooth(0.06, 0.86, t);
    const turn = smooth(0.02, 0.8, t);
    mesh.visible = t < 1;
    paper.pose({
      tip: Math.max(this.tip * (1 - smooth(0.1, 0.5, t)), lift * (1 - smooth(0.2, 0.6, t)) * 0.9),
      lean: 1 - smooth(0, 0.4, t),
      unfold: smooth(0.22, 0.76, t),
      flex: Math.sin(Math.PI * smooth(0.04, 0.85, t)) * 0.95,
      blank: smooth(0.5, 0.85, t),
    });
    shadow.material.uniforms.uA!.value = 0.5 * (1 - smooth(0, 0.3, t));
    shadow.material.uniforms.uSoft!.value = 0.007 + 0.03 * lift + 0.004 * this.tip;
    mesh.position.copy(this.restPos);
    mesh.quaternion.copy(this.restQuat);
    mesh.scale.set(1, 1, 1);
    if (t <= 0) return;

    const width = this.host.clientWidth;
    const height = this.host.clientHeight;
    const card = this.options.getTicketRect?.() ?? { x: width * 0.05, y: height * 0.14, w: 400, h: 257 };
    // The ticket stays put while this layer moves with the camera, so aim through the camera's own scale.
    const { scale, shiftY } = this.lock ?? { scale: 1, shiftY: 0 };
    const to = {
      x: (card.x - width / 2) / scale + width / 2,
      y: (card.y - height / 2 - shiftY) / scale + height / 2,
      w: card.w / scale,
      h: card.h / scale,
    };
    const px = height / 2 / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)); // CSS px per metre at one metre
    const away = (SHEET_W * px) / to.w;
    const end = new THREE.Vector3(((to.x + to.w / 2 - width / 2) * away) / px, (-(to.y + to.h / 2 - height / 2) * away) / px, -away);
    const near = end.clone().add(new THREE.Vector3(0.05, -0.07, -0.16));
    camera.localToWorld(end);
    camera.localToWorld(near);
    const up = this.restPos.clone().add(new THREE.Vector3(-0.03, 0.34, 0.12));
    const a = (1 - travel) ** 3;
    const b = 3 * travel * (1 - travel) ** 2;
    const c = 3 * travel ** 2 * (1 - travel);
    const d = travel ** 3;
    mesh.position.set(0, 0, 0).addScaledVector(this.restPos, a).addScaledVector(up, b).addScaledVector(near, c).addScaledVector(end, d);
    const facing = camera.quaternion.clone().multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), Math.PI / 2));
    mesh.quaternion.slerpQuaternions(this.restQuat, facing, turn);
    // A small roll in the air that is gone at both ends.
    mesh.quaternion.multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), 0.2 * Math.sin(Math.PI * travel)));
    mesh.scale.z = THREE.MathUtils.lerp(1, (to.h / to.w) * (SHEET_W / SHEET_L), travel);
  }

  /** Reached one end: hand over to the ticket, or lie back in the tray, and shrink the canvas again. */
  private settle(): void {
    this.setLanded(this.open >= 1);
    this.resize();
    this.syncPointer();
    this.reconcile();
  }

  private setLanded(landed: boolean): void {
    if (this.landed === landed) return;
    this.landed = landed;
    this.options.onLanded?.(landed);
  }

  // ---- drawing ----

  private show(): void {
    const { lock } = this;
    const seen = this.ready && lock !== null;
    this.host.style.visibility = seen ? "visible" : "hidden";
    if (!lock) return;
    const still = lock.scale > 0.99999 && Math.abs(lock.shiftY) < 0.001;
    this.host.style.transform = still ? "" : `translate3d(0,${lock.shiftY.toFixed(3)}px,0) scale(${lock.scale.toFixed(6)})`;
    const c = this.open > 0 ? null : lock.clip;
    this.host.style.clipPath = c
      ? `inset(${c.top.toFixed(1)}px ${(this.host.clientWidth - c.right).toFixed(1)}px ${(this.host.clientHeight - c.bottom).toFixed(1)}px ${c.left.toFixed(1)}px)`
      : "";
  }

  private steaming(): boolean { return this.near && !this.steamDisabled && !this.reduced.matches; }

  private busy(): boolean {
    if (this.disposed || !this.ready || !this.visible || this.tabHidden) return false;
    return this.steaming() || Boolean(this.steam?.fading) || this.open !== (this.wantOpen ? 1 : 0) || this.tip !== (this.lifted && this.open === 0 ? 1 : 0);
  }

  private reconcile(): void {
    const busy = this.busy();
    if (busy === this.ticking || !this.ticker) return;
    this.ticking = busy;
    this.slowSum = 0;
    this.slowFrames = 0;
    if (busy) { this.ticker.add(this.onTick); return; }
    this.ticker.remove(this.onTick);
  }

  private readonly onTick = (_time: number, deltaMs: number) => {
    if (!this.busy()) { this.reconcile(); return; }
    const dt = Math.min(50, Math.max(0, deltaMs)) / 1000;
    const goal = this.wantOpen ? 1 : 0;
    if (this.open !== goal) {
      const wasStill = !this.flying();
      const speed = this.wantOpen ? 1 / OPEN_S : 1 / (this.near ? CLOSE_S : CLOSE_S * 0.6);
      this.open = this.wantOpen ? Math.min(1, this.open + dt * speed) : Math.max(0, this.open - dt * speed);
      if (this.open === goal) { this.settle(); this.show(); return; }
      if (wasStill) { this.resize(); this.show(); }
      this.setLanded(this.wantOpen && this.open >= LAND_AT);
    }

    let tip = this.lifted ? 1 : 0;
    let glint = -1;
    if (this.inviting && this.near && this.open === 0 && !this.lifted && !this.reduced.matches) {
      this.glintClock = (this.glintClock + dt) % GLINT_EVERY_S;
      const g = this.glintClock / GLINT_S;
      if (g < 1) { glint = -0.25 + g * 1.65; tip = 0.42 * Math.sin(Math.PI * g); }
    }
    if (this.open > 0) tip = 0;
    this.tip += (tip - this.tip) * (1 - Math.exp(-dt * 12));
    if (Math.abs(tip - this.tip) < 0.002) this.tip = tip;
    if (this.paper) this.paper.glint = glint;
    this.poseSheet();
    this.steam?.update(dt, this.steaming());
    this.render();
    this.watchSpeed(deltaMs);
  };

  private render(): void {
    if (this.camera && !this.disposed) this.renderer.render(this.scene, this.camera);
  }

  private watchSpeed(deltaMs: number): void {
    if (this.options.adaptiveGuard === false || deltaMs <= 0 || deltaMs > 400) return;
    this.slowSum += deltaMs;
    this.slowFrames += 1;
    if (this.slowFrames < 24) return;
    const average = this.slowSum / this.slowFrames;
    this.slowSum = 0;
    this.slowFrames = 0;
    if (average <= SLOW_FRAME_MS) return;
    if (!this.steamDisabled) {
      console.warn(`[journey:room3d] steam off, slow frames (${Math.round(average)} ms)`);
      this.steamDisabled = true;
      this.steam?.reset();
      this.render();
      return;
    }
    console.warn(`[journey:room3d] foreground off, slow frames (${Math.round(average)} ms)`);
    this.abandon();
  }

  // ---- pointer ----

  private syncPointer(): void {
    this.renderer.domElement.style.pointerEvents = this.near && this.open === 0 && !this.wantOpen ? "auto" : "none";
  }

  /** True only if the bill is the first thing under the pointer. */
  private hitsBill(clientX: number, clientY: number): boolean {
    if (!this.camera || !this.hitMesh || !this.ready || !this.near || this.open > 0) return false;
    const box = this.renderer.domElement.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0) return false;
    this.pointerNdc.set(((clientX - box.left) / box.width) * 2 - 1, -((clientY - box.top) / box.height) * 2 + 1);
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    return this.raycaster.intersectObjects(this.pickables, false)[0]?.object === this.hitMesh;
  }

  private setHover(hovering: boolean): void {
    if (this.hovering === hovering) return;
    this.hovering = hovering;
    this.renderer.domElement.style.cursor = hovering ? "pointer" : "";
    this.options.onHover?.(hovering);
  }

  private readonly onPointerMove = (event: PointerEvent) => {
    if (event.pointerType !== "touch") this.setHover(this.hitsBill(event.clientX, event.clientY));
  };
  private readonly onPointerLeave = () => { this.press = null; this.setHover(false); };
  private readonly onPointerDown = (event: PointerEvent) => {
    if (event.button !== 0 || !event.isPrimary) return;
    this.press = { x: event.clientX, y: event.clientY, at: performance.now(), id: event.pointerId, wheeled: false };
  };
  private readonly onPointerUp = (event: PointerEvent) => {
    const { press } = this;
    this.press = null;
    if (!press || press.id !== event.pointerId || press.wheeled) return;
    if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > CLICK_SLOP_PX || performance.now() - press.at > CLICK_MAX_MS) return;
    if (this.hitsBill(event.clientX, event.clientY)) this.options.onActivate?.();
  };
  private readonly onWheel = () => { if (this.press) this.press.wheeled = true; };
  private readonly onVisibility = () => { this.tabHidden = document.visibilityState === "hidden"; this.reconcile(); };

  // ---- failure and cleanup ----

  private readonly onContextLost = (event: Event) => {
    event.preventDefault();
    if (this.disposed) return;
    console.warn("[journey:room3d] foreground WebGL context lost");
    this.abandon();
  };

  private abandon(): void {
    this.setHover(false);
    this.dispose();
    this.options.onUnavailable?.();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    if (this.ticking) this.ticker?.remove(this.onTick);
    this.ticking = false;
    this.manager.abort();
    this.resizer.disconnect();
    const canvas = this.renderer.domElement;
    canvas.removeEventListener("pointermove", this.onPointerMove);
    canvas.removeEventListener("pointerleave", this.onPointerLeave);
    canvas.removeEventListener("pointerdown", this.onPointerDown);
    canvas.removeEventListener("pointerup", this.onPointerUp);
    canvas.removeEventListener("pointercancel", this.onPointerLeave);
    canvas.removeEventListener("wheel", this.onWheel);
    canvas.removeEventListener("webglcontextlost", this.onContextLost);
    document.removeEventListener("visibilitychange", this.onVisibility);
    Object.assign(this.host.style, { visibility: "hidden", transform: "", clipPath: "" });
    this.steam?.dispose();
    this.paper?.dispose();
    this.shadow?.geometry.dispose();
    this.shadow?.material.dispose();
    if (this.rootGroup) this.disposeSubtree(this.rootGroup);
    for (const material of this.ownedMaterials) material.dispose();
    this.ownedMaterials.clear();
    this.envRenderTarget?.dispose();
    this.renderer.dispose();
    canvas.remove();
  }

  private disposeMeshMaterial(mesh: THREE.Mesh): void {
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    for (const m of mats) {
      this.disposeMaterialTextures(m);
      m.dispose();
    }
  }

  private disposeMaterialTextures(mat: THREE.Material): void {
    for (const value of Object.values(mat)) {
      if (value && typeof value === "object" && "isTexture" in value && (value as THREE.Texture).isTexture) {
        (value as THREE.Texture).dispose();
      }
    }
  }

  private disposeSubtree(root: THREE.Object3D): void {
    root.traverse((obj) => {
      if (obj instanceof THREE.Mesh || obj instanceof THREE.LineSegments) {
        obj.geometry.dispose();
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) {
          this.disposeMaterialTextures(m);
          m.dispose();
        }
      }
    });
  }
}
