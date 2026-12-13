// pro-edit post FX: punch-in zooms, shake, whip transitions, light leaks, film grain, B-roll drawing
import { W, H, S, ctx, out, clamp, prog, easeOut, easeInOut } from './common.js';
const tmp = document.createElement('canvas'); tmp.width = W; tmp.height = H; const tc = tmp.getContext('2d');
function snap() { tc.clearRect(0, 0, W, H); tc.drawImage(out, 0, 0); }
const gc = document.createElement('canvas'); gc.width = gc.height = 256; { const g = gc.getContext('2d'), id = g.createImageData(256, 256); for (let i = 0; i < id.data.length; i += 4) { const v = Math.random() * 255; id.data[i] = id.data[i + 1] = id.data[i + 2] = v; id.data[i + 3] = 255; } g.putImageData(id, 0, 0); }
let gpat = null;
// punch list: [start, amount, end]; snaps in over 0.12s and holds until end
export function punchZ(t, list) { let z = 1; for (const [a, amt, b] of list) if (t >= a && t < b) z *= 1 + amt * easeOut(clamp((t - a) / 0.12)); return z; }
// shake list: [start, amp(px@1080), dur]
export function shakeXY(t, list) { let x = 0, y = 0; for (const [a, amp, d] of list) { const u = (t - a) / d; if (u >= 0 && u < 1) { const k = amp * S * (1 - u) ** 2; x += k * Math.sin(t * 91.7) ; y += k * Math.sin(t * 73.3 + 1.3); } } return [x, y]; }
export function transform(z, dx = 0, dy = 0) {
  if (Math.abs(z - 1) < 1e-4 && !dx && !dy) return; snap();
  ctx.save(); ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H); ctx.translate(W / 2 + dx, H / 2 + dy); ctx.scale(z, z); ctx.translate(-W / 2, -H / 2); ctx.drawImage(tmp, 0, 0); ctx.restore();
}
// vertical whip-pan with motion blur around each cut
export function whip(t, cuts, d = 0.14) {
  for (const c of cuts) { const x = (t - c) / d; if (x <= -1 || x >= 1) continue;
    const e = (1 - Math.abs(x)) ** 2, off = (x < 0 ? -1 : 1) * e * H * 0.28, bl = e * H * 0.09, n = 9; snap();
    ctx.save(); ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H); ctx.globalCompositeOperation = 'lighter'; ctx.globalAlpha = 1 / n;
    for (let i = 0; i < n; i++) { const y = -off + (i / (n - 1) - 0.5) * bl; ctx.drawImage(tmp, 0, y); ctx.drawImage(tmp, 0, y + (off > 0 ? -H : H)); }
    ctx.restore(); return; }
}
export function leak(t, list, d = 0.5) {
  for (const [c, hue] of list) { const u = (t - c) / d; if (u < -0.3 || u > 1) continue; const a = u < 0 ? (u + 0.3) / 0.3 : (1 - u) ** 1.5;
    ctx.save(); ctx.globalCompositeOperation = 'screen'; const x = W * (0.15 + 0.7 * clamp(u + 0.3)), g = ctx.createRadialGradient(x, H * 0.25, 0, x, H * 0.25, H * 0.7);
    g.addColorStop(0, `hsla(${hue},100%,60%,${0.75 * a})`); g.addColorStop(0.5, `hsla(${hue + 10},100%,45%,${0.3 * a})`); g.addColorStop(1, 'rgba(0,0,0,0)'); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); ctx.restore(); }
}
export function grain(t, a = 0.05) {
  if (!gpat) gpat = ctx.createPattern(gc, 'repeat'); const f = Math.floor(t * 30);
  ctx.save(); ctx.globalAlpha = a; ctx.globalCompositeOperation = 'overlay'; ctx.translate((f * 97) % 256, (f * 53) % 256); ctx.scale(2 * S, 2 * S); ctx.fillStyle = gpat; ctx.fillRect(-256, -256, W / S, H / S); ctx.restore();
}
// B-roll: timeline entries {t0,t1,name,n,src,speed,z0,z1,fx,fy,freeze:[a,b]}
const IMG = new Image(); let cur = '';
export function brollAt(t, list) { const e = list.find(e => t >= e.t0 && t < e.t1); if (!e) return null;
  let tt = t; if (e.freeze) tt = Math.min(t, e.freeze[0]) + Math.max(0, t - e.freeze[1]);
  const idx = Math.min(e.n - 1, Math.max(0, Math.floor(((e.src || 0) + (tt - e.t0) * (e.speed || 1)) * 30)));
  return { e, idx, u: (t - e.t0) / (e.t1 - e.t0), frozen: e.freeze && t >= e.freeze[0] && t < e.freeze[1] }; }
export async function loadB(b) { const src = `br/${b.e.name}/f_${String(b.idx + 1).padStart(4, '0')}.jpg`; if (src === cur) return; await new Promise(r => { IMG.onload = r; IMG.onerror = r; IMG.src = src; }); cur = src; }
export function drawB(b) { const e = b.e, z = e.z0 + (e.z1 - e.z0) * easeInOut(clamp(b.u)); const iw = IMG.naturalWidth || 1080, ih = IMG.naturalHeight || 1920;
  const sc = Math.max(W / iw, H / ih) * z, dw = iw * sc, dh = ih * sc; const x = W / 2 - dw * e.fx + (dw - W) * 0 , y = H / 2 - dh * e.fy;
  ctx.save(); ctx.imageSmoothingQuality = 'high'; ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H);
  ctx.drawImage(IMG, clamp(x, W - dw, 0), clamp(y, H - dh, 0), dw, dh); if (b.frozen) { ctx.globalCompositeOperation = 'saturation'; ctx.fillStyle = 'hsl(0,0%,50%)'; ctx.globalAlpha = 0.85; ctx.fillRect(0, 0, W, H); } ctx.restore(); }
