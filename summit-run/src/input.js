// Keyboard, touch, tilt and gamepad. State is sampled once per frame; nothing is queued, so releases act immediately.
const clamp=(v,a,b)=>v<a?a:v>b?b:v;
const KEY={KeyW:'up',ArrowUp:'up',KeyS:'down',ArrowDown:'down',KeyA:'left',ArrowLeft:'left',KeyD:'right',ArrowRight:'right',Space:'hand',KeyB:'back'};
const ACT={KeyC:'camera',KeyR:'recover',KeyF:'drs',KeyM:'trans',KeyQ:'shiftDown',KeyE:'shiftUp',KeyL:'lights',KeyP:'photo',Escape:'pause',Enter:'enter',F3:'diag'};
const PAD={3:'camera',2:'recover',1:'drs',4:'shiftDown',5:'shiftUp',9:'pause',8:'lights',12:'photo',13:'trans'};
export class Input{
  constructor(set,onAction){this.set=set;this.act=onAction;this.keys=new Set();this.touch={steer:0,thr:0,brk:0,hand:0,on:false};this.tilt=null;this.pad=[];this.source='keyboard';this.state={steer:0,throttle:0,brake:0,handbrake:0,analog:false,back:false};this.enabled=true;
    addEventListener('keydown',e=>{if(e.target.matches&&e.target.matches('input,select,textarea'))return;const k=KEY[e.code],a=ACT[e.code];if(k){this.keys.add(k);this.source='keyboard';if(this.enabled)e.preventDefault();}if(a&&!e.repeat){if(a==='enter'){if(!this.enabled)return;}else e.preventDefault();this.act(a);}});
    addEventListener('keyup',e=>{const k=KEY[e.code];if(k)this.keys.delete(k);});
    const clr=()=>this.clear();addEventListener('blur',clr);document.addEventListener('visibilitychange',()=>{if(document.hidden)clr();});addEventListener('pagehide',clr);
  }
  clear(){this.keys.clear();Object.assign(this.touch,{steer:0,thr:0,brk:0,hand:0});for(const f of this.resets||[])f();}
  /** Each control owns its pointer, so any number of fingers work together. */
  bindTouch(root){this.resets=[];const q=s=>root.querySelector(s),S=q('.t-steer'),knob=q('.t-knob');let id=null,x0=0;
    const end=()=>{id=null;this.touch.steer=0;knob.style.transform='';S.classList.remove('on');};this.resets.push(end);
    S.addEventListener('pointerdown',e=>{if(id!==null)return;id=e.pointerId;x0=e.clientX;try{S.setPointerCapture(id);}catch{}S.classList.add('on');this.source='touch';e.preventDefault();});
    S.addEventListener('pointermove',e=>{if(e.pointerId!==id)return;const r=78/this.set.sens,d=clamp((e.clientX-x0)/r,-1,1);if(Math.abs(e.clientX-x0)>r)x0=e.clientX-Math.sign(d)*r;this.touch.steer=Math.sign(d)*Math.pow(Math.abs(d),1.35);knob.style.transform=`translateX(${d*52}px)`;});
    for(const t of['pointerup','pointercancel','lostpointercapture'])S.addEventListener(t,e=>{if(e.pointerId===id)end();});
    for(const[sel,k]of[['.t-gas','thr'],['.t-brake','brk'],['.t-hand','hand']]){const b=q(sel);let p=null;const off=()=>{p=null;this.touch[k]=0;b.classList.remove('on');};this.resets.push(off);const val=e=>{const r=b.getBoundingClientRect();this.touch[k]=k==='hand'?1:clamp(1.25-(e.clientY-r.top)/r.height*.85,.4,1);};
      b.addEventListener('pointerdown',e=>{if(p!==null)return;p=e.pointerId;try{b.setPointerCapture(p);}catch{}b.classList.add('on');this.source='touch';val(e);e.preventDefault();});b.addEventListener('pointermove',e=>{if(e.pointerId===p)val(e);});for(const t of['pointerup','pointercancel','lostpointercapture'])b.addEventListener(t,e=>{if(e.pointerId===p)off();});}
    root.addEventListener('contextmenu',e=>e.preventDefault());}
  /** Returns true when the device really delivers orientation data. */
  async enableTilt(){try{const c=window.claude&&window.claude.use?await window.claude.use('permissions').catch(()=>null):null;if(c&&c.request)await c.request(['motion']).catch(()=>{});if(typeof DeviceOrientationEvent==='undefined')return false;if(DeviceOrientationEvent.requestPermission&&await DeviceOrientationEvent.requestPermission()!=='granted')return false;}catch{return false;}
    return new Promise(res=>{let ok=false;this._t=e=>{if(e.gamma===null&&e.beta===null)return;if(!ok){ok=true;res(true);}const a=(screen.orientation?screen.orientation.angle:window.orientation||0),r=a===90?e.beta:a===270||a===-90?-e.beta:a===180?-e.gamma:e.gamma;this.tilt=clamp(r/(26/this.set.sens),-1,1);};addEventListener('deviceorientation',this._t);setTimeout(()=>{if(!ok){this.disableTilt();res(false);}},1000);});}
  disableTilt(){if(this._t)removeEventListener('deviceorientation',this._t);this._t=null;this.tilt=null;}
  poll(){const s=this.state,k=this.keys,t=this.touch;let steer=(k.has('right')?1:0)-(k.has('left')?1:0),thr=k.has('up')?1:0,brk=k.has('down')?1:0,hand=k.has('hand')?1:0,an=false;
    if(t.thr||t.brk||t.hand||t.steer){thr=Math.max(thr,t.thr);brk=Math.max(brk,t.brk);hand=Math.max(hand,t.hand);}
    if(t.steer){steer=t.steer;an=true;}else if(this.tilt!==null&&!steer){const a=Math.abs(this.tilt);steer=a<.05?0:Math.sign(this.tilt)*(a-.05)/.95;an=true;}
    let pads=[];try{pads=navigator.getGamepads?navigator.getGamepads():[];}catch{}
    for(const p of pads){if(!p||!p.connected)continue;const dz=.09,x=p.axes[0]||0,a=Math.abs(x),B=i=>p.buttons[i]?p.buttons[i].value||+p.buttons[i].pressed:0;const g=a<dz?0:Math.sign(x)*Math.pow((a-dz)/(1-dz),1.5)*Math.min(1.2,this.set.sens);const T=v=>v<.04?0:(v-.04)/.96;
      if(g||B(7)>.04||B(6)>.04||B(0)){this.source='gamepad';}if(g){steer=clamp(g,-1,1);an=true;}thr=Math.max(thr,T(B(7)));brk=Math.max(brk,T(B(6)));hand=Math.max(hand,B(0)>.5?1:0);s.padBack=B(11)>.5;
      for(const i in PAD){const d=B(i)>.5;if(d&&!this.pad[i])this.act(PAD[i]);this.pad[i]=d;}break;}
    if(!this.enabled){steer=thr=brk=hand=0;}s.steer=steer;s.throttle=thr;s.brake=brk;s.handbrake=hand;s.analog=an;s.back=k.has('back')||!!s.padBack;return s;}
}
