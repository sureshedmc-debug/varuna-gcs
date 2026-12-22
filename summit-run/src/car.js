// Car visuals: decodes the Blender asset, builds materials, animates parts from simulation state only.
import * as T from '../vendor/three.module.min.js';
import {META,DATA} from '../assets/car.js';
import {U,patch} from './gfx.js';
import {SPEC,CG} from './vehicle.js';
export const PAINTS={White:[0xe9eaec,0],'Guards Red':[0xb80a10,0],'Racing Yellow':[0xf0b400,0],'GT Silver':[0xa9adb1,.75],'Python Green':[0x3fae2a,0],'Shark Blue':[0x0a63b8,0],Black:[0x08080a,0]};
let raw=null;const bytes=()=>{if(raw)return raw;const s=atob(DATA),b=new Uint8Array(s.length);for(let i=0;i<s.length;i++)b[i]=s.charCodeAt(i);return raw=b.buffer;};
function part(name){return META.parts[name].map(([mat,n,ni,o,wide])=>{const b=bytes(),g=new T.BufferGeometry(),P=new Int16Array(b,o,n*4),N=new Int8Array(b,o+n*8,n*4),pos=new Float32Array(n*3),ao=new Float32Array(n);
  for(let i=0;i<n;i++){pos[i*3]=P[i*4]*META.q;pos[i*3+1]=P[i*4+1]*META.q;pos[i*3+2]=P[i*4+2]*META.q;ao[i]=N[i*4+3]/127;}
  g.setAttribute('position',new T.BufferAttribute(pos,3));g.setAttribute('normal',new T.InterleavedBufferAttribute(new T.InterleavedBuffer(N,4),3,0,true));g.setAttribute('aAO',new T.BufferAttribute(ao,1));g.setIndex(new T.BufferAttribute(wide?new Uint32Array(b,o+n*12,ni):new Uint16Array(b,o+n*12,ni),1));return[mat,g];});}
export class CarModel{
  constructor(scene){this.root=new T.Group();this.body=new T.Group();this.body.position.set(0,-CG.y,-CG.z);this.root.add(this.body);scene.add(this.root);
    this.uD={uDmg:{value:Array.from({length:8},()=>new T.Vector4(0,0,0,0))},uInv:{value:new T.Matrix4()},uDirt:{value:0}};this.dmgN=0;this.materials();this.lod=[new T.Group(),new T.Group()];this.body.add(...this.lod);
    const put=(n,grp,pv)=>{const g=new T.Group();if(pv)g.position.set(...pv);for(const[m,geo]of part(n)){const o=new T.Mesh(geo,this.m[m]);o.castShadow=!['glass','lens','frit','screen','tach'].includes(m);o.receiveShadow=!['glass','lens'].includes(m);if(m==='glass')o.renderOrder=6;if(m==='lens')o.renderOrder=6;o.userData.mat=m;g.add(o);}grp.add(g);return g;};
    const pv=META.pivot,L0=this.lod[0],L1=this.lod[1];
    this.shell=put('body',L0);this.doorL=put('door_L',L0,pv.door_L);put('door_R',L0,pv.door_R);put('body_lo',L1);this.doorLo=put('door_L_lo',L1,pv.door_L);put('door_R_lo',L1,pv.door_R);
    this.interior=put('interior',this.body);this.uvScreens();const st=new T.Group();st.position.set(...pv.steering);st.rotation.x=-.42;this.body.add(st);this.wheelS=new T.Group();st.add(this.wheelS);put('steering',this.wheelS);
    put('wing',L0);put('wing_lo',L1);this.flap=put('flap',this.body,pv.flap);
    this.hubs=[0,1,2,3].map(i=>{const f=i<2,left=i%2===0,h=new T.Group(),sp=new T.Group(),t=f?'F':'R';h.position.set((left?-1:1)*(f?SPEC.trackF:SPEC.trackR)/2,f?SPEC.rF:SPEC.rR,(f?-1:1)*SPEC.wheelbase/2);this.body.add(h);h.add(sp);const a=new T.Group(),b=new T.Group();put('wheel_'+t,a);put('wheel_'+t+'_lo',b);sp.add(a,b);const br=put('brake_'+t,h);if(left){sp.scale.x=-1;br.scale.x=-1;}return{h,sp,a,b,left};});
    // soft contact shadow
    const c=document.createElement('canvas');c.width=64;c.height=128;const g=c.getContext('2d');g.filter='blur(7px)';g.fillStyle='#000';g.fillRect(13,15,38,98);g.filter='blur(3px)';for(const[x,y]of[[13,30],[43,30],[13,90],[43,90]])g.fillRect(x,y,9,16);this.blob=new T.Mesh(new T.PlaneGeometry(2.75,5.7),new T.MeshBasicMaterial({map:new T.CanvasTexture(c),transparent:true,depthWrite:false,opacity:.86,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-4,fog:false}));this.blob.renderOrder=1;scene.add(this.blob);
    this.door=0;this.setLod(0);
  }
  materials(){const P=(o)=>new T.MeshPhysicalMaterial(o),S=(o)=>new T.MeshStandardMaterial(o),uD=this.uD;
    const base={vpars:'attribute float aAO;varying float vAO;varying vec3 vLP;uniform mat4 uInv;\n',vert:'vAO=aAO;',post:'vLP=(uInv*wp_).xyz;',fpars:'varying float vAO;varying vec3 vLP;uniform vec4 uDmg[8];uniform float uDirt;float gSc=0.,gDt=0.;\n',ao:false,uniforms:uD,
      done:s=>{s.fragmentShader=s.fragmentShader.replace('#include <aomap_fragment>','{float a=mix(1.,vAO,.92);float t=mix(1.,.16,uTun);reflectedLight.indirectDiffuse*=a*t;reflectedLight.indirectSpecular*=mix(a,1.,.25)*t;\n#ifdef USE_CLEARCOAT\nclearcoatSpecularIndirect*=smoothstep(.0,.55,vAO)*t;\n#endif\n}');}};
    const lamp='outgoingLight+=diffuseColor.rgb*vec3(1.,.78,.50)*uTun*(.20+.55*max(dot(normal,(viewMatrix*vec4(0.,1.,0.,0.)).xyz),0.))*vAO*(.6+.7*pow(.5+.5*cos(vWP.x*.4488),2.));';
    const K=(m,key,x={})=>patch(m,{...base,key:'car'+key,out:lamp,...x,map:'bakedSun*=1.-uTun;'+(x.map||'')});
    const dmg=`{float n=texture2D(uNoise,vLP.zy*vec2(.9,1.7)+vLP.x*.7).r,g=texture2D(uNoise,vec2(vLP.z*.55+vLP.x,vLP.y*9.)).b;for(int i=0;i<8;i++){vec4 d=uDmg[i];if(d.w>0.){float q=1.-distance(vLP,d.xyz)/(.22+d.w*.55);if(q>0.)gSc=max(gSc,smoothstep(.36,.62,q*.62+g*.38+n*.15)*min(1.,d.w*1.5));}}
      gDt=clamp(uDirt*(smoothstep(.75,.1,vLP.y+(n-.5)*.4)*1.15+.10)*(.45+n),0.,.85);vec3 sc=mix(vec3(.10,.10,.105),vec3(.42,.42,.43),step(.62,g));diffuseColor.rgb=mix(diffuseColor.rgb,sc,gSc);diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.12,.098,.070),gDt);}`;
    const carb=`{vec3 p=vLP*150.;vec2 q=vec2(p.x+p.y*.7,p.z+p.y*.7);vec2 f=fract(q*.5);float w=step(.5,fract((floor(q.x)+floor(q.y))*.25));float fd=1.-smoothstep(1.2,5.,length(vViewPosition));float s=mix(f.x,f.y,w);diffuseColor.rgb*=mix(1.,.45+1.3*s*(w>.5?1.:.55),fd);}`;
    const grit='{float n=texture2D(uNoise,vLP.xz*9.+vLP.y*7.).b;diffuseColor.rgb*=.8+.4*n;}';
    this.paint=K(P({color:0xe9eaec,roughness:.42,metalness:0,clearcoat:1,clearcoatRoughness:.035,envMapIntensity:1}),'paint',{map:dmg,rough:'roughnessFactor=mix(roughnessFactor,.7,max(gSc,gDt));'});
    this.paint.userData={};const done0=base.done;
    this.m={paint:this.paint,carbon:K(P({color:0x17181a,roughness:.40,metalness:.25,clearcoat:1,clearcoatRoughness:.06}),'carbon',{map:carb}),black:K(S({color:0x0e0e10,roughness:.52}),'black'),mesh:K(S({color:0x040405,roughness:.85}),'mesh'),
      rubber:K(S({color:0x0d0d0e,roughness:.90}),'rubber',{map:'diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.085,.075,.06),uDirt*.5);'}),wheel:K(P({color:0x9c0a10,roughness:.34,metalness:.45,clearcoat:.8,clearcoatRoughness:.08}),'wheel'),metal:K(S({color:0x9a9a9c,roughness:.32,metalness:1}),'metal'),
      disc:K(S({color:0x6a6a6d,roughness:.34,metalness:.9}),'disc',{map:'{float a=atan(vLP.y-.36,vLP.z),r=0.;}'}),caliper:K(P({color:0xb30d10,roughness:.4,clearcoat:1}),'cal'),
      glass:K(P({color:0x05070a,roughness:.02,metalness:0,transparent:true,opacity:.42,depthWrite:false,side:T.DoubleSide,envMapIntensity:1.2}),'glass',{out:'float fr=pow(1.-abs(dot(normal,normalize(vViewPosition))),4.);diffuseColor.a=clamp(diffuseColor.a+fr*.6,0.,1.);'}),lens:K(P({color:0xffffff,roughness:.02,transparent:true,opacity:.10,depthWrite:false}),'lens',{out:'float fr=pow(1.-abs(dot(normal,normalize(vViewPosition))),3.);diffuseColor.a=clamp(diffuseColor.a+fr*.6,0.,1.);'}),
      ledw:new T.MeshBasicMaterial({color:new T.Color(1.6,1.6,1.55)}),ledr:new T.MeshBasicMaterial({color:new T.Color(.7,.01,.008)}),
      alcantara:K(S({color:0x1b1b1d,roughness:.97}),'alc',{map:grit}),leather:K(S({color:0x1d1d1f,roughness:.58}),'lea',{map:grit}),red:K(S({color:0xa5080d,roughness:.5}),'red'),chrome:K(S({color:0xc9c9cc,roughness:.14,metalness:1}),'chr'),mirror:K(S({color:0xd8dde2,roughness:.03,metalness:1,envMapIntensity:1.3}),'mir'),frit:K(P({color:0x040405,roughness:.10,clearcoat:1}),'frit')};
    const c=this.cv=document.createElement('canvas');c.width=1024;c.height=512;this.cx=c.getContext('2d');this.ct=new T.CanvasTexture(c);this.ct.colorSpace=T.SRGBColorSpace;this.ct.anisotropy=4;this.m.tach=new T.MeshBasicMaterial({map:this.ct});this.m.screen=this.m.tach;
  }
  uvScreens(){for(const o of this.interior.children){const m=o.userData.mat;if(m!=='tach'&&m!=='screen')continue;const P=o.geometry.attributes.position,uv=new Float32Array(P.count*2);for(let i=0;i<P.count;i++){const x=P.getX(i),y=P.getY(i);let u,v;if(m==='tach'){u=(x+.36)/.116+.5;v=(y-.872)/.116+.5;u*=.5;}else if(x>-.15){u=.5+(x+.135)/.27*.5;v=(y-.80)/.105*.42;}else{const l=x<-.36,a=l?-.525:-.294;u=.5+(l?0:.25)+(x-a)/.099*.25;v=.45+(y-.845)/.048*.5;}uv[i*2]=u;uv[i*2+1]=v;}o.geometry.setAttribute('uv',new T.BufferAttribute(uv,2));}}
  setPaint(n){const[c,m]=PAINTS[n]||PAINTS.White;this.paint.color.set(c);this.paint.metalness=m;this.paint.roughness=m?.34:.45;}
  setEnv(t){for(const k in this.m){const m=this.m[k];if('envMap'in m&&m.isMeshStandardMaterial){if(!m.envMap!==!t)m.needsUpdate=true;m.envMap=t;}}}
  setLod(l){this.l=l;this.lod[0].visible=l===0;this.lod[1].visible=l===1;for(const h of this.hubs){h.a.visible=l===0;h.b.visible=l===1;}}
  cockpit(on){this.m.glass.opacity=on?.10:.42;}
  hit(h){const s=Math.min(1,h.dv/16+Math.min(.35,h.vt*h.dv/160));if(s<.06||h.kind==='ground')return;let k=-1;const a=this.uD.uDmg.value;for(let i=0;i<8;i++)if(a[i].w>0&&Math.hypot(a[i].x-h.lx,a[i].y-.5,a[i].z-h.lz)<.45)k=i;if(k<0)k=this.dmgN++%8;a[k].set(h.lx,.5,h.lz,Math.min(1,a[k].w+s));if(h.lz<-1.7&&s>.35)this.lampBroken=true;}
  repair(){for(const v of this.uD.uDmg.value)v.set(0,0,0,0);this.dmgN=0;this.lampBroken=false;this.uD.uDirt.value=0;}
  /** s: interpolated {p,q}, v: vehicle */
  update(s,v,dt,o){this.root.position.set(s.p[0],s.p[1],s.p[2]);this.root.quaternion.set(s.q[0],s.q[1],s.q[2],s.q[3]);
    for(let i=0;i<4;i++){const w=v.wheels[i],h=this.hubs[i],y=(w.front?SPEC.rF:SPEC.rR)+Math.max(-.07,Math.min(.10,w.contact?w.vis:-.07));h.y=h.y===undefined?y:h.y+(y-h.y)*Math.min(1,dt*30);h.h.position.y=h.y;h.h.rotation.y=-w.steer;h.sp.rotation.x=-w.angle;}
    this.wheelS.rotation.z=-v.steer*7.5;const fl=v.wing>=0?v.wing*.40:v.wing*.55;this.flap.rotation.x=fl;
    const bk=v.brake>.05&&!v.reversing||(v.reversing&&v.throttle<.02&&v.brake>.05);this.m.ledr.color.setRGB(bk?7:.75,bk?.10:.012,bk?.05:.008);const l=o.lights?(this.lampBroken?2.2:7):1.5;this.m.ledw.color.setRGB(l,l*.97,l*.90);
    this.doorL.rotation.y=this.doorLo.rotation.y=-this.door*1.05;this.root.updateMatrixWorld(true);this.uD.uInv.value.copy(this.body.matrixWorld).invert();
    const g=o.ground;this.blob.visible=!!g;if(g){const n=new T.Vector3(g.nx,g.ny,g.nz),f=new T.Vector3(0,0,-1).applyQuaternion(this.root.quaternion);f.addScaledVector(n,-f.dot(n)).normalize();const r=f.clone().cross(n);this.blob.matrixAutoUpdate=false;const c=new T.Vector3(0,-CG.y,-CG.z).applyQuaternion(this.root.quaternion).add(this.root.position);const y=g.y+.022-(n.x*(c.x-g.x)+n.z*(c.z-g.z))/n.y;this.blob.matrix.makeBasis(r,f,n).setPosition(c.x,y,c.z);this.blob.matrixWorldNeedsUpdate=true;this.blob.material.opacity=.88*Math.max(0,1-Math.max(0,c.y-y)*1.6);}
  }
  drawDash(v,info){const g=this.cx,C=256,r=v.rpm;g.fillStyle='#07080a';g.fillRect(0,0,1024,512);const A=k=>(-225+k*270/10)*Math.PI/180;g.lineCap='butt';
    g.strokeStyle='#b3131a';g.lineWidth=14;g.beginPath();g.arc(C,C,222,A(9),A(10));g.stroke();g.fillStyle='#f2f2f0';g.strokeStyle='#f2f2f0';g.font='600 46px "Barlow Semi Condensed",Arial';g.textAlign='center';g.textBaseline='middle';
    for(let k=0;k<=20;k++){const a=A(k/2),m=k%2===0;g.lineWidth=m?7:3;g.beginPath();g.moveTo(C+Math.cos(a)*230,C+Math.sin(a)*230);g.lineTo(C+Math.cos(a)*(m?200:212),C+Math.sin(a)*(m?200:212));g.stroke();if(m){g.fillStyle=k>=18?'#e8343b':'#f2f2f0';g.fillText(k/2,C+Math.cos(a)*166,C+Math.sin(a)*166);}}
    g.fillStyle='#f2f2f0';g.font='700 104px "Barlow Semi Condensed",Arial';g.fillText(Math.round(v.kmh),C,C+104);g.font='500 26px Arial';g.fillText('km/h',C,C+166);const a=A(r/1000);g.strokeStyle='#ff3b30';g.lineWidth=11;g.beginPath();g.moveTo(C-Math.cos(a)*34,C-Math.sin(a)*34);g.lineTo(C+Math.cos(a)*204,C+Math.sin(a)*204);g.stroke();g.fillStyle='#16171a';g.beginPath();g.arc(C,C,44,0,7);g.fill();g.fillStyle='#fff';g.font='700 62px "Barlow Semi Condensed",Arial';g.fillText(info.gear,C,C+3);
    // shift lights in the left cluster pane, assists in the right one, lap data in the centre
    const n=Math.max(0,Math.min(8,Math.floor((r-7000)/230))),flash=r>8850&&(performance.now()/60|0)%2;for(let i=0;i<8;i++){g.fillStyle=i<n||flash?(flash?'#3b8cff':i<3?'#35d05a':i<6?'#ffd02b':'#ff3b30'):'#1c1e22';g.fillRect(528+i*28,40,20,34);}g.fillStyle='#9aa0a8';g.font='500 30px Arial';g.fillText('Oil 98°  Fuel 41 l',640,120);g.fillText(info.trans,640,180);
    [['ABS',v.absOn],['TC',v.tcOn],['PSM',v.escOn],['DRS',v.drs]].forEach(([t,on],i)=>{g.fillStyle=on?'#ffb000':'#3a3d42';g.fillText(t,806+(i%2)*120,60+(i>>1)*80);});
    g.fillStyle='#0c0e12';g.fillRect(512,298,512,214);g.fillStyle='#c9ced6';g.font='600 40px "Barlow Semi Condensed",Arial';g.fillText(info.title,768,340);g.font='700 76px "Barlow Semi Condensed",Arial';g.fillStyle='#fff';g.fillText(info.line,768,415);g.font='500 28px Arial';g.fillStyle='#8c929b';g.fillText(info.sub,768,476);this.ct.needsUpdate=true;}
}
