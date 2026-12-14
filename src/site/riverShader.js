// A river at sunset, drawn per pixel: every pixel's view ray either rises
// into the sky (gradient, sun, thin clouds, the far tree line) or lands on
// the water, where layered waves and the visitor's ripples bend the surface,
// and the surface mixes its reflection of the sky with the dark water under
// it by the Fresnel law. Nothing here is a video or a picture.

export const VERT = `#version 300 es
in vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.0, 1.0); }
`

export const DROPS = 24

export const FRAG = `#version 300 es
precision highp float;
out vec4 outColor;
uniform vec2 uRes;
uniform float uTime;
uniform vec4 uCam;     // x = height, y = pitch, z = yaw, w = lens (focal length)
uniform vec4 uDrop[${DROPS}]; // x, z = where; z of vec = start time; w = strength

const vec3 SUN = normalize(vec3(0.24, 0.06, -1.0));
const float H = 0.16;

float hash(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}
float fbm(vec2 p) {
  float v = 0.0, a = 0.5;
  for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.03 + 17.1; a *= 0.5; }
  return v;
}

// the sky without the far bank
vec3 skyBase(vec3 rd) {
  float y = max(rd.y, 0.0);
  vec3 hor = vec3(0.95, 0.38, 0.13);
  vec3 mid = vec3(0.26, 0.11, 0.17);
  vec3 zen = vec3(0.012, 0.022, 0.07);
  vec3 c = mix(hor, mid, smoothstep(0.0, 0.07, y));
  c = mix(c, zen, smoothstep(0.03, 0.30, y));
  float s = max(dot(rd, SUN), 0.0);
  c += vec3(1.0, 0.50, 0.22) * pow(s, 8.0) * 0.35;
  c += vec3(1.0, 0.68, 0.38) * pow(s, 90.0) * 0.8 + vec3(1.0, 0.8, 0.55) * pow(s, 900.0) * 1.5;
  c += vec3(1.0, 0.92, 0.75) * smoothstep(0.99986, 0.99993, s) * 14.0;
  // thin evening clouds, lit from below near the sun
  if (rd.y > 0.0) {
    vec2 q = rd.xz / (rd.y + 0.06);
    q = q * vec2(0.35, 1.6) + vec2(uTime * 0.012, 0.0);
    float cl = fbm(q);
    cl = smoothstep(0.52, 0.82, cl) * smoothstep(0.012, 0.06, rd.y) * (1.0 - smoothstep(0.22, 0.45, rd.y));
    vec3 cc = mix(vec3(0.30, 0.17, 0.22), vec3(1.0, 0.58, 0.32), pow(s, 3.0));
    c = mix(c, cc, cl * 0.75);
  }
  return c;
}

// the far bank: a hazy line of trees along the horizon
float bankHeight(vec3 rd) {
  float az = atan(rd.x, -rd.z);
  return 0.010 + 0.016 * fbm(vec2(az * 7.0, 1.3)) + 0.007 * fbm(vec2(az * 38.0, 4.1)) - 0.008;
}
vec3 sky(vec3 rd) {
  vec3 c = skyBase(rd);
  float bh = bankHeight(rd);
  if (rd.y < bh) {
    vec3 haze = skyBase(vec3(rd.x, 0.0, rd.z));
    vec3 trees = vec3(0.045, 0.040, 0.060);
    c = mix(trees, haze, 0.38 + 0.25 * smoothstep(bh - 0.012, bh, rd.y));
  }
  return c;
}

// layered travelling waves with sharp crests; fewer far away
float waves(vec2 p, float t, int n) {
  p.y += t * 0.32; // the current runs toward you
  float h = 0.0, w = 0.0, a = 1.0, f = 0.55, ang = 0.6;
  for (int i = 0; i < 10; i++) {
    if (i >= n) break;
    vec2 d = vec2(cos(ang), sin(ang));
    float x = dot(d, p) * f + t * sqrt(f) * 1.25;
    h += exp(sin(x) - 1.0) * a;
    w += a;
    a *= 0.76; f *= 1.31; ang += 2.399;
  }
  return h / w;
}

float ripples(vec2 p) {
  float h = 0.0;
  for (int i = 0; i < ${DROPS}; i++) {
    vec4 d = uDrop[i];
    float age = uTime - d.z;
    if (age < 0.0 || age > 7.0 || d.w <= 0.0) continue;
    float r = length(p - d.xy);
    float x = r - age * 1.05;
    float env = exp(-x * x * 5.0) * exp(-age * 0.55) / (1.0 + r * 1.2);
    h += sin(x * 23.0) * env * d.w;
  }
  return h;
}

float surface(vec2 p, int n) { return H * waves(p, uTime, n) + ripples(p); }

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;
  float cp = cos(uCam.y), sp = sin(uCam.y), cy = cos(uCam.z), sy = sin(uCam.z);
  vec3 fwd = vec3(sy * cp, sp, -cy * cp);
  vec3 right = normalize(cross(fwd, vec3(0.0, 1.0, 0.0)));
  vec3 up = cross(right, fwd);
  vec3 rd = normalize(fwd * uCam.w + right * uv.x + up * uv.y);
  vec3 ro = vec3(0.0, uCam.x, 0.0);

  vec3 col;
  if (rd.y >= -0.0005) {
    col = sky(rd);
  } else {
    float t = -ro.y / rd.y;
    vec2 p = ro.xz + rd.xz * t;
    int n = t < 18.0 ? 10 : (t < 60.0 ? 7 : 4);
    float e = 0.012 + t * 0.0018;
    float hx = surface(p - vec2(e, 0.0), n) - surface(p + vec2(e, 0.0), n);
    float hz = surface(p - vec2(0.0, e), n) - surface(p + vec2(0.0, e), n);
    vec3 nrm = normalize(vec3(hx, 2.0 * e, hz));
    nrm = normalize(mix(nrm, vec3(0.0, 1.0, 0.0), smoothstep(40.0, 260.0, t) * 0.55));

    vec3 v = -rd;
    float fres = 0.02 + 0.98 * pow(1.0 - max(dot(nrm, v), 0.0), 5.0);
    vec3 rr = reflect(rd, nrm);
    rr.y = max(rr.y, 0.001);
    vec3 refl = sky(rr);

    // under the surface: dark river water, a little light through the crests
    float crest = waves(p, uTime, 5);
    vec3 body = vec3(0.006, 0.018, 0.022);
    body += vec3(0.05, 0.075, 0.055) * pow(crest, 3.0) * max(dot(nrm, SUN) + 0.4, 0.0);
    col = mix(body, refl, fres);

    float s = max(dot(rr, SUN), 0.0);
    col += vec3(1.0, 0.72, 0.42) * (pow(s, 1400.0) * 40.0 + pow(s, 160.0) * 1.4);

    float fog = 1.0 - exp(-t * 0.0055);
    col = mix(col, sky(vec3(rd.x, 0.0, rd.z)), fog);
  }

  // film response, then a soft vignette
  col *= 0.82;
  col = col * (2.51 * col + 0.03) / (col * (2.43 * col + 0.59) + 0.14);
  col = pow(clamp(col, 0.0, 1.0), vec3(0.92));
  vec2 q = gl_FragCoord.xy / uRes;
  col *= 0.55 + 0.45 * pow(16.0 * q.x * q.y * (1.0 - q.x) * (1.0 - q.y), 0.18);
  outColor = vec4(col, 1.0);
}
`

// The same camera in JS, so a pointer on the screen can be turned into a
// point on the water.
export function screenToWater(x, y, w, h, cam) {
  const [height, pitch, yaw, focal = 1.55] = cam
  const u = (x - 0.5 * w) / h
  const v = (0.5 * h - y) / h
  const cp = Math.cos(pitch), sp = Math.sin(pitch), cy = Math.cos(yaw), sy = Math.sin(yaw)
  const fwd = [sy * cp, sp, -cy * cp]
  let right = [-fwd[2], 0, fwd[0]] // cross(fwd, up)
  const rl = Math.hypot(right[0], right[2]) || 1
  right = [right[0] / rl, 0, right[2] / rl]
  const up = [
    right[1] * fwd[2] - right[2] * fwd[1],
    right[2] * fwd[0] - right[0] * fwd[2],
    right[0] * fwd[1] - right[1] * fwd[0],
  ]
  const rd = [0, 1, 2].map((i) => fwd[i] * focal + right[i] * u + up[i] * v)
  if (rd[1] >= -0.01) return null
  const t = -height / rd[1]
  if (t > 60) return null
  return [rd[0] * t, rd[2] * t]
}
