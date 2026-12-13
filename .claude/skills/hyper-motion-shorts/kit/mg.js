// motion-graphics kit: progress bar, burst rings, gauge, flow diagram, graph, icon line-draw, HUD
import { W, H, S, ctx, clamp, prog, lerp, easeOut, easeOutBack, easeInOut, text, panel } from './common.js';
const Y = '#FFD21F';
const inOut = (t, a, b, fi = 0.3, fo = 0.3) => clamp(Math.min(easeOut(prog(t, a, a + fi)), 1 - prog(t, b - fo, b)));
export function progressBar(t, END) { const h = 9 * S; ctx.save(); ctx.fillStyle = 'rgba(255,255,255,0.16)'; ctx.fillRect(0, 0, W, h); ctx.fillStyle = Y; ctx.shadowColor = Y; ctx.shadowBlur = 16 * S; ctx.fillRect(0, 0, W * clamp(t / END), h); ctx.restore(); }
export function burst(t, list) { for (const [a, x, y, col] of list) { const u = (t - a) / 0.7; if (u < 0 || u > 1) continue; const e = easeOut(u);
  ctx.save(); ctx.strokeStyle = col; ctx.globalAlpha = 1 - u; ctx.shadowColor = col; ctx.shadowBlur = 25 * S;
  for (const [r0, lw] of [[1, 10], [0.62, 5]]) { ctx.lineWidth = lw * S * (1 - u * 0.6); ctx.beginPath(); ctx.arc(x, y, (60 + 520 * e) * r0 * S, 0, 7); ctx.stroke(); }
  ctx.lineWidth = 6 * S; ctx.lineCap = 'round'; for (let k = 0; k < 12; k++) { const an = k / 12 * 6.283 + 0.2, r1 = (120 + 420 * e) * S, r2 = r1 + 90 * S * (1 - u); ctx.beginPath(); ctx.moveTo(x + Math.cos(an) * r1, y + Math.sin(an) * r1); ctx.lineTo(x + Math.cos(an) * r2, y + Math.sin(an) * r2); ctx.stroke(); }
  ctx.restore(); } }
// semicircle gauge; val 0..1
export function gauge(t, a, b, x, y, r, val, label, danger = false) { const k = inOut(t, a, b); if (k <= 0) return; const p = easeOutBack(prog(t, a, a + 0.4)); r *= S;
  ctx.save(); ctx.globalAlpha = k; ctx.translate(x, y); ctx.scale(p, p);
  panel(-r * 1.25, -r * 1.2, r * 2.5, r * 1.75, 0.6);
  ctx.lineCap = 'round'; ctx.lineWidth = 22 * S; ctx.strokeStyle = 'rgba(255,255,255,0.15)'; ctx.beginPath(); ctx.arc(0, 0, r, Math.PI, 2 * Math.PI); ctx.stroke();
  const g = ctx.createLinearGradient(-r, 0, r, 0); g.addColorStop(0, '#3ad1ff'); g.addColorStop(0.55, Y); g.addColorStop(1, '#ff4a3a'); ctx.strokeStyle = g; ctx.shadowColor = '#3ad1ff'; ctx.shadowBlur = 18 * S;
  ctx.beginPath(); ctx.arc(0, 0, r, Math.PI, Math.PI + Math.PI * clamp(val, 0.001, 1)); ctx.stroke(); ctx.shadowBlur = 0;
  ctx.lineWidth = 4 * S; ctx.strokeStyle = 'rgba(255,255,255,0.6)'; for (let i = 0; i <= 10; i++) { const an = Math.PI + Math.PI * i / 10; ctx.beginPath(); ctx.moveTo(Math.cos(an) * r * 0.78, Math.sin(an) * r * 0.78); ctx.lineTo(Math.cos(an) * r * (i % 5 ? 0.84 : 0.7), Math.sin(an) * r * (i % 5 ? 0.84 : 0.7)); ctx.stroke(); }
  const an = Math.PI + Math.PI * clamp(val); ctx.strokeStyle = danger ? '#ff4a3a' : '#fff'; ctx.lineWidth = 8 * S; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(an) * r * 0.86, Math.sin(an) * r * 0.86); ctx.stroke();
  ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(0, 0, 14 * S, 0, 7); ctx.fill();
  text(label, 0, r * 0.32, 34 * S, { fill: danger ? '#ff4a3a' : '#fff' }); text(`${Math.round(clamp(val) * 100)}%`, 0, -r * 0.38, 54 * S, { fill: danger ? '#ff4a3a' : Y });
  ctx.restore(); }
// icons (drawn centered, size s)
const IC = {
  pellet(s) { ctx.beginPath(); ctx.roundRect(-s * 0.3, -s * 0.36, s * 0.6, s * 0.72, s * 0.12); ctx.stroke(); ctx.beginPath(); ctx.ellipse(0, -s * 0.24, s * 0.3, s * 0.1, 0, 0, 7); ctx.stroke(); },
  rod(s) { ctx.beginPath(); ctx.roundRect(-s * 0.1, -s * 0.48, s * 0.2, s * 0.96, s * 0.1); ctx.stroke(); for (let i = -3; i <= 3; i++) { ctx.beginPath(); ctx.moveTo(-s * 0.1, i * s * 0.13); ctx.lineTo(s * 0.1, i * s * 0.13); ctx.stroke(); } },
  asm(s) { for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { ctx.beginPath(); ctx.arc((i - 1.5) * s * 0.24, (j - 1.5) * s * 0.24, s * 0.08, 0, 7); ctx.stroke(); } },
  core(s) { for (let i = -3; i <= 3; i++) for (let j = -3; j <= 3; j++) if (i * i + j * j <= 10) { ctx.strokeRect(i * s * 0.13 - s * 0.05, j * s * 0.13 - s * 0.05, s * 0.1, s * 0.1); } },
  atom(s) { ctx.beginPath(); ctx.arc(0, 0, s * 0.09, 0, 7); ctx.fill(); for (let k = 0; k < 3; k++) { ctx.beginPath(); ctx.ellipse(0, 0, s * 0.45, s * 0.16, k * Math.PI / 3, 0, 7); ctx.stroke(); } },
  steam(s, t = 0) { for (let k = -1; k <= 1; k++) { ctx.beginPath(); for (let y = -0.45; y <= 0.45; y += 0.05) { const x = k * 0.25 + 0.07 * Math.sin(y * 14 + t * 8 + k); y === -0.45 ? ctx.moveTo(x * s, y * s) : ctx.lineTo(x * s, y * s); } ctx.stroke(); } },
  turbine(s, t = 0) { ctx.beginPath(); ctx.arc(0, 0, s * 0.45, 0, 7); ctx.stroke(); for (let k = 0; k < 6; k++) { const a = k / 6 * 6.283 + t * 6; ctx.beginPath(); ctx.moveTo(0, 0); ctx.quadraticCurveTo(Math.cos(a + 0.5) * s * 0.3, Math.sin(a + 0.5) * s * 0.3, Math.cos(a) * s * 0.4, Math.sin(a) * s * 0.4); ctx.stroke(); } },
  gen(s) { ctx.beginPath(); ctx.arc(0, 0, s * 0.45, 0, 7); ctx.stroke(); ctx.beginPath(); ctx.moveTo(s * 0.06, -s * 0.32); ctx.lineTo(-s * 0.14, s * 0.04); ctx.lineTo(s * 0.04, s * 0.04); ctx.lineTo(-s * 0.06, s * 0.32); ctx.lineTo(s * 0.16, -s * 0.06); ctx.lineTo(-s * 0.02, -s * 0.06); ctx.closePath(); ctx.fill(); },
  grid(s) { ctx.beginPath(); ctx.moveTo(-s * 0.3, s * 0.45); ctx.lineTo(0, -s * 0.45); ctx.lineTo(s * 0.3, s * 0.45); ctx.moveTo(-s * 0.4, -s * 0.2); ctx.lineTo(s * 0.4, -s * 0.2); ctx.moveTo(-s * 0.3, s * 0.05); ctx.lineTo(s * 0.3, s * 0.05); ctx.moveTo(-s * 0.18, -s * 0.2); ctx.lineTo(s * 0.22, s * 0.45); ctx.moveTo(s * 0.18, -s * 0.2); ctx.lineTo(-s * 0.22, s * 0.45); ctx.stroke(); },
  fire(s) { ctx.beginPath(); ctx.moveTo(0, -s * 0.45); ctx.bezierCurveTo(s * 0.4, -s * 0.05, s * 0.35, s * 0.45, 0, s * 0.45); ctx.bezierCurveTo(-s * 0.35, s * 0.45, -s * 0.4, 0, -s * 0.1, -s * 0.15); ctx.bezierCurveTo(-s * 0.05, s * 0.05, s * 0.05, -s * 0.2, 0, -s * 0.45); ctx.stroke(); },
  drop(s) { ctx.beginPath(); ctx.moveTo(0, -s * 0.45); ctx.bezierCurveTo(s * 0.35, -s * 0.05, s * 0.35, s * 0.42, 0, s * 0.42); ctx.bezierCurveTo(-s * 0.35, s * 0.42, -s * 0.35, -s * 0.05, 0, -s * 0.45); ctx.stroke(); },
};
export function icon(name, x, y, s, col, t = 0, lw = 6) { ctx.save(); ctx.translate(x, y); ctx.strokeStyle = ctx.fillStyle = col; ctx.lineWidth = lw * S; ctx.lineCap = ctx.lineJoin = 'round'; IC[name](s, t); ctx.restore(); }
// flow diagram: steps [{icon,label}], active index (float ok)
export function flow(t, a, b, yf, steps, active, { stagger = 0.12, size = 150 } = {}) { const k = inOut(t, a, b); if (k <= 0) return; const n = steps.length, bs = Math.min(size * S, W * 0.8 / n), gap = (W * 0.92 - n * bs) / (n - 1), x0 = W * 0.04 + bs / 2, y = H * yf;
  ctx.save(); ctx.globalAlpha = k;
  for (let i = 0; i < n - 1; i++) { const p = easeOut(prog(t, a + stagger * (i + 1), a + stagger * (i + 1) + 0.25)); if (p <= 0) continue; const xa = x0 + i * (bs + gap) + bs / 2 + 6 * S, xb = xa + (gap - 12 * S) * p;
    ctx.strokeStyle = i < active ? Y : 'rgba(255,255,255,0.55)'; ctx.lineWidth = 5 * S; ctx.setLineDash([12 * S, 9 * S]); ctx.lineDashOffset = -t * 70 * S; ctx.beginPath(); ctx.moveTo(xa, y); ctx.lineTo(xb, y); ctx.stroke(); ctx.setLineDash([]);
    if (p > 0.95) { ctx.fillStyle = ctx.strokeStyle; ctx.beginPath(); ctx.moveTo(xb + 4 * S, y); ctx.lineTo(xb - 12 * S, y - 10 * S); ctx.lineTo(xb - 12 * S, y + 10 * S); ctx.fill(); } }
  steps.forEach((st, i) => { const p = easeOutBack(prog(t, a + stagger * i, a + stagger * i + 0.35)); if (p <= 0) return; const x = x0 + i * (bs + gap), on = Math.abs(i - active) < 0.5, done = i < active - 0.5;
    ctx.save(); ctx.translate(x, y); const sc = p * (on ? 1.12 + 0.03 * Math.sin(t * 8) : 1); ctx.scale(sc, sc);
    ctx.fillStyle = on ? 'rgba(255,210,31,0.22)' : 'rgba(8,12,18,0.72)'; ctx.strokeStyle = on ? Y : done ? 'rgba(255,210,31,0.7)' : 'rgba(255,255,255,0.4)'; ctx.lineWidth = (on ? 6 : 3) * S; if (on) { ctx.shadowColor = Y; ctx.shadowBlur = 30 * S; }
    ctx.beginPath(); ctx.roundRect(-bs / 2, -bs / 2, bs, bs, 22 * S); ctx.fill(); ctx.stroke(); ctx.shadowBlur = 0;
    icon(st.icon, 0, -bs * 0.08, bs * 0.55, on ? Y : '#fff', t, 5); let fs = Math.min(26 * S, bs * 0.17); ctx.font = `900 ${fs}px MontB`; const tw = ctx.measureText(st.label).width; if (tw > bs * 0.88) fs *= bs * 0.88 / tw; text(st.label, 0, bs * 0.36, fs, { fill: on ? Y : '#fff' }); ctx.restore(); });
  ctx.restore(); }
// growing exponential graph in a panel
export function graph(t, a, b, x, y, w, h, vals, label) { const k = inOut(t, a, b); if (k <= 0) return; w *= S; h *= S; const p = clamp((t - a - 0.2) / (b - a - 0.8));
  ctx.save(); ctx.globalAlpha = k; ctx.translate(x - w / 2, y - h / 2); panel(0, 0, w, h, 0.66); const pad = 40 * S, gw = w - 2 * pad, gh = h - 2 * pad - 30 * S, mx = Math.max(...vals);
  ctx.strokeStyle = 'rgba(255,255,255,0.25)'; ctx.lineWidth = 2 * S; ctx.beginPath(); ctx.moveTo(pad, pad); ctx.lineTo(pad, pad + gh); ctx.lineTo(pad + gw, pad + gh); ctx.stroke();
  const pts = vals.map((v, i) => [pad + gw * i / (vals.length - 1), pad + gh - gh * v / mx]); const m = p * (vals.length - 1), last = Math.floor(m);
  ctx.strokeStyle = Y; ctx.lineWidth = 7 * S; ctx.lineJoin = 'round'; ctx.shadowColor = Y; ctx.shadowBlur = 18 * S; ctx.beginPath(); ctx.moveTo(...pts[0]);
  for (let i = 1; i <= last; i++) ctx.lineTo(...pts[i]); if (last < vals.length - 1) { const f = m - last; ctx.lineTo(lerp(pts[last][0], pts[last + 1][0], f), lerp(pts[last][1], pts[last + 1][1], f)); } ctx.stroke(); ctx.shadowBlur = 0;
  for (let i = 0; i <= last; i++) { ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(...pts[i], 9 * S, 0, 7); ctx.fill(); text(String(vals[i]), pts[i][0], pts[i][1] - 34 * S, 30 * S, { fill: '#fff' }); }
  text(label, w / 2, h - 30 * S, 30 * S, { fill: 'rgba(255,255,255,0.85)' }); ctx.restore(); }
// line-draw a named icon progressively (dash trick)
export function drawIcon(t, a, b, name, x, y, s, col) { const k = inOut(t, a, b, 0.1); if (k <= 0) return; const p = easeInOut(prog(t, a, a + 0.6)), L = 6 * s;
  ctx.save(); ctx.globalAlpha = k; ctx.setLineDash([L * p, L]); ctx.shadowColor = col; ctx.shadowBlur = 25 * S; ctx.translate(x, y); ctx.strokeStyle = col; ctx.fillStyle = 'rgba(0,0,0,0)'; ctx.lineWidth = 10 * S; ctx.lineCap = ctx.lineJoin = 'round'; KETTLE(s, t, p); ctx.restore(); }
function KETTLE(s, t, p) { ctx.beginPath(); ctx.moveTo(-s * 0.42, s * 0.4); ctx.lineTo(s * 0.42, s * 0.4); ctx.bezierCurveTo(s * 0.5, -s * 0.1, s * 0.3, -s * 0.3, 0, -s * 0.3); ctx.bezierCurveTo(-s * 0.3, -s * 0.3, -s * 0.5, -s * 0.1, -s * 0.42, s * 0.4); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(s * 0.38, s * 0.05); ctx.quadraticCurveTo(s * 0.62, -s * 0.02, s * 0.7, -s * 0.28); ctx.stroke(); ctx.beginPath(); ctx.arc(0, -s * 0.36, s * 0.22, Math.PI * 1.05, Math.PI * 1.95); ctx.stroke(); ctx.beginPath(); ctx.moveTo(-s * 0.08, -s * 0.33); ctx.lineTo(s * 0.08, -s * 0.33); ctx.stroke();
  if (p > 0.9) { ctx.setLineDash([]); ctx.lineWidth = 7 * S; for (let k = 0; k < 3; k++) { ctx.globalAlpha *= 0.85; ctx.beginPath(); for (let y = 0; y < 0.5; y += 0.03) { const x = s * (0.74 + k * 0.08) + s * 0.05 * Math.sin(y * 18 - t * 9 + k); const yy = -s * (0.36 + y * 0.9); y === 0 ? ctx.moveTo(x, yy) : ctx.lineTo(x, yy); } ctx.stroke(); } } }
// HUD target reticle (corner brackets + rotating ticks)
export function reticle(t, a, b, x, y, r, col = '#5fd0ff', label = '') { const k = inOut(t, a, b); if (k <= 0) return; const p = easeOutBack(prog(t, a, a + 0.35)); r *= S * lerp(1.6, 1, clamp(p));
  ctx.save(); ctx.globalAlpha = k; ctx.strokeStyle = col; ctx.lineWidth = 5 * S; ctx.shadowColor = col; ctx.shadowBlur = 14 * S; const l = r * 0.35;
  for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { ctx.beginPath(); ctx.moveTo(x + sx * r, y + sy * (r - l)); ctx.lineTo(x + sx * r, y + sy * r); ctx.lineTo(x + sx * (r - l), y + sy * r); ctx.stroke(); }
  ctx.setLineDash([6 * S, 14 * S]); ctx.lineDashOffset = -t * 40 * S; ctx.beginPath(); ctx.arc(x, y, r * 0.82, 0, 7); ctx.stroke(); ctx.setLineDash([]);
  const sy = y - r + 2 * r * ((t * 0.8) % 1); ctx.globalAlpha = k * 0.5; ctx.beginPath(); ctx.moveTo(x - r, sy); ctx.lineTo(x + r, sy); ctx.stroke();
  if (label) { ctx.globalAlpha = k; text(label, x, y + r + 40 * S, 32 * S, { fill: col }); } ctx.restore(); }
// data card with typed lines
export function card(t, a, b, x, y, lines, col = '#5fd0ff') { const k = inOut(t, a, b); if (k <= 0) return; ctx.save(); ctx.globalAlpha = k; ctx.font = `900 ${36 * S}px MontB`; const w = Math.max(...lines.map(l => ctx.measureText(l).width)) + 70 * S, h = lines.length * 54 * S + 40 * S;
  const p = easeOut(prog(t, a, a + 0.3)); panel(x - w / 2, y, w * p, h, 0.7); ctx.fillStyle = col; ctx.fillRect(x - w / 2, y, 8 * S, h * p);
  lines.forEach((l, i) => { const n = Math.floor(l.length * clamp((t - a - 0.25 - i * 0.25) / 0.35)); if (n > 0) text(l.slice(0, n), x - w / 2 + 35 * S, y + 47 * S + i * 54 * S, 36 * S, { fill: i ? '#fff' : col, align: 'left' }); }); ctx.restore(); }
// scale/zoom counter
export function zoomCounter(t, a, b, x, y, maxExp) { const k = inOut(t, a, b, 0.15, 0.2); if (k <= 0) return; const e = Math.round(maxExp * easeInOut(prog(t, a, b - 0.3)));
  ctx.save(); ctx.globalAlpha = k; text('ZOOM', x, y - 52 * S, 34 * S, { fill: '#5fd0ff' }); text(`×${(10 ** e).toLocaleString('en-US')}`, x, y + 10 * S, (e > 9 ? 70 : 84) * S, { fill: '#fff', stroke: '#000', lw: 10 * S }); ctx.restore(); }
// equal energy bars
export function bars(t, a, b, y, rows) { const k = inOut(t, a, b); if (k <= 0) return; ctx.save(); ctx.globalAlpha = k; const w = W * 0.62, x = W / 2 - w / 2;
  panel(x - 30 * S, H * y - 60 * S, w + 60 * S, rows.length * 110 * S + 70 * S, 0.62); text('ENERGY', W / 2, H * y - 22 * S, 32 * S, { fill: Y });
  rows.forEach(([lab, col], i) => { const yy = H * y + 30 * S + i * 110 * S, p = easeOut(prog(t, a + 0.15 + i * 0.12, a + 0.9 + i * 0.12)); text(lab, x, yy, 32 * S, { fill: '#fff', align: 'left' });
    ctx.fillStyle = 'rgba(255,255,255,0.12)'; ctx.fillRect(x, yy + 26 * S, w, 26 * S); ctx.fillStyle = col; ctx.shadowColor = col; ctx.shadowBlur = 16 * S; ctx.fillRect(x, yy + 26 * S, w * p, 26 * S); ctx.shadowBlur = 0; }); ctx.restore(); }
