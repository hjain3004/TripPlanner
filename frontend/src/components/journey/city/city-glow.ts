import * as THREE from "three";

const SHEET = `out vec2 at; void main(){ at=position.xy*.5+.5; gl_Position=vec4(position.xy,0.,1.); }`;
const HEAD = `precision highp float; in vec2 at; out vec4 o; uniform sampler2D tFrom; uniform vec2 uStep;`;

/** Half the size each time. The first pass keeps only what is bright, and holds single glittering points back so they don't flicker. */
const SMALLER = `${HEAD} uniform float uFrom;
vec3 take(vec2 by){
  vec3 c=min(texture(tFrom,at+by*uStep).rgb,vec3(6.)); if(uFrom<=0.) return c;
  float light=dot(c,vec3(.2126,.7152,.0722)); return c*smoothstep(uFrom,uFrom+.45,light)/(1.+light*.5);
}
void main(){ o=vec4(take(vec2(0.))*.5+(take(vec2(-1.,-1.))+take(vec2(1.,-1.))+take(vec2(-1.,1.))+take(vec2(1.,1.)))*.125,1.); }`;

/** Back up again, each size softened and added to the next. */
const LARGER = `${HEAD} uniform float uShare;
vec3 take(float x,float y){ return texture(tFrom,at+vec2(x,y)*uStep).rgb; }
void main(){ o=vec4(((take(-1.,0.)+take(1.,0.)+take(0.,-1.)+take(0.,1.))*2.+take(-1.,-1.)+take(1.,-1.)+take(-1.,1.)+take(1.,1.)+take(0.,0.)*4.)/16.*uShare,1.); }`;

/** The finished picture: the glow, bright light that rolls off instead of clipping, cool shade and warm light, slightly darker corners. */
const FINISH = `${HEAD} uniform sampler2D tGlow; uniform float uGlow;
float hash(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
void main(){
  vec3 c=texture(tFrom,at).rgb+texture(tGlow,at).rgb*uGlow;
  float light=dot(c,vec3(.2126,.7152,.0722));
  c*=mix(vec3(.97,.995,1.04),vec3(1.02,1.003,.98),smoothstep(.015,.5,light));
  c=max(mix(vec3(light),c,1.1),0.);
  vec2 off=at-.5; c*=1.-.14*pow(dot(off,off)*2.,2.);
  c=mix(c,.8+.22*(1.-exp(-(c-.8)/.22)),step(.8,c));
  c=clamp(c,0.,1.); c=mix(1.055*pow(c,vec3(1./2.4))-.055,c*12.92,lessThan(c,vec3(.0031308)));
  o=vec4(c+(hash(gl_FragCoord.xy)-.5)/255.,1.); // less than one step of colour: keeps the sky from banding
}`;

/** Sizes of the glow, each half the one before. */
const SIZES = 6;

/** The last steps of a city's picture. Draw the picture into `picture`, then call `finish`. */
export class CityGlow {
  readonly picture = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, depthBuffer: false });
  private readonly sizes = Array.from({ length: SIZES }, () => new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, depthBuffer: false }));
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.Camera();
  private readonly smaller = this.pass(SMALLER, { uFrom: { value: 0 } });
  private readonly larger = this.pass(LARGER, { uShare: { value: 1 } }, THREE.AdditiveBlending);
  private readonly last = this.pass(FINISH, { tGlow: { value: null }, uGlow: { value: 0.07 } });
  private readonly sheet: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>;

  constructor() {
    const shape = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
    this.sheet = new THREE.Mesh(shape, this.last);
    this.sheet.frustumCulled = false;
    this.scene.add(this.sheet);
  }

  resize(width: number, height: number): void {
    this.picture.setSize(width, height);
    this.sizes.forEach((size, i) => size.setSize(Math.max(1, width >> (i + 1)), Math.max(1, height >> (i + 1))));
  }

  finish(renderer: THREE.WebGLRenderer): void {
    const { sizes, smaller, larger, last, picture } = this, clears = renderer.autoClear;
    renderer.autoClear = false; // the sizes are added to each other
    sizes.forEach((size, i) => {
      smaller.uniforms.uFrom!.value = i ? 0 : 0.6;
      this.run(renderer, smaller, sizes[i - 1] ?? picture, size);
    });
    for (let i = SIZES - 1; i > 0; i--) this.run(renderer, larger, sizes[i]!, sizes[i - 1]!);
    last.uniforms.tGlow!.value = sizes[0]!.texture;
    this.run(renderer, last, picture, null);
    renderer.autoClear = clears;
  }

  dispose(): void {
    for (const target of [this.picture, ...this.sizes]) target.dispose();
    for (const material of [this.smaller, this.larger, this.last]) material.dispose();
    this.sheet.geometry.dispose();
  }

  private pass(fragmentShader: string, uniforms: Record<string, THREE.IUniform>, blending: THREE.Blending = THREE.NoBlending): THREE.ShaderMaterial {
    return new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: SHEET, fragmentShader, blending, depthTest: false, depthWrite: false,
      uniforms: { tFrom: { value: null }, uStep: { value: new THREE.Vector2() }, ...uniforms },
    });
  }

  private run(renderer: THREE.WebGLRenderer, material: THREE.ShaderMaterial, from: THREE.WebGLRenderTarget, to: THREE.WebGLRenderTarget | null): void {
    material.uniforms.tFrom!.value = from.texture;
    (material.uniforms.uStep!.value as THREE.Vector2).set(1 / from.width, 1 / from.height);
    this.sheet.material = material;
    renderer.setRenderTarget(to);
    renderer.render(this.scene, this.camera);
  }
}
