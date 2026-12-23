import * as THREE from "three";

/** Size of the steam's own plane, metres. It stands behind the lid and faces the guest. */
export const STEAM_W = 0.46;
export const STEAM_H = 0.66;

const VERTEX = /* glsl */ `
  varying vec2 vUv;
  void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`;

// Three soft wisps that rise, lean with the draught, curl and thin out. The window is behind them, so their
// rims are brightest. Everything is noise over time, so nothing loops.
const FRAGMENT = /* glsl */ `
  uniform float uTime, uOpacity; varying vec2 vUv;
  float h(vec2 p){ p=fract(p*vec2(127.1,311.7)); p+=dot(p,p+34.23); return fract(p.x*p.y); }
  float n(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
    return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y); }
  float fbm(vec2 p){ float v=0.,a=.55; for(int i=0;i<3;i++){ v+=a*n(p); p=mat2(.8,-.6,.6,.8)*p*2.1+7.3; a*=.45; } return v; }
  float wisp(vec2 u, float x0, float seed, float width, float reach, float t){
    float y=u.y, up=smoothstep(.0,.9,y);
    float spine=x0+.05*y+(.085*sin(y*5.2-t*.62+seed)+.05*(fbm(vec2(y*2.6-t*.34,seed))-.5)*2.)*up;
    float w=width*mix(.42,2.6,pow(y/reach,1.15)), d=(u.x-spine)/w;
    float body=exp(-d*d*1.9), rim=exp(-pow(abs(d)-.72,2.)*9.);
    float tear=fbm(vec2(d*1.1+seed*3.,y*5.4-t*.80)+vec2(fbm(vec2(d,y*3.-t*.3)),0.));
    float puff=.62+.38*sin(t*.47+seed*2.1);                                   // each wisp comes and goes on its own
    float life=smoothstep(.0,.07,y)*(1.-smoothstep(reach*.40,reach,y))*(1.-smoothstep(.78,1.,y));
    return (body*.72+rim*.42)*smoothstep(.26,.74,tear+.16*(1.-y))*life*puff; }
  void main(){
    float t=uTime;
    float d=wisp(vUv,.50,0.3,.105,1.25,t)+.85*wisp(vUv,.45,2.7,.080,1.05,t*1.07)+.70*wisp(vUv,.55,5.1,.072,.85,t*.93);
    d*=smoothstep(.0,.10,vUv.x)*smoothstep(1.,.90,vUv.x);
    float a=(1.-exp(-d*1.5))*.78*uOpacity; if(a<.003) discard;
    vec3 c=mix(vec3(.93,.94,.97),vec3(1.,.972,.925),smoothstep(.75,.1,vUv.y));
    gl_FragColor=vec4(c,a); }`;

export type KettleSteam = {
  mesh: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>;
  /** Advances the wisps, and fades them in or away. */
  update: (seconds: number, on: boolean) => void;
  readonly fading: boolean;
  reset: () => void;
  dispose: () => void;
};

export function createKettleSteam(origin: THREE.Vector3): KettleSteam {
  const geometry = new THREE.PlaneGeometry(STEAM_W, STEAM_H);
  geometry.translate(0, STEAM_H / 2, 0);
  const material = new THREE.ShaderMaterial({
    uniforms: { uTime: { value: 3.7 }, uOpacity: { value: 0 } },
    vertexShader: VERTEX,
    fragmentShader: FRAGMENT,
    transparent: true,
    depthWrite: false,
    toneMapped: false,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = "KettleSteam";
  mesh.position.copy(origin);
  mesh.renderOrder = 3;
  let time = 3.7;
  let opacity = 0;
  const write = () => {
    material.uniforms.uTime!.value = time;
    material.uniforms.uOpacity!.value = opacity;
  };
  return {
    mesh,
    get fading() { return opacity > 0; },
    update(seconds, on) {
      time += seconds;
      opacity = Math.min(1, Math.max(0, opacity + (on ? seconds / 1.1 : -seconds / 0.45)));
      write();
    },
    reset() {
      opacity = 0;
      write();
    },
    dispose() {
      geometry.dispose();
      material.dispose();
    },
  };
}
