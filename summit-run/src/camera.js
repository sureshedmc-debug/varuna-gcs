// Spring-damped cameras. Chase views stay inside the barriers, above the ground and below the tunnel roof.
import * as T from '../vendor/three.module.min.js';
import {CG} from './vehicle.js';
const clamp=(v,a,b)=>v<a?a:v>b?b:v,mix=(a,b,t)=>a+(b-a)*t,wrap=a=>Math.atan2(Math.sin(a),Math.cos(a)),k=(r,dt)=>1-Math.exp(-r*dt);
export const VIEWS=[['chase','Chase'],['close','Close chase'],['cockpit','Cockpit'],['hood','Hood'],['bumper','Bumper']];
const FIX={cockpit:[-.36,1.03,.27,-.075],hood:[0,1.10,-.55,-.045],bumper:[0,.46,-2.42,.0]};
export class Rig{
  constructor(cam,track,set){this.cam=cam;this.t=track;this.set=set;this.view='chase';this.yaw=0;this.dist=6;this.h=1.6;this.trauma=0;this.idle=0;this.orbA=0;this.fov=56;this.look=0;this.head=new T.Vector3();this.pos=new T.Vector3();this.tgt=new T.Vector3();this.o={};this.blend=1;this.fp=new T.Vector3();this.fq=new T.Quaternion();this.n=0;this.roll=0;}
  /** Smoothly travel from the present camera pose into the next view. */
  ease(sec=.7){this.blend=0;this.blendT=sec;this.fp.copy(this.cam.position);this.fq.copy(this.cam.quaternion);this.ff=this.cam.fov;}
  set_(v){this.view=v;this.idle=0;}
  next(){const i=VIEWS.findIndex(a=>a[0]===this.view);this.set_(VIEWS[(i+1)%VIEWS.length][0]);return VIEWS[(i+1)%VIEWS.length][1];}
  hit(dv){this.trauma=Math.min(1,this.trauma+dv/14);}
  snap(yaw){this.yaw=yaw;this.dist=6;this.trauma=0;this.first=true;}
  safe(p,ref){const t=this.t,o=this.o;if(t.local(p.x,p.z,o)){const L=t.at(o.lat>0?t.OR:t.OL,o),r={};const inT=t.inRange(o.i,t.tunnel,0),rl=t.local(ref.x,ref.z,r)?Math.abs(r.lat):0;const lim=Math.max(inT?3.9:L-.35,Math.min(rl+.3,L+3));if(Math.abs(o.lat)>lim&&rl<L+.5){const d=(Math.abs(o.lat)-lim)*Math.sign(o.lat);p.x+=o.tz*d;p.z-=o.tx*d;}
      if(inT&&rl<6)p.y=Math.min(p.y,t.at(t.Y,o)+4.4);}
    const g=t.groundY(p.x,p.z,ref.y);if(p.y<g+.55)p.y=g+.55;return p;}
  update(dt,car,v,inp,game){const c=this.cam,q=car.root.quaternion,P=car.root.position,sp=v.speed,red=this.set.reduced;const f=new T.Vector3(0,0,-1).applyQuaternion(q),carYaw=Math.atan2(-f.x,-f.z);let fov=56,view=this.view;
    const chase=view==='chase'||view==='close';if(sp<.6&&chase&&!inp.throttle&&!inp.steer&&!game.hold)this.idle+=dt;else{if(this.idle>9)this.ease(.8);this.idle=0;}
    if(this.idle>9&&!red){if(this.idle-dt<=9)this.ease(1.6);this.orbA+=dt*.16;const a=carYaw+Math.PI+this.orbA;c.position.set(P.x-Math.sin(a)*5.6,P.y+.55+.35*Math.sin(this.orbA*.7),P.z-Math.cos(a)*5.6);this.safe(c.position,P);c.up.set(0,1,0);c.lookAt(P.x,P.y+.12,P.z);fov=42;}
    else if(chase){const close=view==='close',hv=Math.hypot(v.v[0],v.v[2]),vy=hv>4&&v.vLong>0?Math.atan2(-v.v[0],-v.v[2]):carYaw;let want=carYaw+clamp(wrap(vy-carYaw),-.9,.9)*.55;if(v.vLong<-2.5&&inp.brake)want=carYaw;if(this.first){this.yaw=want;}this.yaw+=wrap(want-this.yaw)*k(5.2,dt);
      const D=(close?4.15:5.9)+clamp(v.accLong,-10,11)*(close?.022:.045)+sp*.006;this.dist=this.first?D:mix(this.dist,D,k(5,dt));const H=close?.88:1.22;const pitch=Math.asin(clamp(f.y,-.6,.6));this.h=this.first?pitch:mix(this.h,pitch,k(4,dt));this.first=false;
      const a=this.yaw+(inp.back?Math.PI:0),d=this.dist;c.position.set(P.x+Math.sin(a)*d,P.y+H-Math.sin(this.h)*d*.85*(inp.back?-1:1),P.z+Math.cos(a)*d);this.safe(c.position,P);
      this.look=mix(this.look,clamp(-v.w[1]*.9,-1.2,1.2)*Math.min(1,sp/14),k(3,dt));const L=5,lx=P.x-Math.sin(a)*L-(-Math.cos(a))*this.look*-1*(inp.back?-1:1),lz=P.z-Math.cos(a)*L-Math.sin(a)*this.look*(inp.back?-1:1);c.up.set(0,1,0);c.lookAt(lx,P.y+(close?.42:.55)+Math.sin(this.h)*L*(inp.back?-1:1),lz);
      this.roll=mix(this.roll,clamp(v.accLat*.0022,-.03,.03),k(4,dt));if(!red)c.rotateZ(-this.roll);fov=(close?60:55)+Math.min(17,sp*.21);}
    else{const F=FIX[view],h=this.head;h.x=mix(h.x,clamp(-v.accLat*.0028,-.05,.05),k(7,dt));h.z=mix(h.z,clamp(v.accLong*.0034,-.05,.04),k(7,dt));const s=red?0:view==='cockpit'?1:0;c.position.set(F[0]+h.x*s,F[1]-CG.y,F[2]-CG.z+h.z*s).applyQuaternion(q).add(P);c.quaternion.copy(q);const st=view==='cockpit'?clamp(-v.steer*.35,-.16,.16):0;c.rotateY(st+(inp.back?Math.PI:0));c.rotateX(F[3]);fov=(view==='cockpit'?66:64)+Math.min(12,sp*.14);}
    this.trauma=Math.max(0,this.trauma-dt*1.9);this.n+=dt;const sh=(red?0:this.set.shake),rough=v.wheels.reduce((a,w)=>a+(w.contact&&w.surface&&w.surface!==3?1:0),0)/4,A=sh*(this.trauma*this.trauma*.055+Math.min(1,sp/85)**2*.0022+rough*Math.min(1,sp/25)*.007),t=this.n*31;if(A>0){c.rotateX(Math.sin(t*1.1+Math.sin(t*.37)*2)*A);c.rotateY(Math.sin(t*.93+1.7+Math.sin(t*.51)*2)*A);c.rotateZ(Math.sin(t*.71+.6)*A*.6);}
    fov+=this.set.fov;if(c.aspect<1)fov=Math.min(92,fov*1.28);this.fov=mix(this.fov,fov,k(4,dt));c.fov=this.fov;
    if(this.blend<1){this.blend=Math.min(1,this.blend+dt/this.blendT);const e=this.blend*this.blend*(3-2*this.blend);const p=c.position.clone(),r=c.quaternion.clone();c.position.lerpVectors(this.fp,p,e);c.quaternion.slerpQuaternions(this.fq,r,e);c.fov=mix(this.ff,this.fov,e);}
    c.near=view==='cockpit'&&this.idle<9?.06:.14;c.updateProjectionMatrix();c.updateMatrixWorld();}
}
