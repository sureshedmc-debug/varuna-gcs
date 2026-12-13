import { ctx, out, W, H, S } from '../common.js';
import { HY, loadFonts, headline, chapter, stepper, tag, callout, counter, matrix, sweep } from '../hyper.js';
function bg(c1){ const g=ctx.createRadialGradient(W/2,H*.62,10,W/2,H*.62,H*.6); g.addColorStop(0,c1); g.addColorStop(1,'#020304'); ctx.fillStyle=g; ctx.fillRect(0,0,W,H); }
window.renderAt = t => { ctx.clearRect(0,0,W,H);
  if (t<3){ bg('#10301a'); kHook(t); }
  else if (t<6){ bg('#3a2508'); chapter(t,3,6,1,'SILICON'); headline(t,3.1,6,[['GROWN INTO',HY.white],['ONE CRYSTAL',HY.orange]],.2,92,'a single-crystal ingot'); stepper(t,3,6,0); callout(t,3.6,6,W*.5,H*.55,W*.2,H*.5,'MELT','molten silicon'); }
  else if (t<9){ bg('#0b1a10'); chapter(t,6,9,4,'TRANSISTOR'); headline(t,6.1,9,[['ON = 1',HY.lime,110],['OFF = 0',HY.grey,110]],.21,100,'the 1s and 0s'); stepper(t,6,9,3); tag(t,6.5,9,'SOURCE',W*.2,H*.47,HY.orange); tag(t,6.6,9,'GATE',W*.5,H*.42,HY.lime); tag(t,6.7,9,'DRAIN',W*.8,H*.43,HY.orange); }
  else { bg('#15301a'); headline(t,9,12,[['AI =',HY.white,80],['MULTIPLYING',HY.lime,110]],.19,100,'giant grids of numbers'); matrix(t,9.4,12,W/2,H*.52,[[3,1,4,1,5,9,2,6,5],[2,7,1,8,2,8,1,8,2],[18,55,19,51,89,59,57,66,60]]); sweep(t,9.2,.6); }
  return out.toDataURL('image/jpeg',.9); };
function kHook(t){ headline(t,0,3,[['This chip has',HY.white,42]],.07); counter(t,0.2,3,W/2,H*.15,0,208,v=>Math.round(v)+'',170,HY.lime); headline(t,0.5,3,[['BILLION',HY.lime,80],['SWITCHES',HY.white,64]],.22); }
await loadFonts(); window.READY = true;
