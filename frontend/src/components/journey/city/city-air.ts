/** Most bends a river's course may have. */
export const BENDS = 16;

export const AIR_VERTEX = `out vec2 at; out vec3 ray; uniform mat4 uTurn; uniform vec2 uLens;
void main(){ at=position.xy*.5+.5; ray=mat3(uTurn)*vec3(position.xy*uLens,-1.); gl_Position=vec4(position.xy,0.,1.); }`;

/**
 * Drawn over Google's city: sky, distance haze in the colour of that sky, passing cloud shadows, and a moving river.
 * Google's city has no light of its own to change, so all of this works from colour and distance alone.
 * The colours are light, not screen colours, and may be brighter than white: `CityGlow` finishes the picture.
 */
export const AIR_FRAGMENT = `precision highp float; precision highp sampler2D;
in vec2 at; in vec3 ray; out vec4 o;
uniform sampler2D tCity, tFar; uniform mat4 uToScreen; uniform vec3 uEye, uSun, uLow, uHigh, uGlow, uWater;
uniform vec2 uPixel, uNearFar, uCourse[${BENDS}]; uniform float uTime, uLevel, uReach; uniform int uBends;

float hash(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
float noise(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*f*(f*(f*6.-15.)+10.);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y); }
float fbm(vec2 p){ float s=0.,a=.5; for(int i=0;i<5;i++){ s+=a*noise(p); p=mat2(1.6,1.2,-1.2,1.6)*p; a*=.5; } return s; }
float depthAt(vec2 u){ float d=texture(tFar,u).r; return uNearFar.x*uNearFar.y/(uNearFar.y-(uNearFar.y-uNearFar.x)*d); }

vec3 air(vec3 d){
  float up=max(d.y,0.), sun=max(dot(d,uSun),0.);
  vec3 c=mix(uLow,uHigh,1.-exp(-up*3.4));
  // Haze lights up towards the sun: a wide glow, and a narrow one around it.
  float toward=dot(d,uSun), wide=.45/pow(1.3-1.1*toward,1.5);
  return c+uGlow*(.16*pow(sun,6.)+(.05+.12*wide)*exp(-up*6.));
}
vec3 sky(vec3 d){
  vec3 c=air(d);
  float high=smoothstep(.02,.2,d.y);
  if(high>0.){
    vec2 p=d.xz/(d.y+.12)*1.5+uTime*vec2(.004,.0015);
    float n=fbm(p+.6*fbm(p*.7)), body=smoothstep(.5,.78,n), under=smoothstep(.55,.95,fbm(p+uSun.xz*.16));
    c=mix(c,mix(vec3(1.),uLow*.86,under*.7),body*high*.82);
  }
  return c+uGlow*pow(max(dot(d,uSun),0.),900.)*2.;
}
float shore(vec2 p){
  float best=1e9;
  for(int i=0;i<uBends-1;i++){ vec2 a=uCourse[i],b=uCourse[i+1]-a,q=p-a; best=min(best,length(q-b*clamp(dot(q,b)/dot(b,b),0.,1.))); }
  return best;
}
/** The slope of the river's surface, and in z how much of it is too fine to see from here. Slow swell, chop that comes in patches, and calm streaks between. */
vec3 waves(vec2 p,float far,float steep){
  float t=uTime, seen=far*uPixel.y*2.6/sqrt(max(steep,.03)); // a pixel covers more water at a flat angle
  float wind=smoothstep(.34,.7,noise(p*.011+vec2(t*.014,-t*.01))*.65+noise(p*.031-vec2(t*.02,0.))*.35);
  vec2 slope=vec2(0.); float lost=0.;
  #define WAVE(size,speed,tall) { float k=1./size, here=smoothstep(size*.55,size*.12,seen); vec2 q=p*k+speed*t; float e=.12, h=noise(q); \
    slope+=vec2(noise(q+vec2(e,0.))-h,noise(q+vec2(0.,e))-h)/e*(tall)*here; lost+=(tall)*(tall)*(1.-here); }
  WAVE(26.,vec2(.05,.03),.035)
  WAVE(9.,vec2(-.1,.09),.03+.03*wind)
  WAVE(3.1,vec2(.2,-.24),.03+.08*wind)
  WAVE(1.2,vec2(-.35,.28),.03+.11*wind)
  WAVE(.45,vec2(.6,.7),.03+.11*wind)
  return vec3(slope,lost*.4+.0008);
}
vec3 water(vec3 p,vec3 d,float far,vec3 photo){
  vec3 w=waves(p.xz,far,-d.y), n=normalize(vec3(-w.x,1.,-w.y));
  vec3 r=reflect(d,n); r.y=abs(r.y)+sqrt(w.z)*.35; r=normalize(r);
  vec3 seen=sky(r);
  // Buildings are looked up over calmer water: every small wave on its own would break them into flecks.
  r=reflect(d,normalize(vec3(-w.x*.22,1.,-w.y*.22))); r.y=abs(r.y);
  float step=6.;
  for(int i=0;i<30;i++){
    vec4 q=uToScreen*vec4(p+r*step,1.); vec2 u=q.xy/q.w*.5+.5;
    if(q.w<=0.||u.x<0.||u.x>1.||u.y<0.||u.y>1.) break;
    float there=depthAt(u), past=q.w-there;
    if(past>.5&&past<step*.3+8.&&there<uNearFar.y*.5){
      vec2 edge=smoothstep(vec2(0.),vec2(.08),u)*smoothstep(vec2(0.),vec2(.08),1.-u);
      seen=mix(seen,texture(tCity,u).rgb,edge.x*edge.y*.8); break;
    }
    step*=1.2;
  }
  float mirror=.02+.98*pow(1.-max(dot(-d,n),0.),5.)/(1.+w.z*9.);
  vec3 body=mix(uWater,photo,.35);
  // Sun on the water: how many of the small waves here are tilted just right.
  vec3 h=normalize(uSun-d); vec2 off=h.xz/h.y+w.xy; float rough=w.z+.006;
  float glint=exp(-dot(off,off)/(2.*rough))/(6.283*rough)*(.02+.98*pow(1.-max(dot(uSun,h),0.),5.));
  return mix(body,seen,clamp(mirror*1.15,0.,.9))+mix(uGlow,vec3(1.),.6)*min(glint*2.4,5.);
}
/** How much air lies in between: thin air everywhere, and a layer of haze over the streets that drifts in banks. */
float haze(vec3 p,float far){
  float thin=exp(-max((uEye.y+p.y)*.5,0.)/1600.), high=pow(far*thin/9000.,1.3);
  float a=max(uEye.y,0.)/110., b=max(p.y,0.)/110., low=abs(b-a)<.01?exp(-a):(exp(-min(a,b))-exp(-max(a,b)))/abs(b-a);
  vec2 q=p.xz/1100.+uTime*vec2(.007,.004); float banks=.55+.9*smoothstep(.25,.75,noise(q)*.65+noise(q*2.3+4.)*.35);
  low*=max(far-400.,0.)/6500.*banks;
  return max(1.-exp(-high-low),smoothstep(12000.,25000.,far));
}
void main(){
  vec3 d=normalize(ray); float depth=texture(tFar,at).r;
  vec3 c;
  if(depth>=1.) c=sky(d);
  else {
    float z=depthAt(at), far=z*length(ray); vec3 p=uEye+ray*z;
    c=texture(tCity,at).rgb;
    // Half-size steps would only blur: a light sharpening brings back edges lost when the picture is scaled.
    vec3 around=(texture(tCity,at+vec2(uPixel.x,0.)).rgb+texture(tCity,at-vec2(uPixel.x,0.)).rgb+texture(tCity,at+vec2(0.,uPixel.y)).rgb+texture(tCity,at-vec2(0.,uPixel.y)).rgb)*.25;
    c=max(c+clamp((c-around)*.45,-.06,.06),0.);
    float level=uLevel-dot(p.xz,p.xz)/1.274e7, wet=0.;
    if(uBends>1&&p.y<level+.6&&far<9000.) wet=smoothstep(level+.6,level-.1,p.y)*(1.-smoothstep(uReach*.86,uReach,shore(p.xz)));
    // The photographs are a little flat and blue: more depth, warmer light, richer green.
    float grey=dot(c,vec3(.2126,.7152,.0722));
    c.b-=.6*max(c.b-max(c.r,c.g),0.)*(1.-smoothstep(.12,.55,grey)); // shade was photographed very blue
    wet*=1.-smoothstep(.2,.36,grey); // boats and landing stages lie as low as the water
    c=mix(vec3(grey),c,1.16); c*=vec3(1.06,1.01,.95);
    c=mix(c,c*c*(3.-2.*c),.32)*1.1;
    vec2 s=p.xz/1500.+uTime*vec2(.006,.003); c*=1.-.24*smoothstep(.42,.66,noise(s)*.65+noise(s*2.7)*.35);
    if(wet>0.) c=mix(c,water(p,d,far,c),wet);
    float veil=haze(p,far); // a little of it is blue, a lot is as bright as the sky behind
    c=mix(c,air(normalize(vec3(d.x,max(d.y,0.),d.z)))*mix(vec3(.72,.86,1.03),vec3(1.),smoothstep(.2,1.,veil)),veil);
  }
  o=vec4(max(c,0.),1.);
}`;
