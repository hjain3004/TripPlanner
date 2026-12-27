/** Shared by every page that falls from the globe through the clouds. */
const GLOBE = `#version 300 es
precision highp float;
out vec4 o;
uniform vec2 uRes, uCut;
uniform float uAspect, uT, uH, uDeck;
uniform vec3 uF, uU, uR;          // camera basis
uniform vec3 uN;                  // from the Earth's middle to the camera; -uF while it looks straight down
uniform float uSpace;             // how dark the sky is beside the globe
uniform vec3 uEP, uNorthP; // target frame
uniform float uRetreat, uAhead, uTravel;
uniform float uAlt[8];

uniform vec3 uSun;
uniform sampler2D tEarth, tClouds, tWide, tAerial, tDepth;
const float R = 6371.0;
float hsh(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float vn(vec2 p){ vec2 i=floor(p), f=fract(p); vec2 u=f*f*(3.-2.*f);
  return mix(mix(hsh(i),hsh(i+vec2(1,0)),u.x),mix(hsh(i+vec2(0,1)),hsh(i+vec2(1,1)),u.x),u.y); }
float fbm(vec2 p, float fp, float seed){
  float s=7.0, a=1.0, sum=0., norm=0.;
  mat2 rot=mat2(0.8,0.6,-0.6,0.8);
  vec2 q=p+seed*17.3;
  for(int i=0;i<14;i++){
    norm+=a;
    float w=clamp((s/(fp*3.0))-1.0,0.,1.);
    if(w>0.) sum+=a*w*(vn(q/s+float(i)*3.1)-0.5);
    q=rot*q; s*=0.5; a*=0.6;
  }
  return 0.5+sum/norm*1.6;
}
vec3 earthCol(vec3 q){
  vec3 n=normalize(q);
  float lat=asin(clamp(n.y,-1.,1.)); float lon=atan(-n.z,n.x);
  vec2 uv=vec2(lon/6.2831853+0.5, 0.5-lat/3.14159265);
  // Longitude jumps from +180 to -180 in the Pacific. Without this the jump shows as a thin line.
  vec2 du=dFdx(uv), dv=dFdy(uv); du.x-=floor(du.x+.5); dv.x-=floor(dv.x+.5);
  vec3 c=textureGrad(tEarth,uv,du,dv).rgb;
  c=pow(c,vec3(0.9))*1.12;
  float cl=textureGrad(tClouds,uv,du,dv).r;
  float lam=clamp(dot(n,uSun),0.,1.);
  c=mix(c,vec3(1.0),cl*0.85);
  return c*(0.42+0.7*lam);
}
vec3 bg(vec2 p){ float r=length(p*vec2(uAspect,1.)); return mix(mix(vec3(0.36,0.60,0.88),vec3(0.13,0.32,0.62),smoothstep(1.55,2.15,r)),vec3(.05,.085,.17),uSpace); }

`;

const LAKE = `
// Intersect the pixel ray with the opening camera's inverse-depth surface.
// A camera setback of b projects a point at Z to (x,y)/(1+b/Z).
// The wider Flow capture supplies the border outside the film gate.
vec3 approach(){
  // Identical crop, filter and texture coordinates to SHOT_FRAGMENT at the join.
  float a=uRes.x/uRes.y;
  vec2 sz=a>2560./1440.?vec2(2560.,2560./a):vec2(1440.*a,1440.);
  vec2 screen=vec2(gl_FragCoord.x,uRes.y-gl_FragCoord.y)/uRes;
  vec2 uv=(vec2(1280.,720.)+(screen-.5)*sz)/vec2(2560.,1440.);
  float footprint=max(1.,sz.x/uRes.x*float(textureSize(tAerial,0).y)/1440.);
  if(uRetreat==0.) return textureLod(tAerial,vec2((uv.x-uCut.x)/uCut.y,uv.y),log2(footprint)).rgb;
  vec2 ray=uv-.5;
  for(int i=0;i<4;i++){
    float invZ = textureLod(tDepth,uv,5.).r * (255./90.);
    uv = .5 + ray * (1. + uRetreat * invZ);
  }
  vec2 edge = min(uv,1.-uv)*vec2(2560.,1440.);
  float inset = min(edge.x,edge.y);
  vec3 outside = textureLod(tWide,uv*.5+.25,0.).rgb;
  uv.x=(uv.x-uCut.x)/uCut.y;
  vec3 inside = textureLod(tAerial,uv,log2(footprint)).rgb;
  return mix(outside,inside,smoothstep(0.,min(64.,uRetreat*2000.)+.001,inset));
}

`;

const SKY = `
vec3 cloudCol(float lit, float depth, vec2 p){                // morning sun from the left, as on the Singapore page
  vec3 shade=mix(vec3(.62,.72,.86),vec3(.76,.83,.92),depth);
  return mix(shade,mix(vec3(.985,.985,.98),vec3(1.,.95,.88),clamp(.5-p.x*.5,0.,1.)*uAhead),lit); }
// Looking ahead: banks of cloud hang at fixed distances and the camera flies through them.
vec4 banks(vec2 p){
  const float at[5]=float[5](.5,.95,1.6,2.5,3.7); const float wide[5]=float[5](14.,9.,6.,5.,5.); const float open[5]=float[5](-.35,.34,.47,.53,.56);
  vec4 acc=vec4(0.); vec2 s=vec2(p.x*uRes.x/uRes.y,p.y);
  for(int i=0;i<5;i++){
    float r=at[i]-uTravel; if(r<=0.) continue;
    vec2 q=s*r*wide[i]+vec2(float(i)*23.,float(i)*-11.); float fp=r*wide[i]*2./uRes.y, n=fbm(q,fp,float(i)+9.);
    float th=open[i]+(i>1?.13*(1.-smoothstep(.1,1.1,length(s*vec2(.6,1.)))):0.); // the lake opens up in the middle first
    float a=smoothstep(th-.11,th+.11,n)*smoothstep(0.,.42,r);
    float lit=smoothstep(.28,.74,n+1.5*(n-fbm(q+vec2(-.55,.6),fp,float(i)+9.)));    // lit from the upper left
    acc.rgb+=(1.-acc.a)*a*cloudCol(lit,float(4-i)/4.,p); acc.a+=(1.-acc.a)*a; if(acc.a>.995) break; }
  return acc; }

vec3 above(vec2 p){
  float T=uT*min(1.0,1.7778/uAspect);
  vec3 d=normalize(uF + p.x*T*uAspect*uR + p.y*T*uU);
  vec3 C=uN*(R+uH);
  vec3 col=bg(p);
  // earth
  float b=dot(C,d); float c0=uH*(2.0*R+uH); float disc=b*b-c0;
  bool hit=disc>0. && b<0.;
  float fpBase = 2.0*T/uRes.y;
  if(hit){
    float t=c0/(-b+sqrt(disc));
    vec3 q=C+t*d;
    col=earthCol(q);
    // atmosphere edge
    float rim=1.0-clamp(-dot(normalize(q),d),0.,1.);
    col=mix(col,vec3(0.56,0.76,0.98),pow(rim,2.4)*0.85*smoothstep(200.,2000.,uH));
    col=mix(col,vec3(.74,.88,1.),uSpace*smoothstep(.86,1.,rim)); // meets the glow outside, so the edge has no steps
  }
  // halo outside globe
  if(!hit){
    float miss=sqrt(max(dot(C,C)-b*b,0.))-R;
    float thin=exp(-max(miss,0.)/75.);
    col=mix(mix(col,vec3(0.56,0.76,0.98),exp(-max(miss,0.)/220.0)*0.85),mix(col,mix(vec3(.12,.36,.86),vec3(.74,.88,1.),thin*thin),thin),uSpace);
  }
  // cloud deck, front to back
  if(uDeck>0.001){
    vec4 acc=vec4(0);
    for(int i=7;i>=1;i--){

      float a=uAlt[i];
      if(a>=uH) continue;
      float bb=dot(C,d); float cc=(uH-a)*(2.0*R+uH+a); float dd=bb*bb-cc;
      if(dd<0.||bb>0.) continue;
      float t=cc/(-bb+sqrt(dd));
      vec3 rel=uN*(uH-a)+t*d;
      vec2 xy=vec2(dot(rel,uEP),dot(rel,uNorthP));
      float r=length(xy);
      float mask=(1.0-smoothstep(1400.0,2200.0,r))*uDeck;
      if(mask<=0.) continue;
      float fp=t*fpBase;
      float scale = i==1 ? 9.0 : mix(1.0,.125,smoothstep(30.,550.,uH));
      float n=fbm(xy*scale,fp*scale,float(i));
      float th=i>=6?0.47:0.54;
      th=mix(th,0.30,1.0-smoothstep(0.7,1.1,a));
      float band=vn(xy/150.0+float(i)*0.7)*0.6+vn(xy/55.0+float(i)*1.9)*0.4;
      th+=(0.5-band)*0.62*smoothstep(8.0,60.0,uH);
      float al=smoothstep(th-0.10,th+0.10,n)*mask*smoothstep(0.0,0.16,uH-a);
      if(i==1) al=smoothstep(.03,.42,uH-a)*mask; // always a closed bank before the camera looks up
      float lit=smoothstep(.33,.72,n);
      vec3 cc2=cloudCol(lit,float(i-1)/6.,p);
      acc.rgb+=(1.0-acc.a)*al*cc2; acc.a+=(1.0-acc.a)*al;
      if(acc.a>=1.) break;
    }
    col=col*(1.0-acc.a)+acc.rgb;
  }
  return col;
}
`;

/** Ends on the first picture of the Japan film. */
export const GLOBE_FRAGMENT = `${GLOBE}${LAKE}${SKY}
void main(){
  vec2 p=2.*gl_FragCoord.xy/uRes-1.; vec3 c=vec3(0.);
  if(uAhead<1.) c=above(p);
  if(uAhead>0.){
    vec3 f=vec3(0.); vec4 k=uTravel<3.7?banks(p):vec4(0.);
    if(k.a<.995) f=approach();
    f=f*(1.-k.a)+k.rgb; c=mix(c,f,uAhead);
  }
  o=vec4(c,1.);
}`;

/** Only the globe and the clouds, see-through where the clouds part. Goes over a live 3D city. */
export const GLOBE_OVERLAY_FRAGMENT = `${GLOBE}${SKY}
void main(){
  vec2 p=2.*gl_FragCoord.xy/uRes-1.; vec4 c=vec4(0.);
  if(uAhead<1.) c=vec4(above(p),1.);
  if(uAhead>0.) c=mix(c,uTravel<3.7?banks(p):vec4(0.),uAhead);
  o=c;
}`;
