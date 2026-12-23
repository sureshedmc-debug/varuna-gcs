// Online times. Everything here stays hidden while API is empty. Nothing is sent unless the player presses the button.
// claude.ai blocks outside servers, so this can only work on the game's own web address.
import {store,fmt,COURSES} from './modes.js';
const API=globalThis.__EMBER_API||'';
export const online=!!API;
const el=(t,p={},...k)=>{const e=document.createElement(t);Object.assign(e,p);e.append(...k);return e;};
const key=()=>{let k=store.get('key',null);if(!k){k=[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');store.set('key',k);}return k;};
// The free server sleeps when idle and can take about a minute to wake, hence the long limit.
async function call(method,path,body){let r;try{r=await fetch(API+path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body&&JSON.stringify(body),signal:AbortSignal.timeout(80000)});}catch{throw Error('Online times could not be reached. Try again later.');}const j=await r.json().catch(()=>({}));if(!r.ok)throw Error(j.error||'Online times are not available right now.');return j;}
const slow=p=>{const t=setTimeout(()=>{p.textContent='Waking the server. This can take a minute.';},4000);return()=>clearTimeout(t);};
function table(scores,mine){const t=el('table');scores.forEach((s,i)=>t.append(el('tr',{className:i+1===mine?'good':''},el('td',{textContent:`${i+1}  ${s.name}`}),el('td',{textContent:fmt(s.t)}))));return t;}
/** Form on the results sheet. */
export function postForm(b,mode,splits){const box=el('div'),msg=el('p',{textContent:'Your name and time will be visible to everyone.'}),name=el('input',{type:'text',id:'o-name',maxLength:16,autocomplete:'off',spellcheck:false,value:store.get('name','')}),go=el('button',{textContent:'Post my time'});msg.setAttribute('role','status');
  const send=async()=>{if(go.disabled)return;go.disabled=true;msg.textContent='Posting';const stop=slow(msg);try{const r=await call('POST','/scores',{mode,name:name.value,key:key(),splits});store.set('name',name.value.trim());store.set('posted',true);box.replaceChildren(el('p',{textContent:`You are number ${r.rank} online with ${fmt(r.best)}.`}),table(r.scores,r.rank));}catch(e){msg.textContent=e.message;go.disabled=false;}finally{stop();}};
  go.onclick=send;name.onkeydown=e=>{if(e.key==='Enter')send();};box.append(el('label',{className:'opt'},'Your name',name),go,msg);b.append(el('h3',{textContent:'Online top 20'}),box);}
/** Both online tables. */
export function boards(b){for(const m of Object.keys(COURSES)){const p=el('p',{textContent:'Loading'}),d=el('div',{},p),stop=slow(p);b.append(el('h3',{textContent:COURSES[m].name}),d);call('GET','/scores?mode='+m).then(r=>d.replaceChildren(r.scores.length?table(r.scores):el('p',{textContent:'No times yet. Finish a run to post the first one.'}))).catch(e=>{p.textContent=e.message;}).finally(stop);}
  if(store.get('posted',false)){const x=el('button',{textContent:'Remove my online times'});x.style.marginTop='20px';x.onclick=async()=>{x.disabled=true;try{await call('DELETE','/scores',{key:key()});store.del('posted');x.textContent='Your online times are removed';}catch(e){x.textContent=e.message;x.disabled=false;}};b.append(x);}}
