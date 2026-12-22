import * as THREE from "three";

/** The bill as a real sheet: 220 mm wide, its top third folded forward while it lies in the tray (metres). */
export const SHEET_W = 0.22;
export const SHEET_L = 0.1413;
const FLAP = 0.043;
const BODY = SHEET_L - FLAP;
const FOLD_Z = SHEET_L / 2 - BODY;
/** Middle of the part that lies on the tray, in the sheet's own coordinates. */
export const LYING_Z = SHEET_L / 2 - BODY / 2;
const COLS = 28;
const BODY_ROWS = 22;
const FLAP_ROWS = 10;
/** Resting against the far rim, and how much further it tips for a hand or a glint. */
const LEAN = (6.6 * Math.PI) / 180;
const TIP = (17 * Math.PI) / 180;
const FOLDED = (171 * Math.PI) / 180;

const VERTEX = /* glsl */ `
  varying vec2 vUv; varying vec3 vN; varying float vS;
  attribute float along;
  void main(){ vUv=uv; vS=along; vN=normalize(mat3(modelMatrix)*normal); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`;

const FRAGMENT = /* glsl */ `
  uniform sampler2D map; uniform float uInk, uFlat, uGlint, uEdge, uCover; uniform vec3 uKey; uniform vec3 uTicket;
  varying vec2 vUv; varying vec3 vN; varying float vS;
  void main(){
    vec2 q=abs(vUv-.5)*vec2(400.,257.)-vec2(200.,128.5)+14.*uFlat;                       // the ticket has round corners
    if(uFlat>.01 && length(max(q,0.))>14.*uFlat) discard;
    vec4 t=texture2D(map,vUv); vec3 n=normalize(vN); if(!gl_FrontFacing) n=-n;
    bool front=gl_FrontFacing;
    float fibre=t.a*2.-1.;
    vec3 base=vec3(.985,.945,.865)*(1.+fibre*.05);
    if(!front) base*=vec3(.975,.965,.945);
    vec3 ink=t.rgb; float amount=front? uInk : 0.;
    vec3 c=mix(base, base*ink, amount);
    float key=max(dot(n,uKey),0.);
    c*=mix(mix(vec3(.94,.91,.87),vec3(.70,.66,.62),uCover), vec3(1.05,1.0,.92), smoothstep(.05,.80,key));
    // the fold presses a soft shadow onto the sheet just below its edge
    if(front && vS>=0.) c*=1.-uCover*.42*(1.-smoothstep(uEdge,uEdge+.011,vS));
    if(vS<0.) c*=1.-.10*uCover*(1.-smoothstep(0.,.006,-vS));
    float band=vUv.x*.8+vUv.y*.35, g=exp(-pow((band-uGlint)/.075,2.));
    c+=g*vec3(.20,.155,.085);
    c=mix(c,uTicket,uFlat);
    gl_FragColor=vec4(c,1.);
  }`;

export type PaperPose = {
  /** 0 leaning on the tray's far rim, 1 tipped up from the back so the guest can read it. */
  tip: number;
  /** 1 while it rests against the rim, 0 once it is in the air. */
  lean: number;
  /** 0 folded, 1 open and flat. */
  unfold: number;
  /** Air catching the sheet while it moves. */
  flex: number;
  /** 0 lit paper with ink, 1 the ticket's own flat colour. */
  blank: number;
};

/** One bending sheet, updated on the CPU. Under a thousand points, only while it moves. */
export class PaperSheet {
  readonly mesh: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>;
  private readonly rows: { v: number; flap: boolean; along: number }[] = [];

  constructor(map: THREE.Texture) {
    for (let r = 0; r <= BODY_ROWS; r += 1) this.rows.push({ v: (BODY * (1 - r / BODY_ROWS)) / 1, flap: false, along: BODY * (1 - r / BODY_ROWS) });
    for (let r = 0; r <= FLAP_ROWS; r += 1) this.rows.push({ v: (FLAP * r) / FLAP_ROWS, flap: true, along: -(FLAP * r) / FLAP_ROWS });
    const count = this.rows.length * (COLS + 1);
    const uv = new Float32Array(count * 2);
    const along = new Float32Array(count);
    const index: number[] = [];
    this.rows.forEach((row, r) => {
      for (let c = 0; c <= COLS; c += 1) {
        const i = r * (COLS + 1) + c;
        uv[i * 2] = c / COLS;
        uv[i * 2 + 1] = (row.flap ? BODY + row.v : BODY - row.v) / SHEET_L;
        along[i] = row.along;
        if (c < COLS && r < this.rows.length - 1 && r !== BODY_ROWS) {
          const b = i + COLS + 1;
          index.push(i, i + 1, b, i + 1, b + 1, b);
        }
      }
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(count * 3), 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
    geometry.setAttribute("along", new THREE.BufferAttribute(along, 1));
    geometry.setIndex(index);
    const material = new THREE.ShaderMaterial({
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
      side: THREE.DoubleSide,
      toneMapped: false,
      uniforms: {
        map: { value: map },
        uInk: { value: 1 },
        uFlat: { value: 0 },
        uGlint: { value: -1 },
        uEdge: { value: 0 },
        uCover: { value: 1 },
        uKey: { value: new THREE.Vector3(-0.42, 0.86, -0.28).normalize() },
        uTicket: { value: new THREE.Vector3(255 / 255, 253 / 255, 250 / 255) },
      },
    });
    this.mesh = new THREE.Mesh(geometry, material);
    this.mesh.name = "BillSheet";
    this.mesh.frustumCulled = false;
    this.mesh.renderOrder = 4;
    this.pose({ tip: 0, lean: 1, unfold: 0, flex: 0, blank: 0 });
  }

  set glint(at: number) { this.mesh.material.uniforms.uGlint!.value = at; }

  pose({ tip, lean, unfold, flex, blank }: PaperPose): void {
    const { geometry, material } = this.mesh;
    const p = geometry.attributes.position as THREE.BufferAttribute;
    // The flap loosens a little when the sheet is lifted, then swings over and lies flat.
    const angle = FOLDED * (1 - unfold) - 0.2 * tip * (1 - unfold);
    // Seen from a cushion the tray is almost edge-on. The sheet turns on its near edge, so tipping shows more of it.
    const pitch = LEAN * lean + TIP * tip;
    const pc = Math.cos(pitch);
    const ps = Math.sin(pitch);
    const hinge = SHEET_L / 2;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    this.rows.forEach((row, r) => {
      for (let c = 0; c <= COLS; c += 1) {
        const x = (c / COLS - 0.5) * SHEET_W;
        const s = c / COLS - 0.5;
        const rest = 0.0007 * (1 - unfold) * Math.sin(c * 0.37 + row.along * 40); // handmade paper is never dead flat
        let y: number;
        let z: number;
        if (row.flap) {
          const soft = 0.0011 * (1 - unfold); // thickness of the fold itself
          y = row.v * sin + soft;
          z = FOLD_Z - row.v * cos;
        } else {
          const k = row.v / BODY;
          z = FOLD_Z + row.v;
          y = tip * 0.007 * Math.sin(Math.PI * k); // it bows a little as it is drawn up
        }
        const airy = (z / SHEET_L) * Math.PI;
        y += flex * (0.016 * Math.cos(airy) + 0.011 * (s * s * 4 - 0.4)) + Math.abs(rest);
        const back = hinge - z;
        p.setXYZ(r * (COLS + 1) + c, x, y * pc + back * ps, hinge - back * pc + y * ps);
      }
    });
    p.needsUpdate = true;
    geometry.computeVertexNormals();
    const u = material.uniforms;
    u.uEdge!.value = Math.max(0, -cos) * FLAP;
    u.uCover!.value = 1 - unfold;
    u.uInk!.value = 1 - blank;
    u.uFlat!.value = blank;
  }

  dispose(): void {
    this.mesh.geometry.dispose();
    (this.mesh.material.uniforms.map!.value as THREE.Texture).dispose();
    this.mesh.material.dispose();
  }
}
