// Procedural textures, generated at start-up so nothing has to be downloaded.
import * as T from '../vendor/three.module.min.js';
import {fbm,noise} from './track.js';
const cv=(w,h)=>{const c=document.createElement('canvas');c.width=w;c.height=h;return[c,c.getContext('2d')];};
let seed=9;export const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;export const reseed=n=>{seed=n;};
const fin=(t,rep=true,an=4,srgb=false)=>{if(rep)t.wrapS=t.wrapT=T.RepeatWrapping;t.anisotropy=an;if(srgb)t.colorSpace=T.SRGBColorSpace;t.generateMipmaps=true;t.minFilter=T.LinearMipmapLinearFilter;t.magFilter=T.LinearFilter;t.needsUpdate=true;return t;};
// tileable fbm: R smooth, G stretched ridges, B fine grain, A cells
export function noiseTex(n=256){const d=new Uint8Array(n*n*4),w=(x,y,p,s)=>{let a=.5,v=0,f=p;for(let o=0;o<5;o++){v+=a*tile(x*f,y*f,f,s+o*13);a*=.5;f*=2;}return v;};
  const h=(i,j,s)=>{let q=(i*374761393+j*668265263+s*1274126177)|0;q=Math.imul(q^(q>>>13),1274126177);return((q^(q>>>16))>>>0)/4294967295;};
  const tile=(x,y,p,s)=>{const i=Math.floor(x),j=Math.floor(y),f=x-i,g=y-j,u=f*f*(3-2*f),v=g*g*(3-2*g),H=(a,b)=>h((a+p)%p,(b+p)%p,s);return(H(i,j)*(1-u)+H(i+1,j)*u)*(1-v)+(H(i,j+1)*(1-u)+H(i+1,j+1)*u)*v;};
  for(let y=0;y<n;y++)for(let x=0;x<n;x++){const k=(y*n+x)*4,u=x/n,v=y/n;d[k]=w(u,v,4,1)*255*1.03;d[k+1]=(1-Math.abs(w(u,v,4,50)*2-1))*255;d[k+2]=tile(u*64,v*64,64,7)*140+tile(u*128,v*128,128,9)*115;d[k+3]=tile(u*16,v*16,16,3)*255;}
  return fin(new T.DataTexture(d,n,n));}
// asphalt: RG normal, B albedo variation, A crack mask
export function asphaltTex(n=512){const H=new Float32Array(n*n),C=new Float32Array(n*n);reseed(41);
  for(let i=0;i<n*n/11;i++){const x=rnd()*n|0,y=rnd()*n|0,r=1+rnd()*1.9,h=.35+rnd()*.65;for(let b=-3;b<=3;b++)for(let a=-3;a<=3;a++){const q=1-(a*a+b*b)/(r*r);if(q>0){const k=((y+b+n)%n)*n+(x+a+n)%n;H[k]=Math.max(H[k],h*Math.sqrt(q));}}}
  for(let c=0;c<7;c++){let x=rnd()*n,y=rnd()*n,a=rnd()*6.28;for(let i=0;i<260;i++){a+=(rnd()-.5)*.8;x+=Math.cos(a)*1.1;y+=Math.sin(a)*1.1;const k=(((y|0)%n+n)%n)*n+((x|0)%n+n)%n;C[k]=1;if(rnd()<.45)C[(k+1)%(n*n)]=.7;}}
  const d=new Uint8Array(n*n*4);for(let y=0;y<n;y++)for(let x=0;x<n;x++){const k=y*n+x,X=(H[y*n+(x+1)%n]-H[y*n+(x+n-1)%n]),Y=(H[((y+1)%n)*n+x]-H[((y+n-1)%n)*n+x]);d[k*4]=127-X*105;d[k*4+1]=127-Y*105;d[k*4+2]=95+H[k]*105+(rnd()-.5)*34;d[k*4+3]=C[k]*255;}
  return fin(new T.DataTexture(d,n,n),true,8);}
const canvasTex=(c,rep,an)=>fin(new T.CanvasTexture(c),rep,an||4,true);
// foliage atlas: 4 cells across (cedar bough, pine tuft, broadleaf spray, grass)
export function foliageTex(){const n=256,[c,g]=cv(n*4,n);reseed(5);
  const blade=(x0,y0,x1,y1,w,col)=>{g.strokeStyle=col;g.lineWidth=w;g.lineCap='round';g.beginPath();g.moveTo(x0,y0);g.lineTo(x1,y1);g.stroke();};
  // cedar bough grows from the bottom centre up
  g.save();blade(128,254,128,20,3,'#3b2a1a');for(let i=0;i<64;i++){const t=i/64,y=250-t*232,sp=(1-t*.80)*108*Math.min(1,t*5+.35);for(const s of[-1,1]){const l=sp*(.55+rnd()*.55),ex=128+s*l,ey=y-l*(.30+.35*rnd()),v=40+rnd()*40;blade(128,y,ex,ey,1.4,`rgb(${v*.7|0},${v*.86|0},${v*.42|0})`);
      const n=5+l*.20|0;for(let k=0;k<n;k++){const q=.18+.82*(k+rnd())/n,px=128+s*l*q,py=y+(ey-y)*q;for(const e of[-1,1]){const b=Math.atan2(ey-y,ex-128)+e*(.55+rnd()*.35),z=(7+rnd()*8)*(1.1-q*.5),u=48+rnd()*52;blade(px,py,px+Math.cos(b)*z,py+Math.sin(b)*z,2.1,`rgb(${u*.60|0},${u*1.0|0},${u*.40|0})`);}}}}
  g.restore();
  for(let p=0;p<46;p++){const a=rnd()*6.28,r=Math.sqrt(rnd())*84,x=n+128+Math.cos(a)*r,y=128+Math.sin(a)*r*.72;for(let k=0;k<46;k++){const b=rnd()*6.28,l=10+rnd()*19,v=46+rnd()*52-(y-128)*.18;blade(x,y,x+Math.cos(b)*l,y+Math.sin(b)*l*.8-3,1.5,`rgb(${v*.66|0},${v*1.02|0},${v*.48|0})`);}}
  for(let p=0;p<560;p++){const a=rnd()*6.28,r=Math.pow(rnd(),.6)*112,x=n*2+128+Math.cos(a)*r,y=128+Math.sin(a)*r;const v=96+rnd()*80-(y-128)*.28,s=5+rnd()*7;g.save();g.translate(x,y);g.rotate(rnd()*6.28);g.fillStyle=`rgb(${v|0},${v|0},${v|0})`;g.beginPath();g.ellipse(0,0,s,s*.5,0,0,6.3);g.fill();g.restore();}
  for(let p=0;p<58;p++){const x=n*3+40+rnd()*176,h=70+Math.pow(rnd(),.7)*175,b=(rnd()-.5)*130,v=88+rnd()*80;g.strokeStyle=`rgb(${v*.82|0},${v|0},${v*.42|0})`;g.lineWidth=2.2+rnd()*2.2;g.beginPath();g.moveTo(x,n);g.quadraticCurveTo(x+b*.2,n-h*.6,Math.min(n*4-4,Math.max(n*3+4,x+b)),n-h);g.stroke();}
  // bleed colour under transparent texels so mips keep their tint
  const im=g.getImageData(0,0,n*4,n),d=im.data,av=[[34,62,26],[46,72,34],[112,112,112],[86,104,44]];for(let i=0;i<d.length;i+=4)if(d[i+3]<8){const q=av[((i/4)%(n*4))/n|0];d[i]=q[0];d[i+1]=q[1];d[i+2]=q[2];}
  const t=new T.DataTexture(new Uint8Array(d.buffer.slice(0)),n*4,n);t.flipY=false;t.colorSpace=T.SRGBColorSpace;return fin(flip(t,n*4,n),false,4);}
const flip=(t,w,h)=>{const a=t.image.data,b=new Uint8Array(a.length);for(let y=0;y<h;y++)b.set(a.subarray(y*w*4,(y+1)*w*4),(h-1-y)*w*4);t.image={data:b,width:w,height:h};return t;};
export function wallTex(){const n=512,[c,g]=cv(n,n);reseed(12);g.fillStyle='#5d5d58';g.fillRect(0,0,n,n);const h=64;for(let r=0;r<8;r++)for(let k=0;k<5;k++){const w=n/4,x=k*w-(r%2)*w/2,v=118+rnd()*34;g.fillStyle=`rgb(${v},${v-2},${v-9})`;g.fillRect(x+2,r*h+2,w-4,h-4);g.fillStyle='rgba(255,255,255,.10)';g.fillRect(x+2,r*h+2,w-4,3);g.fillStyle='rgba(0,0,0,.18)';g.fillRect(x+2,r*h+h-6,w-4,4);}
  for(let i=0;i<9000;i++){const v=rnd();g.fillStyle=v>.5?'rgba(255,255,255,.05)':'rgba(0,0,0,.07)';g.fillRect(rnd()*n,rnd()*n,1+rnd()*4,1+rnd()*3);}
  for(let i=0;i<70;i++){const x=rnd()*n,y=rnd()*n*.5,l=60+rnd()*260,q=g.createLinearGradient(0,y,0,y+l);q.addColorStop(0,`rgba(28,32,22,${.10+rnd()*.16})`);q.addColorStop(1,'rgba(28,32,22,0)');g.fillStyle=q;g.fillRect(x,y,5+rnd()*20,l);}
  for(let i=0;i<240;i++){const x=rnd()*n,y=n-Math.pow(rnd(),2)*n*.6,r=4+rnd()*20;g.fillStyle=`rgba(${58+rnd()*26},${80+rnd()*26},34,${.10+rnd()*.20})`;g.beginPath();g.ellipse(x,y,r,r*.6,0,0,7);g.fill();}
  return canvasTex(c,true,8);}
export function signTex(){ // atlas 4x2 of 256px signs
  const [c,g]=cv(1024,512),cell=(i,f)=>{g.save();g.translate((i%4)*256,(i/4|0)*256);f();g.restore();};
  const dia=()=>{g.save();g.translate(128,128);g.rotate(Math.PI/4);g.fillStyle='#111';g.beginPath();g.roundRect(-86,-86,172,172,14);g.fill();g.fillStyle='#f4b900';g.beginPath();g.roundRect(-81,-81,162,162,11);g.fill();g.restore();};
  const arrow=(p)=>{g.strokeStyle='#111';g.lineWidth=17;g.lineJoin='round';g.beginPath();p.forEach(([x,y],i)=>i?g.lineTo(x,y):g.moveTo(x,y));g.stroke();const[a,b]=p.slice(-2),t=Math.atan2(b[1]-a[1],b[0]-a[0]);g.save();g.translate(b[0],b[1]);g.rotate(t);g.fillStyle='#111';g.beginPath();g.moveTo(26,0);g.lineTo(-8,-23);g.lineTo(-8,23);g.fill();g.restore();};
  cell(0,()=>{dia();arrow([[112,188],[112,120],[138,84],[158,72]]);});cell(1,()=>{dia();arrow([[144,188],[144,120],[118,84],[98,72]]);});
  cell(2,()=>{dia();arrow([[96,186],[96,100],[112,78],[138,78],[156,100],[156,140]]);});cell(3,()=>{dia();arrow([[160,186],[160,100],[144,78],[118,78],[100,100],[100,140]]);});
  cell(4,()=>{g.fillStyle='#e8e8e4';g.fillRect(0,40,256,176);g.fillStyle='#c3131b';for(let i=0;i<3;i++){const x=22+i*76;g.beginPath();g.moveTo(x,58);g.lineTo(x+34,58);g.lineTo(x+66,128);g.lineTo(x+34,198);g.lineTo(x,198);g.lineTo(x+32,128);g.fill();}});
  cell(5,()=>{g.fillStyle='#0d4a8f';g.fillRect(0,40,256,176);g.strokeStyle='#fff';g.lineWidth=5;g.strokeRect(9,49,238,158);g.fillStyle='#fff';g.font='700 44px "Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif';g.textAlign='center';g.fillText('展望台',128,112);g.font='600 30px "Barlow Semi Condensed",Arial';g.fillText('Summit view',128,160);g.fillText('P  200 m',128,194);});
  cell(6,()=>{g.fillStyle='#fff';g.beginPath();g.arc(128,128,96,0,7);g.fill();g.strokeStyle='#c3131b';g.lineWidth=22;g.stroke();g.fillStyle='#12357f';g.font='800 104px Arial';g.textAlign='center';g.fillText('50',128,166);});
  cell(7,()=>{g.fillStyle='#19643a';g.fillRect(0,40,256,176);g.strokeStyle='#fff';g.lineWidth=5;g.strokeRect(9,49,238,158);g.fillStyle='#fff';g.font='700 40px "Noto Sans JP","Hiragino Sans",sans-serif';g.textAlign='center';g.fillText('隧道',128,112);g.font='600 30px Arial';g.fillText('Tunnel 175 m',128,166);});
  return canvasTex(c,false,8);}
export const softDot=()=>{const[c,g]=cv(64,64),q=g.createRadialGradient(32,32,0,32,32,32);q.addColorStop(0,'rgba(255,255,255,1)');q.addColorStop(.4,'rgba(255,255,255,.45)');q.addColorStop(1,'rgba(255,255,255,0)');g.fillStyle=q;g.fillRect(0,0,64,64);return canvasTex(c,false,1);};
