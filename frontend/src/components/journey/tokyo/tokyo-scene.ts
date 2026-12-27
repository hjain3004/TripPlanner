import * as THREE from "three";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { GLOBE_OVERLAY_FRAGMENT } from "../globe-shader";
import {
  BANK, CLOUD_DEPTH, LAYERS, LOOK, add, altitude, clamp, ease, frameAt, lens, nAt, nrm, slerp, soft, type V3,
} from "../globe-scene";
import { googleCity, type GoogleCity } from "./google-city";
import { standInCity } from "./stand-in";
import { CENTRE, TOKYO_PLACES, cityCamera, tokyoAt } from "./tokyo-path";

const LENS = 0.43; // half-height of the view, as a tangent: the lens the fall ends on
const HOME = nAt(19, 98);
const TOKYO = nAt(CENTRE.lat, CENTRE.lon);
const TOKYO_FRAME = frameAt(TOKYO);
/** The clouds stay closed until the city has loaded, but never longer than this. */
const PATIENCE = 15;

type Events = {
  onReady: () => void;
  onScreens: (screens: number) => void;
  /** True while the clouds wait for the city. */
  onHold: (held: boolean) => void;
  onCredits: (text: string) => void;
  /** Google's city could not be loaded; the plain blocks are shown. */
  onStandIn: (reason: string) => void;
  onFail: (reason: string) => void;
};

/** The globe, the fall through the clouds and a camera flight over Shinjuku, on one canvas. */
export class TokyoScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(46, 1, 12, 60000);
  private readonly veilScene = new THREE.Scene();
  private readonly veilCamera = new THREE.Camera();
  private readonly veil: THREE.RawShaderMaterial;
  private readonly route: LineMaterial;
  private readonly sky: THREE.Mesh;
  private readonly abort = new AbortController();
  private readonly colour: (name: string) => string;
  private readonly eye = new THREE.Vector3();
  private readonly aim = new THREE.Vector3();
  private readonly arm = new THREE.Vector3();
  private readonly orbit = new THREE.Spherical();
  private readonly look = { yaw: 0, pitch: 0, toYaw: 0, toPitch: 0 };
  private city: GoogleCity | null = null;
  private standing = false;
  private asked = 0;
  private open = 0;
  private held = false;
  private credits = "";
  private readonly widths: number[] = [];
  private screens = 0;
  private shown = -1;
  private frame = 0;
  private last = 0;
  private visible = true;
  private dragging: number | null = null;

  constructor(
    private readonly host: HTMLElement,
    private readonly pins: HTMLElement[],
    private readonly key: string | undefined,
    private readonly events: Events,
  ) {
    const style = getComputedStyle(host);
    this.colour = (name) => style.getPropertyValue(name).trim();
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.autoClear = false;
    this.renderer.shadowMap.enabled = !key;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.shadowMap.autoUpdate = false;
    host.append(this.renderer.domElement);
    this.scene.fog = new THREE.FogExp2(this.colour("--jr-city-haze"), 0.00016);

    this.sky = new THREE.Mesh(
      new THREE.SphereGeometry(1, 48, 32),
      new THREE.ShaderMaterial({
        side: THREE.BackSide, depthWrite: false, depthTest: false, fog: false,
        uniforms: { low: { value: new THREE.Color(this.colour("--jr-city-haze")) }, high: { value: new THREE.Color(this.colour("--jr-city-sky")) }, glow: { value: new THREE.Color(this.colour("--jr-city-glow")) } },
        vertexShader: "varying vec3 d; void main(){ d=position; vec4 p=projectionMatrix*mat4(mat3(viewMatrix))*vec4(position,1.); gl_Position=p.xyww; }",
        fragmentShader: `varying vec3 d; uniform vec3 low, high, glow;
          void main(){ vec3 n=normalize(d); float up=max(n.y,0.); vec3 c=mix(low,high,pow(up,.62));
            c=mix(c,glow,.55*exp(-up*9.)*smoothstep(-.2,1.,dot(normalize(n.xz),vec2(-.9,-.44))));
            gl_FragColor=vec4(c,1.);
            #include <colorspace_fragment>
          }`,
      }),
    );
    this.sky.frustumCulled = false;
    this.sky.renderOrder = -1;
    this.scene.add(this.sky);

    this.route = new LineMaterial({ color: this.colour("--jr-pin"), linewidth: 4.5, transparent: true, fog: false });
    this.scene.add(this.drawRoute());

    this.veil = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3, depthTest: false, depthWrite: false, transparent: true,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
      vertexShader: "in vec3 position; void main(){ gl_Position=vec4(position,1.); }",
      fragmentShader: GLOBE_OVERLAY_FRAGMENT.replace("#version 300 es\n", ""),
      uniforms: Object.fromEntries(
        Object.entries({
          uRes: new THREE.Vector2(), uAspect: 1, uT: 0, uH: 0, uDeck: 0, uAhead: 0, uTravel: 0, uAlt: LAYERS,
          uF: new THREE.Vector3(), uU: new THREE.Vector3(), uR: new THREE.Vector3(), uSun: new THREE.Vector3(),
          uEP: new THREE.Vector3(...TOKYO_FRAME.east), uNorthP: new THREE.Vector3(...TOKYO_FRAME.north),
          tEarth: null, tClouds: null,
        }).map(([name, value]) => [name, { value }]),
      ),
    });
    const cover = new THREE.BufferGeometry();
    cover.setAttribute("position", new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
    const sheet = new THREE.Mesh(cover, this.veil);
    sheet.frustumCulled = false;
    this.veilScene.add(sheet);
    this.bindLook();
  }

  /** Hops between the places, in the order they are visited. */
  private drawRoute(): Line2 {
    const points: number[] = [], from = new THREE.Vector3();
    TOKYO_PLACES.slice(1).forEach((place, i) => {
      const start = TOKYO_PLACES[i]!.at, rise = start.distanceTo(place.at) * 0.16;
      for (let k = i === 0 ? 0 : 1; k <= 40; k++) {
        const t = k / 40;
        from.lerpVectors(start, place.at, t);
        points.push(from.x, from.y - 8 + Math.sin(Math.PI * t) * rise, from.z);
      }
    });
    const line = new Line2(new LineGeometry().setPositions(points), this.route);
    line.frustumCulled = false;
    return line;
  }

  async load(): Promise<void> {
    const loader = new THREE.TextureLoader();
    const large = this.renderer.capabilities.maxTextureSize >= 8192;
    const [earth, clouds] = await Promise.all(
      [large ? "earth-8k.webp" : "earth.webp", "clouds.webp"].map((file) => loader.loadAsync(`/journey/globe/${file}`)),
    );
    if (this.abort.signal.aborted) return;
    [earth, clouds].forEach((texture) => {
      if (!texture) return;
      texture.flipY = false;
      texture.wrapS = THREE.RepeatWrapping;
    });
    this.veil.uniforms.tEarth!.value = earth;
    this.veil.uniforms.tClouds!.value = clouds;
    if (!this.key) this.useStandIn();
    this.resize();
    // Compile and upload everything behind the poster, so the first scroll does not stutter.
    this.render(0);
    this.events.onReady();
    this.wake();
  }

  private useStandIn(reason?: string): void {
    if (this.standing) return;
    this.standing = true;
    this.city?.dispose();
    this.city = null;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.needsUpdate = true;
    this.scene.add(standInCity(this.colour));
    if (reason) this.events.onStandIn(reason);
  }

  setScreens(screens: number): void {
    this.screens = screens;
    this.wake();
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.wake();
  }

  resize(): void {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (!w || !h) return;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.fov = 2 * THREE.MathUtils.radToDeg(Math.atan(LENS * Math.min(1, 16 / 9 / (w / h))));
    this.camera.updateProjectionMatrix();
    this.route.resolution.set(w, h);
    this.city?.resize(this.camera, this.renderer);
    this.shown = -1;
    this.wake();
  }

  private bindLook(): void {
    const canvas = this.renderer.domElement, options = { signal: this.abort.signal };
    canvas.addEventListener("pointerdown", (event) => {
      if (!event.isPrimary || tokyoAt(this.screens).city < 0.995) return;
      this.dragging = event.pointerId;
      canvas.setPointerCapture(event.pointerId);
    }, options);
    canvas.addEventListener("pointermove", (event) => {
      if (this.dragging !== event.pointerId) return;
      const scale = 2.4 / canvas.clientHeight;
      this.look.toYaw -= event.movementX * scale;
      this.look.toPitch = clamp(this.look.toPitch - event.movementY * scale, -0.55, 0.22);
      this.wake();
    }, options);
    canvas.addEventListener("lostpointercapture", () => { this.dragging = null; }, options);
  }

  private wake(): void {
    if (this.frame || !this.visible || this.abort.signal.aborted) return;
    this.last = performance.now();
    this.frame = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    this.frame = 0;
    if (!this.visible || this.abort.signal.aborted) return;
    const dt = Math.min(0.1, (now - this.last) / 1000);
    this.last = now;
    try {
      this.render(dt);
    } catch (error) {
      this.events.onFail(error instanceof Error ? error.message : "3D stopped");
      return;
    }
    const moving = Math.abs(this.look.toYaw - this.look.yaw) + Math.abs(this.look.toPitch - this.look.pitch) > 1e-4;
    // Google's city keeps loading while the page stands still. The plain blocks do not change.
    if (this.city || moving || this.held || (this.open > 0 && this.open < 1)) this.frame = requestAnimationFrame(this.tick);
  };

  private render(dt: number): void {
    const { turn, fall, city } = tokyoAt(this.screens);
    // Google counts one use per visit, from the moment a visitor picks Tokyo. Nobody else is counted.
    if (turn > 0 && !this.asked) {
      this.asked = performance.now();
      if (this.key) {
        this.city = googleCity(this.key, (reason) => this.useStandIn(reason));
        this.city.resize(this.camera, this.renderer);
        this.scene.add(this.city.group);
      }
    }
    const waited = this.asked ? (performance.now() - this.asked) / 1000 : 0;
    const ready = this.standing || (this.city?.ready() ?? false) || waited > PATIENCE;
    const ahead = soft(clamp((fall - BANK + LOOK) / LOOK));
    this.open = ready ? (ahead > 0 ? Math.min(1, this.open + dt / 1.1) : 1) : ahead > 0 ? 0 : this.open;
    const held = ahead >= 1 && !ready;
    if (held !== this.held) {
      this.held = held;
      this.events.onHold(held);
    }
    const parting = CLOUD_DEPTH * clamp((fall - BANK) / (1 - BANK) / 0.7) * soft(this.open);

    this.aimCamera(city, dt);
    this.city?.update(this.camera);
    this.renderer.clear();
    if (ahead > 0 || dt === 0) this.renderer.render(this.scene, this.camera);
    if (ahead < 1 || parting < 3.7) this.drawVeil(turn, fall, ahead, parting);
    this.placePins(ahead >= 1 ? clamp((parting - 2.6) / 1) : 0);
    const text = this.city?.credits() ?? "";
    if (text !== this.credits) this.events.onCredits((this.credits = text));
    if (this.screens !== this.shown) this.events.onScreens((this.shown = this.screens));
  }

  private aimCamera(city: number, dt: number): void {
    const { look, eye, aim, arm, orbit } = this;
    const k = 1 - Math.exp(-dt * 9), free = soft(clamp((city - 0.94) / 0.06));
    if (city < 0.94) look.toYaw = look.toPitch = 0;
    look.yaw += (look.toYaw - look.yaw) * k;
    look.pitch += (look.toPitch - look.pitch) * k;
    cityCamera(city, eye, aim);
    orbit.setFromVector3(arm.subVectors(eye, aim));
    orbit.theta += look.yaw * free;
    orbit.phi = clamp(orbit.phi + look.pitch * free, 0.35, 1.42);
    this.camera.position.setFromSpherical(orbit).add(aim);
    this.camera.lookAt(aim);
    this.camera.updateMatrixWorld();
  }

  private drawVeil(turn: number, fall: number, ahead: number, parting: number): void {
    const n = slerp(HOME, TOKYO, ease(turn)), frame = frameAt(n), height = altitude(fall);
    const u = this.veil.uniforms, set = (name: string, v: V3) => (u[name]!.value as THREE.Vector3).set(...v);
    this.renderer.getDrawingBufferSize(u.uRes!.value as THREE.Vector2);
    u.uAspect!.value = this.camera.aspect;
    u.uT!.value = lens(fall);
    u.uH!.value = height;
    u.uDeck!.value = ease(clamp(Math.log(3600 / height) / Math.log(3600 / 560)));
    u.uAhead!.value = ahead;
    u.uTravel!.value = parting;
    set("uF", frame.f);
    set("uU", frame.up);
    set("uR", frame.r);
    set("uSun", nrm(add(n, add(frame.up, frame.r, -0.4), 0.55)));
    this.renderer.render(this.veilScene, this.veilCamera);
  }

  private placePins(shown: number): void {
    const { clientWidth: w, clientHeight: h } = this.host;
    this.route.opacity = shown;
    const taken: { x: number; y: number; w: number; h: number }[] = [];
    // The nearest place keeps its name; a name that would cover it waits until there is room.
    const order = TOKYO_PLACES.map((place, i) => ({ place, i, far: place.at.distanceTo(this.camera.position) })).sort((a, b) => a.far - b.far);
    order.forEach(({ place, i }) => {
      const pin = this.pins[i], label = pin?.querySelector("span");
      if (!pin || !label) return;
      const at = this.arm.copy(place.at).project(this.camera);
      const inside = at.z < 1 && Math.abs(at.x) < 1.1 && Math.abs(at.y) < 1.1;
      pin.style.visibility = shown > 0 && inside ? "visible" : "hidden";
      pin.style.opacity = String(shown);
      if (!inside) return;
      const x = ((at.x + 1) / 2) * w, y = ((1 - at.y) / 2) * h;
      pin.style.transform = `translate(${x}px,${y}px)`;
      const box = { x, y, w: (this.widths[i] ??= label.offsetWidth), h: 56 };
      const free = taken.every((other) => Math.abs(other.x - x) > (other.w + box.w) / 2 + 8 || Math.abs(other.y - y) > box.h);
      pin.dataset.named = String(free);
      if (free) taken.push(box);
    });
  }

  dispose(): void {
    this.abort.abort();
    cancelAnimationFrame(this.frame);
    this.city?.dispose();
    for (const scene of [this.scene, this.veilScene])
      scene.traverse((item) => {
        if (item instanceof THREE.InstancedMesh) item.dispose();
        if (item instanceof THREE.Light) item.dispose();
        if (!(item instanceof THREE.Mesh)) return;
        item.geometry.dispose();
        (item.material as THREE.Material).dispose();
      });
    (this.veil.uniforms.tEarth!.value as THREE.Texture | null)?.dispose();
    (this.veil.uniforms.tClouds!.value as THREE.Texture | null)?.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
