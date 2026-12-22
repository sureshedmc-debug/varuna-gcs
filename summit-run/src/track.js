// Road spline, terrain height field, barriers and collision queries. No rendering dependency.
// Lateral convention: +lat is to the right of the direction of travel. Bank/grade are dy per metre.
import { BODY, CG } from './vehicle.js';
const clamp=(v,a,b)=>v<a?a:v>b?b:v, mix=(a,b,t)=>a+(b-a)*t, sm=(a,b,x)=>{const t=clamp((x-a)/(b-a),0,1);return t*t*(3-2*t);};
// deterministic noise
const P=new Uint8Array(512); { let s=77123; const r=()=>(s=(s*16807)%2147483647)/2147483647; const p=[...Array(256).keys()]; for(let i=255;i>0;i--){const j=(r()*(i+1))|0;[p[i],p[j]]=[p[j],p[i]];} for(let i=0;i<512;i++)P[i]=p[i&255]; }
export function noise(x,y){const xi=Math.floor(x),yi=Math.floor(y),xf=x-xi,yf=y-yi,u=xf*xf*xf*(xf*(xf*6-15)+10),v=yf*yf*yf*(yf*(yf*6-15)+10),X=xi&255,Y=yi&255;
  const g=(h,a,b)=>{h&=7;const s=h<4?a:b,t=h<4?b:a;return((h&1)?-s:s)+((h&2)?-t:t)*0.6;};
  const a=P[P[X]+Y],b=P[P[X+1]+Y],c=P[P[X]+Y+1],d=P[P[X+1]+Y+1];
  return mix(mix(g(a,xf,yf),g(b,xf-1,yf),u),mix(g(c,xf,yf-1),g(d,xf-1,yf-1),u),v)*0.8;}
export const fbm=(x,y,o=4)=>{let a=0.5,s=0;for(let i=0;i<o;i++){s+=a*noise(x,y);x=x*2.03+17.1;y=y*2.03-9.3;a*=0.5;}return s;};
const ridged=(x,y,o=5)=>{let a=0.5,s=0;for(let i=0;i<o;i++){const n=1-Math.abs(noise(x,y));s+=a*n*n;x=x*2.07+31.7;y=y*2.07+11.9;a*=0.5;}return s;};

// Control points: x, z, elevation, slope of the hillside to the left / right (+ rises, - falls)
const CP=[
 [-60,-20,162,.55,-.4],[45,-34,161,.6,-.5],[150,-22,157,.6,0],[236,2,152,.5,0],[264,40,148,.4,0],[236,76,144,0,0],[140,80,137,0,0],[40,70,130,0,0],
 [-22,74,126,0,0],[-54,107,122,-.3,0],[-22,141,118,0,0],[72,142,111,0,0],[170,134,104,0,0],[230,140,100,.3,0],[262,173,96,.4,0],[230,206,92,0,0],
 [130,208,85,0,0],[30,200,78,0,0],[-26,205,74,0,0],[-59,238,70,-.3,0],[-26,272,66,0,-.25],[70,266,60,0,-.35],[165,286,54,.1,-.4],[262,266,48,.3,-.35],
 [368,274,43,.5,-.4],[455,334,38,.5,-.5],[497,432,34,0,0],[503,500,33,0,0],[500,570,33.5,0,0],[476,664,36,.5,-.4],[405,738,39,.5,-.35],[300,772,42,.5,-.3],
 [200,768,45,.2,.1],[110,752,49,.2,.2],[15,742,53,.2,.1],[-90,722,58,.4,-.25],[-190,684,64,.45,-.4],[-262,606,71,.5,-.5],[-252,506,79,.5,-.5],[-306,414,88,.45,-.45],
 [-396,352,97,.4,-.3],[-434,256,106,.45,-.1],[-376,164,114,.1,-.3],[-398,62,123,.4,-.3],[-392,-42,132,.45,-.3],[-312,-114,140,.5,-.3],[-212,-134,147,.5,-.35],[-128,-84,155,.5,-.45],
];
export const HALF=3.9, WATER=14;
export const BAR={none:0,rail:1,wall:2,concrete:3,bridge:4,tunnel:5};
const PEAKS=[[-120,-620,300,300],[330,-430,230,240],[760,60,230,260],[930,430,170,230],[820,900,240,300],[300,1240,270,300],[-240,1130,250,290],[-720,760,260,280],[-860,240,330,300],[-700,-330,300,310],[110,762,34,95],[-560,560,90,150]];

export class Track {
  constructor(){
    this.buildSpline(); this.buildIndex(); this.buildSides(); this.buildTerrain(); this.obstacles=[]; this.obGrid=new Map(); this._l={i:0,t:0,s:0,lat:0,d:0,y:0};
  }
  buildSpline(){
    const n=CP.length, dense=[], pt=(i,t)=>{const p=[0,1,2,3].map(k=>CP[(i+k-1+n)%n]);
      const T=[0]; for(let k=1;k<4;k++)T[k]=T[k-1]+Math.sqrt(Math.hypot(p[k][0]-p[k-1][0],p[k][1]-p[k-1][1])); const u=T[1]+(T[2]-T[1])*t;
      return [0,1,2,3,4].map(c=>{const L=(a,b,ta,tb)=>a+(b-a)*(u-ta)/(tb-ta); const a1=L(p[0][c],p[1][c],T[0],T[1]),a2=L(p[1][c],p[2][c],T[1],T[2]),a3=L(p[2][c],p[3][c],T[2],T[3]); const b1=L(a1,a2,T[0],T[2]),b2=L(a2,a3,T[1],T[3]); return L(b1,b2,T[1],T[2]);});};
    for(let i=0;i<n;i++)for(let k=0;k<60;k++)dense.push(pt(i,k/60));
    let len=0; const cum=[0]; for(let i=1;i<=dense.length;i++){const a=dense[i-1],b=dense[i%dense.length];len+=Math.hypot(b[0]-a[0],b[1]-a[1]);cum.push(len);}
    const N=this.N=Math.round(len/2); this.ds=len/N; this.length=len;
    const F=()=>new Float32Array(N); this.X=F();this.Y=F();this.Z=F();this.TX=F();this.TZ=F();this.K=F();this.BANK=F();this.GR=F();const SL=F(),SR=F();
    let j=0; for(let i=0;i<N;i++){const s=i*this.ds; while(cum[j+1]<s)j++; const t=(s-cum[j])/(cum[j+1]-cum[j]),a=dense[j],b=dense[(j+1)%dense.length]; this.X[i]=mix(a[0],b[0],t);this.Z[i]=mix(a[1],b[1],t);this.Y[i]=mix(a[2],b[2],t);SL[i]=mix(a[3],b[3],t);SR[i]=mix(a[4],b[4],t);}
    const blur=(A,r,it=3)=>{for(let q=0;q<it;q++){const B=A.slice();let s=0;for(let k=-r;k<=r;k++)s+=B[(k+N)%N];for(let i=0;i<N;i++){A[i]=s/(2*r+1);s+=B[(i+r+1)%N]-B[(i-r+N)%N];}}}; this.blur=blur;
    blur(this.X,3);blur(this.Z,3);blur(this.Y,11);
    for(let i=0;i<N;i++){const a=(i-1+N)%N,b=(i+1)%N,dx=this.X[b]-this.X[a],dz=this.Z[b]-this.Z[a],l=Math.hypot(dx,dz);this.TX[i]=dx/l;this.TZ[i]=dz/l;this.GR[i]=(this.Y[b]-this.Y[a])/l;}
    for(let i=0;i<N;i++){const a=(i-1+N)%N,b=(i+1)%N;this.K[i]=(this.TX[a]*this.TZ[b]-this.TZ[a]*this.TX[b])/(2*this.ds);} blur(this.K,4);
    for(let i=0;i<N;i++)this.BANK[i]=-clamp(this.K[i]*3.2,-0.085,0.085); blur(this.BANK,6);
    this.SL=SL;this.SR=SR;
    const near=(x,z)=>{let b=0,d=1e9;for(let i=0;i<N;i++){const q=(this.X[i]-x)**2+(this.Z[i]-z)**2;if(q<d){d=q;b=i;}}return b;}; this.near=near;
    this.start=near(-10,-30); this.bridge=[near(499,444),near(502,556)]; this.tunnel=[near(196,767),near(22,743)]; this.descentEnd=near(478,650);
  }
  buildIndex(){
    const b=this.b={x0:-660,z0:-340,cell:4,nx:350,nz:330}; const n=b.nx*b.nz; this.idx=new Int16Array(n).fill(-1); const D=new Float32Array(n).fill(1e9), R=17;
    for(let i=0;i<this.N;i++){const cx=Math.round((this.X[i]-b.x0)/4),cz=Math.round((this.Z[i]-b.z0)/4);
      for(let z=cz-R;z<=cz+R;z++)for(let x=cx-R;x<=cx+R;x++){if(x<0||z<0||x>=b.nx||z>=b.nz)continue;const d=(b.x0+x*4-this.X[i])**2+(b.z0+z*4-this.Z[i])**2,k=z*b.nx+x;if(d<D[k]&&d<4300){D[k]=d;this.idx[k]=i;}}}
  }
  /** Project a point on the centre line. Returns false when far from the road. */
  local(x,z,o){
    const b=this.b,cx=Math.round((x-b.x0)/4),cz=Math.round((z-b.z0)/4); if(cx<0||cz<0||cx>=b.nx||cz>=b.nz)return false;
    const c=this.idx[cz*b.nx+cx]; if(c<0)return false; const N=this.N,X=this.X,Z=this.Z; let bd=1e9;
    for(let k=-3;k<=2;k++){const i=(c+k+N)%N,j=(i+1)%N,ax=X[i],az=Z[i],dx=X[j]-ax,dz=Z[j]-az,t=clamp(((x-ax)*dx+(z-az)*dz)/(dx*dx+dz*dz),0,1),px=x-ax-dx*t,pz=z-az-dz*t,d=px*px+pz*pz;
      if(d<bd){bd=d;o.i=i;o.t=t;const tx=mix(this.TX[i],this.TX[j],t),tz=mix(this.TZ[i],this.TZ[j],t);o.lat=Math.sign(-px*tz+pz*tx)*Math.sqrt(d);o.tx=tx;o.tz=tz;}}
    o.j=(o.i+1)%N;o.s=(o.i+o.t)*this.ds;o.d=Math.sqrt(bd);return true;
  }
  at(A,o){return A[o.i]+(A[o.j]-A[o.i])*o.t;}
  sAhead(s){return ((s%this.length)+this.length)%this.length;}
  pose(s,lat=0,o={}){s=this.sAhead(s)/this.ds;const i=Math.floor(s)%this.N,j=(i+1)%this.N,t=s-Math.floor(s),g=A=>mix(A[i],A[j],t);const tx=g(this.TX),tz=g(this.TZ);o.x=g(this.X)-tz*lat;o.z=g(this.Z)+tx*lat;o.y=g(this.Y)+g(this.BANK)*lat;o.yaw=Math.atan2(-tx,-tz);o.tx=tx;o.tz=tz;o.gr=g(this.GR);o.k=g(this.K);o.bank=g(this.BANK);o.i=i;return o;}
  inRange(i,r,pad=0){return i>=r[0]-pad&&i<=r[1]+pad;}
  // natural ground before the road is cut in
  natural(x,z,near,o){
    let w=0,h=0; const st=near?5:14; for(let i=0;i<this.N;i+=st){if(this.inRange(i,this.bridge,14))continue;const d=(this.X[i]-x)**2+(this.Z[i]-z)**2+30,q=1/(d*d*Math.sqrt(d));w+=q;h+=q*this.Y[i];} h/=w;
    const d=o?o.d:200, f=sm(10,150,d);
    if(o){const s=o.lat>0?this.at(this.SR,o):this.at(this.SL,o);h+=s*Math.max(0,d-9)*(1-sm(38,66,d))*0.95+s*34*sm(20,66,d)*(1-0);} 
    else h+=0;
    const far=clamp((Math.sqrt(1/Math.pow(w,0.4))-20)/300,0,1);
    for(const p of PEAKS){const r=((x-p[0])**2+(z-p[1])**2)/(p[3]*p[3]);if(r<9)h+=p[2]*Math.exp(-r*1.1)*(o?sm(8,60,d):1)*(0.72+0.5*ridged(x/210+p[0],z/210,4));}
    h+=fbm(x/90,z/90,4)*mix(3,34,f)+fbm(x/19,z/19,3)*2.2*sm(8,30,d);
    // lake basin and gorge
    const lx=(x-120)/225,lz=(z-492)/118, L=lx*lx+lz*lz, basin=1-sm(0.55,2.0,L);
    const gz=492+22*Math.sin(x/95), g=x>250?(1-sm(14,62,Math.abs(z-gz)))*sm(250,330,x)*(1-sm(880,1000,x)):0; const c=Math.max(basin,g);
    return mix(h,WATER-5-5*c,Math.min(1,c*1.05)*(o?sm(6,34,o.d+(this.inRange(o.i,this.bridge,2)?60:0)):1));
  }
  buildSides(){
    const N=this.N,o={},A=()=>new Float32Array(N); this.OL=A();this.OR=A();this.WL=A();this.WR=A();this.BL=new Uint8Array(N);this.BR=new Uint8Array(N);
    const vp=[this.start-34,this.start+4]; this.viewpoint=vp; // paved lay-by on the valley side
    for(const sd of [-1,1]){const O=sd<0?this.OL:this.OR,B=sd<0?this.BL:this.BR,Wl=sd<0?this.WL:this.WR,H=A();
      for(let i=0;i<N;i++){const p=this.pose(i*this.ds,sd*26,{}); if(!this.local(p.x,p.z,o)){H[i]=0;continue;} H[i]=this.natural(p.x,p.z,true,o)-this.Y[i];} this.blur(H,9,2);
      const outer=i=>{const k=this.K[i];return sd*k<-0.006;};
      for(let i=0;i<N;i++){B[i]=H[i]<-3||(outer(i)&&H[i]<3)?BAR.rail:H[i]>4?BAR.wall:BAR.none;O[i]=HALF+(B[i]===BAR.none?2.6:B[i]===BAR.wall?1.25:1.0);}
      // remove short runs so barriers read as deliberate installations
      for(let pass=0;pass<3;pass++){let i=0;while(i<N){let j=i;while(j<N&&B[j]===B[i])j++;if(j-i<16&&j<N&&i>0){const v=B[i-1]||BAR.rail;for(let k=i;k<j;k++)B[k]=v;}i=j;}}
      for(let i=0;i<N;i++){Wl[i]=B[i]===BAR.wall?clamp(1.1+H[i]*0.16,1.4,3.6):0;O[i]=HALF+(B[i]===BAR.none?2.6:B[i]===BAR.wall?1.3:0.95);
        if(this.inRange(i,this.bridge,1)){B[i]=BAR.bridge;O[i]=HALF+0.7;Wl[i]=0;} if(this.inRange(i,this.tunnel,0)){B[i]=BAR.tunnel;O[i]=HALF+0.95;Wl[i]=0;}
        if(sd>0&&this.inRange(i,vp)){const u=(i-vp[0])/(vp[1]-vp[0]);O[i]=HALF+1+15*sm(0,0.28,u)*(1-sm(0.76,1,u));B[i]=BAR.concrete;Wl[i]=0;} }
      this.blur(O,2,2); const W2=Wl.slice(); this.blur(Wl,2,2); for(let i=0;i<N;i++)if(!W2[i])Wl[i]=0;
    }
  }
  buildTerrain(){
    const g=this.g={x0:-600,z0:-300,cell:4,nx:321,nz:309}; const H=this.H=new Float32Array(g.nx*g.nz),D=this.D=new Float32Array(g.nx*g.nz),o={};
    for(let z=0;z<g.nz;z++)for(let x=0;x<g.nx;x++){const wx=g.x0+x*4,wz=g.z0+z*4,k=z*g.nx+x,has=this.local(wx,wz,o);
      let h=this.natural(wx,wz,true,has?o:null); D[k]=has?o.d:99;
      if(has&&this.inRange(o.i,this.bridge,0)){if(o.d<12)h=Math.min(h,this.at(this.Y,o)-0.45);}
      else if(has){const R=o.lat>0,off=this.at(R?this.OR:this.OL,o),wh=this.at(R?this.WR:this.WL,o),y=this.at(this.Y,o)+this.at(this.BANK,o)*clamp(o.lat,-off,off);
        const tun=this.inRange(o.i,this.tunnel,0);
        if(tun){h=Math.max(h,y+9+3*fbm(wx/30,wz/30));}
        else if(o.d<off+4.6)h=y-0.45; else {let u=sm(off+4.6,off+34,o.d); h=mix(y+wh*0.96-0.05,wh>0?Math.max(h,y+wh):h,u);} }
      H[k]=h;}
  }
  terrain(x,z){const g=this.g,fx=(x-g.x0)/4,fz=(z-g.z0)/4; if(fx<0||fz<0||fx>=g.nx-1||fz>=g.nz-1)return this.natural(x,z,false,null);
    const i=fx|0,j=fz|0,u=fx-i,v=fz-j,k=j*g.nx+i,H=this.H; // triangle split matches the mesh: (0,0)-(0,1)-(1,0) / (1,0)-(0,1)-(1,1)
    return u+v<1?H[k]+(H[k+1]-H[k])*u+(H[k+g.nx]-H[k])*v:H[k+g.nx+1]+(H[k+g.nx]-H[k+g.nx+1])*(1-u)+(H[k+1]-H[k+g.nx+1])*(1-v);}
  /** Drivable surface height at (o already projected). Road, shoulder, wall top and blend to terrain. */
  surf(x,z,o){const R=o.lat>0,a=Math.abs(o.lat),off=this.at(R?this.OR:this.OL,o),yb=this.at(this.Y,o)+this.at(this.BANK,o)*clamp(o.lat,-off,off); o.off=off;
    if(a<=off+0.3)return yb-(a>HALF+0.2?0.03*Math.min(1,a-HALF-0.2):0);
    if(this.inRange(o.i,this.bridge,0)&&a<off+1)return yb; if(this.inRange(o.i,this.tunnel,0))return a<off+2?yb:this.terrain(x,z);
    const wh=this.at(R?this.WR:this.WL,o); if(a>off+10)return this.terrain(x,z); if(this.inRange(o.i,this.bridge,0))return this.terrain(x,z);
    return mix(yb+wh-0.03,Math.max(this.terrain(x,z),yb+wh-3-wh),sm(off+0.3,off+10,a))+0.0;}
  surface(x,z,s,lat){const wet=clamp(fbm(s/38+3,lat/9,3)*2.4+0.02,0,1);return wet;}
  ground(x,z,out,yHint){
    const o=this._l; out.bump=0;out.surface=0;out.wet=0;out.mu=1;out.roll=0.012;
    if(this.local(x,z,o)){const y=out.y=this.surf(x,z,o),a=Math.abs(o.lat),off=o.off;
      if(this.inRange(o.i,this.tunnel,0)&&yHint!==undefined&&a>=off+2)out.y=y;
      if(a<=off+0.3){const gr=this.at(this.GR,o),bk=this.at(this.BANK,o); // plane from grade along the tangent and bank across it
        let nx=-gr*o.tx+bk*o.tz,nz=-gr*o.tz-bk*o.tx;const m=1/Math.hypot(nx,1,nz);out.nx=nx*m;out.ny=m;out.nz=nz*m;
        const paved=a<HALF+0.25||this.inRange(o.i,this.viewpoint)||this.inRange(o.i,this.bridge)||this.inRange(o.i,this.tunnel);
        if(paved){const w=this.inRange(o.i,this.tunnel)?0:clamp((this.surface(x,z,o.s,o.lat)-0.35)*2,0,1);out.wet=w;out.mu=1-0.17*w;out.bump=noise(o.s*0.9,o.lat*0.8)*0.0035;
          if(a>HALF-0.35&&this.kerb(o.i,o.lat)){out.surface=3;out.bump+=0.012+0.012*Math.sin(o.s*9);out.mu*=0.97;}}
        else{out.surface=1;out.mu=0.68;out.roll=0.045;out.bump=noise(x*2.1,z*2.1)*0.022;}
        return out;}
      out.surface=2;}
    else out.y=this.terrain(x,z), out.surface=2;
    const e=0.6,h=(X,Z)=>this.local(X,Z,o)?this.surf(X,Z,o):this.terrain(X,Z),dx=(h(x+e,z)-h(x-e,z))/(2*e),dz=(h(x,z+e)-h(x,z-e))/(2*e),m=1/Math.hypot(dx,1,dz);
    out.nx=-dx*m;out.ny=m;out.nz=-dz*m;out.mu=0.52;out.roll=0.085;out.bump=noise(x*1.3,z*1.3)*0.045;return out;
  }
  kerb(i,lat){return Math.abs(this.K[i])>0.021&&lat*this.K[i]>0;}
  addObstacle(x,z,r,h,kind,ref){const ob={x,z,r,h,kind,ref,y:this.groundY(x,z)};this.obstacles.push(ob);const k=(Math.floor(x/8)+500)*1000+Math.floor(z/8)+500;let c=this.obGrid.get(k);if(!c)this.obGrid.set(k,c=[]);c.push(ob);return ob;}
  groundY(x,z){const o={};return this.local(x,z,o)?this.surf(x,z,o):this.terrain(x,z);}
  collide(car,x0,z0,dt){
    const o=this._c||(this._c={}),r=this._r||(this._r=[0,0,0]); car.barrier=0; if(car.side===undefined||car.fresh){car.side=[1,1];car.fresh=false;}
    if(this.local(car.p[0],car.p[2],o)){
      const oL=this.at(this.OL,o),oR=this.at(this.OR,o),bl=this.BL[o.i],br=this.BR[o.i];
      if(!bl)car.side[0]=o.lat>-oL?1:-1; if(!br)car.side[1]=o.lat<oR?1:-1; // sides may only change through a gap
      // swept guard: the centre may never end a step beyond a solid barrier
      for(let k=0;k<2;k++){const b=k?br:bl,off=k?oR:oL,sg=k?1:-1,pen=(sg*o.lat-(off-0.7))*car.side[k];if(b&&pen>0&&pen<4){const nx=-sg*car.side[k]*-o.tz,nz=-sg*car.side[k]*o.tx;car.p[0]+=nx*pen;car.p[2]+=nz*pen;}}
      if(Math.max(-o.lat+BODY.zr+0.3-oL,o.lat+BODY.zr+0.3-oR)>-0.1||car.side[0]<0||car.side[1]<0)
      for(const c of CORNERS){car.toWorld(c[0],c[1],c[2],r);const px=car.p[0]+r[0],pz=car.p[2]+r[2];if(!this.local(px,pz,o))continue;const R=o.lat>0?1:0,b=R?this.BR[o.i]:this.BL[o.i];if(!b)continue;
        const off=this.at(R?this.OR:this.OL,o),sg=R?1:-1,sd=car.side[R],pen=(Math.abs(o.lat)-off)*sd;if(pen<=0||pen>2.6)continue;
        const top=this.at(this.Y,o)+(b===2?this.at(R?this.WR:this.WL,o):b===5?6:1.0);if(car.p[1]+r[1]-0.5>top)continue;
        const nx=sg*sd*o.tz,nz=-sg*sd*o.tx; car.contact(r[0],r[1],r[2],nx,0,nz,pen,b===1?0.24:0.34,b===1?0.12:0.06,b===1||b===4?'metal':'stone');car.barrier=b;}
    }
    // trees, posts, rocks: vertical cylinders against the body box
    const p=car.p,gx=Math.floor(p[0]/8)+500,gz=Math.floor(p[2]/8)+500,l=this._o||(this._o=[0,0,0]);
    for(let a=-1;a<=1;a++)for(let b=-1;b<=1;b++){const c=this.obGrid.get((gx+a)*1000+gz+b);if(!c)continue;for(const ob of c){if(ob.down)continue;const dx=ob.x-p[0],dz=ob.z-p[2];if(dx*dx+dz*dz>10)continue;if(p[1]-0.4>ob.y+ob.h)continue;
      car.toLocal(dx,0,dz,l);const zf=BODY.zf-CG.z,zr=BODY.zr-CG.z,qx=clamp(l[0],-BODY.x,BODY.x),qz=clamp(l[2],zf,zr);let nx=qx-l[0],nz=qz-l[2],d=Math.hypot(nx,nz);if(d>=ob.r)continue;let pen=ob.r-d,cx=qx,cz=qz;
      if(d<1e-4){const ex=BODY.x-Math.abs(l[0]),ef=l[2]-zf,er=zr-l[2];if(ex<ef&&ex<er){nx=-Math.sign(l[0]||1);nz=0;pen=ob.r+ex;}else if(ef<er){nx=0;nz=1;pen=ob.r+ef;}else{nx=0;nz=-1;pen=ob.r+er;}}else{nx/=d;nz/=d;}
      if(ob.kind==='post'){ob.down=true;ob.vx=car.v[0];ob.vz=car.v[2];car.impulse(-car.v[0]*9,0,-car.v[2]*9,0,0,0);car.hits.push({kind:'post',dv:1.5,vt:0,x:ob.x,y:ob.y+0.5,z:ob.z,nx:0,ny:1,nz:0,lx:cx,ly:0.4,lz:cz});if(this.onPost)this.onPost(ob);continue;}
      const w=car.toWorld(nx,0,nz,[0,0,0]),rr=car.toWorld(cx,-0.05,cz,r),m=Math.hypot(w[0],w[2])||1;car.contact(rr[0],rr[1],rr[2],w[0]/m,0,w[2]/m,pen,0.35,0.05,ob.kind);car.barrier=9;}}
  }
}
const CORNERS=[];{const z=CG.z,x=BODY.x;for(const sx of[-1,1])CORNERS.push([sx*x*0.86,-0.02,BODY.zf-z],[sx*x,-0.02,BODY.zf-z+0.5],[sx*x,-0.02,-0.2],[sx*x,-0.02,BODY.zr-z-0.35],[sx*x*0.92,-0.02,BODY.zr-z]);CORNERS.push([0,-0.02,BODY.zf-z],[0,-0.02,BODY.zr-z]);}
