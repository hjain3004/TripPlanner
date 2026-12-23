/** Moving water, fixed to the bay. Both programs use it with the same clock, so it runs on through the hand-over. */
const WATER = `
uniform float water, clock; uniform vec4 drops[8];
float hash(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float noise(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*f*(f*(f*6.-15.)+10.);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y); }
// Ripples from the pointer: circles on the water, seen in perspective. Farther ones are larger, so they read the same size.
vec2 rings(vec2 e){
  float z=1./max(.14*(e.y-.5878),.0015); vec2 P=vec2((e.x-.5)*z/.7955,z), s=vec2(0.);
  for(int i=0;i<8;i++){ vec4 d=drops[i]; if(d.w<=0.) continue;
    float zz=1./max(.14*(d.y-.5878),.0015); vec2 v=P-vec2((d.x-.5)*zz/.7955,zz);
    float S=zz/8., r=length(v)/S, front=d.z*.95, q=(r-front)/(.22+.2*d.z);
    float a=d.w*exp(-d.z*1.1)*smoothstep(0.,.12,d.z)*exp(-q*q); s+=v/max(length(v),.02)*a*sin((r-front)*13.); }
  return s; }
float wa, wb, wCalm, wBreeze, wK; vec2 wRings;
// e is a place in the opening picture, 0 to 1. The bay goes on past its edges.
vec2 swell(vec2 e, float k){
  float z=1./max(.14*(e.y-.5878),.0015), lz=log(z), x=(e.x-.5)*z/.7955, T=clock;
  vec2 p=vec2(x*5.2,lz*92.); wCalm=clamp(1.-fwidth(p.y)*.55,0.,1.); wK=k;
  wa=noise(p+vec2(T*.55,T*.80)); wb=noise(p*vec2(1.37,1.21)+vec2(-T*.70,T*.45)+17.);
  wBreeze=noise(vec2(x*.16+T*.07,lz*9.-T*.10)); wRings=rings(e)*k;
  return vec2((wa-.5)*.0007*k*water,0.)+wRings*vec2(.0035,.0060); }
vec3 shine(vec3 c){
  c*=1.+clamp(wRings.y*1.7+wRings.x*.8,-.42,.8);
  float w=wK*water*mix(.35,1.,wCalm), ripple=(wa+wb-1.)*mix(.5,1.2,wBreeze);
  c*=1.+w*(.13*ripple+.05*(wBreeze-.5));
  float lum=dot(c,vec3(.3,.59,.11)), gold=smoothstep(0.,.25,c.r-c.b)*smoothstep(.38,.75,lum), glint=smoothstep(.36,.62,wa*wb);
  c+=w*glint*(vec3(.30,.21,.10)*gold+vec3(.03,.04,.05)); return c*(1.-w*gold*.10*(1.-glint)); }
float firm(float k){ return max(k-.03,0.)/.97; }
`;

/** Screen pixel to picture position, 0 to 1. The picture covers the screen and is cropped evenly. */
const FRAME = `
uniform vec2 res; float K;
vec2 framed(){
  float a=res.x/res.y; vec2 uv=vec2(gl_FragCoord.x,res.y-gl_FragCoord.y)/res;
  vec2 sz=a>2560./1440.?vec2(2560.,2560./a):vec2(1440.*a,1440.); K=sz.x/res.x;
  return (vec2(1280.,720.)+(uv-.5)*sz)/vec2(2560.,1440.); }
`;

/** The film. Between two pictures, everything travels along its measured path. */
export const FILM_FRAGMENT = `#version 300 es
precision highp float; out vec4 o;
uniform sampler2D f0,f1,flow,mask,title,sky; uniform float t, range, pic, titleOn;
uniform vec4 tile, cuts; uniform vec3 lifeGrid, skyGrid; uniform mat3 toOpening, toTitle;
${FRAME}${WATER}
vec2 motion(vec2 u){ vec2 n=vec2(320.,180.);
  vec2 q=(clamp(u*n,vec2(.5),n-.5)+tile.xy*n)/(tile.zw*n); return (textureLod(flow,q,0.).rg*255.-128.)/127.*range/vec2(1280.,720.); }
float inside(vec2 u){ vec2 e=smoothstep(vec2(-.002),vec2(.002),u)*smoothstep(vec2(1.002),vec2(.998),u); return e.x*e.y+1e-3; }
vec2 cutTo(vec2 u, vec2 cut){ return vec2((u.x-cut.x)/cut.y,u.y); }                // the portrait film holds only the middle of the view
vec3 fly(vec2 u){
  vec2 F=motion(u), a=u-F*t, b=u+F*(1.-t); float k=smoothstep(.22,.78,t); // let the nearer picture dominate: both are lined up, so one stays crisp
  float pa=(1.-k)*inside(a), pb=k*inside(b), l=log2(max(K,1.));
  return (textureLod(f0,cutTo(a,cuts.xy),l).rgb*pa+textureLod(f1,cutTo(b,cuts.zw),l).rgb*pb)/(pa+pb); }
vec4 cell(sampler2D s, vec3 grid, float n, vec2 u){ vec2 k=grid.xy, c=vec2(mod(n,k.x),floor(n/k.x)), z=vec2(320.,180.);
  return n<grid.z ? textureLod(s,(clamp(u*z,vec2(.5),z-.5)+c*z)/(k*z),0.) : vec4(0.); }
vec3 bay(vec2 u){
  vec2 F=motion(u); float k=firm(mix(cell(mask,lifeGrid,pic,u-F*t).r,cell(mask,lifeGrid,pic+1.,u+F*(1.-t)).r,t));
  vec3 h=toOpening*vec3(u,1.); vec2 d=swell(h.xy/h.z,k); return k>0. ? shine(fly(u+d)) : fly(u); }
// The word stands far behind the hotel: it only shows where the picture is sky.
vec3 letters(vec3 c, vec2 u){
  vec3 h=toTitle*vec3(u,1.); vec2 q=h.xy/h.z, qx=dFdx(q), qy=dFdy(q); if(h.z*toTitle[2][2]<0.||any(lessThan(q,vec2(.003,.004)))||any(greaterThan(q,vec2(.997,.996)))) return c; // the picture's own rim is left out
  vec2 F=motion(u); vec4 S=mix(cell(sky,skyGrid,pic,u-F*t),cell(sky,skyGrid,pic+1.,u+F*(1.-t)),t); if(S.a<=.01) return c;
  float open=smoothstep(.30,.62,S.a)*(1.-smoothstep(.06,.13,length(c-S.rgb)));
  vec4 T=textureGrad(title,q,qx,qy); return mix(c,vec3(1.),T.a*open*titleOn); }
void main(){ vec2 u=framed(); vec3 c=bay(u); if(titleOn>0.) c=letters(c,u); o=vec4(c,1.); }`;

/** Globe, clouds, and the city coming up through them. The last frame is the first picture of the film. */
export const DESCENT_FRAGMENT = `#version 300 es
precision highp float; out vec4 o;
uniform float uT, uH, uDeck, uAhead, uTravel, uZoom, uRise;
uniform vec3 uF, uU, uR, uEP, uNorthP, uSun; uniform float uAlt[8];
uniform sampler2D tEarth, tClouds, tStart, tNear, tWide, tBay, tLife;
${FRAME}${WATER}
const float R=6371.;
float fbm(vec2 p, float fp, float seed){
  float s=7., a=1., sum=0., norm=0.; mat2 rot=mat2(.8,.6,-.6,.8); vec2 q=p+seed*17.3;
  for(int i=0;i<14;i++){ norm+=a; float w=clamp((s/(fp*3.))-1.,0.,1.);
    if(w>0.){ vec2 z=q/s+float(i)*3.1, c=floor(z), f=fract(z); f=f*f*(3.-2.*f);
      sum+=a*w*(mix(mix(hash(c),hash(c+vec2(1,0)),f.x),mix(hash(c+vec2(0,1)),hash(c+vec2(1,1)),f.x),f.y)-.5); }
    q=rot*q; s*=.5; a*=.6; }
  return .5+sum/norm*1.6; }
vec3 earthCol(vec3 q){
  vec3 n=normalize(q); vec2 uv=vec2(atan(-n.z,n.x)/6.2831853+.5,.5-asin(clamp(n.y,-1.,1.))/3.14159265);
  vec2 du=dFdx(uv), dv=dFdy(uv); du.x-=floor(du.x+.5); dv.x-=floor(dv.x+.5);   // no line where longitude jumps from +180 to -180
  vec3 c=pow(textureGrad(tEarth,uv,du,dv).rgb,vec3(.9))*1.12; c=mix(c,vec3(1.),textureGrad(tClouds,uv,du,dv).r*.85);
  return c*(.42+.7*clamp(dot(n,uSun),0.,1.)); }

// Three pictures from one spot, each twice as wide as the next. The sharp ones lie exactly on the wide ones.
float within(vec2 e, vec2 lo, vec2 hi, float soft){ vec2 d=min(e-lo,hi-e); return smoothstep(0.,soft,min(d.x*1.7778,d.y)); }
vec3 view(vec2 e){
  float px=K*uZoom/2560.;                                    // width of a screen pixel, in opening-picture widths
  float a=within(e,vec2(0.),vec2(1.),max((uZoom-1.)*.25,1e-6)*.1);
  if(uZoom<=1.) a=1.;
  vec3 c=textureLod(tStart,e,log2(max(px*2560.,1.))).rgb;
  if(a<1.){ vec3 n=textureLod(tNear,(e-.5)*.5+.5,log2(max(px*1360.,1.))).rgb; float b=within(e,vec2(-.5),vec2(1.5),.03);
    if(b<1.) n=mix(textureLod(tWide,(e-.5)*.25+.5,log2(max(px*680.,1.))).rgb,n,b);
    c=mix(n,c,a); }
  return c; }
vec3 city(){
  vec2 u=framed(), e=.5+(u-.5)*uZoom+vec2(0.,uRise);
  float far=textureLod(tBay,(e-.5)*.25+.5,0.).r, close=textureLod(tLife,clamp(e*vec2(320.,180.),vec2(.5),vec2(319.5,179.5))/vec2(2560.,720.),0.).r;
  float k=firm(uZoom<=1. ? close : mix(far,close,within(e,vec2(0.),vec2(1.),.02)))/uZoom;
  vec2 d=swell(e,k); return k>0. ? shine(view(e+d)) : view(e); }

vec3 cloudCol(float lit, float depth, vec2 p){                // morning sun from the left, as in the pictures
  vec3 shade=mix(vec3(.62,.72,.86),vec3(.76,.83,.92),depth);
  return mix(shade,mix(vec3(.985,.985,.98),vec3(1.,.95,.88),clamp(.5-p.x*.5,0.,1.)*uAhead),lit); }
// Looking ahead: banks of cloud hang at fixed distances and the camera flies through them.
vec4 banks(vec2 p){
  const float at[5]=float[5](.5,.95,1.6,2.5,3.7); const float wide[5]=float[5](14.,9.,6.,5.,5.); const float open[5]=float[5](-.35,.34,.47,.53,.56);
  vec4 acc=vec4(0.); vec2 s=vec2(p.x*res.x/res.y,p.y);
  for(int i=0;i<5;i++){
    float r=at[i]-uTravel; if(r<=0.) continue;
    vec2 q=s*r*wide[i]+vec2(float(i)*23.,float(i)*-11.); float fp=r*wide[i]*2./res.y, n=fbm(q,fp,float(i)+9.);
    float th=open[i]+(i>1?.13*(1.-smoothstep(.1,1.1,length(s*vec2(.6,1.)))):0.); // the bay opens up in the middle first
    float a=smoothstep(th-.11,th+.11,n)*smoothstep(0.,.42,r);
    float lit=smoothstep(.28,.74,n+1.5*(n-fbm(q+vec2(-.55,.6),fp,float(i)+9.)));    // lit from the upper left
    acc.rgb+=(1.-acc.a)*a*cloudCol(lit,float(4-i)/4.,p); acc.a+=(1.-acc.a)*a; if(acc.a>.995) break; }
  return acc; }

vec4 deck(vec3 C, vec3 d, float px, vec2 p){                  // looking down: layers of cloud over the island
  vec4 acc=vec4(0.);
  for(int i=7;i>=1;i--){
    float a=uAlt[i]; if(a>=uH) continue;
    float b=dot(C,d), c=(uH-a)*(2.*R+uH+a), D=b*b-c; if(D<0.||b>0.) continue;
    float t=c/(-b+sqrt(D)); vec3 rel=-uF*(uH-a)+t*d; vec2 xy=vec2(dot(rel,uEP),dot(rel,uNorthP));
    float mask=(1.-smoothstep(1400.,2200.,length(xy)))*uDeck; if(mask<=0.) continue;
    float scale=i==1?9.:mix(1.,.125,smoothstep(30.,550.,uH)), n=fbm(xy*scale,t*px*scale,float(i));
    float th=mix(i>=6?.47:.54,.30,1.-smoothstep(.7,1.1,a));
    th+=(.5-noise(xy/150.+float(i)*.7)*.6-noise(xy/55.+float(i)*1.9)*.4)*.62*smoothstep(8.,60.,uH);
    float al=smoothstep(th-.10,th+.10,n)*mask*smoothstep(0.,.16,uH-a);
    if(i==1) al=smoothstep(.03,.42,uH-a)*mask;                // always a closed bank before the camera looks up
    acc.rgb+=(1.-acc.a)*al*cloudCol(smoothstep(.33,.72,n),float(i-1)/6.,p); acc.a+=(1.-acc.a)*al; if(acc.a>=1.) break; }
  return acc; }

vec3 above(vec2 p){
  float asp=res.x/res.y, T=uT*min(1.,1.7778/asp); vec3 d=normalize(uF+p.x*T*asp*uR+p.y*T*uU), C=-uF*(R+uH);
  float r=length(p*vec2(asp,1.)); vec3 air=vec3(.56,.76,.98), col=mix(vec3(.36,.60,.88),vec3(.13,.32,.62),smoothstep(1.55,2.15,r));
  float b=dot(C,d), c0=uH*(2.*R+uH), D=b*b-c0;
  if(D>0.&&b<0.){ vec3 q=C+c0/(-b+sqrt(D))*d; float rim=1.-clamp(-dot(normalize(q),d),0.,1.);
    col=mix(earthCol(q),air,pow(rim,2.4)*.85*smoothstep(200.,2000.,uH)); }
  else col=mix(col,air,exp(-max(sqrt(max(dot(C,C)-b*b,0.))-R,0.)/220.)*.85);
  if(uDeck>.001){ vec4 k=deck(C,d,2.*T/res.y,p); col=col*(1.-k.a)+k.rgb; }
  return col; }

void main(){
  vec2 p=2.*gl_FragCoord.xy/res-1.; vec3 c=vec3(0.);
  if(uAhead<1.) c=above(p);
  if(uAhead>0.){ vec3 f=vec3(0.); vec4 k=uTravel<3.7?banks(p):vec4(0.); if(k.a<.995) f=city(); f=f*(1.-k.a)+k.rgb; c=mix(c,f,uAhead); }
  o=vec4(c,1.); }`;
