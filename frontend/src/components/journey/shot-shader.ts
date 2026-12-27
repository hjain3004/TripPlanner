/**
 * One camera move in two parts that share their seam: the way to the front door (pictures baked from the stills,
 * moved along their measured motion), then the inn itself in live 3D.
 *
 * The inn is one simple 3D set, lit and textured from three stills: porch, sliding front doors, corridor,
 * far doors and tea room. Every pixel traces one ray, so the whole walk is a single camera with no cuts.
 * Lengths are in picture pixels at depth 1 of the corridor still; its end wall is at depth 1.
 */
export const SHOT_VERTEX = `#version 300 es
void main(){ vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2); gl_Position=vec4(p*2.-1.,0.,1.); }`;

export const SHOT_FRAGMENT = `#version 300 es
precision highp float; out vec4 o;
uniform vec2 res; uniform float cz, cy, vy, door; uniform sampler2D tB,tD,tC,f0,f1,flow,mask; uniform float flight, t, range; uniform vec4 tile; uniform vec4 life; uniform vec3 lifeGrid; uniform float pic; uniform mat3 toLake, toFar; uniform vec2 cut;
const float ZB=-1.685, ZD=-.3, ZF=-.46, YB=20.;                  // front-door camera, door, porch front
const float W=421., FL=232., C1=-492., C2=-328.;
vec4 L(sampler2D t, vec2 p, float k){ return textureLod(t, p/vec2(2560.,1440.), log2(max(k,1.))); }
float K;                                                            // picture pixels per screen pixel at 1:1
vec3 B(vec3 q){ float z=max(q.z-ZB,.05); return L(tB, vec2(1280.,955.)+vec2(q.x,q.y-YB)/z, K*(q.z-cz)/z).rgb; }
float sm(float a,float b,float x){ return smoothstep(a,b,x); }
vec3 room(vec3 ro, vec3 rd){                                        // through the far doors
  float g=1.06/(1.06-cz), k0=.3167*g; vec2 s=rd.xy; float u=clamp(cz/.6833,0.,1.);
  vec2 r=vec2(1280.,720.)+vec2(s.x,s.y+cy-5.*(1.-u))/k0;
  const vec2 V=vec2(1280.,704.); if(r.y<2.){ float z0=1./(V.y-2.), z=1./(V.y-r.y); r=V+(r-V)*z/(2.*z0-z); }   // ceiling above the picture: carry the beams on towards us
  return L(tC,r,K/k0).rgb; }
vec3 world(vec2 px){
  vec3 ro=vec3(0.,cy,cz), rd=vec3(px.x-1280., px.y-vy, 1.); float t; vec3 q;
  if(cz<ZF){ t=ZF-cz; q=ro+rd*t; if(abs(q.x)>649.||q.y<-433.||q.y>FL) return B(q); }
  if(cz<ZD){                                                        // porch, then the sliding doors
    float tx=649./max(abs(rd.x),1e-3), ty=rd.y>0.?(FL-cy)/rd.y:(-433.-cy)/min(rd.y,-1e-3); t=min(tx,ty);
    if(t<ZD-cz){ q=ro+rd*t; return B(q); }
    t=ZD-cz; q=ro+rd*t; vec2 p=vec2(1280.,955.)+vec2(q.x,q.y-YB)/(ZD-ZB); float k=K*t/(ZD-ZB);
    if(p.y<680.||p.y>1108.||p.x<1041.||p.x>1519.) return L(tB,p,k).rgb;
    float a=mix(1281.,1062.,door), b=mix(1280.,1497.,door), side=0.; vec3 c;
    if(p.x<a){ float e=a-p.x; c=e<19.?L(tB,vec2(1062.-e,p.y),k).rgb:L(tB,vec2(1041.-e,p.y),k).rgb; c*=mix(.72,1.,sm(0.,16.,p.x-1041.)); return c; }
    if(p.x>b){ float e=p.x-b; c=e<19.?L(tB,vec2(1497.+e,p.y),k).rgb:L(tB,vec2(1519.+e,p.y),k).rgb; c*=mix(.72,1.,sm(0.,16.,1519.-p.x)); return c; }
    if(p.y<704.) return L(tB,p,k).rgb;
  }
  // corridor: the wall posts sit every 0.2, so the picture repeats by whole bays
  float tx=W/max(abs(rd.x),1e-3), ty=rd.y>0.?(FL-cy)/rd.y:(C2-cy)/min(rd.y,-1e-3), te=1.-cz; t=min(tx,ty);
  if(t<te){ q=ro+rd*t; float z=q.z<.413? .413+mod(q.z-.413,.4) : q.z;
    bool fl=rd.y>0.&&ty<tx; float n=clamp((z-.413)/.4,0.,1.), x=q.x;
    vec3 c;
    if(fl){                                                                              // floorboards running down the corridor, cut from the wall's own timber
      float bw=42., id=floor(x/bw), h=fract(sin(id*91.7)*437.5), bx=fract(x/bw), a=q.z*2036.+h*900., z2=.655+.0205*(bx+floor(h*5.)), y=abs(mod(a,600.)-300.)-140.;
      vec2 tp=vec2(1280.+421./z2,792.+y/z2); float fw=K*t; 
      c=L(tD,tp,fw*1.3).rgb*(2.1+.5*(h-.5)*.6); float gap=1.-.55*sm(fw*1.5+1.2,0.,min(bx,1.-bx)*bw)*clamp(6./fw/4.,0.,1.); c*=gap; }
    else { c=L(tD, vec2(1280.,792.)+q.xy/z, K*pow(max(t/z,1.),1.5)).rgb; c*=tx<ty? mix(3.2,1.,pow(n,.7)) : mix(3.,1.,pow(n,.7)); }   // undo the dark edges of the picture
    c=pow(c,vec3(.82))*1.2;
    float inside=exp(-1.5*(1.-q.z)), day=exp(-5.5*max(0.,q.z-ZD));                       // light from the room, and from the open front door
    c*=.62+.75*inside+(fl?.7:1.1)*day*vec3(1.1,.97,.82);
    if(fl){                                                                              // polished boards: the bright room mirrored, soft and stretched
      vec2 e=ro.xy+rd.xy*te; float y=2.*FL-e.y, dz=1.-q.z; vec3 r=vec3(0.); float ws=0.;
      for(int k=0;k<9;k++){ float a=float(k)/4.-1., w=1.-.75*abs(a); vec2 m=vec2(e.x, y+a*(60.+150.*dz)); 
        float in_=sm(-330.,-150.,m.y); r+=w*in_*textureLod(tD,(vec2(1280.,792.)+vec2(m.x,clamp(m.y,-250.,205.)))/vec2(2560.,1440.),4.2+dz).rgb; ws+=w; }
      float fres=.30+.5*pow(1.-clamp((FL-cy)/(length(vec2(FL-cy,(q.z-cz)*900.))),0.,1.),3.); float grain=.55+2.2*dot(c,vec3(.33));
      c=c*vec3(.62,.56,.50)+r/ws*fres*min(grain,1.2)*vec3(.85,.72,.58); }
    return c; }
  // end wall with its own sliding doors
  vec2 e=(ro+rd*te).xy; float g=1.06/(1.06-cz), s=max(cz,0.);
  float hw=min(311.+112.*sm(.16,.60,s),(405.*g-3.)*(1.-cz)), sl=hw-311.;
  float ek=K*te; vec3 wcol;
  bool pan=abs(e.x)>hw&&e.y<212.&&e.y>-264.;
  wcol=L(tD,vec2(1280.,792.)+vec2(pan?e.x-sign(e.x)*sl:e.x,e.y),ek).rgb; wcol=mix(pow(wcol,vec3(.80))*1.12,wcol,sm(.15,.5,dot(wcol,vec3(.33))));
  float aa=1.2*ek; float op=sm(-aa,aa,hw-abs(e.x))*sm(-aa,aa,208.-e.y)*sm(-aa,aa,e.y+257.);
  vec3 r2=room(ro, vec3(px.x-1280., px.y-vy, 1.));
  return mix(wcol,r2,op); }
vec2 motion(vec2 u){ vec2 n=vec2(240.,135.);                                            // how far this spot moves to the next picture, in picture widths and heights
  vec2 q=(clamp(u*n,vec2(.5),n-.5)+tile.xy*n)/(tile.zw*n); return (textureLod(flow,q,0.).rg*255.-128.)/127.*range/vec2(1280.,720.); }
float lead(float x){ return smoothstep(.22,.78,x); }                                       // let the nearer picture dominate: both are lined up, so one stays crisp
float inside(vec2 u){ vec2 e=smoothstep(vec2(-.002),vec2(.002),u)*smoothstep(vec2(1.002),vec2(.998),u); return e.x*e.y+1e-3; }
vec2 cutTo(vec2 u){ return vec2((u.x-cut.x)/cut.y,u.y); }                                   // the portrait film holds only the middle of the view
vec3 fly(vec2 u){                                                                         // between two flight pictures, everything moves along its own path
  if(t==0. && pic==0.) return textureLod(f0,cutTo(u),log2(max(K*float(textureSize(f0,0).y)/1440.,1.))).rgb;
  vec2 F=motion(u), a=u-F*t, b=u+F*(1.-t); float k=lead(t);
  float wa=(1.-k)*inside(a), wb=k*inside(b); float l=log2(max(K*float(textureSize(f0,0).y)/1440.,1.));   // the size is set by hand: left to the graphics card, it guesses wrong along the edge of the mist
  return (textureLod(f0,cutTo(a),l).rgb*wa+textureLod(f1,cutTo(b),l).rgb*wb)/(wa+wb); }
float hash(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float noise(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*f*(f*(f*6.-15.)+10.);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y); }
vec2 lifeAt(float n, vec2 u){ vec2 k=vec2(lifeGrid.x,lifeGrid.y), c=vec2(mod(n,k.x),floor(n/k.x)), s=vec2(320.,180.);   // red = water, green = mist, for one picture
  return n<lifeGrid.z ? textureLod(mask,(clamp(u*s,vec2(.5),s-.5)+c*s)/(k*s),0.).rg : vec2(0.); }
vec3 lake(vec2 u){                                                                        // moving water and mist, fixed to the scene: both are worked out in the opening view's coordinates
  vec2 F=motion(u), k=mix(lifeAt(pic,u-F*t),lifeAt(pic+1.,u+F*(1.-t)),t); k=max(k-.03,0.)/.97;
  vec3 h=toLake*vec3(u,1.), g=toFar*vec3(u,1.); vec2 e=h.xy/h.z, q=g.xy/g.z*vec2(6.,20.);
  float iz=max(.08713*(e.y-.3397),.0015), z=1./iz, lz=log(z), x=(e.x-.5)*z/.7955, T=life.z, water=k.x*life.x*smoothstep(.0015,.004,iz);
  vec2 p=vec2(x*5.2,lz*92.); float calm=clamp(1.-fwidth(p.y)*.55,0.,1.); if(k.x+k.y<=0.) return fly(u);
  float a=noise(p+vec2(T*.55,T*.80)), b=noise(p*vec2(1.37,1.21)+vec2(-T*.70,T*.45)+17.);
  vec3 c=fly(u+vec2((a-.5)*.0007*water,0.)); water*=mix(.35,1.,calm);
  float near=smoothstep(95.,35.,z), breeze=noise(vec2(x*.16+T*.07,lz*9.-T*.10)), ripple=(a+b-1.)*mix(.5,1.2,breeze);
  c*=1.+water*(.17*ripple*mix(.45,1.,near)+.05*(breeze-.5));
  float lum=dot(c,vec3(.3,.59,.11)), gold=smoothstep(0.,.25,c.r-c.b)*smoothstep(.38,.75,lum), glint=smoothstep(.36,.62,a*b);
  c+=water*glint*(vec3(.30,.21,.10)*gold+vec3(.035,.045,.055)); c*=1.-water*gold*.10*(1.-glint);
  float M=life.w, m=noise(q+vec2(-M*.16,M*.03))*.58+noise(q*vec2(2.3,1.9)+vec2(-M*.30,-M*.05)+9.)*.30+noise(q*vec2(5.1,3.4)+vec2(-M*.52,M*.08)+31.)*.12;
  m=smoothstep(.30,.68,m); return mix(c, mix(vec3(1.,.86,.72),vec3(.83,.87,.95),smoothstep(.04,.42,q.x/6.)), clamp(k.y*life.y*(.10+.62*m),0.,.8)); }
void main(){
  float a=res.x/res.y, asp=2560./1440.; vec2 uv=vec2(gl_FragCoord.x,res.y-gl_FragCoord.y)/res; 
  vec2 sz= a>asp? vec2(2560.,2560./a):vec2(1440.*a,1440.); K=sz.x/res.x;
  vec2 px=vec2(1280.,720.)+(uv-.5)*sz;
  if(flight>0.){ vec2 u=px/vec2(2560.,1440.); o=vec4(life.x+life.y>0. ? lake(u) : fly(u),1.); return; }
  o=vec4(world(px),1.); }`;
