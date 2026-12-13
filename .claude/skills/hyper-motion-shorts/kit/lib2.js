import { THREE, W, H, S, clamp, prog, lerp, easeOutBack, easeOut, V3, rng, ctx, canvasTex, std, mk, text, panel } from './common.js';
export function bLabel(t, a, b, str, x, y, col = '#fff', size = 48) { const k = easeOutBack(prog(t, a, a + 0.35)) * (1 - prog(t, b - 0.3, b)); if (k <= 0) return; ctx.save(); ctx.globalAlpha = clamp(k); ctx.font = `900 ${size * S}px MontB`; const tw = ctx.measureText(str).width + 44 * S; panel(x - tw / 2, y - size * S * 0.78, tw, size * S * 1.56, 0.82); text(str, x, y, size * S, { fill: col }); ctx.restore(); }
export function makeSegs(tj, END) { const SG = [0, ...tj.segs.slice(1).map(s => s.start)]; return { SG, seg(t) { let i = 0; for (let k = SG.length - 1; k >= 0; k--) if (t >= SG[k]) { i = k; break; } const a = SG[i], b = i < SG.length - 1 ? SG[i + 1] : END; return { i, a, b, u: clamp((t - a) / (b - a)) }; } }; }
// value noise fbm for procedural textures
export function noise2(seed = 1) { const r = rng(seed), P = new Float32Array(256 * 256); for (let i = 0; i < P.length; i++) P[i] = r();
  const n = (x, y) => { const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf); const g = (a, b) => P[((b & 255) << 8) | (a & 255)];
    return lerp(lerp(g(xi, yi), g(xi + 1, yi), u), lerp(g(xi, yi + 1), g(xi + 1, yi + 1), u), v); };
  return (x, y, oct = 5) => { let s = 0, a = 0.5, f = 1; for (let o = 0; o < oct; o++) { s += a * n(x * f, y * f); a *= 0.5; f *= 2.03; } return s; }; }
export function makeEarth(scene, R) {
  const fb = noise2(7), fc = noise2(11), w = 1024, h = 512;
  const day = canvasTex(w, h, (g) => { const id = g.createImageData(w, h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const lat = (y / h - 0.5) * Math.PI, lon = x / w * Math.PI * 2; const cx = Math.cos(lat) * Math.cos(lon), cz = Math.cos(lat) * Math.sin(lon), cy = Math.sin(lat);
      const e = fb(cx * 1.7 + 5 + cy * 0.6, cz * 1.7 + cy * 1.3 + 5, 6) - 0.52 + 0.04 * Math.cos(lat * 2); const pol = Math.abs(cy) > 0.86 + fb(x * 0.03, y * 0.03, 2) * 0.1;
      let c; if (pol) c = [235, 240, 245]; else if (e < 0) { const d = clamp(-e * 6); c = [lerp(28, 8, d), lerp(78, 32, d), lerp(120, 70, d)]; } else { const m = fb(cx * 6, cz * 6 + cy * 3, 4), dry = clamp(1 - Math.abs(cy) * 2.2 + (m - 0.5)); c = [lerp(52, 168, dry), lerp(84, 140, dry), lerp(40, 92, dry)]; if (e > 0.12) c = c.map(v => v * 0.8 + 30); }
      const k = (y * w + x) * 4; id.data[k] = c[0]; id.data[k + 1] = c[1]; id.data[k + 2] = c[2]; id.data[k + 3] = 255; } g.putImageData(id, 0, 0); });
  const rough = canvasTex(w, h, (g) => { g.drawImage(day.image, 0, 0); const id = g.getImageData(0, 0, w, h); for (let k = 0; k < id.data.length; k += 4) { const water = id.data[k + 2] > id.data[k] + 30; const v = water ? 70 : 230; id.data[k] = id.data[k + 1] = id.data[k + 2] = v; } g.putImageData(id, 0, 0); });
  const cl = canvasTex(w, h, (g) => { const id = g.createImageData(w, h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const lat = (y / h - 0.5) * Math.PI, lon = x / w * Math.PI * 2; const cx = Math.cos(lat) * Math.cos(lon), cz = Math.cos(lat) * Math.sin(lon), cy = Math.sin(lat);
      const v = clamp((fc(cx * 3 + 9, cz * 3 + cy * 2.5, 6) - 0.5) * 3.2); const k = (y * w + x) * 4; id.data[k] = id.data[k + 1] = id.data[k + 2] = 255; id.data[k + 3] = v * 235; } g.putImageData(id, 0, 0); });
  day.colorSpace = THREE.SRGBColorSpace; day.anisotropy = 8;
  const G = new THREE.Group(); scene.add(G);
  const earth = mk(new THREE.SphereGeometry(R, 128, 96), std({ map: day, roughnessMap: rough, roughness: 1, metalness: 0 }), 0, 0, 0, G);
  const clouds = mk(new THREE.SphereGeometry(R * 1.008, 128, 96), std({ map: cl, transparent: true, depthWrite: false, roughness: 1 }), 0, 0, 0, G); clouds.castShadow = false;
  const atmo = new THREE.Mesh(new THREE.SphereGeometry(R * 1.035, 96, 64), new THREE.ShaderMaterial({ transparent: true, side: THREE.BackSide, blending: THREE.AdditiveBlending, depthWrite: false, uniforms: { uSun: { value: V3(1, 0, 0) } },
    vertexShader: 'varying vec3 vN; varying vec3 vV; varying vec3 vW; void main(){ vN=normalize(mat3(modelMatrix)*normal); vec4 wp=modelMatrix*vec4(position,1.0); vW=wp.xyz; vV=normalize(cameraPosition-wp.xyz); gl_Position=projectionMatrix*viewMatrix*wp; }',
    fragmentShader: 'uniform vec3 uSun; varying vec3 vN; varying vec3 vV; varying vec3 vW; void main(){ float f=pow(clamp(1.0-abs(dot(vN,vV)),0.0,1.0),2.2); float l=clamp(dot(normalize(vW),uSun)*0.8+0.35,0.0,1.0); gl_FragColor=vec4(vec3(0.25,0.55,1.3)*f*1.5*l,f*l); }' }));
  G.add(atmo); return { G, earth, clouds, atmo };
}
export function stars(scene, n = 5000, r = 2000, seed = 3) { const R = rng(seed), p = new Float32Array(n * 3), c = new Float32Array(n * 3); for (let i = 0; i < n; i++) { const v = V3(R() - 0.5, R() - 0.5, R() - 0.5).normalize().multiplyScalar(r); p.set([v.x, v.y, v.z], i * 3); const b = 0.3 + R() * R() * 1.4; c.set([b, b, b * (0.9 + R() * 0.3)], i * 3); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(p, 3)); g.setAttribute('color', new THREE.BufferAttribute(c, 3)); const pts = new THREE.Points(g, new THREE.PointsMaterial({ size: 1.8 * S, sizeAttenuation: false, vertexColors: true, depthWrite: false })); scene.add(pts); return pts; }
// soft glow sprite
const glowTex = canvasTex(128, 128, (g, w, h) => { const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,0.45)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(0, 0, w, h); });
export function glowSprite(color, size) { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, toneMapped: false })); s.scale.set(size, size, 1); return s; }
export function wood(seed = 4) { const t = canvasTex(1024, 1024, (g, w, h) => { const fb = noise2(seed); const id = g.createImageData(w, h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const v = fb(x * 0.004, y * 0.06, 5), r = Math.sin((x * 0.02 + v * 9)) * 0.5 + 0.5; const k = (y * w + x) * 4; id.data[k] = 70 + r * 40 + v * 30; id.data[k + 1] = 44 + r * 24 + v * 18; id.data[k + 2] = 26 + r * 12; id.data[k + 3] = 255; } g.putImageData(id, 0, 0); }); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; return t; }
