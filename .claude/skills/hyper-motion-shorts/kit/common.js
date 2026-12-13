import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { BokehPass } from 'three/addons/postprocessing/BokehPass.js';
export { THREE };

const P = new URLSearchParams(location.search);
export const W = +P.get('w') || 540, H = +P.get('h') || 960, S = W / 1080;
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const prog = (t, a, b) => clamp((t - a) / (b - a));
export const lerp = (a, b, x) => a + (b - a) * x;
export const easeOutBack = x => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); };
export const easeOut = x => 1 - Math.pow(1 - x, 3);
export const easeInOut = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
export const inR = (t, a, b) => t >= a && t < b;
export const V3 = (x, y, z) => new THREE.Vector3(x, y, z);
export function rng(seed) { return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

export const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1); renderer.setSize(W, H);
renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);
export const out = document.createElement('canvas'); out.width = W; out.height = H; export const ctx = out.getContext('2d');
export const pmrem = new THREE.PMREMGenerator(renderer);
export const camera = new THREE.PerspectiveCamera(45, W / H, 0.01, 3000);
export const studioEnv = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

export function canvasTex(w, h, draw, rep) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  if (rep) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rep, rep); } return t;
}
export const std = o => new THREE.MeshStandardMaterial(o);
export const phys = o => new THREE.MeshPhysicalMaterial(o);
export const mk = (geo, mat, x = 0, y = 0, z = 0, parent) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; if (parent) parent.add(m); return m; };
export const glow = (r, g, b) => new THREE.MeshBasicMaterial({ color: new THREE.Color(r, g, b) });
export function orbit(tg, aDeg, r, h) { const a = THREE.MathUtils.degToRad(aDeg); return { pos: V3(tg.x + Math.sin(a) * r, tg.y + h, tg.z + Math.cos(a) * r), tg }; }

// gloved hands
const glove = phys({ color: 0x3b6fe0, roughness: 0.42, sheen: 0.5, sheenColor: 0x9fc0ff, side: THREE.DoubleSide });
const sleeveM = std({ color: 0xe8ecf0, roughness: 0.85, side: THREE.DoubleSide });
export function makeHand(left, sleeveMat = sleeveM, gloveMat = glove) {
  const h = new THREE.Group(); h.rotation.order = 'YXZ';
  const inner = new THREE.Group(); h.add(inner); if (left) inner.scale.x = -1;
  const palm = mk(new THREE.SphereGeometry(1, 24, 16), gloveMat, 0.0, 0.03, 0.068, inner); palm.scale.set(0.043, 0.017, 0.048);
  const fingers = [];
  const finger = (x, len, baseZ, yaw = 0, thumb = false) => {
    const piv = new THREE.Group(); piv.position.set(x, 0.03, baseZ); piv.rotation.y = yaw; inner.add(piv);
    const L1 = len * 0.55, L2 = len * 0.45, r = thumb ? 0.0095 : 0.0083;
    const c1 = new THREE.CapsuleGeometry(r, L1, 4, 10); c1.rotateX(-Math.PI / 2); c1.translate(0, 0, -L1 / 2); mk(c1, gloveMat, 0, 0, 0, piv);
    const p2 = new THREE.Group(); p2.position.z = -L1; piv.add(p2);
    const c2 = new THREE.CapsuleGeometry(r * 0.93, L2, 4, 10); c2.rotateX(-Math.PI / 2); c2.translate(0, 0, -L2 / 2); mk(c2, gloveMat, 0, 0, 0, p2);
    fingers.push({ piv, p2, thumb }); return piv;
  };
  finger(-0.026, 0.058, 0.035, 0); finger(-0.009, 0.064, 0.03, 0); finger(0.008, 0.06, 0.032, 0); finger(0.024, 0.05, 0.037, 0.06);
  const th = finger(-0.04, 0.052, 0.075, -0.75, true); th.position.y = 0.022; th.rotation.z = 0.5;
  const fore = new THREE.CapsuleGeometry(0.028, 0.2, 4, 14); fore.rotateX(Math.PI / 2); fore.translate(0, 0, 0.1); mk(fore, gloveMat, 0, 0.035, 0.1, inner);
  const sl = new THREE.CylinderGeometry(0.045, 0.05, 0.5, 20, 1, true); sl.rotateX(Math.PI / 2); sl.translate(0, 0, 0.25); mk(sl, sleeveMat, 0, 0.035, 0.27, inner);
  h.userData.curl = c => { fingers.forEach(f => { const k = f.thumb ? 0.6 : 1; f.piv.rotation.x = -c * k * 0.9; f.p2.rotation.x = -c * k; }); };
  return h;
}

// post
export const composer = new EffectComposer(renderer); composer.setPixelRatio(1); composer.setSize(W, H);
export const rpass = new RenderPass(new THREE.Scene(), camera); composer.addPass(rpass);
class DOF extends BokehPass { render(r, w, rd) { const hid = []; this.scene.traverse(o => { const m = o.material; if (o.visible && (o.isPoints || o.isSprite || o.isLine || (m && !Array.isArray(m) && (m.depthWrite === false || m.blending === THREE.AdditiveBlending)))) { o.visible = false; hid.push(o); } }); super.render(r, w, rd); hid.forEach(o => o.visible = true); } }
export const dof = new DOF(new THREE.Scene(), camera, { focus: 5, aperture: 0.002, maxblur: 0.006 }); composer.addPass(dof);
export const CINE = { dof: 0.015, shake: 0.004 };
export const bloom = new UnrealBloomPass(new THREE.Vector2(W, H), 0.35, 0.45, 3.0); composer.addPass(bloom);
composer.addPass(new OutputPass());
export const grade = new ShaderPass({ uniforms: { tDiffuse: { value: null }, uTime: { value: 0 } }, vertexShader: 'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
  fragmentShader: `uniform sampler2D tDiffuse; uniform float uTime; varying vec2 vUv;
  void main(){ vec2 d=vUv-0.5; float k=0.003*dot(d,d)*4.0;
    vec3 c=vec3(texture2D(tDiffuse,vUv+d*k).r, texture2D(tDiffuse,vUv).g, texture2D(tDiffuse,vUv-d*k).b);
    c=mix(c, c*c*(3.0-2.0*c), 0.32); float l=dot(c,vec3(0.299,0.587,0.114)); c=mix(vec3(l),c,1.12);
    c+=vec3(-0.02,0.025,0.05)*(1.0-l)+vec3(0.06,0.02,-0.035)*l;
    float n=fract(sin(dot(vUv*vec2(1280.0,720.0)+uTime*37.0,vec2(12.9898,78.233)))*43758.5453); c+=(n-0.5)*0.03;
    gl_FragColor=vec4(clamp(c,0.0,1.0),1.0); }` });
composer.addPass(grade);
export function render3D(scene, t, sh) {
  camera.fov = sh.fov || 45; camera.aspect = W / H; camera.position.copy(sh.pos); camera.up.set(0, 1, 0);
  if (sh.roll) camera.up.set(Math.sin(sh.roll), Math.cos(sh.roll), 0);
  const dist = sh.pos.distanceTo(sh.tg), sk = (sh.shake ?? CINE.shake) * dist;
  const tg = sh.tg.clone().add(new THREE.Vector3(Math.sin(t * 1.3) * 0.6 + Math.sin(t * 2.9 + 1) * 0.4, Math.sin(t * 1.7 + 2) * 0.5 + Math.sin(t * 3.3) * 0.3, Math.sin(t * 1.1 + 4) * 0.5).multiplyScalar(sk));
  camera.lookAt(tg); camera.updateProjectionMatrix(); camera.updateMatrixWorld();
  const fd = sh.focus ?? dist, ap = sh.dof ?? CINE.dof; dof.enabled = ap > 0; dof.scene = scene; dof.uniforms.focus.value = fd; dof.uniforms.aperture.value = ap / Math.max(fd, 1e-3);
  rpass.scene = scene; grade.uniforms.uTime.value = t; composer.render(); ctx.drawImage(renderer.domElement, 0, 0);
}

// overlay
export function text(str, x, y, size, { fill = '#fff', stroke = null, lw = 0, align = 'center', alpha = 1, spacing = 0, weight = 900 } = {}) {
  ctx.save(); ctx.globalAlpha = alpha; ctx.font = `${weight} ${size}px MontB`; ctx.textAlign = align; ctx.textBaseline = 'middle';
  if (spacing) ctx.letterSpacing = spacing + 'px';
  if (stroke) { ctx.lineJoin = 'round'; ctx.strokeStyle = stroke; ctx.lineWidth = lw; ctx.strokeText(str, x, y); }
  ctx.fillStyle = fill; ctx.fillText(str, x, y); ctx.restore();
}
let chunks = [];
export function buildChunks(caps, timing) {
  chunks = [];
  timing.segs.forEach((sg, i) => {
    const words = caps[i].toUpperCase().split(' '); const groups = [];
    for (let k = 0; k < words.length;) { const n = words.length - k === 4 ? 2 : Math.min(3, words.length - k); groups.push(words.slice(k, k + n)); k += n; }
    const total = words.join(' ').length; let acc = sg.start;
    groups.forEach(g => { const len = g.join(' ').length + 1; const d = sg.dur * len / (total + groups.length); const ws = []; let wa = acc; g.forEach(w => { ws.push([w, wa]); wa += d * (w.length + 1) / (len + g.length - 1); }); chunks.push({ a: acc, b: acc + d, ws }); acc += d; });
    chunks[chunks.length - 1].b = sg.start + sg.dur + 0.3;
  });
}
export function caption(t, yf = 0.76) {
  const c = chunks.find(c => t >= c.a && t < c.b); if (!c) return;
  const pop = easeOutBack(prog(t, c.a, c.a + 0.15)); let size = 70 * S * (0.85 + 0.15 * pop);
  ctx.save(); ctx.font = `900 ${size}px MontB`;
  { const tw0 = ctx.measureText(c.ws.map(w => w[0]).join(' ') + ' ').width; if (tw0 > W * 0.88) { size *= W * 0.88 / tw0; ctx.font = `900 ${size}px MontB`; } }
  const widths = c.ws.map(([w]) => ctx.measureText(w + ' ').width); const tw = widths.reduce((a, b) => a + b, 0); const sp = ctx.measureText(' ').width;
  let x = W / 2 - tw / 2; const y = H * yf;
  c.ws.forEach(([w, wa], i) => { const active = t >= wa && (i === c.ws.length - 1 || t < c.ws[i + 1][1]); text(w, x + widths[i] / 2 - sp / 2, y, size, { fill: active ? '#FFD21F' : '#fff', stroke: '#000', lw: 14 * S }); x += widths[i]; });
  ctx.restore();
}
export function pill(label, sub, t, a) {
  const k = easeOutBack(prog(t, a, a + 0.3)); if (k <= 0) return;
  ctx.save(); ctx.globalAlpha = clamp(k); ctx.font = `900 ${46 * S}px MontB`; const w = ctx.measureText(sub).width + 80 * S, h = 128 * S, x = W / 2 - w / 2, y = H * 0.06;
  ctx.translate(W / 2, y + h / 2); ctx.scale(k, k); ctx.translate(-W / 2, -(y + h / 2));
  ctx.fillStyle = 'rgba(10,14,20,0.72)'; ctx.beginPath(); ctx.roundRect(x, y, w, h, 30 * S); ctx.fill();
  text(label, W / 2, y + 36 * S, 30 * S, { fill: '#FFD21F', spacing: 4 * S }); text(sub, W / 2, y + 86 * S, 46 * S); ctx.restore();
}
export function title(t, a, fadeEnd, main, sub, yf = 0.2) {
  const k = t < 0.05 ? 1 : easeOutBack(prog(t, a, a + 0.5)); const fo = fadeEnd ? 1 - prog(t, fadeEnd - 0.3, fadeEnd) : 1;
  ctx.save(); ctx.font = `900 ${200 * S}px MontB`; let sz = 200 * S; const mw = ctx.measureText(main).width; if (mw > W * 0.9) sz *= W * 0.9 / mw; ctx.restore(); sz *= (1.15 - 0.15 * k);
  ctx.save(); ctx.shadowColor = 'rgba(0,0,0,0.6)'; ctx.shadowBlur = 30 * S;
  text(main, W / 2, H * yf, sz, { stroke: '#0b1220', lw: 16 * S, alpha: clamp(k) * fo, spacing: 4 * S }); ctx.restore();
  const k2 = prog(t, a + 0.3, a + 0.7);
  ctx.save(); ctx.globalAlpha = k2 * fo; ctx.fillStyle = '#FFD21F'; ctx.fillRect(W / 2 - 330 * S * k2, H * yf + sz * 0.56, 660 * S * k2, 8 * S); ctx.restore();
  if (sub) text(sub, W / 2, H * yf + sz * 0.56 + 54 * S, 44 * S, { stroke: '#0b1220', lw: 10 * S, alpha: k2 * fo, spacing: 2 * S });
}
export function proj(v, cam = camera, rect = [0, 0, W, H]) { const cs = v.clone().applyMatrix4(cam.matrixWorldInverse); if (cs.z > -0.001) return null; const p = v.clone().project(cam); return { x: rect[0] + (p.x + 1) / 2 * rect[2], y: rect[1] + (1 - p.y) / 2 * rect[3], d: -cs.z }; }
export function brackets(cx, cy, w, h, col, lw) {
  const l = Math.min(w, h) * 0.3; ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.lineCap = 'round'; ctx.beginPath();
  const x0 = cx - w / 2, x1 = cx + w / 2, y0 = cy - h / 2, y1 = cy + h / 2;
  ctx.moveTo(x0, y0 + l); ctx.lineTo(x0, y0); ctx.lineTo(x0 + l, y0); ctx.moveTo(x1 - l, y0); ctx.lineTo(x1, y0); ctx.lineTo(x1, y0 + l);
  ctx.moveTo(x1, y1 - l); ctx.lineTo(x1, y1); ctx.lineTo(x1 - l, y1); ctx.moveTo(x0 + l, y1); ctx.lineTo(x0, y1); ctx.lineTo(x0, y1 - l); ctx.stroke();
}
const _box = new THREE.Box3();
export function screenBox(obj, rect, pad = 8 * S) {
  _box.setFromObject(obj); let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, ok = false;
  for (let i = 0; i < 8; i++) { const p = proj(V3(i & 1 ? _box.max.x : _box.min.x, i & 2 ? _box.max.y : _box.min.y, i & 4 ? _box.max.z : _box.min.z), camera, rect); if (!p) continue; ok = true; x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y); }
  if (!ok) return null; return { x: x0 - pad, y: y0 - pad, w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad };
}
export const COL = { GREEN: 'rgba(60,255,140,1)', CYAN: 'rgba(80,230,255,1)', YEL: 'rgba(255,210,31,1)', RED: 'rgba(255,70,60,1)', GREY: 'rgba(200,205,210,1)', ORANGE: 'rgba(255,150,40,1)', BLUE: 'rgba(90,150,255,1)' };
export function detBox(bx, col, label, appear, opts = {}) {
  if (!bx || appear <= 0) return; if (!opts.any && (bx.h > H * 0.6 || bx.x + bx.w < 0 || bx.x > W)) return;
  const k = easeOutBack(clamp(appear)); const cx = bx.x + bx.w / 2, cy = bx.y + bx.h / 2; const w = Math.max(36 * S, bx.w) * (1.3 - 0.3 * k), h = Math.max(30 * S, bx.h) * (1.3 - 0.3 * k);
  ctx.save(); ctx.globalAlpha = clamp(appear * 3) * (opts.alpha ?? 1);
  if (opts.dashed) { ctx.setLineDash([10 * S, 8 * S]); ctx.strokeStyle = col; ctx.lineWidth = 3 * S; ctx.strokeRect(cx - w / 2, cy - h / 2, w, h); ctx.setLineDash([]); }
  else { ctx.fillStyle = col.replace('1)', '0.12)'); ctx.fillRect(cx - w / 2, cy - h / 2, w, h); brackets(cx, cy, w, h, col, 5 * S); }
  if (label) { const fs = (opts.fs || 26) * S; ctx.font = `900 ${fs}px MontB`; const tw = ctx.measureText(label).width + 20 * S; const lx = clamp(cx - w / 2, 6 * S, W - tw - 6 * S); ctx.fillStyle = col; ctx.fillRect(lx, cy - h / 2 - fs * 1.45, tw, fs * 1.35); text(label, lx + 10 * S, cy - h / 2 - fs * 0.78, fs, { fill: '#06140c', align: 'left' }); }
  ctx.restore();
}
export function callout(world, label, t, a, b, side, dy = -120) {
  const k = easeOut(prog(t, a, a + 0.35)) * (1 - prog(t, b - 0.3, b)); if (k <= 0) return;
  const p = proj(world); if (!p) return;
  const lx = side > 0 ? W * 0.72 : W * 0.28, ly = p.y + dy * S;
  ctx.save(); ctx.globalAlpha = k; ctx.strokeStyle = '#5fe8ff'; ctx.lineWidth = 4 * S;
  ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(lerp(p.x, lx, k), lerp(p.y, ly, k)); ctx.stroke();
  ctx.fillStyle = '#5fe8ff'; ctx.beginPath(); ctx.arc(p.x, p.y, 9 * S, 0, 7); ctx.fill();
  ctx.font = `900 ${34 * S}px MontB`; const tw = ctx.measureText(label).width + 34 * S;
  ctx.fillStyle = 'rgba(8,14,22,0.88)'; ctx.beginPath(); ctx.roundRect(lx - tw / 2, ly - 30 * S, tw, 60 * S, 14 * S); ctx.fill();
  text(label, lx, ly + 2 * S, 34 * S, { fill: '#e8fbff' }); ctx.restore();
}
export function vignette(s) { const g = ctx.createRadialGradient(W / 2, H / 2, H * 0.25, W / 2, H / 2, H * 0.78); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(0,0,0,${s})`); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); }
export function panel(x, y, w, h, a = 0.75) { ctx.fillStyle = `rgba(8,12,18,${a})`; ctx.beginPath(); ctx.roundRect(x, y, w, h, 22 * S); ctx.fill(); }
export function flash(t, cuts, d = 0.12, a = 0.5) { for (const c of cuts) { const x = t - c; if (x >= 0 && x < d && c > 0) { ctx.fillStyle = `rgba(255,255,255,${a * (1 - x / d)})`; ctx.fillRect(0, 0, W, H); } } }
export async function boot(caps, timingUrl, init, renderAt) {
  const f = new FontFace('MontB', 'url(../font.woff2)'); await f.load(); document.fonts.add(f);
  const tj = await (await fetch(timingUrl)).json(); buildChunks(caps, tj);
  await init(tj);
  window.renderAt = t => { renderAt(t); return out.toDataURL('image/jpeg', 0.93); };
  window.renderAt(1); window.READY = true;
}
