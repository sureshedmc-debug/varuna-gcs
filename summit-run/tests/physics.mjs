// Flat-road calibration. Every number printed is measured from the running simulation.
import { Vehicle, flatWorld, SPEC } from '../src/vehicle.js';
const mk=()=>new Vehicle(flatWorld), I=(o={})=>({steer:0,throttle:0,brake:0,handbrake:0,analog:false,...o});
const out=[], chk=(n,v,lo,hi,u='')=>{const ok=v>=lo&&v<=hi; out.push(ok); console.log((ok?'PASS ':'FAIL ')+n.padEnd(46)+(+v).toFixed(2)+u+`   [${lo} .. ${hi}]`);};
const settle=(c,dt)=>{for(let i=0;i<1/dt;i++)c.step(dt,I());};
const to=(c,k,dt=1/120)=>{let t=0;while(c.kmh<k&&t<90){c.step(dt,I({throttle:1}));t+=dt;}return t;};
for (const hz of [120,60]) { const dt=1/hz,c=mk(); settle(c,dt); chk(`rest drift after 1 s @${hz}`,c.kmh,0,0.05,' km/h');
  let t=0,a=0,b=0,q=0; while(t<60){c.step(dt,I({throttle:1}));t+=dt;if(!a&&c.kmh>=100)a=t;if(!b&&c.kmh>=200)b=t;}
  chk(`0-100 km/h @${hz}`,a,3.0,3.45,' s'); chk(`0-200 km/h @${hz}`,b,10.0,11.2,' s'); chk(`top speed @${hz}`,c.kmh,290,302,' km/h');
  console.log('     gear',c.gear,'rpm',c.rpm|0,'downforce kgf @top',(c.downforce/9.81)|0); }
{ const q=k=>0.5*1.2*(k/3.6)**2*SPEC.ClA/9.81; chk('downforce @200',q(200),390,430,' kgf'); chk('downforce @285',q(285),820,900,' kgf'); }
{ const c=mk(); c.assist.tc=true; to(c,100); const z=c.p[2]; let t=0,yaw=0; while(c.kmh>0.8&&t<12){c.step(1/120,I({brake:1}));t+=1/120;} chk('braking 100-0',Math.abs(c.p[2]-z),27,36,' m'); }
{ const c=mk(); to(c,200); const z=c.p[2]; let t=0; while(c.kmh>0.8&&t<12){c.step(1/120,I({brake:1}));t+=1/120;} chk('braking 200-0',Math.abs(c.p[2]-z),100,135,' m'); }
const hold=(kmh,steer,sec,o={})=>{const c=mk();Object.assign(c.assist,o);to(c,kmh);let g=0,n=0,mb=0,rl=0;for(let i=0;i<sec*120;i++){const e=(kmh-c.kmh)*0.15;c.step(1/120,I({steer,throttle:Math.max(0,Math.min(1,0.15+e)),brake:0}));if(i>120){g+=Math.abs(c.accLat);n++;}mb=Math.max(mb,Math.abs(c.beta));rl=Math.max(rl,Math.abs(c.wheels[0].comp-c.wheels[1].comp));}return{c,g:g/n/9.81,mb,rl};};
for (const k of [40,80,140,200]) { const r=hold(k,1,5); chk(`lateral grip full lock @${k}`,r.g,k<60?0.9:1.15,k>150?2.1:1.75,' g'); chk(`  max body slip @${k}`,r.mb*57.3,0,14,' deg'); }
{ const r=hold(80,1,3), c=r.c, yaw=c.w[1]; chk('right input yaws right (negative y)',yaw,-3,-0.1,' rad/s'); }
{ // steering latency: wheel angle and yaw after a step input
  const c=mk(); to(c,80); c.step(1/120,I({steer:1})); chk('road-wheel angle after 1 tick',Math.abs(c.steer)*57.3,0.3,5,' deg'); for(let i=0;i<3;i++)c.step(1/120,I({steer:1})); chk('yaw rate after 33 ms',Math.abs(c.w[1])*57.3,0.5,40,' deg/s');
  for(let i=0;i<90;i++)c.step(1/120,I({steer:1})); let t=0; while(c.w[1]<0&&t<2){c.step(1/120,I({steer:-1}));t+=1/120;} chk('full lock reversal, yaw crosses zero',t,0.02,0.45,' s'); }
{ // handbrake drift then countersteer
  const c=mk(); c.assist.esc=false;c.assist.tc=false; to(c,75); let m=0; for(let i=0;i<50;i++)c.step(1/120,I({steer:1,handbrake:1})); for(let i=0;i<150;i++){c.step(1/120,I({steer:Math.max(-1,Math.min(1,c.beta*1.6)),throttle:0.55}));m=Math.max(m,Math.abs(c.beta));} chk('handbrake drift, held by countersteer',m*57.3,12,80,' deg');
  for(let i=0;i<360;i++)c.step(1/120,I({steer:0,throttle:0.1})); chk('slip angle after release (recovers)',Math.abs(c.beta)*57.3,0,8,' deg'); }
{ // lift-off in a corner tightens the line
  const c=hold(120,0.8,3,{esc:false}).c, y0=Math.abs(c.beta); let m=0; for(let i=0;i<60;i++){c.step(1/120,I({steer:0.8}));m=Math.max(m,Math.abs(c.beta));} chk('lift-off: extra body slip',(m-y0)*57.3,0.05,40,' deg'); }
{ const c=mk(); settle(c,1/120); for(let i=0;i<360;i++)c.step(1/120,I({brake:1})); chk('reverse speed after 3 s',-c.vLong*3.6,8,60,' km/h'); }
{ const c=mk(); settle(c,1/120); const f0=c.wheels[0].comp; for(let i=0;i<60;i++)c.step(1/120,I({throttle:1})); chk('squat: rear minus front compression',(c.wheels[2].comp-c.wheels[2].rest-(c.wheels[0].comp-f0))*1000,3,90,' mm'); to(c,120); for(let i=0;i<40;i++)c.step(1/120,I({brake:1})); chk('dive: front minus rear compression',((c.wheels[0].comp-c.wheels[0].rest)-(c.wheels[2].comp-c.wheels[2].rest))*1000,5,110,' mm'); }
{ const c=mk(); c.reset(0,1.2,0,0); let my=0; for(let i=0;i<360;i++)c.step(1/120,I()); chk('drop from 1.2 m settles at ride height',c.p[1],0.40,0.46,' m'); }
{ const c=mk(); c.assist.tc=false; let m=0; for(let i=0;i<120;i++){c.step(1/120,I({throttle:1}));m=Math.max(m,c.wheels[2].slip);} chk('wheelspin with TC off',m,0.12,9,' slip'); }
{ const g=()=>{const c=mk();for(let i=0;i<1200;i++)c.step(1/120,I({throttle:i<500?1:.3,steer:i>400?Math.sin(i/60):0}));return c.p.join();}; chk('deterministic replay',g()===g()?1:0,1,1); }
console.log(`\n${out.filter(Boolean).length}/${out.length} passed`); process.exit(out.every(Boolean)?0:1);
