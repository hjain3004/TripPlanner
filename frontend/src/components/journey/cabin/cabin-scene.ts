import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { freeContext } from "../free-context";
import { WIDE, type Place } from "./cabin-place";

/** The cabin was modelled in metres, seen from this far in front of the wall, with the glass a little behind it. */
const EYE = 0.86;
const GLASS = 0.95;
/** Half-height of the view, as a tangent. */
const LENS = 0.36 / 0.555 / 2 / GLASS;
/** The wall leans back towards the ceiling, along a circle of this radius. */
const CURVE = 2.1;
/** At the end of the push the camera is this close to the glass, and nothing of the frame is on screen. */
const THROUGH = 0.03;
/** The lower edge of the shade: 0.055 of the glass covered when open, all of it when closed. */
const shadeEdge = (closed: number) => 0.18 - (0.055 + 0.948 * closed) * 0.36;
/** The visitor's head moves with the pointer by this much, in metres. */
const HEAD = 0.011;
const MOST_WIDE = 2880;
const FOLDER = "/journey/cabin/";
const SHEETS = { tClosed: "light-closed.webp", tStart: "light-start.webp", tEnd: "light-end.webp" } as const;

const VERTEX = `
uniform float uEdge; varying vec2 vUv; varying vec2 vAt;
void main(){
  vec3 p=position;
  #ifdef SHADE
  p.y+=uEdge; p.z+=p.y*p.y/${(2 * CURVE).toFixed(1)};
  #endif
  vUv=uv; vAt=p.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
}`;
/** The sheets hold the finished light of three settings: shade closed, open over the Earth, open over the city. */
const FRAGMENT = `
uniform sampler2D tClosed,tStart,tEnd,tWeave; uniform float uShut,uHome; varying vec2 vUv; varying vec2 vAt;
float speck(vec2 p){ return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715)))); }
void main(){
  vec3 open=mix(texture2D(tStart,vUv).rgb,texture2D(tEnd,vUv).rgb,uHome);
  #ifdef SHADE
  float shut=smoothstep(0.,.1,uShut);
  #else
  float shut=uShut;
  #endif
  vec3 c=mix(open,texture2D(tClosed,vUv).rgb,shut);
  #ifdef WEAVE
  c*=1.+(texture2D(tWeave,vAt*9.952).r-.5)*WEAVE;
  #endif
  gl_FragColor=vec4(c+(speck(gl_FragCoord.xy)-.5)/255.,1.);
}`;
/** The inner pane: a little cabin light on it, more towards two corners. */
const PANE_FRAGMENT = `
uniform float uVeil; varying vec2 vAt;
void main(){ float t=clamp(dot(vAt/vec2(.119,.18),vec2(.45,-.35))*.5+.5,0.,1.);
  float a=(t<.45?mix(.15,.03,t/.45):mix(.03,.09,(t-.45)/.55))*uVeil; gl_FragColor=vec4(vec3(a),a); }`;

export type CabinView = {
  /** 0 in the seat, 1 outside the glass. */
  push: number;
  /** 0 open, 1 closed. */
  shut: number;
  /** 0 the light of the first seat, 1 of the last. */
  home: number;
};
/** Where the wall is, for words written on it. Null once it is out of sight. */
/** How much larger the window is on screen than from the seat. */
export const closeness = (push: number) => Math.pow(GLASS / THROUGH, push);

export type Wall = { scale: number; x: number; y: number } | null;

const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));

/** The plane cabin, on its own see-through canvas over the globe and the city. It draws only when something in it has moved. */
export class CabinScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(THREE.MathUtils.radToDeg(2 * Math.atan(LENS)), 1, 0.004, 20);
  private readonly abort = new AbortController();
  private readonly uniforms = {
    tClosed: { value: null as THREE.Texture | null }, tStart: { value: null as THREE.Texture | null }, tEnd: { value: null as THREE.Texture | null },
    tWeave: { value: null as THREE.Texture | null }, uShut: { value: 1 }, uHome: { value: 0 }, uEdge: { value: shadeEdge(1) }, uVeil: { value: 1 },
  };
  private readonly pointer = { x: 0, y: 0 };
  private readonly head = { x: 0, y: 0 };
  private drawn = "";
  private ready = false;
  private width = 0;
  private height = 0;
  private place = WIDE;

  /** `placeOf` says where the window stands for a size of the screen; without it always in the middle. */
  constructor(private readonly host: HTMLElement, private readonly onFail: (reason: string) => void, private readonly placeOf: (width: number, height: number) => Place = () => WIDE) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: "high-performance" });
    this.renderer.setClearColor(0x000000, 0);
    const canvas = this.renderer.domElement;
    canvas.setAttribute("aria-hidden", "true");
    canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.fail("graphics context lost"); }, { signal: this.abort.signal });
    window.addEventListener("pointermove", ({ clientX, clientY }) => {
      this.pointer.x = clamp((2 * clientX) / innerWidth - 1, -1);
      this.pointer.y = clamp(1 - (2 * clientY) / innerHeight, -1);
    }, { passive: true, signal: this.abort.signal });
    host.append(canvas);
    this.resize();
  }

  /** Everything for the first seat. The light of the last one follows by itself. */
  async load(): Promise<void> {
    const [gltf, closed, start, weave] = await Promise.all([
      new GLTFLoader().loadAsync(`${FOLDER}cabin.glb`), this.sheet(SHEETS.tClosed), this.sheet(SHEETS.tStart), this.sheet("weave.webp"),
    ]);
    if (this.abort.signal.aborted) return;
    weave.wrapS = weave.wrapT = THREE.RepeatWrapping;
    weave.generateMipmaps = true;
    weave.minFilter = THREE.LinearMipmapLinearFilter;
    weave.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    const u = this.uniforms;
    u.tClosed.value = closed;
    u.tStart.value = u.tEnd.value = start;
    u.tWeave.value = weave;
    const look = (defines: Record<string, string | number>) =>
      new THREE.ShaderMaterial({ uniforms: u, vertexShader: VERTEX, fragmentShader: FRAGMENT, defines, side: THREE.DoubleSide, toneMapped: false });
    const looks: Record<string, THREE.Material> = { Wall: look({ WEAVE: "0.75" }), Linen: look({ WEAVE: "0.95" }), Frame: look({}), Shade: look({ SHADE: 1 }) };
    for (const [name, material] of Object.entries(looks)) {
      const part = gltf.scene.getObjectByName(name);
      if (!(part instanceof THREE.Mesh)) throw new Error(`the cabin has no ${name}`);
      part.material = material;
      part.frustumCulled = false; // the shade moves in the shader
    }
    this.scene.add(gltf.scene);
    const pane = new THREE.Mesh(new THREE.PlaneGeometry(0.26, 0.38), new THREE.ShaderMaterial({
      uniforms: u, vertexShader: VERTEX, fragmentShader: PANE_FRAGMENT, transparent: true, depthWrite: false, toneMapped: false,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
    }));
    pane.position.z = -0.112;
    this.scene.add(pane);
    await this.renderer.compileAsync(this.scene, this.camera);
    if (this.abort.signal.aborted) return;
    this.ready = true;
    void this.sheet(SHEETS.tEnd).then((end) => {
      if (this.abort.signal.aborted) return;
      u.tEnd.value = end;
      this.renderer.initTexture(end); // now, not in the middle of the flight
      this.drawn = "";
    }, () => { /* the first light stays */ });
  }

  /** Returns where the wall now is on screen. */
  draw({ push, shut, home }: CabinView, dt: number): Wall {
    const gone = push > 0.999, canvas = this.renderer.domElement;
    if (!this.ready || !this.width) return gone ? null : { scale: 1, x: 0, y: 0 };
    const visibility = gone ? "hidden" : "visible";
    if (canvas.style.visibility !== visibility) canvas.style.visibility = visibility;
    if (gone) return null;
    const near = 1 - Math.exp(-dt * 3.5), still = 1 - push;
    this.head.x += (this.pointer.x * HEAD - this.head.x) * near;
    this.head.y += (this.pointer.y * HEAD * 0.6 - this.head.y) * near;
    const [x = 0, y = 0] = [this.head.x * still, this.head.y * still].map((n) => Math.round(n * 20000) / 20000);
    // The same share closer in every moment looks like an even move.
    const glass = GLASS * Math.pow(THROUGH / GLASS, push), wall = glass - GLASS + EYE;
    const state = [glass.toFixed(5), shut.toFixed(4), home, x, y, this.width, this.height].join();
    const { scale, x: across, y: down } = this.place, wide = scale * this.width, high = scale * this.height, pixels = high / (2 * LENS);
    if (state !== this.drawn) {
      this.drawn = state;
      this.camera.position.set(x, y, wall);
      // The head moves, but the view outside stays in its place: only the frame shifts in front of it.
      this.camera.setViewOffset(wide, high, wide / 2 - across * this.width - (x * pixels) / glass, high / 2 - down * this.height + (y * pixels) / glass, this.width, this.height);
      const u = this.uniforms;
      u.uShut.value = shut;
      u.uHome.value = home;
      u.uEdge.value = shadeEdge(shut);
      u.uVeil.value = still * still;
      this.renderer.render(this.scene, this.camera);
    }
    if (wall < 0.06) return null;
    const drift = pixels * (1 / glass - 1 / wall);
    return { scale: EYE / wall, x: x * drift, y: -y * drift };
  }

  resize(): void {
    const { clientWidth, clientHeight } = this.host;
    if (!clientWidth || !clientHeight) return;
    this.width = clientWidth;
    this.height = clientHeight;
    this.place = this.placeOf(clientWidth, clientHeight);
    this.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2, MOST_WIDE / clientWidth));
    this.renderer.setSize(clientWidth, clientHeight, false);
    this.camera.aspect = clientWidth / clientHeight;
    this.camera.updateProjectionMatrix();
    this.drawn = "";
  }

  dispose(): void {
    this.abort.abort();
    this.scene.traverse((item) => {
      if (!(item instanceof THREE.Mesh)) return;
      (item.geometry as THREE.BufferGeometry).dispose();
      (item.material as THREE.Material).dispose();
    });
    for (const { value } of Object.values(this.uniforms)) if (value instanceof THREE.Texture) value.dispose();
    freeContext(this.renderer.getContext());
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  private async sheet(file: string): Promise<THREE.Texture> {
    const response = await fetch(FOLDER + file, { signal: this.abort.signal });
    if (!response.ok) throw new Error(`missing ${file}`);
    const texture = new THREE.Texture(await createImageBitmap(await response.blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" }));
    Object.assign(texture, { flipY: false, colorSpace: THREE.NoColorSpace, generateMipmaps: false, minFilter: THREE.LinearFilter });
    texture.needsUpdate = true;
    return texture;
  }

  private fail(reason: string): void {
    if (!this.abort.signal.aborted) this.onFail(reason);
  }
}
