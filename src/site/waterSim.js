// A dark river surface behind the home page, drawn as if looking down at the
// water from a low drone. Two layers move it:
//   - real ripples: a wave-equation height field on the GPU, laid out on the
//     water plane itself, so a ripple near the bottom of the screen is big and
//     one near the top is small and squashed by perspective;
//   - a slow, always-moving swell of wind waves, drawn analytically.
// The surface reflects a night sky with two soft lights (cyan and violet, the
// brand colours), which is what makes the glitter on the wave crests. Under the
// surface, faint caustics play on the riverbed. A drone's searchlight drifts
// across the water and every few seconds sends out a sonar ping.
// Plain WebGL2, no three.js: the whole thing is two small shaders.

const CAM_H = 1
const PITCH = (50 * Math.PI) / 180 // camera looks 50° down
const TAN_H = Math.tan((25 * Math.PI) / 180) // half of a 50° vertical field of view
const PARALLAX = 0.00055 // world units the camera drifts per scrolled pixel
const MAX_DROPS = 8
const PING_EVERY = 9 // seconds
const PING_LIFE = 3.6

const VERT = `#version 300 es
out vec2 vUv;
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  vUv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`

// One step of the height field: r = height, g = vertical speed.
const STEP = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 o;
uniform sampler2D uState;
uniform vec2 uTexel;
uniform float uShift;
uniform vec2 uWorld;
uniform vec4 uDrops[${MAX_DROPS}];
uniform int uCount;
uniform vec3 uLine;
uniform float uSeed;
vec4 at(vec2 uv) { return (uv.y < 0.0 || uv.y > 1.0) ? vec4(0.0) : texture(uState, uv); }
void main() {
  vec2 uv = vec2(vUv.x, vUv.y + uShift);
  vec4 s = at(uv);
  float avg = 0.25 * (at(uv + vec2(uTexel.x, 0.0)).r + at(uv - vec2(uTexel.x, 0.0)).r
                    + at(uv + vec2(0.0, uTexel.y)).r + at(uv - vec2(0.0, uTexel.y)).r);
  s.g += (avg - s.r) * 2.0;
  s.g *= 0.994;
  s.r += s.g;
  s.r *= 0.9985;
  // soak up waves at the edges instead of bouncing them back
  float e = min(min(vUv.x, 1.0 - vUv.x), min(vUv.y, 1.0 - vUv.y));
  s.rg *= mix(0.9, 1.0, smoothstep(0.0, 0.05, e));
  for (int i = 0; i < ${MAX_DROPS}; i++) {
    if (i >= uCount) break;
    vec4 d = uDrops[i];
    float r = length((vUv - d.xy) * uWorld) / d.z;
    if (r < 1.0) s.r += d.w * (0.5 + 0.5 * cos(r * 3.14159265));
  }
  if (uLine.z != 0.0) {
    float k = (vUv.y - uLine.x) / uLine.y;
    s.r += uLine.z * exp(-k * k) * (0.7 + 0.3 * sin(vUv.x * 21.0 + uSeed) * sin(vUv.x * 6.0 - uSeed * 1.7));
  }
  o = s;
}`

const RENDER = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 o;
uniform sampler2D uState;
uniform vec2 uTexel;
uniform vec2 uRes;
uniform float uTime, uCamZ, uChop, uSimOn;
uniform vec4 uArea;   // xMin, xRange, zMin, zRange (camera-relative)
uniform vec4 uPool;   // searchlight: x, z, radius, strength
uniform vec4 uPing;   // sonar ping: x, z, age 0..1, on
const float CAM_H = ${CAM_H.toFixed(1)};
const float PITCH = ${PITCH.toFixed(6)};
const float TAN_H = ${TAN_H.toFixed(6)};
const vec3 L1 = normalize(vec3(-0.38, 0.50, -1.0));
const vec3 L2 = normalize(vec3(0.62, 0.40, -1.0));

vec3 rayDir(vec2 uv) {
  vec2 s = uv * 2.0 - 1.0;
  float a = uRes.x / uRes.y;
  float sp = sin(PITCH), cp = cos(PITCH);
  return normalize(vec3(s.x * TAN_H * a, -sp + s.y * TAN_H * cp, -cp - s.y * TAN_H * sp));
}

// wind waves: xy = slope (dh/dx, dh/dz), z = height. Waves too small for the
// pixel they land on fade out, so the far water doesn't fizz.
vec3 waves(vec2 p, float fp) {
  vec3 acc = vec3(0.0);
  for (int i = 0; i < 7; i++) {
    float fi = float(i);
    float ang = fi * 2.39996 + 0.5;
    vec2 dir = vec2(cos(ang), sin(ang));
    float wl = 0.62 * pow(0.74, fi);
    float k = 6.2831853 / wl;
    float w = sqrt(9.8 * k) * 0.22;
    float amp = wl * 0.011 * smoothstep(1.5 * fp, 6.0 * fp, wl);
    float ph = k * dot(dir, p) - w * uTime + fi * 1.7;
    acc.xy += amp * k * cos(ph) * dir;
    acc.z += amp * sin(ph);
  }
  return acc;
}

float caustic(vec2 q) {
  // tileable caustic: it works on a period of 2π, shifted well away from the origin
  vec2 p = mod(q, 6.2831853) - 250.0;
  vec2 i = p;
  float c = 1.0;
  float inten = 0.005;
  for (int n = 0; n < 3; n++) {
    float t = uTime * 0.18 * (1.0 - (3.5 / float(n + 1)));
    i = p + vec2(cos(t - i.x) + sin(t + i.y), sin(t - i.y) + cos(t + i.x));
    c += 1.0 / length(vec2(p.x / (sin(i.x + t) / inten), p.y / (cos(i.y + t) / inten)));
  }
  c /= 3.0;
  c = 1.17 - pow(c, 1.4);
  return min(pow(abs(c), 8.0), 1.5);
}

vec3 sky(vec3 r) {
  vec3 s = mix(vec3(0.075, 0.115, 0.16), vec3(0.006, 0.012, 0.024), smoothstep(0.0, 0.75, r.y));
  float a1 = max(dot(r, L1), 0.0), a2 = max(dot(r, L2), 0.0);
  s += vec3(0.30, 0.86, 1.0) * (pow(a1, 4.0) * 0.42 + pow(a1, 80.0) * 0.9 + pow(a1, 2400.0) * 16.0);
  s += vec3(0.66, 0.50, 1.0) * (pow(a2, 4.0) * 0.30 + pow(a2, 80.0) * 0.6 + pow(a2, 2400.0) * 11.0);
  return s;
}

float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }

void main() {
  vec3 d = rayDir(vUv);
  float t = CAM_H / max(-d.y, 1e-3);
  vec3 hit = t * d;                          // camera-relative point on the water
  vec2 pw = vec2(hit.x, hit.z + uCamZ);      // world position (drifts with scroll)
  float fp = t * 2.0 * TAN_H / uRes.y / max(-d.y, 0.2);

  vec2 g = waves(pw, fp).xy * uChop;
  vec2 gs = vec2(0.0); // slope of the real ripples alone
  if (uSimOn > 0.5) {
    vec2 suv = vec2((hit.x - uArea.x) / uArea.y, (hit.z - uArea.z) / uArea.w);
    vec2 tw = uTexel * uArea.yw;
    float hl = texture(uState, suv - vec2(uTexel.x, 0.0)).r, hr = texture(uState, suv + vec2(uTexel.x, 0.0)).r;
    float hd = texture(uState, suv - vec2(0.0, uTexel.y)).r, hu = texture(uState, suv + vec2(0.0, uTexel.y)).r;
    gs = vec2(hr - hl, hu - hd) / (2.0 * tw);
    g += gs;
  }
  vec3 n = normalize(vec3(-g.x, 1.0, -g.y));
  vec3 v = -d;
  float ndv = clamp(dot(n, v), 0.0, 1.0);
  // a softer Fresnel than glass-true water, so the swell reads at night
  float F = 0.05 + 0.95 * pow(1.0 - ndv, 3.0);
  vec3 r = reflect(d, n);
  r.y = abs(r.y);

  // the searchlight pool, nudged by the surface so it wobbles with the water
  vec2 dq = hit.xz - uPool.xy + n.xz * 0.05;
  float pool = exp(-dot(dq, dq) / (uPool.z * uPool.z)) * uPool.w;

  // under the surface: deep water and caustics on the riverbed
  vec3 deep = mix(vec3(0.012, 0.032, 0.044), vec3(0.006, 0.013, 0.022), smoothstep(0.4, 2.3, t));
  float c = caustic(pw * 2.3 + n.xz * 0.4);
  deep += vec3(0.12, 0.56, 0.62) * c * (0.03 + 0.22 * pool) * smoothstep(2.6, 0.5, t);
  deep += vec3(0.05, 0.24, 0.28) * pool * 0.16;

  vec3 col = mix(deep, sky(r), F);

  // glints where ripples tilt the drone's light back at us
  vec3 lp = vec3(uPool.x, -CAM_H + 0.8, uPool.y);
  vec3 L = normalize(lp - hit);
  float spec = pow(max(dot(reflect(-L, n), v), 0.0), 260.0);
  col += vec3(0.75, 0.95, 1.0) * spec * pool * 0.9;

  // sonar ping: a dashed ring that spreads over the water
  if (uPing.w > 0.5) {
    vec2 pq = hit.xz - uPing.xy + n.xz * 0.03;
    float dist = length(pq);
    float R = uPing.z * 1.5;
    float w = 0.005 + 0.02 * uPing.z;
    float fade = pow(1.0 - uPing.z, 2.0);
    float ring = exp(-pow((dist - R) / w, 2.0)) + 0.45 * exp(-pow((dist - R * 0.72) / (w * 0.8), 2.0));
    float ang = atan(pq.y, pq.x);
    float dash = smoothstep(0.25, 0.32, fract(ang * 7.0 / 6.2831853 + uTime * 0.05));
    col += vec3(0.40, 0.90, 1.0) * ring * fade * (0.35 + 0.65 * dash) * 0.16;
  }

  // ripples catch a soft light on one flank and shade on the other, so they read
  // even in the dark near water
  float rel = dot(gs, normalize(vec2(-0.55, 0.85)));
  col += vec3(0.30, 0.78, 0.92) * min(max(rel, 0.0), 1.2) * 0.22 - col * min(max(-rel, 0.0), 1.0) * 0.5;

  // haze toward the far water
  col = mix(col, vec3(0.022, 0.034, 0.050), smoothstep(1.3, 2.4, t) * 0.5);
  col = 1.0 - exp(-col);
  col += (hash(gl_FragCoord.xy + fract(uTime)) - 0.5) / 255.0;
  o = vec4(col, 1.0);
}`

function compile(gl, type, src) {
  const s = gl.createShader(type)
  gl.shaderSource(s, src)
  gl.compileShader(s)
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
    console.warn('[water] shader:', gl.getShaderInfoLog(s))
    gl.deleteShader(s)
    return null
  }
  return s
}

function program(gl, vs, fsSrc) {
  const fs = compile(gl, gl.FRAGMENT_SHADER, fsSrc)
  if (!fs) return null
  const p = gl.createProgram()
  gl.attachShader(p, vs)
  gl.attachShader(p, fs)
  gl.linkProgram(p)
  gl.deleteShader(fs)
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
    console.warn('[water] link:', gl.getProgramInfoLog(p))
    return null
  }
  const u = {}
  const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS)
  for (let i = 0; i < n; i++) {
    const name = gl.getActiveUniform(p, i).name.replace(/\[0\]$/, '')
    u[name] = gl.getUniformLocation(p, name)
  }
  return { p, u }
}

/** Returns null when WebGL2 is missing (the page keeps its plain background). */
export function createWater(canvas, { mobile = false, still = false } = {}) {
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance' })
  if (!gl) return null
  const vs = compile(gl, gl.VERTEX_SHADER, VERT)
  const render = vs && program(gl, vs, RENDER)
  if (!render) return null
  const step = program(gl, vs, STEP)
  const vao = gl.createVertexArray()
  const floatOK = !!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float'))

  let W = 1, H = 1
  // render scale: soft water looks the same at a lower resolution; slow GPUs step it down
  let quality = mobile ? 0.55 : 0.75
  let area = { xMin: -1, xRange: 2, zMin: -2, zRange: 2 }
  let sim = null // { w, h, tex: [a, b], fbo: [a, b], cur, texel }
  let simOn = false
  const drops = []
  let line = null
  let shiftAcc = 0
  let lastCamZ = null
  let pingAt = -100
  let ping = [0, 0]

  // where a screen point lands on the water (camera-relative x, z)
  function toWater(x, y) {
    const sx = (x / W) * 2 - 1
    const sy = 1 - (y / H) * 2
    const a = W / H
    const sp = Math.sin(PITCH), cp = Math.cos(PITCH)
    const dx = sx * TAN_H * a, dy = -sp + sy * TAN_H * cp, dz = -cp - sy * TAN_H * sp
    const t = CAM_H / -dy
    return [dx * t, dz * t]
  }

  function freeSim() {
    if (!sim) return
    sim.tex.forEach((t) => gl.deleteTexture(t))
    sim.fbo.forEach((f) => gl.deleteFramebuffer(f))
    sim = null
  }

  function makeSim() {
    freeSim()
    simOn = false
    if (!floatOK || !step || still) return
    const top = toWater(W, 0)
    const bottom = toWater(0, H)
    const xr = top[0] * 1.04
    area = { xMin: -xr, xRange: 2 * xr, zMin: top[1] - 0.05, zRange: bottom[1] + 0.03 - (top[1] - 0.05) }
    const texelWorld = Math.max(area.xRange, area.zRange) / (mobile ? 256 : 400)
    const w = Math.ceil(area.xRange / texelWorld), h = Math.ceil(area.zRange / texelWorld)
    const tex = [], fbo = []
    for (let i = 0; i < 2; i++) {
      const t = gl.createTexture()
      gl.bindTexture(gl.TEXTURE_2D, t)
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
      const f = gl.createFramebuffer()
      gl.bindFramebuffer(gl.FRAMEBUFFER, f)
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0)
      tex.push(t)
      fbo.push(f)
    }
    const ok = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE
    gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    sim = { w, h, tex, fbo, cur: 0, texelWorld }
    simOn = ok
    if (!ok) freeSim()
  }

  function resize(w, h) {
    W = w
    H = h
    const pr = Math.min(window.devicePixelRatio || 1, 1.5) * quality
    canvas.width = Math.max(1, Math.round(w * pr))
    canvas.height = Math.max(1, Math.round(h * pr))
    makeSim()
  }

  /** Lower the render resolution one notch; false once it is as low as it goes. */
  function degrade() {
    if (quality <= 0.4) return false
    quality = Math.max(0.4, quality - 0.12)
    const pr = Math.min(window.devicePixelRatio || 1, 1.5) * quality
    canvas.width = Math.max(1, Math.round(W * pr))
    canvas.height = Math.max(1, Math.round(H * pr))
    return true
  }

  /** Drop something into the water at a screen point. radius in world units, strength in height. */
  function drop(x, y, radius = 0.03, strength = 0.004) {
    if (!simOn) return
    const [wx, wz] = toWater(x, y)
    const u = (wx - area.xMin) / area.xRange, v = (wz - area.zMin) / area.zRange
    if (u < -0.05 || u > 1.05 || v < -0.05 || v > 1.05) return
    if (drops.length >= MAX_DROPS) drops.shift()
    drops.push([u, v, radius, strength])
  }

  /** A long swell rolling in from the bottom (dir > 0, scrolling down) or the top. */
  function swell(dir, strength) {
    if (!simOn) return
    line = [dir > 0 ? 0.96 : 0.04, 0.018, Math.min(0.012, strength)]
  }

  const dropBuf = new Float32Array(MAX_DROPS * 4)

  function simStep(shiftTexels, first) {
    const src = sim.cur, dst = 1 - sim.cur
    gl.bindFramebuffer(gl.FRAMEBUFFER, sim.fbo[dst])
    gl.viewport(0, 0, sim.w, sim.h)
    gl.useProgram(step.p)
    gl.activeTexture(gl.TEXTURE0)
    gl.bindTexture(gl.TEXTURE_2D, sim.tex[src])
    gl.uniform1i(step.u.uState, 0)
    gl.uniform2f(step.u.uTexel, 1 / sim.w, 1 / sim.h)
    gl.uniform1f(step.u.uShift, shiftTexels / sim.h)
    gl.uniform2f(step.u.uWorld, area.xRange, area.zRange)
    const count = first ? drops.length : 0
    if (count) {
      dropBuf.fill(0)
      drops.forEach((d, i) => dropBuf.set(d, i * 4))
      gl.uniform4fv(step.u.uDrops, dropBuf)
      drops.length = 0
    }
    gl.uniform1i(step.u.uCount, count)
    gl.uniform3f(step.u.uLine, ...(first && line ? line : [0, 1, 0]))
    gl.uniform1f(step.u.uSeed, Math.random() * 100)
    if (first) line = null
    gl.drawArrays(gl.TRIANGLES, 0, 3)
    sim.cur = dst
  }

  /** now: seconds, scrollY: px, chop: 1 = calm, more = rougher. */
  function frame({ now, scrollY = 0, chop = 1 }) {
    gl.bindVertexArray(vao)
    const camZ = scrollY * PARALLAX

    // the searchlight drifts in slow loops over the water
    const far = toWater(W * 0.5, H * 0.08)[1], near = toWater(W * 0.5, H * 0.92)[1]
    const xHalf = toWater(W, H * 0.5)[0]
    const poolX = Math.sin(now * 0.083) * xHalf * 0.6 + Math.sin(now * 0.21) * xHalf * 0.1
    const poolZ = near + (far - near) * (0.42 + 0.2 * Math.sin(now * 0.061 + 1.3))
    const poolR = 0.16 + 0.04 * Math.sin(now * 0.37)

    if (simOn) {
      if (lastCamZ === null) lastCamZ = camZ
      shiftAcc += (camZ - lastCamZ) / sim.texelWorld
      lastCamZ = camZ
      let shift = Math.trunc(shiftAcc)
      shiftAcc -= shift
      shift = Math.max(-sim.h, Math.min(sim.h, shift))
      if (!still && now - pingAt > PING_EVERY) {
        pingAt = now
        ping = [poolX, poolZ]
        const u = (poolX - area.xMin) / area.xRange, v = (poolZ - area.zMin) / area.zRange
        drops.push([u, v, 0.05, 0.05])
        if (drops.length > MAX_DROPS) drops.shift()
      }
      simStep(-shift, true)
      simStep(0, false)
    } else if (!still && now - pingAt > PING_EVERY) {
      pingAt = now
      ping = [poolX, poolZ]
    }

    gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    gl.viewport(0, 0, canvas.width, canvas.height)
    gl.useProgram(render.p)
    gl.activeTexture(gl.TEXTURE0)
    if (simOn) gl.bindTexture(gl.TEXTURE_2D, sim.tex[sim.cur])
    gl.uniform1i(render.u.uState, 0)
    gl.uniform2f(render.u.uTexel, simOn ? 1 / sim.w : 0, simOn ? 1 / sim.h : 0)
    gl.uniform2f(render.u.uRes, canvas.width, canvas.height)
    gl.uniform1f(render.u.uTime, now)
    gl.uniform1f(render.u.uCamZ, camZ)
    gl.uniform1f(render.u.uChop, chop)
    gl.uniform1f(render.u.uSimOn, simOn ? 1 : 0)
    gl.uniform4f(render.u.uArea, area.xMin, area.xRange, area.zMin, area.zRange)
    gl.uniform4f(render.u.uPool, poolX, poolZ, poolR, still ? 0.6 : 1)
    const age = (now - pingAt) / PING_LIFE
    gl.uniform4f(render.u.uPing, ping[0], ping[1], Math.min(age, 1), !still && age < 1 ? 1 : 0)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  function dispose() {
    freeSim()
    gl.deleteProgram(render.p)
    if (step) gl.deleteProgram(step.p)
    gl.deleteShader(vs)
    gl.deleteVertexArray(vao)
  }

  return { frame, drop, swell, resize, degrade, dispose, get ripples() { return simOn } }
}
