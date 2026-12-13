// How Starlink works on a plane — real footage + hyper-motion graphics (no 3D)
import { ctx, out, W, H, S, clamp, prog, lerp, easeOut, easeInOut, easeOutBack, vignette } from '../common.js';
import { HY, loadFonts, kText, headline, chapter, stepper, tag, callout, counter, sweep, glitch } from '../hyper.js';
import { punchZ, shakeXY, transform, whip, leak, grain, brollAt, loadB, drawB } from '../post.js';
const END = 55.0;
const SEG = [0.35, 5.67, 11.47, 17.04, 21.92, 26.56, 32.0, 37.49, 41.83, 45.63, 48.51, END];
const B = (t0, t1, name, n, z0 = 1.12, z1 = 1.0) => ({ t0, t1, name, n, z0, z1, fx: 0.5, fy: 0.5 });
const BROLL = [B(0, 2.7, 'e01', 84, 1.0, 1.15), B(2.7, 5.67, 'e02', 93, 1.15, 1.0), B(5.67, 11.47, 'e03', 178, 1.0, 1.25), B(11.47, 17.04, 'e04', 172, 1.0, 1.2),
  B(17.04, 18.2, 'e05', 39, 1.2, 1.05), B(18.2, 21.92, 'e06', 114, 1.0, 1.12), B(21.92, 26.56, 'e07', 144, 1.12, 1.0), B(26.56, 32.0, 'e08', 168, 1.0, 1.1),
  B(32.0, 37.49, 'e09', 168, 1.1, 1.0), B(37.49, 41.83, 'e10', 132, 1.15, 1.0), B(41.83, 45.63, 'e11', 117, 1.0, 1.15), B(45.63, 48.51, 'e12', 90, 1.15, 1.0), B(48.51, END, 'e13', 198, 1.0, 1.18)];
const CUTS = [2.7, 5.67, 11.47, 17.04, 18.2, 21.92, 26.56, 32.0, 37.49, 41.83, 45.63, 48.51];
const WHIPS = [5.67, 17.04, 32.0, 41.83], GL = [11.47, 26.56, 45.63];
const PUNCH = [[0.45, 0.07, 2.7], [13.6, 0.08, 17.04], [19.2, 0.06, 21.92], [34.6, 0.09, 35.4], [46.3, 0.08, 48.51], [52.6, 0.06, END]];
const SHAKE = [[17.04, 22, 0.6], [34.6, 14, 0.4], [46.3, 10, 0.4]];
const LEAKS = [[0.05, 30], [21.92, 195], [48.51, 32]];
const NST = 6;

const mono = (s, x, y, size, col, align = 'center', a = 1) => { ctx.save(); ctx.globalAlpha = a; ctx.font = `700 ${size * S}px JBMono`; ctx.textAlign = align; ctx.textBaseline = 'middle'; ctx.shadowColor = 'rgba(0,0,0,.9)'; ctx.shadowBlur = 10 * S; ctx.fillStyle = col; ctx.fillText(s, x, y); ctx.restore(); };
const env = (t, a, b, i = 0.3, o = 0.3) => prog(t, a, a + i) * (1 - prog(t, b - o, b));
function topShade(a = 0.75, h = 0.48) { const g = ctx.createLinearGradient(0, 0, 0, H * h); g.addColorStop(0, `rgba(3,5,8,${a})`); g.addColorStop(1, 'rgba(3,5,8,0)'); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H * h);
  const g2 = ctx.createLinearGradient(0, H, 0, H * 0.72); g2.addColorStop(0, 'rgba(3,5,8,0.55)'); g2.addColorStop(1, 'rgba(3,5,8,0)'); ctx.fillStyle = g2; ctx.fillRect(0, H * 0.72, W, H * 0.28); }
function dim(a) { ctx.fillStyle = `rgba(3,5,8,${a})`; ctx.fillRect(0, 0, W, H); }
function glowLine(x1, y1, x2, y2, col, w = 4, a = 1, dash = null) { ctx.save(); ctx.globalAlpha = a; ctx.strokeStyle = col; ctx.lineCap = 'round'; if (dash) ctx.setLineDash(dash.map(d => d * S));
  ctx.shadowColor = col; ctx.shadowBlur = 22 * S; ctx.lineWidth = w * S; ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  ctx.shadowBlur = 0; ctx.strokeStyle = 'rgba(255,255,255,0.9)'; ctx.lineWidth = w * 0.35 * S; ctx.stroke(); ctx.restore(); }
function dot(x, y, r, col, a = 1) { ctx.save(); ctx.globalAlpha = a; ctx.fillStyle = col; ctx.shadowColor = col; ctx.shadowBlur = r * 4; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(x, y, r * 0.45, 0, 7); ctx.fill(); ctx.restore(); }
// satellite icon: body + two solar wings
function sat(x, y, s, col = HY.lime, a = 1, rot = -0.35) { ctx.save(); ctx.globalAlpha = a; ctx.translate(x, y); ctx.rotate(rot); const u = s * S;
  ctx.shadowColor = col; ctx.shadowBlur = 14 * S; ctx.fillStyle = 'rgba(10,14,20,0.85)'; ctx.strokeStyle = col; ctx.lineWidth = 2.5 * S;
  for (const sx of [-1, 1]) { ctx.beginPath(); ctx.rect(sx > 0 ? 9 * u : -39 * u, -7 * u, 30 * u, 14 * u); ctx.fill(); ctx.stroke(); ctx.beginPath(); for (let k = 1; k < 4; k++) { const xx = (sx > 0 ? 9 : -39) * u + k * 7.5 * u; ctx.moveTo(xx, -7 * u); ctx.lineTo(xx, 7 * u); } ctx.stroke(); }
  ctx.fillStyle = '#dfe6ee'; ctx.fillRect(-7 * u, -9 * u, 14 * u, 18 * u); ctx.restore(); }
// signal pulse travelling along a line (u 0..1)
function pulse(x1, y1, x2, y2, u, col, r = 9) { if (u < 0 || u > 1) return; dot(lerp(x1, x2, u), lerp(y1, y2, u), r * S, col); }
function compareBars(t, a, b, y, rows) { const k = env(t, a, b); if (k <= 0) return; const x = W * 0.14, w = W * 0.72;
  ctx.save(); ctx.globalAlpha = k; ctx.fillStyle = 'rgba(3,5,8,0.72)'; ctx.beginPath(); ctx.roundRect(x - 30 * S, H * y - 45 * S, w + 60 * S, rows.length * 120 * S + 40 * S, 18 * S); ctx.fill(); rows.forEach(([lab, val, frac, col], i) => { const yy = H * y + i * 120 * S, p = easeOut(prog(t, a + 0.2 + i * 0.25, a + 1.0 + i * 0.25));
    mono(lab, x, yy, 30, '#E9EEF2', 'left'); mono(val, x + w, yy, 30, col, 'right');
    ctx.fillStyle = 'rgba(255,255,255,0.14)'; ctx.fillRect(x, yy + 26 * S, w, 30 * S); ctx.fillStyle = col; ctx.shadowColor = col; ctx.shadowBlur = 18 * S; ctx.fillRect(x, yy + 26 * S, w * frac * p, 30 * S); ctx.shadowBlur = 0; });
  ctx.restore(); }
// airliner side silhouette, line-drawn (u = draw progress)
function airliner(cx, cy, s, u, col) { const L = s * S; ctx.save(); ctx.translate(cx, cy); ctx.strokeStyle = col; ctx.lineWidth = 4 * S; ctx.shadowColor = col; ctx.shadowBlur = 16 * S; ctx.lineJoin = 'round';
  const P = new Path2D(); P.moveTo(-0.5 * L, 0.02 * L); P.bezierCurveTo(-0.5 * L, -0.05 * L, -0.44 * L, -0.07 * L, -0.38 * L, -0.07 * L); P.lineTo(0.3 * L, -0.07 * L); P.lineTo(0.44 * L, -0.24 * L); P.lineTo(0.5 * L, -0.24 * L); P.lineTo(0.48 * L, -0.04 * L);
  P.lineTo(0.42 * L, 0.03 * L); P.lineTo(-0.36 * L, 0.06 * L); P.bezierCurveTo(-0.45 * L, 0.06 * L, -0.5 * L, 0.05 * L, -0.5 * L, 0.02 * L);
  P.moveTo(-0.08 * L, 0.04 * L); P.lineTo(0.1 * L, 0.2 * L); P.lineTo(0.16 * L, 0.2 * L); P.lineTo(0.06 * L, 0.04 * L); P.moveTo(-0.06 * L, 0.08 * L); P.roundRect(-0.1 * L, 0.07 * L, 0.12 * L, 0.05 * L, 0.025 * L);
  ctx.setLineDash([3000 * S]); ctx.lineDashOffset = 3000 * S * (1 - u); ctx.stroke(P); ctx.setLineDash([]);
  ctx.fillStyle = 'rgba(140,255,58,0.06)'; ctx.globalAlpha = u; ctx.fill(P); ctx.restore(); }

// ---------- scenes ----------
function sceneHook(t) { topShade(0.7, 0.5);
  kText(t, 0.1, 2.7, 'THIS PLANE IS AT', W / 2, H * 0.135, 44, HY.white, { weight: 700 });
  counter(t, 0.2, 2.7, W / 2, H * 0.205, 0, 35000, v => Math.round(v / 100) * 100 >= 35000 ? '35,000 FT' : Math.round(v / 100 * 100).toLocaleString('en-US') + ' FT', 150, HY.lime, 1.1);
  kText(t, 1.2, 2.7, '…and streaming video', W / 2, H * 0.28, 48, HY.white, { weight: 700, glow: 0 });
  
  if (t >= 2.7) { headline(t, 2.75, 5.67, [['FASTER THAN', HY.white], ['HOME WI-FI', HY.lime]], 0.17, 96);
    [['4K STREAM', 0.26, 0.5, HY.lime, 3.2], ['VIDEO CALL', 0.72, 0.58, HY.lime, 3.5]].forEach(([s, x, y, c, a]) => tag(t, a, 5.67, s, W * x, H * y, c, 34));
    wifi(t, 2.9, 5.67, W * 0.5, H * 0.4); } }
function wifi(t, a, b, x, y) { const k = env(t, a, b); if (k <= 0) return; ctx.save(); ctx.globalAlpha = k; ctx.lineCap = 'round'; for (let i = 0; i < 3; i++) { const on = ((t - a) * 3 % 3) > i - 0.2;
  ctx.strokeStyle = on ? HY.lime : 'rgba(255,255,255,.3)'; ctx.shadowColor = HY.lime; ctx.shadowBlur = on ? 18 * S : 0; ctx.lineWidth = 9 * S; ctx.beginPath(); ctx.arc(x, y + 30 * S, (26 + i * 26) * S, -Math.PI * 0.75, -Math.PI * 0.25); ctx.stroke(); }
  dot(x, y + 30 * S, 7 * S, HY.lime); ctx.restore(); }

function sceneGEO(t) { const a = SEG[1], b = SEG[2]; topShade(0.7, 0.45); chapter(t, a, b, 1, 'ORBIT');
  headline(t, a + 0.1, b, [['OLD PLANE WI-FI', HY.white, 78], ['35,786 KM AWAY', HY.orange]], 0.215, 92, 'satellites parked far out in space');
  const ex = W * 0.5, ey = H * 0.56, sx = W * 0.5, sy = H * 0.36, d = easeOut(prog(t, a + 0.6, a + 1.4));
  glowLine(ex, ey - 120 * S, ex, lerp(ey - 120 * S, sy + 40 * S, d), HY.orange, 3, 0.8, [10, 12]); if (d > 0.9) sat(sx, sy, 2.2, HY.orange, 1, 0);
  const cyc = 2.4, u = ((t - a - 1.4) % cyc) / cyc; if (t > a + 1.4) { pulse(ex, ey - 120 * S, sx, sy + 40 * S, u * 2, HY.orange); pulse(sx, sy + 40 * S, ex, ey - 120 * S, u * 2 - 1, HY.orange); }
  callout(t, a + 1.0, b, ex + 4 * S, lerp(ey - 120 * S, sy + 40 * S, 0.5), W * 0.78, H * 0.48, 'DIST', '35,786 km', HY.orange);
  const ms = Math.round(600 * easeOut(prog(t, a + 1.6, a + 3.6)));
  if (t > a + 1.6) { kText(t, a + 1.6, b, `${ms}+ MS`, W / 2, H * 0.75, 110, HY.grey); mono('DELAY PER ROUND TRIP', W / 2, H * 0.8, 28, '#E9EEF2', 'center', env(t, a + 1.8, b)); } }

function sceneLEO(t) { const a = SEG[2], b = SEG[3]; topShade(0.75, 0.48); chapter(t, a, b, 1, 'ORBIT');
  headline(t, a + 0.1, b, [['STARLINK FLIES', HY.white, 80], ['550 KM UP', HY.lime, 120]], 0.215);
  
  if (t > a + 2.1) { kText(t, a + 2.1, b, '65×', W / 2, H * 0.42, 220, HY.lime); kText(t, a + 2.3, b, 'CLOSER', W / 2, H * 0.505, 64, HY.white); }
   sweep(t, a + 2.1, 0.6); }

const SWARM = Array.from({ length: 90 }, (_, i) => ({ lane: i % 6, ph: (i * 0.137) % 1 }));
function sceneSwarm(t) { const a = SEG[3], b = SEG[4];
  if (t < 18.2) { topShade(0.6, 0.4); return; }
  dim(0.15); // satellite trains across the real night sky
  const k = env(t, 18.2, b, 0.5); SWARM.forEach(s => { const x = ((s.ph + (t - 18.2) * 0.08 + s.lane * 0.17) % 1.2 - 0.1) * W, y = H * (0.36 + s.lane * 0.075) - x * 0.25;
    dot(x, y, 3.2 * S, '#d8ffd0', k * 0.95); });
  topShade(0.75, 0.42); chapter(t, 18.2, b, 2, 'SWARM');
  counter(t, 18.3, b, W / 2, H * 0.215, 0, 7000, v => Math.round(v).toLocaleString('en-US') + '+', 150, HY.lime, 1.4);
  kText(t, 18.5, b, 'SATELLITES', W / 2, H * 0.29, 64, HY.white);
  const hx = W * (0.25 + (t - 18.2) * 0.07), hy = H * 0.5 - hx * 0.25; sat(hx, hy, 1.6, HY.lime, env(t, 18.6, b)); // tracked satellite
  callout(t, 19.0, b, hx, hy, hx + W * 0.22, hy + H * 0.09, 'ORBIT', '95 min', HY.lime);
   }

function sceneAntenna(t) { const a = SEG[4], b = SEG[5]; dim(0.45); topShade(0.75, 0.45); chapter(t, a, b, 3, 'ANTENNA');
  headline(t, a + 0.1, b, [['FLAT ANTENNA', HY.white], ['ON THE ROOF', HY.lime]], 0.215, 96, 'no dish · no moving parts');
  const cx = W * 0.5, cy = H * 0.5, L = 900, u = easeInOut(prog(t, a + 0.3, a + 1.6)); airliner(cx, cy, L, u, HY.lime);
  const rx = cx - 0.02 * L * S, ry = cy - 0.07 * L * S; if (t > a + 1.5) { const p = 0.5 + 0.5 * Math.sin(t * 8), k = easeOutBack(prog(t, a + 1.5, a + 1.9));
    ctx.save(); ctx.fillStyle = HY.lime; ctx.shadowColor = HY.lime; ctx.shadowBlur = (20 + 20 * p) * S; ctx.beginPath(); ctx.ellipse(rx, ry - 4 * S, 70 * S * k, 14 * S * k, 0, Math.PI, 0); ctx.fill(); ctx.restore();
    for (let i = 0; i < 3; i++) { const r = ((t - a) * 0.9 + i / 3) % 1; ctx.save(); ctx.globalAlpha = (1 - r) * 0.8; ctx.strokeStyle = HY.lime; ctx.lineWidth = 3 * S; ctx.beginPath(); ctx.arc(rx, ry - 10 * S, (40 + r * 220) * S, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke(); ctx.restore(); } }
  tag(t, a + 1.9, b, 'PHASED-ARRAY ANTENNA', W * 0.5, H * 0.62, HY.lime, 36);  }

function sceneArray(t) { const a = SEG[5], b = SEG[6]; dim(0.62); topShade(0.75, 0.45); chapter(t, a, b, 3, 'ANTENNA');
  headline(t, a + 0.1, b, [['THE BEAM', HY.white], ['STEERS ITSELF', HY.lime]], 0.215, 96, 'thousands of tiny elements');
  // perspective grid of elements with a travelling phase wave
  const NX = 34, NY = 16, cx = W / 2, cy = H * 0.66, k = env(t, a + 0.2, b, 0.5), steer = Math.sin((t - a) * 0.9) * 0.9; ctx.save(); ctx.globalAlpha = k;
  for (let j = 0; j < NY; j++) { const v = j / (NY - 1), sc = 0.55 + 0.45 * v, y = cy - 120 * S + v * 230 * S; for (let i = 0; i < NX; i++) { const u = i / (NX - 1) - 0.5, x = cx + u * W * 0.95 * sc;
    const ph = Math.sin((t - a) * 9 - u * 14 * steer - v * 2); const lit = 0.25 + 0.75 * Math.max(0, ph); const s = 9 * S * sc;
    ctx.fillStyle = `rgba(${Math.round(90 + 50 * lit)},255,${Math.round(40 + 60 * lit)},${0.18 + 0.75 * lit})`; ctx.shadowColor = HY.lime; ctx.shadowBlur = lit * 10 * S; ctx.fillRect(x - s, y - s * 0.6, s * 2, s * 1.2); } }
  ctx.restore();
  // beam cone toward where the phase gradient points
  if (k > 0.2) { const bx = cx + steer * W * 0.36, by = H * 0.41; ctx.save(); ctx.globalAlpha = k * 0.85; const g = ctx.createLinearGradient(cx, cy - 120 * S, bx, by); g.addColorStop(0, 'rgba(140,255,58,0.55)'); g.addColorStop(1, 'rgba(140,255,58,0)');
    ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(cx - 60 * S, cy - 120 * S); ctx.lineTo(bx - 40 * S, by); ctx.lineTo(bx + 40 * S, by); ctx.lineTo(cx + 60 * S, cy - 120 * S); ctx.fill(); ctx.restore();
    glowLine(cx, cy - 120 * S, bx, by + 30 * S, HY.lime, 3, k); sat(bx, by, 1.6, HY.lime, k); }
   }

function sceneHandoff(t) { const a = SEG[6], b = SEG[7], sw = 34.6; topShade(0.75, 0.45); chapter(t, a, b, 4, 'HANDOFF');
  headline(t, a + 0.1, b, [['HANDOFF', HY.lime, 120], ['IN MILLISECONDS', HY.white, 76]], 0.215);
  const ax = W * (0.95 - (t - a) * 0.17), bx = W * (1.45 - (t - a) * 0.17), sy = H * 0.4, px = W * 0.5, py = H * 0.86;
  sat(ax, sy - (ax - W / 2) * 0.12, 2, HY.cyan, 1); sat(bx, sy - (bx - W / 2) * 0.12, 2, HY.lime, 1);
  
  const on = t < sw ? [ax, sy - (ax - W / 2) * 0.12, HY.cyan] : [bx, sy - (bx - W / 2) * 0.12, HY.lime];
  if (t > a + 0.4) { glowLine(px, py, on[0], on[1] + 20 * S, on[2], 5, 0.9); pulse(px, py, on[0], on[1] + 20 * S, ((t * 1.6) % 1), on[2]); }
  if (t > sw && t < sw + 0.35) { const u = (t - sw) / 0.35; ctx.save(); ctx.globalAlpha = 1 - u; ctx.strokeStyle = '#fff'; ctx.lineWidth = 6 * S; ctx.beginPath(); ctx.arc(on[0], on[1], (30 + 200 * u) * S, 0, 7); ctx.stroke(); ctx.restore(); }
  if (t > sw) { kText(t, sw, b, 'SWITCHED', W / 2, H * 0.55, 56, HY.lime); }
  
  dot(px, py, 10 * S, HY.lime); mono('YOUR PLANE', px, py + 34 * S, 24, '#fff'); }

const LSAT = [[0.1, 0.52], [0.3, 0.46], [0.5, 0.43], [0.7, 0.46], [0.9, 0.52]];
function sceneLaser(t) { const a = SEG[7], b = SEG[8]; dim(0.2); topShade(0.78, 0.42); chapter(t, a, b, 5, 'LASERS');
  headline(t, a + 0.1, b, [['LASER LINKS', HY.lime, 116], ['IN SPACE', HY.white]], 0.215, 90);
  const P = LSAT.map(([x, y]) => [W * x, H * y]);
  P.forEach(([x, y], i) => sat(x, y, 1.5, '#ffffff', env(t, a + 0.2 + i * 0.08, b)));
  for (let i = 0; i < 4; i++) { const s = a + 0.8 + i * 0.35, d = easeOut(prog(t, s, s + 0.3)); if (d > 0) glowLine(P[i][0], P[i][1], lerp(P[i][0], P[i + 1][0], d), lerp(P[i][1], P[i + 1][1], d), HY.red, 4, 1); }
  const u = ((t - a - 2.2) * 0.8) % 1; if (t > a + 2.2) { const f = u * 4, i = Math.min(3, Math.floor(f)); pulse(P[i][0], P[i][1], P[i + 1][0], P[i + 1][1], f - i, '#fff', 8); }
  callout(t, a + 1.4, b, W * 0.5, H * 0.72, W * 0.14, H * 0.8, 'OCEAN', 'no ground station', HY.cyan); }

const CHAIN = ['PLANE', 'SAT', 'GROUND', 'FIBRE', 'WEB'];
function sceneGround(t) { const a = SEG[8], b = SEG[9]; topShade(0.78, 0.45); chapter(t, a, b, 6, 'GROUND');
  headline(t, a + 0.1, b, [['GROUND STATION', HY.white, 84], ['TO THE INTERNET', HY.lime, 84]], 0.215);
  const y = H * 0.7, xs = CHAIN.map((_, i) => W * (0.12 + i * 0.19)), k = env(t, a + 0.4, b);
  if (k > 0) { ctx.save(); ctx.fillStyle = 'rgba(3,5,8,0.6)'; ctx.fillRect(0, y - 70 * S, W, 140 * S); ctx.restore(); }
  for (let i = 0; i < 4; i++) { const d = easeOut(prog(t, a + 0.7 + i * 0.3, a + 1.0 + i * 0.3)); if (d > 0) glowLine(xs[i] + 50 * S, y, lerp(xs[i] + 50 * S, xs[i + 1] - 50 * S, d), y, HY.lime, 3, k); }
  CHAIN.forEach((s, i) => tag(t, a + 0.5 + i * 0.3, b, s, xs[i], y, i === 4 ? HY.lime : HY.white, 26));
  if (t > a + 2) { const f = ((t - a - 2) * 1.5) % 1 * 4, i = Math.floor(f); pulse(xs[i] + 50 * S, y, xs[i + 1] - 50 * S, y, f - i, HY.lime, 8); } }

function sceneRTT(t) { const a = SEG[9], b = SEG[10]; dim(0.25); topShade(0.8, 0.5);
  kText(t, a, b, 'ROUND TRIP', W / 2, H * 0.15, 64, HY.white, { weight: 800 });
  counter(t, a + 0.2, b, W / 2, H * 0.235, 600, 50, v => '~' + Math.round(v) + ' MS', 170, HY.lime, 1.0);
  compareBars(t, a + 0.6, b, 0.7, [['OLD WI-FI', '600+ ms', 1, HY.grey], ['STARLINK', '~50 ms', 0.09, HY.lime]]); }

function sceneEnd(t) { const a = SEG[10]; topShade(0.8, 0.52);
  headline(t, a + 0.1, END, [['FLAT ANTENNA', HY.white, 90], ['+ LASER WEB', HY.lime, 110], ['= INTERNET AT 35,000 FT', HY.white, 52]], 0.16);
  [[0.15, 0.42], [0.42, 0.37], [0.7, 0.4], [0.92, 0.45]].forEach(([x, y], i) => sat(W * x - (t - a) * 20 * S, H * y, 1.3, HY.lime, env(t, a + 0.8 + i * 0.15, END)));
  if (t > a + 1.6) glowLine(W * 0.55, H * 0.64, W * 0.42 - (t - a) * 20 * S, H * 0.37 + 18 * S, HY.lime, 4, env(t, a + 1.6, END, 0.4)); sweep(t, a + 0.1, 0.7); }

window.renderAt = t => {
  const br = brollAt(t, BROLL); if (br) drawB(br); else { ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H); }
  const [sx, sy] = shakeXY(t, SHAKE); transform(punchZ(t, PUNCH), sx, sy); vignette(0.3);
  if (t < SEG[1]) sceneHook(t); else if (t < SEG[2]) sceneGEO(t); else if (t < SEG[3]) sceneLEO(t); else if (t < SEG[4]) sceneSwarm(t);
  else if (t < SEG[5]) sceneAntenna(t); else if (t < SEG[6]) sceneArray(t); else if (t < SEG[7]) sceneHandoff(t); else if (t < SEG[8]) sceneLaser(t);
  else if (t < SEG[9]) sceneGround(t); else if (t < SEG[10]) sceneRTT(t); else sceneEnd(t);
  leak(t, LEAKS); whip(t, WHIPS); glitch(t, GL); grain(t, 0.045);
  if (t > END - 0.25) { ctx.fillStyle = `rgba(0,0,0,${prog(t, END - 0.25, END)})`; ctx.fillRect(0, 0, W, H); }
  return out.toDataURL('image/jpeg', 0.92);
};
const _r = window.renderAt; window.renderAt = async t => { const bb = brollAt(t, BROLL); if (bb) await loadB(bb); return _r(t); };
await loadFonts(); window.READY = true;
