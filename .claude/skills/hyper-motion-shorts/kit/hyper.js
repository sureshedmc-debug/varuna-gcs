// hyper.js — "Hyper Motion" overlay kit (dark + neon, chapter HUD, kinetic two-tone headlines)
// Use on the 2D overlay ctx after render3D. All sizes are in 1080-wide units (× S).
import { ctx, W, H, S, clamp, prog, easeOutBack, easeOut } from './common.js';

export const HY = { lime: '#8CFF3A', orange: '#FFB23A', cyan: '#6FF0FF', violet: '#B58CFF', red: '#FF5A4E', grey: '#9AA0A6', white: '#FFFFFF', ink: '#05070A' };
const HEAD = 'Montserrat', MONO = 'JBMono';

export async function loadFonts() {
  const f = [new FontFace(HEAD, 'url(../fonts/Montserrat.ttf)', { weight: '100 900' }), new FontFace(MONO, 'url(../fonts/JetBrainsMono-Bold.ttf)', { weight: '700' })];
  for (const x of f) { await x.load(); document.fonts.add(x); }
}
const env = (t, a, b, i = 0.25, o = 0.25) => prog(t, a, a + i) * (1 - prog(t, b - o, b));
function rr(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }

// Kinetic text: pop-in (scale overshoot + blur-in + rise), soft neon glow, fade-up exit.
export function kText(t, a, b, str, x, y, size, col = HY.white, { weight = 900, glow = 0.6, delay = 0, align = 'center', font = HEAD, maxW = 960 } = {}) {
  const s0 = a + delay, k = prog(t, s0, s0 + 0.28), ex = prog(t, b - 0.22, b); if (k <= 0 || ex >= 1) return 0;
  ctx.save(); ctx.font = `${weight} ${size * S}px ${font}`; let fs = size * S; const mw = ctx.measureText(str).width;
  if (mw > maxW * S) { fs *= maxW * S / mw; ctx.font = `${weight} ${fs}px ${font}`; }
  const sc = 1.35 - 0.35 * easeOutBack(k), dy = (1 - easeOut(k)) * 40 * S - ex * 30 * S;
  ctx.globalAlpha = k * (1 - ex); ctx.translate(x, y + dy); ctx.scale(sc, sc); ctx.filter = `blur(${(1 - k) * 8 * S}px)`;
  ctx.textAlign = align; ctx.textBaseline = 'middle';
  ctx.shadowColor = 'rgba(0,0,0,0.85)'; ctx.shadowBlur = 18 * S; ctx.fillStyle = col; ctx.fillText(str, 0, 0);
  if (glow > 0 && col !== HY.white) { ctx.shadowColor = col; ctx.shadowBlur = 34 * S * glow; ctx.globalAlpha *= 0.55; ctx.fillText(str, 0, 0); }
  ctx.restore(); return fs;
}

// Two-tone stacked headline. lines = [['GROWN INTO', '#fff'], ['ONE CRYSTAL', HY.orange]]; 2nd+ lines stagger 0.12s.
export function headline(t, a, b, lines, y = 0.215, size = 92, sub = null) {
  let yy = H * y;
  lines.forEach(([s, c, sz], i) => { const z = (sz || size); kText(t, a, b, s, W / 2, yy, z, c, { delay: i * 0.12 }); yy += z * S * 1.02; });
  if (sub) kText(t, a, b, sub, W / 2, yy + 8 * S, 40, '#E9EEF2', { weight: 600, delay: 0.3, glow: 0 });
}

// Chapter pill "01 · SILICON" + HUD corner brackets that draw in.
export function chapter(t, a, b, num, name, y = 0.165, col = HY.lime) {
  const k = env(t, a, b, 0.35); if (k <= 0) return; const str = `${String(num).padStart(2, '0')} · ${name}`;
  ctx.save(); ctx.globalAlpha = k; ctx.font = `700 ${30 * S}px ${MONO}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.letterSpacing = `${4 * S}px`; const w = ctx.measureText(str).width + 46 * S, h = 52 * S, cy = H * y;
  rr(W / 2 - w / 2, cy - h / 2, w, h, h / 2); ctx.fillStyle = 'rgba(5,7,10,0.65)'; ctx.fill(); ctx.lineWidth = 3 * S; ctx.strokeStyle = col; ctx.shadowColor = col; ctx.shadowBlur = 12 * S; ctx.stroke();
  ctx.shadowBlur = 0; ctx.fillStyle = col; ctx.fillText(str, W / 2, cy + 2 * S);
  const L = 56 * S * easeOut(prog(t, a, a + 0.45)), bx = W * 0.11, by = cy - 20 * S, bw = W * 0.78; ctx.lineWidth = 4 * S;
  ctx.beginPath(); ctx.moveTo(bx, by + L); ctx.lineTo(bx, by); ctx.lineTo(bx + L, by); ctx.moveTo(bx + bw - L, by); ctx.lineTo(bx + bw, by); ctx.lineTo(bx + bw, by + L); ctx.stroke(); ctx.restore();
}

// Progress stepper: n dots, glowing line fills to step i (+u within step).
export function stepper(t, a, b, i, n = 5, u = 1, y = 0.63, col = HY.lime) {
  const k = env(t, a, b, 0.3); if (k <= 0) return; const x0 = W * 0.18, x1 = W * 0.82, dx = (x1 - x0) / (n - 1), cy = H * y;
  ctx.save(); ctx.globalAlpha = k; ctx.lineWidth = 3 * S; ctx.strokeStyle = 'rgba(255,255,255,0.25)'; ctx.beginPath(); ctx.moveTo(x0, cy); ctx.lineTo(x1, cy); ctx.stroke();
  const fill = x0 + dx * i * easeOut(prog(t, a, a + 0.5));
  ctx.strokeStyle = col; ctx.lineWidth = 6 * S; ctx.shadowColor = col; ctx.shadowBlur = 16 * S; ctx.beginPath(); ctx.moveTo(x0, cy); ctx.lineTo(Math.max(x0, fill), cy); ctx.stroke();
  for (let q = 0; q < n; q++) { const on = q <= i && x0 + dx * q <= fill + 1; ctx.beginPath(); ctx.arc(x0 + dx * q, cy, (on ? 11 : 9) * S, 0, 7);
    ctx.fillStyle = on ? col : '#0b0d10'; ctx.shadowBlur = on ? 20 * S : 0; ctx.fill(); ctx.lineWidth = 3 * S; ctx.strokeStyle = on ? col : 'rgba(255,255,255,0.55)'; ctx.stroke(); }
  ctx.restore();
}

// Outlined label box (SOURCE / GATE / DRAIN style), pops in.
export function tag(t, a, b, str, x, y, col = HY.lime, size = 38) {
  const k = env(t, a, b, 0.25); if (k <= 0) return; const sc = 0.6 + 0.4 * easeOutBack(prog(t, a, a + 0.3));
  ctx.save(); ctx.globalAlpha = k; ctx.translate(x, y); ctx.scale(sc, sc); ctx.font = `800 ${size * S}px ${HEAD}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  const w = ctx.measureText(str).width + 30 * S, h = size * 1.35 * S; rr(-w / 2, -h / 2, w, h, 8 * S); ctx.fillStyle = 'rgba(8,10,8,0.82)'; ctx.fill();
  ctx.lineWidth = 3 * S; ctx.strokeStyle = col; ctx.stroke(); ctx.fillStyle = col; ctx.fillText(str, 0, 2 * S); ctx.restore();
}

// Mono callout: target ring at (tx,ty), leader line, chip "MELT · molten silicon" at (x,y).
export function callout(t, a, b, tx, ty, x, y, key, val = '', col = HY.orange) {
  const k = env(t, a, b, 0.3); if (k <= 0) return; const d = easeOut(prog(t, a, a + 0.4));
  ctx.save(); ctx.globalAlpha = k; ctx.strokeStyle = col; ctx.lineWidth = 2.5 * S;
  ctx.beginPath(); ctx.arc(tx, ty, (10 + 8 * Math.sin(t * 6)) * S * d, 0, 7); ctx.stroke(); ctx.beginPath(); ctx.arc(tx, ty, 4 * S, 0, 7); ctx.fillStyle = col; ctx.fill();
  ctx.beginPath(); ctx.moveTo(tx, ty); ctx.lineTo(tx + (x - tx) * d, ty + (y - ty) * d); ctx.stroke();
  if (d > 0.6) { ctx.font = `700 ${24 * S}px ${MONO}`; ctx.textBaseline = 'middle'; const s1 = key, s2 = val ? `  ·  ${val}` : '';
    const w1 = ctx.measureText(s1).width, w2 = ctx.measureText(s2).width, w = w1 + w2 + 24 * S, h = 40 * S, left = Math.min(W - w - 24 * S, Math.max(24 * S, x < tx ? x - w : x));
    rr(left, y - h / 2, w, h, 6 * S); ctx.fillStyle = 'rgba(5,7,10,0.85)'; ctx.fill(); ctx.strokeStyle = 'rgba(255,255,255,0.25)'; ctx.stroke();
    ctx.fillStyle = col; ctx.fillText(s1, left + 12 * S, y + 1 * S); ctx.fillStyle = '#DDE3E8'; ctx.fillText(s2, left + 12 * S + w1, y + 1 * S); }
  ctx.restore();
}

// Rolling number counter, e.g. counter(t,0,3,W/2,H*.12,0,208,v=>v+'',150,HY.lime)
export function counter(t, a, b, x, y, from, to, fmt = v => Math.round(v).toLocaleString('en-US'), size = 150, col = HY.lime, dur = 1.2) {
  const u = easeOut(prog(t, a, a + dur)); kText(t, a, b, fmt(from + (to - from) * u), x, y, size, col);
}

// Number-grid panels "A × B = C" revealed cell by cell (matrix multiply beat).
export function matrix(t, a, b, x, y, mats, col = HY.lime) {
  const k = env(t, a, b, 0.3); if (k <= 0) return; const cs = 46 * S; let xx = x - (mats.length * 3 * cs + (mats.length - 1) * 60 * S) / 2;
  ctx.save(); ctx.globalAlpha = k; ctx.font = `700 ${28 * S}px ${MONO}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  mats.forEach((m, mi) => { const st = a + mi * 0.35; rr(xx - 8 * S, y - 8 * S, 3 * cs + 16 * S, 3 * cs + 16 * S, 8 * S); ctx.fillStyle = 'rgba(5,10,5,0.8)'; ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 2 * S; ctx.stroke();
    m.forEach((v, q) => { if (t < st + q * 0.04) return; ctx.fillStyle = '#E8FFE0'; ctx.fillText(v, xx + (q % 3 + 0.5) * cs, y + (Math.floor(q / 3) + 0.5) * cs); });
    if (mi < mats.length - 1) { ctx.fillStyle = col; ctx.font = `900 ${44 * S}px ${HEAD}`; ctx.fillText(mi === mats.length - 2 ? '=' : '×', xx + 3 * cs + 30 * S, y + 1.5 * cs); ctx.font = `700 ${28 * S}px ${MONO}`; }
    xx += 3 * cs + 60 * S; });
  ctx.restore();
}

// Full-frame neon scan sweep (light passes over the frame on a beat).
export function sweep(t, a, d = 0.5, col = 'rgba(140,255,58,0.35)') {
  const u = prog(t, a, a + d); if (u <= 0 || u >= 1) return; const y = H * (1.2 - 1.4 * easeOut(u));
  const g = ctx.createLinearGradient(0, y - 160 * S, 0, y + 160 * S); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(0.5, col); g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.save(); ctx.globalCompositeOperation = 'lighter'; ctx.fillStyle = g; ctx.fillRect(0, y - 160 * S, W, 320 * S); ctx.restore();
}

// Chromatic-split "glitch" on hard cuts (call after everything else; d in s).
export function glitch(t, cuts, d = 0.12) {
  const c = cuts.find(c => t >= c && t < c + d); if (c === undefined) return; const u = 1 - (t - c) / d, off = 14 * S * u;
  ctx.save(); ctx.globalAlpha = 0.35 * u; ctx.globalCompositeOperation = 'lighter';
  ctx.filter = 'sepia(1) hue-rotate(-50deg) saturate(6)'; ctx.drawImage(ctx.canvas, off, 0); ctx.filter = 'sepia(1) hue-rotate(160deg) saturate(6)'; ctx.drawImage(ctx.canvas, -off, 0); ctx.restore();
}
