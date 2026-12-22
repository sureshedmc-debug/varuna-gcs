// Renderer core: shared uniforms, sky, atmosphere, baked sun visibility, HDR post chain.
import * as T from '../vendor/three.module.min.js';
export const SUN=new T.Vector3(0.50,0.345,0.72).normalize();
const v3=v=>`vec3(${v.map(x=>x.toFixed(5)).join(',')})`, S3=v3(SUN.toArray());
export const SUNCOL=[1.0,0.80,0.58];
export const U={uT:{value:0},uMask:{value:null},uMaskB:{value:new T.Vector4()},uSh:{value:new T.Vector4(0,0,0,0)},uTun:{value:0},uNoise:{value:null},uWind:{value:1},uHp:{value:new T.Vector4()},uHd:{value:new T.Vector3(0,0,-1)},
  uSky:{value:null},uCube:{value:null},uCubeOn:{value:0},uHist:{value:null},uPV:{value:new T.Matrix4()},uHi:{value:new T.Vector4(0,0,0,0)},tA:{value:null},tN:{value:null},uDet:{value:1},uCar:{value:new T.Matrix4()},uTail:{value:0}};
// One atmosphere for sky, terrain, foliage and car: aerial haze, valley mist, and warm light scattered towards the sun.
export const ATMO=`
vec3 fogCol(vec3 d){float m=max(dot(d,${S3}),0.);return mix(vec3(.40,.49,.58),vec3(.86,.64,.40),pow(m,3.)*.80);}
vec4 atmo(vec3 cam,vec3 rd,float dist){float m=max(dot(rd,${S3}),0.),g=pow(m,5.);float a=1.-exp(-dist*(.00040+.00072*g)-pow(dist*.00017,2.));
 float k=rd.y/17.,o=.0042*exp(-(cam.y-15.)/17.)*(abs(k*dist)<1e-3?dist:(1.-exp(-min(max(k*dist,-9.),60.)))/k);float b=1.-exp(-max(o,0.));
 vec3 c=fogCol(rd);return vec4(mix(c,mix(vec3(.62,.67,.71),vec3(.88,.70,.50),pow(m,4.)),b/(a+b+1e-4)),1.-(1.-a)*(1.-b));}`;
// Photographed evening sky (Poly Haven, CC0): square-root encoded radiance, sun azimuth aligned with SUN.
const OFF=(219.3/360-Math.atan2(SUN.z,SUN.x)/(2*Math.PI)).toFixed(5);
export const SKY=`uniform sampler2D uSky;
vec3 skyTex(vec3 d){float e=asin(clamp(d.y,0.,1.))*.63662;vec3 c=textureLod(uSky,vec2(atan(d.z,d.x)*.1591549+${OFF},.004+.992*pow(e,1.5)),0.).rgb;c=c*c*8.;float m=max(dot(d,${S3}),0.);
 c=c*vec3(.36,.355,.345);c+=vec3(1.,.74,.42)*(pow(m,7.)*.30*exp(-max(d.y,0.)*1.5)+pow(m,60.)*.7);return c;}`;
// Mirror-like reflections: march the previous frame's depth, fall back to the live cube map, then to the sky.
export const SSR=`uniform samplerCube uCube;uniform float uCubeOn;uniform sampler2D uHist;uniform mat4 uPV;uniform vec4 uHi;
vec4 ssr(vec3 p,vec3 r,float lod,float j){float t=.25+j*.5,st=.42,pt=0.;for(int i=0;i<26;i++){if(float(i)>=uHi.y)break;vec4 c=uPV*vec4(p+r*t,1.);if(c.w<.12)break;vec2 q=c.xy/c.w*.5+.5;if(q.x<0.||q.x>1.||q.y<0.||q.y>1.)break;float dz=c.w-textureLod(uHist,q,0.).a;
  if(dz>0.){if(dz<st*1.5+c.w*.02){float a=pt,b=t;for(int k=0;k<4;k++){float m=.5*(a+b);vec4 e=uPV*vec4(p+r*m,1.);vec2 u=e.xy/e.w*.5+.5;if(e.w>textureLod(uHist,u,0.).a){b=m;q=u;}else a=m;}
      vec2 f=smoothstep(vec2(0.),vec2(.07),q)*smoothstep(vec2(0.),vec2(.07),1.-q);return vec4(textureLod(uHist,q,lod).rgb,f.x*f.y);}}
  pt=t;t+=st;st*=uHi.z;}return vec4(0.);}
vec3 envR(vec3 p,vec3 r,float lod,float j,float open){vec3 e=uCubeOn>.5?textureLod(uCube,r,lod*.8+.6).rgb:skyTex(r)*open;if(uHi.x>.5){vec4 s=ssr(p,r,lod,j);e=mix(e,s.rgb,s.a);}return e;}
float ign(vec2 p){return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715))));}`;
const C=T.ShaderChunk;
C.fog_pars_vertex='#ifdef USE_FOG\nvarying vec3 vFogV;\n#endif'; C.fog_vertex='#ifdef USE_FOG\nvFogV=mvPosition.xyz;\n#endif';
C.fog_pars_fragment='#ifdef USE_FOG\nvarying vec3 vFogV;\n'+ATMO+'\n#endif';
C.fog_fragment='#ifdef USE_FOG\n{vec3 V=transpose(mat3(viewMatrix))*vFogV;float L=length(V);vec4 A=atmo(cameraPosition,V/L,L);gl_FragColor.rgb=mix(gl_FragColor.rgb,A.rgb,A.a);}\n#endif';
/** Inject world position, baked sun visibility (R terrain, G terrain+trees, B canopy occlusion), wind and custom code. */
export function patch(m,o={}){
  m.onBeforeCompile=s=>{Object.assign(s.uniforms,U,o.uniforms||{});
    s.vertexShader='varying vec3 vWP;uniform float uT;uniform float uWind;\n'+(o.vpars||'')+s.vertexShader;
    s.vertexShader=s.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\n'+(o.vert||''));
    s.vertexShader=s.vertexShader.replace('#include <project_vertex>',`vec4 wp_=vec4(transformed,1.);
#ifdef USE_INSTANCING
wp_=instanceMatrix*wp_;
#endif
wp_=modelMatrix*wp_;${o.world||''}vWP=wp_.xyz;vec4 mvPosition=viewMatrix*wp_;gl_Position=projectionMatrix*mvPosition;${o.post||''}`);
    s.vertexShader=s.vertexShader.replace('#include <worldpos_vertex>','vec4 worldPosition=wp_;');
    let f=s.fragmentShader; f='varying vec3 vWP;uniform float uT,uTun;uniform vec4 uHp;uniform vec3 uHd;uniform sampler2D uMask,uNoise;uniform vec4 uMaskB,uSh;float bakedSun=1.,bakedAO=1.;\n'+(o.fpars||'')+f;
    if(o.ssr)f=SKY+SSR+f;if(o.haze)f=f.replace('#include <fog_fragment>',C.fog_fragment.replace('float L=length(V);vec4 A=atmo(cameraPosition,V/L,L);',`float L=length(V);vec4 A=atmo(cameraPosition,V/L,L*${o.haze.toFixed(2)});`));const mask=o.nomask?'':`{vec2 q=(vWP.xz-uMaskB.xy)/uMaskB.zw;vec4 k=texture2D(uMask,q);float e=smoothstep(.0,.03,min(min(q.x,q.y),min(1.-q.x,1.-q.y)));k=mix(vec4(1.,1.,1.,1.),k,e);
      float n=uSh.w>0.?1.-smoothstep(uSh.w*.72,uSh.w*.95,distance(vWP.xz,uSh.xz)):0.;bakedSun=mix(${o.treeMask===false?'k.r':'k.g'},k.r,n);bakedAO=k.b;}`;
    if(o.colorFirst)f=f.replace('#include <color_fragment>','').replace('#include <map_fragment>','#include <color_fragment>\n#include <map_fragment>'); // map code sees the vertex colour
    if(o.leaf)f=f.replace('#include <alphamap_fragment>','diffuseColor.a*=texture2D(alphaMap,vAlphaMapUv,-.75).g;');
    f=f.replace('#include <map_fragment>',(o.leaf?'diffuseColor*=texture2D(map,vMapUv,-.75);':'#include <map_fragment>')+'\n'+mask+(o.map||''));
    f=f.replace('#include <roughnessmap_fragment>','#include <roughnessmap_fragment>\n'+(o.rough||''));
    f=f.replace('#include <normal_fragment_maps>','#include <normal_fragment_maps>\n'+(o.normal||''));
    f=f.replace('#include <lights_fragment_begin>',C.lights_fragment_begin.replace('getDirectionalLightInfo( directionalLight, directLight );','getDirectionalLightInfo( directionalLight, directLight );directLight.color*=bakedSun;'+(o.light||''))
      .replace(/vec3 irradiance = getAmbientLightIrradiance\( ambientLightColor \);/,'$&')+`\n${o.ao===false?'':'#if defined(RE_IndirectDiffuse)\nirradiance*=bakedAO;\n#endif'}`);
    f=f.replace('#include <opaque_fragment>',`if(uHp.w>0.){vec3 hl=vWP-uHp.xyz;float hd=length(hl);hl/=hd;float hc=dot(hl,uHd);outgoingLight+=diffuseColor.rgb*vec3(1.,.96,.88)*uHp.w*smoothstep(.80,.985,hc)*smoothstep(.10,.0,hl.y-uHd.y)*34./(8.+hd*hd*.16)*max(.25,-dot(hl,normalize(cross(dFdx(vWP),dFdy(vWP)))));}\n`+(o.out||'')+'\n#include <opaque_fragment>');
    s.fragmentShader=f; if(o.done)o.done(s);};
  m.customProgramCacheKey=()=>o.key||(o.key='p'+(patch.n=(patch.n||0)+1)); return m;
}
export const depthMat=(map,o={})=>{const d=new T.MeshDepthMaterial({depthPacking:T.RGBADepthPacking,map,alphaTest:0.45});return d;};

export function makeSky(noiseTex){
  const m=new T.ShaderMaterial({side:T.BackSide,depthWrite:false,uniforms:{uSky:U.uSky,n:{value:noiseTex},env:{value:0}},
    vertexShader:'varying vec3 d;void main(){d=position;vec4 p=projectionMatrix*mat4(mat3(viewMatrix))*vec4(position,1.);gl_Position=p.xyww;}',
    fragmentShader:`varying vec3 d;uniform float env;uniform sampler2D n;${ATMO}${SKY}
    void main(){vec3 r=normalize(d);vec3 c=skyTex(r);
      vec4 f=atmo(vec3(0.,60.,0.),r,2600.);c=mix(c,f.rgb,(1.-smoothstep(-.02,.11,r.y))*.8);
      if(env>.5){ // reflection probe: forested ridge line instead of an empty horizon
        float a=atan(r.x,r.z);float ridge=.20+.16*texture2D(n,vec2(a*.16,.2)).r+.08*texture2D(n,vec2(a*.8,.6)).r;float t=smoothstep(ridge+.05,ridge-.06,r.y);
        vec3 g=mix(vec3(.035,.050,.026),vec3(.085,.105,.060),clamp(r.y*4.,0.,1.));g=mix(g,vec3(.060,.060,.058),smoothstep(-.02,-.25,r.y));c=mix(c,g,t);}
      else c+=vec3(42.,31.,18.)*smoothstep(.99985,.99994,dot(r,${S3}));
      gl_FragColor=vec4(c,1.);}`});
  const o=new T.Mesh(new T.SphereGeometry(10,48,24),m);o.frustumCulled=false;o.renderOrder=-10;return o;
}

const FS='varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}';
export class Post{
  constructor(r){this.r=r;this.cam=new T.OrthographicCamera(-1,1,1,-1,0,1);this.q=new T.Mesh(new T.PlaneGeometry(2,2),null);this.q.frustumCulled=false;this.s=new T.Scene();this.s.add(this.q);this.exposure=1;this.dof=0;this.focus=8;
    const M=(f,u)=>new T.ShaderMaterial({vertexShader:FS,fragmentShader:'varying vec2 v;'+f,uniforms:u,depthTest:false,depthWrite:false,toneMapped:false});
    this.down=M(`uniform sampler2D t;uniform vec2 p;uniform float k;void main(){vec3 a=texture2D(t,v+p*vec2(-1,-1)).rgb,b=texture2D(t,v+p*vec2(1,-1)).rgb,c=texture2D(t,v+p*vec2(-1,1)).rgb,d=texture2D(t,v+p).rgb,e=texture2D(t,v).rgb;
      if(k>.5){a=min(a,vec3(12.));b=min(b,vec3(12.));c=min(c,vec3(12.));d=min(d,vec3(12.));e=min(e,vec3(12.));}vec3 s=e*.5+(a+b+c+d)*.125;if(k>.5){float l=dot(s,vec3(.25,.6,.15));s*=smoothstep(.85,2.2,l);}gl_FragColor=vec4(s,1.);}`,{t:{value:null},p:{value:new T.Vector2()},k:{value:0}});
    this.up=M(`uniform sampler2D t,b;uniform vec2 p;void main(){vec3 s=texture2D(t,v).rgb*.25;s+=(texture2D(t,v+vec2(p.x,0.)).rgb+texture2D(t,v-vec2(p.x,0.)).rgb+texture2D(t,v+vec2(0.,p.y)).rgb+texture2D(t,v-vec2(0.,p.y)).rgb)*.125;s+=(texture2D(t,v+p).rgb+texture2D(t,v-p).rgb+texture2D(t,v+p*vec2(1,-1)).rgb+texture2D(t,v+p*vec2(-1,1)).rgb)*.0625;gl_FragColor=vec4(texture2D(b,v).rgb+s,1.);}`,{t:{value:null},b:{value:null},p:{value:new T.Vector2()}});
    // Half-resolution geometry pass: ambient occlusion, view depth and per-pixel camera motion (the car itself stays sharp).
    this.g=M(`uniform sampler2D z;uniform mat4 iV,pV,cI;uniform vec2 nf,tn,px;uniform float on;
      float zl(vec2 q){float d=texture2D(z,q).r;return nf.x*nf.y/(nf.y-d*(nf.y-nf.x));}
      vec3 vp(vec2 q){q=(floor(q/px)+.5)*px;float d=zl(q);return vec3((q*2.-1.)*tn*d,-d);}
      void main(){vec2 v0=v+px*.3;vec3 P=vp(v0);float d=-P.z,ao=1.;
        if(on>.5&&d<140.){vec3 a=vp(v0+vec2(px.x,0.))-P,b=P-vp(v0-vec2(px.x,0.)),c=vp(v0+vec2(0.,px.y))-P,e=P-vp(v0-vec2(0.,px.y));vec3 N=normalize(cross(abs(a.z)<abs(b.z)?a:b,abs(c.z)<abs(e.z)?c:e));
          float j=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))*6.2832,R=min(.55+d*.018,1.8),s=0.;vec2 sr=min(R/(d*tn)*.5,vec2(.16));
          for(int i=0;i<11;i++){float f=(float(i)+.5)/11.,q=j+float(i)*2.39996;vec3 D=vp(v0+vec2(cos(q),sin(q))*sr*f)-P;float l=length(D);s+=max(0.,dot(N,D)/(l+1e-3)-.10)*smoothstep(R*1.6,R*.3,l);}
          ao=clamp(1.-s*.235,0.,1.);ao=mix(ao,1.,smoothstep(70.,140.,d));}
        vec4 w=iV*vec4(P,1.);vec3 l=(cI*w).xyz;vec2 m=vec2(0.);if(!(abs(l.x)<1.12&&l.y>.02&&l.y<1.5&&abs(l.z)<2.45)){vec4 c=pV*w;if(c.w>.05)m=v-(c.xy/c.w*.5+.5);}
        gl_FragColor=vec4(ao,d,m);}`,{z:{value:null},iV:{value:new T.Matrix4()},pV:{value:new T.Matrix4()},cI:{value:new T.Matrix4()},nf:{value:new T.Vector2()},tn:{value:new T.Vector2()},px:{value:new T.Vector2()},on:{value:1}});
    this.keep=M(`uniform sampler2D t,g;uniform vec2 px;void main(){vec3 c=min(texture2D(t,v+px*vec2(.5,.5)).rgb,vec3(9.))+min(texture2D(t,v-px*vec2(.5,.5)).rgb,vec3(9.));gl_FragColor=vec4(c*.5,texture2D(g,v).g);}`,{t:{value:null},g:{value:null},px:{value:new T.Vector2()}});
    this.cI=new T.Matrix4();this.pv=new T.Matrix4();this.vpm=new T.Matrix4();this.blur=1;this.pt=0;
    this.mix=M(`uniform sampler2D t,b,z,g;uniform float ex,bl,ray,dof,focus,tm,sat,ao,mb;uniform vec2 sun,px,nf,gp;
      vec3 aces(vec3 c){c=mat3(.59719,.076,.0284,.35458,.90834,.13383,.04823,.01566,.83777)*c;c=(c*(c+.0245786)-.000090537)/(c*(.983729*c+.432951)+.238081);return clamp(mat3(1.60475,-.10208,-.00327,-.53108,1.10813,-.07276,-.07367,-.00605,1.07602)*c,0.,1.);}
      float zl(vec2 q){float d=texture2D(z,q).r;return nf.x*nf.y/(nf.y-d*(nf.y-nf.x));}
      void main(){vec3 c=texture2D(t,v).rgb;
        if(ao>0.){vec4 G=texture2D(g,v);
          if(mb>0.){vec2 m=G.zw*mb;float L=length(m/px);if(L>1.2){m*=min(1.,46./L);float j=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))-.5,w=1.;for(int i=0;i<9;i++){vec2 q=v+m*((float(i)+.5+j)/9.-.5);vec4 k=texture2D(g,q);float ok=dot(k.zw,k.zw)>dot(G.zw,G.zw)*.03?1.:0.;ok*=step(0.,q.x)*step(q.x,1.)*step(0.,q.y)*step(q.y,1.);c+=min(texture2D(t,q).rgb,vec3(14.))*ok;w+=ok;}c/=w;}}
          float s=0.,w=0.;for(int y=0;y<3;y++)for(int x=0;x<3;x++){vec2 k=texture2D(g,v+(vec2(x,y)-1.)*gp*1.4).rg;float e=1./(.02+abs(k.y-G.y)/max(G.y,.1));s+=k.x*e;w+=e;}c*=mix(1.,s/w,ao);}
        if(dof>0.){float d=zl(v),co=clamp(abs(d-focus)/max(d,.1)*dof,0.,1.)*14.;vec3 s=c;float w=1.;for(int i=0;i<22;i++){float a=float(i)*2.39996,r=sqrt(float(i)+.5)/4.7;vec2 q=v+vec2(cos(a),sin(a))*r*co*px;float dd=zl(q);float k=dd<d-.4&&d>focus?.15:1.;s+=min(texture2D(t,q).rgb,vec3(6.))*k;w+=k;}c=s/w;}
        if(bl>0.)c+=texture2D(b,v).rgb*bl;
        if(ray>0.){vec2 dl=(sun-v)/14.;vec2 q=v;vec3 s=vec3(0.);float w=1.;for(int i=0;i<14;i++){q+=dl;s+=texture2D(b,q).rgb*w;w*=.90;}c+=s*ray*vec3(1.,.82,.6);}
        c*=ex*1.12;vec2 u=v-.5;c*=1.-dot(u,u)*.60;c=aces(c);
        float l=dot(c,vec3(.2126,.7152,.0722));c=mix(vec3(l),c,sat);c=mix(c*vec3(.95,1.005,1.0),c*vec3(1.035,1.,.925),smoothstep(.05,.7,l));c=mix(c,c*c*(3.-2.*c),.22);
        c=pow(c,vec3(1./2.2));c+=(fract(sin(dot(v+tm,vec2(12.9898,78.233)))*43758.5453)-.5)/120.;gl_FragColor=vec4(c,1.);}`,
      {t:{value:null},b:{value:null},z:{value:null},ex:{value:1},bl:{value:0},ray:{value:0},dof:{value:0},focus:{value:8},tm:{value:0},sat:{value:.98},g:{value:null},ao:{value:0},mb:{value:0},gp:{value:new T.Vector2()},sun:{value:new T.Vector2()},px:{value:new T.Vector2()},nf:{value:new T.Vector2(.1,9000)}});
    this.bl=[];}
  size(w,h,samples,bloom){this.dispose();this.w=w;this.h=h;const o={type:T.HalfFloatType,minFilter:T.LinearFilter,magFilter:T.LinearFilter};
    this.rt=new T.WebGLRenderTarget(w,h,{...o,samples});this.rt.depthTexture=new T.DepthTexture(w,h,T.UnsignedIntType);this.bloom=bloom;this.fresh=true;
    if(this.fx){const a=w>>1,b=h>>1;this.gb=new T.WebGLRenderTarget(a,b,{type:T.HalfFloatType,minFilter:T.NearestFilter,magFilter:T.NearestFilter,depthBuffer:false});this.hist=new T.WebGLRenderTarget(a,b,{type:T.HalfFloatType,minFilter:T.LinearMipmapLinearFilter,magFilter:T.LinearFilter,generateMipmaps:true,depthBuffer:false});}
    if(bloom){let a=w>>1,b=h>>1;for(let i=0;i<5;i++){a=Math.max(2,a>>1);b=Math.max(2,b>>1);this.bl.push([new T.WebGLRenderTarget(a,b,{...o,depthBuffer:false}),new T.WebGLRenderTarget(a,b,{...o,depthBuffer:false})]);}}}
  dispose(){for(const k of['gb','hist'])if(this[k]){this[k].dispose();this[k]=null;}U.uHist.value=null;if(this.rt){this.rt.depthTexture.dispose();this.rt.dispose();}for(const [a,b] of this.bl||[]){a.dispose();b.dispose();}this.bl=[];}
  pass(m,t){this.q.material=m;this.r.setRenderTarget(t);this.r.render(this.s,this.cam);}
  render(scene,cam,time,adv=1/60){const r=this.r,u=this.mix.uniforms,V=this.vpm.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse);if(this.fresh){this.pv.copy(V);}
    U.uHist.value=this.hist?this.hist.texture:null;U.uPV.value.copy(this.pv);U.uHi.value.x=this.hist&&this.ssr&&!this.fresh?1:0;U.uHi.value.y=this.ssr;U.uHi.value.z=this.ssr>18?1.24:this.ssr>12?1.32:1.48;r.setRenderTarget(this.rt);r.render(scene,cam);U.uHi.value.x=0;this.calls=r.info.render.calls;this.tris=r.info.render.triangles;
    u.bl.value=0;u.ray.value=0;u.ao.value=0;u.mb.value=0;
    if(this.gb){const g=this.g.uniforms,k=this.keep.uniforms,f=Math.tan(cam.fov*Math.PI/360);g.z.value=this.rt.depthTexture;g.iV.value.copy(cam.matrixWorld);g.pV.value.copy(this.pv);g.cI.value.copy(this.cI);g.nf.value.set(cam.near,cam.far);g.tn.value.set(f*cam.aspect,f);g.px.value.set(1/this.w,1/this.h);g.on.value=this.ao?1:0;this.pass(this.g,this.gb);
      k.t.value=this.rt.texture;k.g.value=this.gb.texture;k.px.value.set(1/this.w,1/this.h);this.pass(this.keep,this.hist);u.g.value=this.gb.texture;u.gp.value.set(2/this.w,2/this.h);u.ao.value=this.ao?.92:.0001;u.mb.value=this.fresh||adv<=0?0:this.blur*Math.min(1.5,1/60/adv);this.pv.copy(V);this.fresh=false;}
    if(this.bloom){const d=this.down.uniforms;let src=this.rt.texture,w=this.w,h=this.h;this.bl.forEach((b,i)=>{d.t.value=src;d.p.value.set(1/w,1/h);d.k.value=i?0:1;this.pass(this.down,b[0]);src=b[0].texture;w=b[0].width;h=b[0].height;});
      const p=this.up.uniforms;let t=this.bl[4][0].texture;for(let i=3;i>=0;i--){p.t.value=t;p.b.value=this.bl[i][0].texture;p.p.value.set(1/this.bl[i+1][0].width,1/this.bl[i+1][0].height);this.pass(this.up,this.bl[i][1]);t=this.bl[i][1].texture;}
      u.b.value=t;u.bl.value=.055;const s=SUN.clone().multiplyScalar(1000).add(cam.position).project(cam),f=cam.getWorldDirection(new T.Vector3()).dot(SUN);if(f>.15&&this.rays){u.sun.value.set(s.x*.5+.5,s.y*.5+.5);u.ray.value=.011*Math.min(1,(f-.15)*2)*this.rays;}}
    u.t.value=this.rt.texture;u.z.value=this.rt.depthTexture;u.ex.value=this.exposure;u.tm.value=time%10;u.dof.value=this.dof;u.focus.value=this.focus;u.px.value.set(1/this.w,1/this.h);u.nf.value.set(cam.near,cam.far);this.pass(this.mix,null);}
}
