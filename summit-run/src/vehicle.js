// Vehicle dynamics: 6-DOF rigid body, four independent contact patches. No rendering dependency.
// Axes: +X right, +Y up, -Z forward. SI units throughout.
export const SPEC = {
  mass: 1525,              // 1450 kg DIN + 75 kg driver
  wheelbase: 2.457, trackF: 1.60, trackR: 1.57,
  cgH: 0.43, frontShare: 0.392,
  Ixx: 480, Iyy: 2050, Izz: 1950, // roll (about z), yaw, pitch are mapped below
  rF: 0.350, rR: 0.367,    // 275/35 R20, 335/30 R21
  gears: [3.75, 2.38, 1.72, 1.34, 1.11, 0.96, 0.84], reverse: 3.42, final: 4.27,
  idle: 950, redline: 9000, eff: 0.915,
  // rpm -> Nm at full throttle; 465 Nm at 6300, 386 kW (525 PS) at 8500
  torque: [[0,180],[1000,250],[2000,325],[3000,372],[4000,408],[5000,436],[6000,462],[6300,465],[7000,459],[8000,444],[8500,434],[9000,404],[9300,120],[9500,0]],
  CdA: 0.945, CdAdrs: 0.80, CdAbrake: 1.25,
  // 409 kgf at 200 km/h and 860 kgf at 285 km/h with rho = 1.2
  ClA: 2.17, ClAdrs: 0.95, aeroFront: 0.33, rho: 1.2,
  kF: 98000, kR: 142000, cF: 6800, cR: 9200, arbF: 42000, arbR: 30000, travel: 0.11,
  muF: 1.40, muR: 1.47, steerMax: 0.60, brakeMax: 21500, brakeFront: 0.60,
};
const S = SPEC, G = 9.81;
const HB = { x: 0.95, yb: -0.30, yt: 0.86, zf: -2.27, zr: 2.30 }; // body box relative to CG height
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
const lerpTab = (t, x) => { if (x <= t[0][0]) return t[0][1]; for (let i = 1; i < t.length; i++) if (x <= t[i][0]) { const a = t[i-1], b = t[i]; return a[1] + (b[1]-a[1])*(x-a[0])/(b[0]-a[0]); } return t[t.length-1][1]; };
export const torqueAt = rpm => lerpTab(S.torque, rpm);

const cgZ = S.wheelbase * (0.5 - S.frontShare); // CG sits this far behind mid-wheelbase
export const CG = { y: S.cgH, z: cgZ };

export class Vehicle {
  constructor(world) {
    this.world = world; // {ground(x,z,out), collide(vehicle,dt)}
    this.p = [0,0,0]; this.q = [0,0,0,1]; this.v = [0,0,0]; this.w = [0,0,0]; this.R = new Float64Array(9);
    this.assist = { abs: true, tc: true, esc: true, steer: true, auto: true };
    this.wheels = [];
    for (let i = 0; i < 4; i++) {
      const front = i < 2, left = i % 2 === 0, t = front ? S.trackF : S.trackR, r = front ? S.rF : S.rR;
      const load = S.mass * G * (front ? S.frontShare : 1 - S.frontShare) / 2, k = front ? S.kF : S.kR;
      this.wheels.push({ front, left, r, k, c: front ? S.cF : S.cR, x: left ? -t/2 : t/2, z: (front ? -S.wheelbase/2 : S.wheelbase/2) - cgZ,
        rest: load / k, load0: load, comp: load / k, prev: load / k, spin: 0, angle: 0, steer: 0, Fz: load, Fx: 0, Fy: 0,
        slip: 0, alpha: 0, slide: 0, contact: true, surface: 0, wet: 0, brake: 0, abs: 1, sx: 0, sy: 0, I: front ? 1.25 : 1.9, cp: [0,0,0] });
    }
    this.gnd = { y: 0, nx: 0, ny: 1, nz: 0, mu: 1, roll: 0.012, surface: 0, wet: 0, bump: 0 };
    this.f = [0,0,0]; this.t = [0,0,0];
    this.hits = []; // impacts since last read
    this.reset(0, 0, 0, 0);
  }
  reset(x, y, z, yaw, pitch = 0, roll = 0) {
    const cy = Math.cos(yaw/2), sy = Math.sin(yaw/2), cx = Math.cos(pitch/2), sx = Math.sin(pitch/2), cz = Math.cos(roll/2), sz = Math.sin(roll/2);
    // yaw * pitch * roll
    const a = [sx*cz, cx*sz, cx*cz, -sx*sz]; // x, z, w, y of pitch*roll (y negative handled below)
    const qx = a[0], qz = a[1], qw = a[2], qy = a[3];
    this.q = [cy*qx + sy*qz, cy*qy + sy*qw, cy*qz - sy*qx, cy*qw - sy*qy];
    this.p = [x, y + S.cgH, z]; this.v = [0,0,0]; this.w = [0,0,0];
    for (const w of this.wheels) { w.spin = 0; w.comp = w.prev = w.rest; w.sx = w.sy = 0; w.abs = 1; w.Fx = w.Fy = 0; w.slide = 0; }
    this.gear = 1; this.rpm = S.idle; this.shiftT = 0; this.shiftFrom = 1; this.steer = 0; this.steerCmd = 0; this.tcCut = 1; this.clutch = 0;
    this.throttle = 0; this.brake = 0; this.drs = false; this.wing = 0; this.reversing = false; this.shiftHold = 0; this.revHold = 0;
    this.ax = this.ay = 0; this.accLong = 0; this.accLat = 0; this.escOn = this.tcOn = this.absOn = false; this.airT = 0; this.speed = 0; this.vLong = 0; this.beta = 0; this.load = 0;
    this.mat(); this.hits.length = 0;
  }
  mat() {
    const [x,y,z,w] = this.q, R = this.R;
    R[0]=1-2*(y*y+z*z); R[1]=2*(x*y-w*z); R[2]=2*(x*z+w*y);
    R[3]=2*(x*y+w*z); R[4]=1-2*(x*x+z*z); R[5]=2*(y*z-w*x);
    R[6]=2*(x*z-w*y); R[7]=2*(y*z+w*x); R[8]=1-2*(x*x+y*y);
  }
  toWorld(x,y,z,o) { const R=this.R; o[0]=R[0]*x+R[1]*y+R[2]*z; o[1]=R[3]*x+R[4]*y+R[5]*z; o[2]=R[6]*x+R[7]*y+R[8]*z; return o; }
  toLocal(x,y,z,o) { const R=this.R; o[0]=R[0]*x+R[3]*y+R[6]*z; o[1]=R[1]*x+R[4]*y+R[7]*z; o[2]=R[2]*x+R[5]*y+R[8]*z; return o; }
  velAt(rx,ry,rz,o) { const w=this.w,v=this.v; o[0]=v[0]+w[1]*rz-w[2]*ry; o[1]=v[1]+w[2]*rx-w[0]*rz; o[2]=v[2]+w[0]*ry-w[1]*rx; return o; }
  addForce(fx,fy,fz,rx,ry,rz) { const f=this.f,t=this.t; f[0]+=fx;f[1]+=fy;f[2]+=fz; t[0]+=ry*fz-rz*fy; t[1]+=rz*fx-rx*fz; t[2]+=rx*fy-ry*fx; }
  // World-space inverse inertia applied to a vector
  invI(x,y,z,o) { const l=this.toLocal(x,y,z,this._l||(this._l=[0,0,0])); return this.toWorld(l[0]/S.Izz, l[1]/S.Iyy, l[2]/S.Ixx, o); }
  impulse(jx,jy,jz,rx,ry,rz) {
    const v=this.v,w=this.w; v[0]+=jx/S.mass; v[1]+=jy/S.mass; v[2]+=jz/S.mass;
    const a=this.invI(ry*jz-rz*jy, rz*jx-rx*jz, rx*jy-ry*jx, this._a||(this._a=[0,0,0])); w[0]+=a[0];w[1]+=a[1];w[2]+=a[2];
  }
  // Resolve one contact: point r (from CG), unit normal n pushing the car out, penetration depth.
  contact(rx,ry,rz,nx,ny,nz,depth,mu,rest,kind) {
    const u=this.velAt(rx,ry,rz,this._u||(this._u=[0,0,0])), vn=u[0]*nx+u[1]*ny+u[2]*nz;
    const eff=(ax,ay,az)=>{const b=this.invI(ry*az-rz*ay,rz*ax-rx*az,rx*ay-ry*ax,this._b||(this._b=[0,0,0]));return 1/S.mass+(b[1]*rz-b[2]*ry)*ax+(b[2]*rx-b[0]*rz)*ay+(b[0]*ry-b[1]*rx)*az;};
    if (vn < 0) {
      const e = vn < -2 ? rest : 0, jn = -(1+e)*vn/eff(nx,ny,nz);
      let tx=u[0]-vn*nx, ty=u[1]-vn*ny, tz=u[2]-vn*nz; const vt=Math.hypot(tx,ty,tz);
      this.impulse(nx*jn,ny*jn,nz*jn,rx,ry,rz);
      if (vt > 1e-3) { tx/=vt;ty/=vt;tz/=vt; const jt=Math.min(mu*jn, vt/eff(tx,ty,tz)); this.impulse(-tx*jt,-ty*jt,-tz*jt,rx,ry,rz); }
      if (this.hits.length < 12) { const l=this.toLocal(rx,ry,rz,[0,0,0]); this.hits.push({ kind, dv:-vn, vt, x:this.p[0]+rx, y:this.p[1]+ry, z:this.p[2]+rz, nx, ny, nz, lx:l[0], ly:l[1]+S.cgH, lz:l[2]+cgZ }); }
    }
    const push = Math.max(0, depth-0.005)*0.6; this.p[0]+=nx*push; this.p[1]+=ny*push; this.p[2]+=nz*push;
  }
  shift(d) {
    if (this.shiftT > 0 || this.shiftHold > 0) return false;
    const n = clamp(this.gear + d, 1, 7); if (n === this.gear || this.reversing) return false;
    if (d < 0) { const rs=(this.wheels[2].spin+this.wheels[3].spin)/2, r=Math.abs(rs)*S.gears[n-1]*S.final*9.549; if (r > S.redline+100) return false; }
    this.shiftFrom = this.gear; this.gear = n; this.shiftT = d > 0 ? 0.055 : 0.085; this.shiftHold = 0.12; this.shifted = d; return true;
  }
  /** inp: {steer -1..1, throttle 0..1, brake 0..1, handbrake 0..1, analog} */
  step(dt, inp) {
    const W=this.wheels, R=this.R, A=this.assist, f=this.f, t=this.t;
    this.mat();
    const vl=this.toLocal(this.v[0],this.v[1],this.v[2],this._vl||(this._vl=[0,0,0])), fwd=-vl[2], lat=vl[0];
    const speed=Math.hypot(this.v[0],this.v[1],this.v[2]); this.speed=speed; this.vLong=fwd;
    this.beta = speed>2.5 ? Math.atan2(lat, Math.abs(fwd)) : 0;
    const wl=this.toLocal(this.w[0],this.w[1],this.w[2],this._wl||(this._wl=[0,0,0])), yaw=wl[1];

    // --- pedals: brake becomes reverse throttle once stationary
    let thr=clamp(inp.throttle,0,1), brk=clamp(inp.brake,0,1);
    if (!this.reversing) { if (brk>0.1 && thr<0.05 && fwd<0.6) { this.revHold+=dt; if (this.revHold>0.18) this.reversing=true; } else this.revHold=0; }
    else if (thr>0.05 && fwd>-0.6) { this.reversing=false; this.revHold=0; this.gear=1; }
    if (this.reversing) { const s=thr; thr=brk; brk=s; }
    const rate=(c,t,u,d)=>c<t?Math.min(t,c+u*dt):Math.max(t,c-d*dt);
    this.throttle=rate(this.throttle,thr,inp.analog?30:9,20); this.brake=rate(this.brake,brk,inp.analog?30:9,22);
    if (this.brake>0.05) this.drs=false;

    // --- steering: limit follows the angle the front tyres can use at this speed
    const av=Math.abs(fwd), peak=0.125, grip=Math.min(1.5+0.0009*speed*speed*0.9, 2.6)*G;
    let lim=S.steerMax;
    if (A.steer && av>4) lim=Math.min(S.steerMax, Math.atan(S.wheelbase*grip/(av*av))+peak*0.95);
    let target=clamp(inp.steer,-1,1)*lim;
    if (A.steer && av>5 && fwd>0) { // caster effect: road wheels trail toward the direction of travel
      const c=clamp(this.beta,-0.55,0.55); target+=c*(Math.abs(c)>0.05?0.72:0.25)*clamp((av-5)/6,0,1); }
    target=clamp(target,-S.steerMax,S.steerMax);
    const sr=(inp.analog?9:(Math.abs(target)<Math.abs(this.steer)||target*this.steer<0?5.2:3.4))*(lim<0.3?0.45+lim*1.83:1);
    this.steer=rate(this.steer,target,sr,sr); this.steerCmd=inp.steer;
    const st=this.steer, L=S.wheelbase, tn=Math.tan(st);
    for (const w of W) if (w.front) w.steer=Math.atan(tn/(1-(w.left?-1:1)*-tn*S.trackF/2/L*0.6));
      else w.steer=clamp(st*0.16,-0.026,0.026)*(av<14?-1:av>22?1:(av-18)/4)*-1*-1; // rear-axle steer, max 1.5 deg

    f[0]=f[1]=f[2]=t[0]=t[1]=t[2]=0; f[1]=-S.mass*G;

    // --- aero
    const wingT=this.drs?1:(this.brake>0.75&&av>30?-1:0); this.wing=rate(this.wing,wingT,7,7);
    const qd=0.5*S.rho*speed*speed, cd=this.wing>=0?S.CdA+(S.CdAdrs-S.CdA)*this.wing:S.CdA+(S.CdAbrake-S.CdA)*-this.wing;
    if (speed>0.1) { const d=qd*cd/speed; f[0]-=this.v[0]*d;f[1]-=this.v[1]*d;f[2]-=this.v[2]*d; }
    const df=0.5*S.rho*fwd*fwd*(S.ClA+(S.ClAdrs-S.ClA)*Math.max(0,this.wing))*Math.max(0,R[4]); this.downforce=df;
    { const ab=S.aeroFront, r=this._r||(this._r=[0,0,0]); this.toWorld(0,0,W[0].z,r); this.addForce(-R[1]*df*ab,-R[4]*df*ab,-R[7]*df*ab,r[0],r[1],r[2]);
      this.toWorld(0,0,W[2].z,r); this.addForce(-R[1]*df*(1-ab),-R[4]*df*(1-ab),-R[7]*df*(1-ab),r[0],r[1],r[2]); }

    // --- suspension
    let grounded=0; const g=this.gnd, r=this._r2||(this._r2=[0,0,0]);
    for (const w of W) {
      // hub height in body space at zero compression offset; strut acts along body up
      this.toWorld(w.x, 0, w.z, r); const px=this.p[0]+r[0], pz=this.p[2]+r[2], py=this.p[1]+r[1];
      this.world.ground(px,pz,g,py); w.gx=g.nx;w.gy=g.ny;w.gz=g.nz;w.mu=g.mu;w.roll=g.roll;w.surface=g.surface;w.wet=g.wet;
      const h=(py-g.y-g.bump)*g.ny/Math.max(0.3,R[1]*g.nx+R[4]*g.ny+R[7]*g.nz); // CG-plane height above ground along strut
      w.comp=clamp(w.rest+(S.cgH-h),-0.05,0.5); w.contact=w.comp>0 && R[4]>0.2;
      w.cp[0]=px-R[1]*h; w.cp[1]=py-R[4]*h; w.cp[2]=pz-R[7]*h; w.vis=S.cgH-h;
    }
    for (let a=0;a<4;a+=2) { const l=W[a], q=W[a+1], arb=(a===0?S.arbF:S.arbR)*(Math.max(l.comp,0)-Math.max(q.comp,0)); l.arb=arb; q.arb=-arb; }
    for (const w of W) {
      if (!w.contact) { w.Fz=0; w.Fx=w.Fy=0; w.prev=Math.max(w.comp,0); w.slide=0; continue; }
      grounded++; const vel=clamp((w.comp-w.prev)/dt,-4,4); w.prev=w.comp;
      let N=w.k*w.comp+(vel>0?w.c*0.8:w.c*1.15)*vel+w.arb; const over=w.comp-w.rest-S.travel; if (over>0) N+=over*620000+vel*9000*(vel>0?1:0);
      w.Fz=clamp(N,0,48000); w.cv=vel;
    }
    this.grounded=grounded; this.airT=grounded?0:this.airT+dt;

    // --- engine and gearbox
    if (this.shiftT>0) this.shiftT-=dt; if (this.shiftHold>0) this.shiftHold-=dt;
    const ratio=(this.reversing?-S.reverse:S.gears[this.gear-1])*S.final, rl=W[2], rr=W[3];
    const drv=(rl.spin+rr.spin)/2, wheelRpm=drv*ratio*9.549;
    // launch clutch slips until the wheels catch up with the engine
    const launch=S.idle+(this.throttle)*(A.tc?4700:6200), slipping=wheelRpm<launch && (this.gear===1||this.reversing);
    const rpmT=slipping?Math.max(S.idle,launch,wheelRpm):Math.max(S.idle,wheelRpm);
    this.rpm+=(clamp(rpmT,S.idle,9400)-this.rpm)*Math.min(1,dt*(this.shiftT>0?26:slipping?9:60));
    // traction control: trim torque from rear slip
    let slipR=0; for (const w of [rl,rr]) if (w.contact) slipR=Math.max(slipR,w.slip*(this.reversing?-1:1));
    const drift=Math.abs(this.beta)>0.12&&Math.abs(inp.steer)>0.2;
    this.tcOn=false; if (A.tc) { const tgt=(av<12?0.115:0.095)+(drift?0.06:0); const c=clamp(1-(slipR-tgt)*9,0.12,1); this.tcCut+=(c-this.tcCut)*Math.min(1,dt*(c<this.tcCut?70:16)); this.tcOn=this.tcCut<0.9&&this.throttle>0.2; } else this.tcCut=1;
    let engT=0; const limiter=this.rpm>S.redline+40?0:1;
    if (this.shiftT<=0) {
      const full=torqueAt(this.rpm), drag=-(16+0.0062*this.rpm); // engine braking
      engT=(full-drag)*this.throttle*(this.reversing?0.5:1)*this.tcCut*limiter+drag;
      if (slipping&&!A.tc&&this.throttle>0.8) engT*=1.35; // clutch dump releases stored crank energy if (this.rpm<=S.idle+30&&this.throttle<0.02) engT=0;
      if (slipping&&this.throttle<0.02) engT=0;
    }
    this.load=this.throttle*(this.shiftT>0?0:this.tcCut);
    const axleT=engT*ratio*(engT*ratio*drv>0?S.eff:1), eng2=0.13*ratio*ratio*(slipping?0:1); // reflected engine inertia
    // limited-slip differential: preload + torque-biased locking
    const dw=rl.spin-rr.spin, lock=clamp(dw*900,-1,1)*(60+Math.abs(axleT)*(axleT*drv>0?0.17:0.22));
    const drvT=[0,0,axleT/2-lock*Math.min(1,Math.abs(dw)*4), axleT/2+lock*Math.min(1,Math.abs(dw)*4)];

    // --- stability control: brake one wheel when yaw departs from intent
    const esc=[0,0,0,0]; this.escOn=false;
    if (A.esc && av>9 && grounded>2) {
      const want=-fwd*Math.tan(st-this.beta*0.0)/L/(1+0.0016*fwd*fwd), wantC=clamp(want,-grip/av,grip/av), err=yaw-wantC;
      if (Math.abs(err)>0.24 && !(inp.handbrake>0.1)) { const m=Math.min(1,(Math.abs(err)-0.24)*2.2); if (Math.abs(yaw)>Math.abs(wantC)||yaw*wantC<0) { esc[err>0?1:0]=m*2100; } else esc[err>0?3:2]=m*700; this.escOn=true; }
    }
    // --- tyres
    this.absOn=false; const sub=4, h=dt/sub, uv=this._uv||(this._uv=[0,0,0]);
    for (let i=0;i<4;i++) {
      const w=W[i], hb=(!w.front&&inp.handbrake>0.1)?2050*inp.handbrake:0;
      let bt=this.brake*S.brakeMax*(w.front?S.brakeFront:1-S.brakeFront)/2*w.r+esc[i];
      if (!w.contact) { w.spin+=(drvT[i]*dt)/(w.I+(w.front?0:eng2/2)); const b=(bt+hb+8)*dt/w.I; w.spin=Math.abs(w.spin)<b?0:w.spin-Math.sign(w.spin)*b; w.spin=clamp(w.spin,-300,300); w.angle+=w.spin*dt; w.slip=0; continue; }
      // contact frame on the ground plane
      const cs=Math.cos(w.steer), sn=Math.sin(w.steer);
      let fx=R[0]*sn-R[2]*cs, fy=R[3]*sn-R[5]*cs, fz=R[6]*sn-R[8]*cs; const dn=fx*w.gx+fy*w.gy+fz*w.gz; fx-=dn*w.gx;fy-=dn*w.gy;fz-=dn*w.gz; const m=1/Math.hypot(fx,fy,fz); fx*=m;fy*=m;fz*=m;
      const sx=fy*w.gz-fz*w.gy, sy=fz*w.gx-fx*w.gz, sz=fx*w.gy-fy*w.gx; // right-hand side
      const rx=w.cp[0]-this.p[0], ry=w.cp[1]-this.p[1], rz=w.cp[2]-this.p[2]; this.velAt(rx,ry,rz,uv);
      const vx=uv[0]*fx+uv[1]*fy+uv[2]*fz, vy=uv[0]*sx+uv[1]*sy+uv[2]*sz, avx=Math.abs(vx);
      const N=w.Fz, mu=(w.front?S.muF:S.muR)*w.mu*(1-0.055*(N/w.load0-1)*(N>w.load0?1:0.4)), D=Math.max(0.2,mu)*N;
      // lateral slip with relaxation length so forces build over distance, not instantly
      const vref=Math.max(avx,2.2), aT=Math.atan2(vy,vref); w.sy+=(aT-w.sy)*Math.min(1,dt*(Math.max(avx,3)/ (w.front?0.28:0.34)));
      const Bx=w.front?17:18, By=w.front?11.5:13.2, C=1.52, E=0.1;
      let Fx=0,Fy=0,sxr=0; let abs=w.abs;
      for (let k=0;k<sub;k++) {
        const den=Math.max(avx,Math.abs(w.spin*w.r)*0.6,1.6); sxr=(w.spin*w.r-vx)/den;
        const nx=sxr*Bx, ny=w.sy*By, rho=Math.hypot(nx,ny)+1e-6, mf=Math.sin(C*Math.atan(rho-E*(rho-Math.atan(rho))));
        const F=D*mf; Fx=F*nx/rho; Fy=-F*ny/rho;
        if (A.abs && bt>0 && avx>2.5 && this.brake>0.05) { const s=-sxr*Math.sign(vx||1); abs+=((s>0.13?0.15:s>0.085?0.72:1.05)-abs)*Math.min(1,h*90); abs=clamp(abs,0.1,1); if (s>0.1) this.absOn=true; } else abs=1;
        const I=w.I+(w.front?0:eng2/2), ks=D*Bx*mf/rho/den, T=drvT[i]-w.roll*N*w.r*clamp(w.spin,-1,1);
        // implicit in the tyre's secant stiffness: unconditionally stable at walking pace
        w.spin=(w.spin+h/I*(T+ks*vx*w.r))/(1+h/I*ks*w.r*w.r);
        const b=(bt*abs+hb)*h/I; w.spin=Math.abs(w.spin)<=b?0:w.spin-Math.sign(w.spin)*b;
      }
      w.abs=abs;
      // bristle friction near standstill holds the car on slopes
      if (Math.abs(vx)<1.2&&Math.abs(vy)<1.2) {
        const kb=N*9, held=(bt+hb>50)||(this.throttle<0.03&&Math.abs(vx)<0.25), b=1-Math.max(Math.abs(vx),Math.abs(vy))/1.2;
        w.sx=clamp((w.sx||0)+vy*dt,-0.12,0.12); const F2=clamp(-kb*w.sx-N*0.9*vy,-D,D); Fy+=(F2-Fy)*b;
        if (held) { w.bx=clamp((w.bx||0)+vx*dt,-0.12,0.12); const F1=clamp(-kb*w.bx-N*0.9*vx,-D,D); Fx+=(F1-Fx)*b; if (Math.abs(vx)<0.3) w.spin=vx/w.r; } else w.bx=0;
      } else { w.sx=0; w.bx=0; }
      Fx-=w.roll*N*clamp(vx,-1,1)*(w.surface?1:0.2); // extra drag from loose ground
      w.Fx=Fx;w.Fy=Fy;w.slip=sxr;w.alpha=w.sy; const slipV=Math.hypot(w.spin*w.r-vx,vy); w.slide=clamp((slipV-1.4)/6,0,1)*clamp(N/3000,0,1)*(Math.hypot(sxr*Bx,w.sy*By)>1.7?1:0); w.slipV=slipV; w.vy=vy;
      w.angle+=w.spin*dt; if (Math.abs(w.angle)>6283) w.angle%=6.283185307179586;
      this.addForce(fx*Fx+sx*Fy+w.gx*N, fy*Fx+sy*Fy+w.gy*N, fz*Fx+sz*Fy+w.gz*N, rx, ry, rz);
    }
    // --- automatic gearbox
    if (A.auto && !this.reversing && this.shiftHold<=0 && this.shiftT<=0) {
      const rs=wheelRpm, gi=this.gear-1, thr2=this.throttle, up=thr2>0.85?8850:3400+thr2*5600;
      if (this.gear<7 && rs>up && slipR<0.16 && av>3 && Math.abs(this.beta)<0.25) this.shift(1);
      else if (this.gear>1) { const lower=Math.abs(rs)*S.gears[gi-1]/S.gears[gi], down=this.brake>0.3?7600:thr2>0.85?7900:thr2>0.4?5600:3000; if (lower<down) this.shift(-1); }
    }
    // --- integrate (semi-implicit Euler, gyroscopic term is negligible at these rates)
    const im=dt/S.mass, v=this.v, ow=this.w;
    const ax=f[0]/S.mass, ay=f[1]/S.mass, az=f[2]/S.mass; this.accLong=-(R[2]*ax+R[5]*ay+R[8]*az); this.accLat=R[0]*ax+R[3]*ay+R[6]*az;
    v[0]+=f[0]*im;v[1]+=f[1]*im;v[2]+=f[2]*im;
    const dwv=this.invI(t[0],t[1],t[2],this._d||(this._d=[0,0,0])); ow[0]+=dwv[0]*dt;ow[1]+=dwv[1]*dt;ow[2]+=dwv[2]*dt;
    const damp=1-0.12*dt; ow[0]*=damp;ow[1]*=damp;ow[2]*=damp;
    const wm=Math.hypot(ow[0],ow[1],ow[2]); if (wm>9) { const k=9/wm; ow[0]*=k;ow[1]*=k;ow[2]*=k; }
    const x0=this.p[0], z0=this.p[2];
    this.p[0]+=v[0]*dt;this.p[1]+=v[1]*dt;this.p[2]+=v[2]*dt;
    const q=this.q,hx=ow[0]*dt/2,hy=ow[1]*dt/2,hz=ow[2]*dt/2,[a,b,c,d]=q;
    q[0]=a+hx*d+hy*c-hz*b;q[1]=b+hy*d+hz*a-hx*c;q[2]=c+hz*d+hx*b-hy*a;q[3]=d-hx*a-hy*b-hz*c;
    const n=1/Math.hypot(q[0],q[1],q[2],q[3]);q[0]*=n;q[1]*=n;q[2]*=n;q[3]*=n;
    this.mat(); this.bodyGround(); if (this.world.collide) this.world.collide(this,x0,z0,dt);
    if (!Number.isFinite(this.p[0]+this.q[0]+this.v[0])) { this.reset(0,0,0,0); this.exploded=true; }
  }
  bodyGround() { // underbody, corners and roof against the ground
    const g=this.gnd, r=[0,0,0], pts=BODY_PTS;
    for (let i=0;i<pts.length;i++) { const b=pts[i]; this.toWorld(b[0],b[1],b[2],r); const x=this.p[0]+r[0], y=this.p[1]+r[1], z=this.p[2]+r[2];
      this.world.ground(x,z,g,y); const d=(g.y-y)*g.ny; if (d>0) this.contact(r[0],r[1],r[2],g.nx,g.ny,g.nz,Math.min(d,0.4),0.45,0.08,'ground'); }
  }
  get kmh() { return this.speed*3.6; }
}
export const BODY = HB;
const BODY_PTS=[]; for (const x of [-0.85,0.85]) { BODY_PTS.push([x,-0.30,-2.1-cgZ],[x,-0.24,2.05-cgZ],[x,0.25,-2.0-cgZ],[x,0.35,2.05-cgZ],[x*0.68,0.84,0.0-cgZ],[x*0.68,0.84,0.5-cgZ]); } BODY_PTS.push([0,-0.33,0]);
export const flatWorld = { ground(x,z,o){ o.y=0;o.nx=0;o.ny=1;o.nz=0;o.mu=1;o.roll=0.012;o.surface=0;o.wet=0;o.bump=0; } };
