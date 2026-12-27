import * as THREE from "three";
import { freeContext } from "../free-context";
import type { FilmProgress } from "../opening/opening-flight";
import { AIR_FRAGMENT, AIR_VERTEX, BENDS } from "./city-air";
import { cityFlight, looks, metres } from "./city-path";
import type { City } from "./cities";
import { CityGlow } from "./city-glow";
import { googleCity, type GoogleCity } from "./google-city";

const LENS = 0.43; // half-height of the view, as a tangent: the lens the fall through the clouds ends on
const NEAR = 3;
const FAR = 70000;
/**
 * A second, unseen camera flies in front, so the city is there in time. In shares of the flight: how far in front it is at least and
 * at most, and how much it gains each second while little is on its way.
 */
const AHEAD = 0.04;
const AHEAD_AT_MOST = 0.42;
const GAIN = 0.07;
const LITTLE = 60;
/** With more than this many pieces on their way and no lead left, the flight slows down, but never to a crawl. */
const MUCH = 340;
const SLOWEST = 0.55;
/** Seconds without moving before the city sharpens fully. */
const REST = 0.5;
/** Back to the globe the camera goes straight up from where it is, this many metres over this many seconds. */
const LEAVE_UP = 2600;
const LEAVE_SECONDS = 3;
/** Seconds nothing may be on its way before the clouds open. Loading pauses for a moment between one level of detail and the next. */
const CALM = 0.5;
/** The clouds stay closed until the city has loaded, but never longer than this many seconds. */
const PATIENCE = 14;
/** Flying by hand: metres a second at street level, more when higher; how far out and how high. */
const WALK = 34;
const OUT = 4200;
const CEILING = 1500;
/** Kept between the camera and any roof below or just ahead of it. */
const CLEAR = 16;
/** In the plane seat the view glides slowly from side to side: this many metres, this fast. */
const GLIDE = 38;
const GLIDE_PACE = 0.085;
/** From wherever the visitor was back to the flight, in metres a second. */
const BACK_SPEED = 260;
/** A press that moves less than this many pixels is a click, not a look around. */
const GRIP = 4;
const MOST_PIXELS = 3.6e6;
const KEYS: Record<string, readonly [right: number, up: number, on: number]> = {
  w: [0, 0, 1], arrowup: [0, 0, 1], s: [0, 0, -1], arrowdown: [0, 0, -1], a: [-1, 0, 0], arrowleft: [-1, 0, 0],
  d: [1, 0, 0], arrowright: [1, 0, 0], e: [0, 1, 0], q: [0, -1, 0],
};
const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const soft = (t: number) => t * t * (3 - 2 * t);

type Events = {
  onCredits: (text: string) => void;
  onFail: (reason: string) => void;
  /** The visitor takes hold of the view, or steers with W, A, S or D, while the flight goes on by itself. True if they may; the city is then theirs. */
  onTake?: () => boolean;
};
type Trip = { from: THREE.Vector3; to: THREE.Vector3; over: number; yaw: [number, number]; pitch: [number, number]; at: number; seconds: number };

/** Google's city under the clouds: the camera's flight through it, then the visitor's own. */
export class CityScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(46, 1, NEAR, FAR);
  private readonly ahead = new THREE.PerspectiveCamera(46, 1, NEAR, FAR);
  private readonly target = new THREE.WebGLRenderTarget(1, 1, { samples: 4, type: THREE.HalfFloatType });
  private readonly airScene = new THREE.Scene();
  private readonly glow = new CityGlow();
  private readonly airMaterial: THREE.ShaderMaterial;
  private readonly abort = new AbortController();
  private readonly at: ReturnType<typeof metres>;
  private readonly fly: ReturnType<typeof cityFlight>;
  private readonly looks: readonly number[];
  private readonly google: GoogleCity;
  private readonly began = performance.now();
  private readonly spots: { id: string; at: THREE.Vector3; view: THREE.Vector3 }[];
  private readonly pressed = new Set<string>();
  private readonly speed = new THREE.Vector3();
  private readonly look = { yaw: 0, pitch: 0, toYaw: 0, toPitch: 0 };
  private readonly down = new THREE.Raycaster();
  private readonly one = new THREE.Vector3();
  private readonly two = new THREE.Vector3();
  private readonly three = new THREE.Vector3();
  private readonly size = new THREE.Vector2();
  private readonly widths = new Map<HTMLElement, number>();
  private front = 0;
  private still = 0;
  private position = 0;
  private roll = 0;
  /** Where the visitor was when the flight took over again, and how far the camera is on its way back. */
  private back: { position: THREE.Vector3; turn: THREE.Quaternion; at: number; far: number } | null = null;
  private leaving: { position: THREE.Vector3; turn: THREE.Quaternion; at: number } | null = null;
  /** How far the camera has climbed from the end of the flight to the plane seat, 0 to 1, and where it began if not there. */
  private rise = 0;
  private bound: number | null = null;
  private climbFrom: { position: THREE.Vector3; turn: THREE.Quaternion } | null = null;
  private readonly seat: { position: THREE.Vector3; turn: THREE.Quaternion; side: THREE.Vector3 } | null;
  private free = false;
  private trip: Trip | null = null;
  private passing = false;
  private dragging: number | null = null;
  /** A press during the flight that may still become a look around. */
  private grip: { id: number; x: number; y: number } | null = null;
  private opened = false;
  private busy = performance.now();
  private quality = 1;
  private ratio = 1;
  private frames: number[] = [];
  private credits = "";
  private dead = false;

  constructor(private readonly host: HTMLElement, private readonly city: City, key: string, private readonly names: HTMLElement[], private readonly events: Events) {
    this.at = metres(city);
    this.fly = cityFlight(city);
    this.looks = looks(city);
    this.spots = city.places.map(({ id, at, view }) => ({ id, at: this.at(at), view: this.at(view) }));
    this.seat = city.seat ? this.pose(this.at(city.seat.eye), this.at(city.seat.aim)) : null;
    this.renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: "high-performance" });
    this.target.depthTexture = new THREE.DepthTexture(1, 1, THREE.FloatType);
    const style = getComputedStyle(host), colour = (name: string) => ({ value: new THREE.Color(style.getPropertyValue(name).trim()) });
    const { from, up } = city.sun, [turn, rise] = [from, up].map(THREE.MathUtils.degToRad) as [number, number];
    const course = (city.river?.course ?? []).slice(0, BENDS).map((bend) => { const p = this.at(bend); return new THREE.Vector2(p.x, p.z); });
    this.airMaterial = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: AIR_VERTEX, fragmentShader: AIR_FRAGMENT, depthTest: false, depthWrite: false,
      uniforms: {
        tCity: { value: this.target.texture }, tFar: { value: this.target.depthTexture },
        uTurn: { value: this.camera.matrixWorld }, uToScreen: { value: new THREE.Matrix4() }, uLens: { value: new THREE.Vector2() },
        uEye: { value: this.camera.position }, uSun: { value: new THREE.Vector3(-Math.sin(turn) * Math.cos(rise), Math.sin(rise), Math.cos(turn) * Math.cos(rise)) },
        uLow: colour("--jr-city-haze"), uHigh: colour("--jr-city-sky"), uGlow: colour("--jr-city-glow"), uWater: colour("--jr-city-water"),
        uPixel: { value: new THREE.Vector2() }, uNearFar: { value: new THREE.Vector2(NEAR, FAR) }, uTime: { value: 0 },
        uLevel: { value: city.river?.level ?? 0 }, uReach: { value: city.river?.reach ?? 0 }, uBends: { value: course.length },
        uCourse: { value: Array.from({ length: BENDS }, (_, i) => course[i] ?? new THREE.Vector2()) },
      },
    });
    const sheet = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
    const air = new THREE.Mesh(sheet, this.airMaterial);
    air.frustumCulled = false;
    this.airScene.add(air);
    this.google = googleCity(key, city, Math.min(12, this.renderer.capabilities.getMaxAnisotropy()), (reason) => this.fail(reason));
    this.scene.add(this.google.group);
    Object.assign(this.down, { firstHitOnly: true });
    const canvas = this.renderer.domElement;
    canvas.setAttribute("aria-hidden", "true");
    canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.fail("graphics context lost"); }, { signal: this.abort.signal });
    host.prepend(canvas); // under the globe and the clouds
    this.bind();
    this.resize();
    this.seek(0);
  }

  /** The same measure a film gives, so the flight waits and slows down for either. */
  get progress(): FilmProgress {
    const started = this.ready, count = 100;
    if (!started) return { loaded: Math.round(clamp(this.google.loaded()) * count), count, picture: 0, started, seconds: 0 };
    // The flight reads this as pictures ready ahead of the camera, and slows down below 18 of them.
    const pace = !this.looks.length && this.front - this.position > 1.6 * AHEAD ? 1 : clamp(1 - (this.google.pending() - MUCH) / 700, SLOWEST, 1);
    return { loaded: pace < 1 ? 2 + 16 * pace : count, count, picture: 0, started, seconds: 0 };
  }

  get ready(): boolean {
    if (!this.opened) {
      const now = performance.now(), loaded = this.google.loaded(), waited = (now - this.began) / 1000;
      if (!loaded || this.google.pending() > 8) this.busy = now;
      this.opened = now - this.busy > CALM * 1000 || (loaded > 0 && waited > PATIENCE);
      if (!loaded && waited > PATIENCE) this.fail("Google's 3D city took too long");
    }
    return this.opened;
  }

  /** Goes to a point of the flight, 0 to 1, and from its end up to the plane seat. `bound` is where a quick move will end: the streets there load first. */
  seek(position: number, rise = 0, bound: number | null = null): void {
    this.bound = bound;
    this.rise = this.seat ? rise : 0;
    // Whoever stops on the way up, or turns round, goes on along the flight.
    if (this.leaving && this.leaving.at > 0.3 && position > 0 && position >= this.position) {
      this.leaving = null;
      this.returnToFlight();
    }
    this.position = position;
  }

  /** On its way back to the globe. */
  get away(): boolean {
    return this.leaving !== null;
  }

  /** The next climb to the plane seat begins here, wherever that is. */
  climbFromHere(): void {
    const { position, quaternion } = this.camera, here = { position: position.clone(), turn: quaternion.clone() };
    this.setFree(false);
    this.back = this.leaving = null;
    this.climbFrom = here;
  }

  /** In the seat. From here the climb leads back to the end of the flight. */
  seated(): void {
    this.climbFrom = null;
  }

  /** Straight up and away. The flight backwards would race past streets that are not loaded. */
  leave(): void {
    if (this.position <= 0) return;
    this.setFree(false);
    this.back = null;
    this.leaving = { position: this.camera.position.clone(), turn: this.camera.quaternion.clone(), at: 0 };
  }

  /** At the end of the flight the visitor flies. */
  setFree(free: boolean): void {
    if (free === this.free) return;
    this.free = free;
    this.pressed.clear();
    this.speed.set(0, 0, 0);
    this.trip = null;
    this.dragging = null;
    this.host.toggleAttribute("data-lenis-prevent", free); // the wheel flies here instead of scrolling the page
    if (!free) {
      this.returnToFlight();
      return;
    }
    this.back = this.leaving = null;
    const { yaw, pitch } = this.facing(this.camera.getWorldDirection(this.one));
    Object.assign(this.look, { yaw, pitch, toYaw: yaw, toPitch: pitch });
  }

  /** Flies on to one of the city's places, over the roofs. */
  visit(id: string): void {
    const spot = this.spots.find((candidate) => candidate.id === id);
    if (!spot || !this.free) return;
    const from = this.camera.position.clone(), far = from.distanceTo(spot.view);
    const { yaw, pitch } = this.facing(this.one.copy(spot.at).setY(spot.at.y * 0.55).sub(spot.view));
    const start = this.look.yaw, turn = THREE.MathUtils.euclideanModulo(yaw - start + Math.PI, 2 * Math.PI) - Math.PI;
    this.speed.set(0, 0, 0);
    this.trip = {
      from, to: spot.view, over: Math.min(260, far * 0.2), yaw: [start, start + turn], pitch: [this.look.pitch, pitch], at: 0, seconds: clamp(2.6 + far / 260, 3, 8),
    };
    this.google.watch(this.camera, this.size, 0.5); // what passes below matters less than what comes
  }

  resize(): void {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (!w || !h) return;
    const ratio = Math.min(devicePixelRatio || 1, 2, Math.sqrt(MOST_PIXELS / (w * h)) * 1.25) * this.quality;
    this.ratio = ratio;
    this.renderer.setPixelRatio(ratio);
    this.renderer.setSize(w, h, false);
    this.renderer.getDrawingBufferSize(this.size);
    this.target.setSize(this.size.x, this.size.y);
    this.glow.resize(this.size.x, this.size.y);
    const tall = LENS * Math.min(1, 16 / 9 / (w / h));
    for (const camera of [this.camera, this.ahead]) {
      camera.aspect = w / h;
      camera.fov = 2 * THREE.MathUtils.radToDeg(Math.atan(tall));
      camera.updateProjectionMatrix();
    }
    const u = this.airMaterial.uniforms;
    (u.uLens!.value as THREE.Vector2).set(tall * this.camera.aspect, tall);
    (u.uPixel!.value as THREE.Vector2).set(1 / this.size.x, 1 / this.size.y);
    this.google.watch(this.camera, this.size, this.trip ? 0.5 : 1);
    this.google.watch(this.ahead, this.size, 0.8);
  }

  /** `clear` is how far the clouds have parted, 0 to 1. While they are closed the city loads but is not drawn. */
  draw(dt: number, clear: number): void {
    if (this.dead) return;
    if (this.free) this.steer(dt);
    else this.follow(dt);
    this.still = (this.free && !this.trip && this.speed.lengthSq() < 1) || this.rise >= 1 ? this.still + dt : 0;
    this.google.detail(this.still > REST, this.ratio);
    this.camera.updateMatrixWorld();
    this.google.update();
    if (clear > 0) {
      const u = this.airMaterial.uniforms;
      u.uTime!.value = (performance.now() - this.began) / 1000;
      (u.uToScreen!.value as THREE.Matrix4).multiplyMatrices(this.camera.projectionMatrix, this.camera.matrixWorldInverse);
      this.renderer.setRenderTarget(this.target);
      this.renderer.render(this.scene, this.camera);
      this.renderer.setRenderTarget(this.glow.picture);
      this.renderer.render(this.airScene, this.camera);
      this.glow.finish(this.renderer);
      this.watchSpeed(dt);
    }
    this.placeNames();
    const text = this.google.credits();
    if (text !== this.credits) this.events.onCredits((this.credits = text));
  }

  dispose(): void {
    if (this.dead) return;
    this.dead = true;
    this.abort.abort();
    this.google.dispose();
    this.target.depthTexture?.dispose();
    this.target.dispose();
    this.airMaterial.dispose();
    this.glow.dispose();
    this.airScene.traverse((item) => { if (item instanceof THREE.Mesh) (item.geometry as THREE.BufferGeometry).dispose(); });
    freeContext(this.renderer.getContext());
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  /** The visitor wants the city, in the middle of the flight. */
  private take(): boolean {
    if (!this.events.onTake?.()) return false;
    this.setFree(true);
    return true;
  }

  private returnToFlight(): void {
    const position = this.camera.position.clone();
    this.fly(this.position, this.two, this.one);
    this.back = { position, turn: this.camera.quaternion.clone(), at: 0, far: position.distanceTo(this.two) };
  }

  private fail(reason: string): void {
    if (!this.dead) this.events.onFail(reason);
  }

  private facing(to: THREE.Vector3) {
    return { yaw: Math.atan2(to.x, to.z), pitch: Math.atan2(to.y, Math.hypot(to.x, to.z)) };
  }

  private direction(yaw: number, pitch: number, into: THREE.Vector3): THREE.Vector3 {
    return into.set(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch));
  }

  private pose(position: THREE.Vector3, aim: THREE.Vector3) {
    const helper = new THREE.PerspectiveCamera();
    helper.position.copy(position);
    helper.lookAt(aim);
    return { position, turn: helper.quaternion.clone(), side: new THREE.Vector3(1, 0, 0).applyQuaternion(helper.quaternion) };
  }

  /** Back and up from the last sight, or from wherever the visitor was, to the view from the plane seat. */
  private climb(dt: number, seat: NonNullable<CityScene["seat"]>): void {
    const { camera, one: aim, two, rise } = this;
    const from = this.climbFrom ?? (this.fly(1, two, aim), this.pose(two.clone(), aim));
    camera.position.lerpVectors(from.position, seat.position, rise);
    camera.position.y = THREE.MathUtils.lerp(from.position.y, seat.position.y, 1 - (1 - rise) ** 1.7); // above the roofs early
    camera.position.addScaledVector(seat.side, GLIDE * soft(rise) * Math.sin(((performance.now() - this.began) / 1000) * GLIDE_PACE));
    camera.quaternion.slerpQuaternions(from.turn, seat.turn, rise);
    this.roll *= Math.exp(-dt * 3);
    this.front = 1;
    this.ahead.position.copy(seat.position);
    this.ahead.quaternion.copy(seat.turn);
    this.ahead.updateMatrixWorld();
  }

  private follow(dt: number): void {
    const { camera, one: aim, two, three, leaving } = this;
    if (this.seat && (this.rise > 0 || this.climbFrom)) {
      this.climb(dt, this.seat);
      return;
    }
    if (leaving && this.position > 0) {
      leaving.at += dt;
      const t = leaving.at / LEAVE_SECONDS;
      camera.position.copy(leaving.position).y += LEAVE_UP * t * t;
      camera.quaternion.copy(leaving.turn);
      this.ahead.position.copy(camera.position);
      this.ahead.quaternion.copy(camera.quaternion);
      this.ahead.updateMatrixWorld();
      return;
    }
    this.leaving = null;
    if (this.opened && this.google.pending() < LITTLE) this.front += dt * GAIN;
    this.front = this.bound ?? Math.min(1, clamp(this.front, this.position + AHEAD, this.position + AHEAD_AT_MOST));
    // With sights to stop at, the next one matters more than the streets on the way to it.
    if (this.looks.length) this.front = this.looks.find((look) => look > (this.bound ?? this.position)) ?? 1;
    this.fly(this.front, this.ahead.position, aim);
    this.ahead.lookAt(aim);
    this.ahead.updateMatrixWorld();
    // The turn over the next moment leans the camera a little, the way an aircraft does.
    this.fly(Math.min(1, this.position + AHEAD), two, aim);
    const turn = this.position > 0.985 ? 0 : this.facing(two.subVectors(aim, two)).yaw;
    this.fly(this.position, camera.position, aim);
    const now = this.facing(three.subVectors(aim, camera.position)).yaw;
    const change = this.position > 0.985 ? 0 : THREE.MathUtils.euclideanModulo(turn - now + Math.PI, 2 * Math.PI) - Math.PI;
    const wanted = clamp(change * 0.3, -0.1, 0.1) * soft(clamp((1 - this.position) / 0.12)) * soft(clamp(this.position / 0.1));
    this.roll += (wanted - this.roll) * (dt ? 1 - Math.exp(-dt * 2.4) : 1);
    camera.up.set(0, 1, 0);
    camera.lookAt(aim);
    camera.rotateZ(this.roll);
    const { back } = this;
    if (!back) return;
    back.at = Math.min(1, back.at + dt / clamp(back.far / BACK_SPEED, 1.2, 6));
    const near = soft(back.at);
    camera.position.lerpVectors(back.position, two.copy(camera.position), near).y += Math.min(160, Math.max(0, back.far - 200) * 0.2) * Math.sin(Math.PI * near); // over the roofs
    camera.quaternion.slerpQuaternions(back.turn, camera.quaternion.clone(), near);
    if (back.at >= 1) this.back = null;
  }

  private steer(dt: number): void {
    const { camera, look, one, two, three } = this;
    const { trip } = this;
    if (!trip && this.passing) this.google.watch(camera, this.size);
    this.passing = trip !== null;
    if (trip) {
      trip.at = Math.min(1, trip.at + dt / trip.seconds);
      const t = trip.at, s = t * t * t * (t * (6 * t - 15) + 10);
      camera.position.lerpVectors(trip.from, trip.to, s).y += trip.over * Math.sin(Math.PI * s);
      look.yaw = look.toYaw = THREE.MathUtils.lerp(...trip.yaw, soft(clamp(t * 1.5)));
      look.pitch = look.toPitch = THREE.MathUtils.lerp(...trip.pitch, s);
      if (t >= 1) this.trip = null;
    } else {
      const k = 1 - Math.exp(-dt * 11);
      look.yaw += (look.toYaw - look.yaw) * k;
      look.pitch += (look.toPitch - look.pitch) * k;
      let right = 0, up = 0, on = 0;
      for (const key of this.pressed) { const [r, u, o] = KEYS[key] ?? [0, 0, 0]; right += r; up += u; on += o; }
      // "On" goes where the eye looks, so looking down and flying on brings the visitor down.
      const pace = (WALK + Math.max(0, camera.position.y) * 0.55) * (this.pressed.has("shift") ? 2.6 : 1);
      this.direction(look.yaw, look.pitch, one).multiplyScalar(on);
      one.x -= Math.cos(look.yaw) * right;
      one.z += Math.sin(look.yaw) * right;
      one.y += up;
      if (one.lengthSq() > 1) one.normalize();
      this.speed.lerp(one.multiplyScalar(pace), 1 - Math.exp(-dt * 3.2));
      if (this.speed.lengthSq() > 0.01) {
        camera.position.addScaledVector(this.speed, dt);
        const out = Math.hypot(camera.position.x, camera.position.z);
        if (out > OUT) { camera.position.x *= OUT / out; camera.position.z *= OUT / out; }
        const floor = Math.max(this.roofAt(camera.position), this.roofAt(two.copy(camera.position).addScaledVector(three.copy(this.speed).setY(0), 0.55)));
        if (camera.position.y < floor + CLEAR) camera.position.y += (floor + CLEAR - camera.position.y) * (1 - Math.exp(-dt * 5));
        camera.position.y = Math.min(CEILING, camera.position.y);
      }
    }
    this.roll *= Math.exp(-dt * 3);
    camera.up.set(0, 1, 0);
    camera.lookAt(this.direction(look.yaw, look.pitch, one).add(camera.position));
    camera.rotateZ(this.roll);
    // The second camera looks where the visitor is going.
    this.ahead.position.copy(trip ? trip.to : two.copy(camera.position).addScaledVector(this.speed, 1.5));
    if (trip) this.ahead.lookAt(this.direction(trip.yaw[1], trip.pitch[1], one).add(trip.to));
    else this.ahead.quaternion.copy(camera.quaternion);
    this.ahead.updateMatrixWorld();
  }

  /** The height of whatever stands at this spot. */
  private roofAt(spot: THREE.Vector3): number {
    this.down.set(this.three.set(spot.x, CEILING, spot.z), new THREE.Vector3(0, -1, 0));
    return this.down.intersectObject(this.google.group, true)[0]?.point.y ?? 0;
  }

  private bind(): void {
    const options = { signal: this.abort.signal }, { host, look, pressed } = this;
    host.addEventListener("pointerdown", (event) => {
      if (!event.isPrimary || event.button !== 0) return;
      if (!this.free) {
        if (this.events.onTake) this.grip = { id: event.pointerId, x: event.clientX, y: event.clientY };
        return;
      }
      this.trip = null;
      this.dragging = event.pointerId;
      host.setPointerCapture(event.pointerId);
    }, options);
    host.addEventListener("pointermove", (event) => {
      const { grip } = this;
      if (grip?.id === event.pointerId) {
        if (Math.hypot(event.clientX - grip.x, event.clientY - grip.y) < GRIP) return;
        this.grip = null;
        if (!this.take()) return;
        this.dragging = event.pointerId;
        host.setPointerCapture(event.pointerId);
      }
      if (this.dragging !== event.pointerId) return;
      const scale = (2 * LENS) / host.clientHeight;
      look.toYaw += event.movementX * scale;
      look.toPitch = clamp(look.toPitch + event.movementY * scale, -1.35, 0.6);
    }, options);
    host.addEventListener("wheel", (event) => {
      if (!this.free) return;
      event.preventDefault();
      this.trip = null;
      const push = clamp(-event.deltaY * (event.deltaMode ? 30 : 1), -120, 120) * (0.02 + Math.max(0, this.camera.position.y) * 0.00035) * 6;
      this.speed.addScaledVector(this.direction(look.yaw, look.pitch, this.one), push).clampLength(0, 60 + this.camera.position.y * 1.2);
    }, { ...options, passive: false });
    host.addEventListener("lostpointercapture", () => { this.dragging = null; }, options);
    for (const end of ["pointerup", "pointercancel"]) window.addEventListener(end, () => { this.grip = null; }, options);
    window.addEventListener("keydown", (event) => {
      const key = event.key.toLowerCase();
      if (event.metaKey || event.ctrlKey || event.altKey || (!KEYS[key] && key !== "shift")) return;
      if (event.target instanceof HTMLElement && event.target.matches("input, textarea, select")) return;
      // The arrow keys still scroll the page along the flight.
      if (!this.free && !("wasd".includes(key) && this.take())) return;
      if (key !== "shift") {
        event.preventDefault();
        this.trip = null;
      }
      pressed.add(key);
    }, options);
    window.addEventListener("keyup", (event) => { pressed.delete(event.key.toLowerCase()); }, options);
    window.addEventListener("blur", () => pressed.clear(), options);
  }

  /** The nearest place keeps its name; a name that would cover it waits until there is room. */
  private placeNames(): void {
    const { clientWidth: w, clientHeight: h } = this.host, taken: { x: number; y: number; w: number }[] = [];
    const order = this.spots.map((spot, i) => ({ spot, name: this.names[i], far: spot.at.distanceTo(this.camera.position) })).sort((a, b) => a.far - b.far);
    for (const { spot, name, far } of order) {
      if (!name) continue;
      const at = this.one.copy(spot.at).project(this.camera), x = ((at.x + 1) / 2) * w, y = ((1 - at.y) / 2) * h;
      let wide = this.widths.get(name);
      if (!wide) this.widths.set(name, (wide = name.offsetWidth));
      const shown = this.free && !this.trip && far > 60 && far < 3500 && at.z < 1 && x > wide / 2 && x < w - wide / 2 && y > 130 && y < h - 40
        && taken.every((other) => Math.abs(other.x - x) > (other.w + (wide ?? 0)) / 2 + 10 || Math.abs(other.y - y) > 62);
      name.dataset.on = String(shown);
      name.inert = !shown;
      if (!shown) continue;
      name.style.transform = `translate(${x}px,${y}px) translate(-50%,-100%)`;
      taken.push({ x, y, w: wide });
    }
  }

  /** On slower machines the picture gets fewer pixels, in two steps, before anything else gives. */
  private watchSpeed(dt: number): void {
    if (dt <= 0 || dt >= 0.1) return;
    this.frames.push(dt);
    if (this.frames.length < 90) return;
    const middle = this.frames.sort((a, b) => a - b)[45] ?? 0;
    this.frames = [];
    if (middle < 0.024 || this.quality < 0.6) return;
    this.quality *= 0.75;
    this.resize();
  }
}
