// The story on the opening river, in 3D over the water shader (RiverHero
// draws the water; this draws what is on it). The AI boat comes out of the
// screen and splashes down, the AI drone flies in over your head, and then
// they work: the drone sweeps the river with its camera cone, locks onto a
// piece of floating plastic (the view pushes in on it), and the boat steers
// over, runs it up its conveyor ramp and moves on to the next. A click on
// the water throws in another piece. Loaded on demand: three.js and the two
// models stay out of the first download.
import * as THREE from 'three'
import { buildJalDhara } from '../lib/jalDharaBoat'
import { buildDrone, makeTextures } from '../lib/droneIntro'

const SUN = new THREE.Vector3(0.24, 0.06, -1).normalize()
const BOAT_SCALE = 0.5
const DRONE_SCALE = 0.5
const DRONE_ALT = 2.15
const AREA = { x0: 2.4, x1: 6.8, z0: -22, z1: -14 } // where the plastic floats (right of the headline)
export const INTRO_END = 7.6

const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
const ease3 = (k) => 1 - Math.pow(1 - clamp(k, 0, 1), 3)
const smooth = (k) => { k = clamp(k, 0, 1); return k * k * (3 - 2 * k) }
const wrapAngle = (a) => Math.atan2(Math.sin(a), Math.cos(a))
// small seeded random so every visit plays the same opening
let seed = 7
const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646 }

function sunsetEnv(renderer) {
  const c = document.createElement('canvas')
  c.width = 512; c.height = 256
  const g = c.getContext('2d')
  const grd = g.createLinearGradient(0, 0, 0, 256)
  grd.addColorStop(0, '#0a1230'); grd.addColorStop(0.36, '#4a2436'); grd.addColorStop(0.48, '#e07a3a')
  grd.addColorStop(0.505, '#3a2418'); grd.addColorStop(1, '#0d0a09')
  g.fillStyle = grd; g.fillRect(0, 0, 512, 256)
  const u = Math.atan2(SUN.z, SUN.x) / (2 * Math.PI) + 0.5
  const v = Math.asin(SUN.y) / Math.PI + 0.5
  const sx = u * 512, sy = (1 - v) * 256
  const rg = g.createRadialGradient(sx, sy, 0, sx, sy, 70)
  rg.addColorStop(0, 'rgba(255,240,210,1)'); rg.addColorStop(0.12, 'rgba(255,175,95,0.85)'); rg.addColorStop(1, 'rgba(255,120,60,0)')
  g.fillStyle = rg; g.fillRect(0, 0, 512, 256)
  const tex = new THREE.CanvasTexture(c)
  tex.mapping = THREE.EquirectangularReflectionMapping
  tex.colorSpace = THREE.SRGBColorSpace
  const pm = new THREE.PMREMGenerator(renderer)
  const env = pm.fromEquirectangular(tex).texture
  tex.dispose(); pm.dispose()
  return env
}

// three kinds of rubbish, a little crumpled so they read as real
function makePlastic(kind, env) {
  const g = new THREE.Group()
  if (kind === 0) {
    const mat = new THREE.MeshPhysicalMaterial({ color: 0xa8d8ff, roughness: 0.12, metalness: 0, transparent: true, opacity: 0.78, clearcoat: 1, envMap: env, envMapIntensity: 1.4 })
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.055, 0.24, 14), mat)
    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.05, 0.06, 12), mat)
    neck.position.y = 0.15
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.024, 0.024, 0.03, 10), new THREE.MeshStandardMaterial({ color: 0x1d6fd8, roughness: 0.4, envMap: env }))
    cap.position.y = 0.195
    const label = new THREE.Mesh(new THREE.CylinderGeometry(0.0565, 0.0565, 0.08, 14, 1, true), new THREE.MeshStandardMaterial({ color: 0xe8412c, roughness: 0.5, envMap: env }))
    g.add(body, neck, cap, label)
    g.rotation.z = Math.PI / 2
    g.userData.label = 'Plastic bottle'
  } else {
    const geo = new THREE.IcosahedronGeometry(kind === 1 ? 0.13 : 0.09, 2)
    const p = geo.attributes.position
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i), z = p.getZ(i)
      const n = 0.72 + 0.28 * Math.sin(x * 41 + y * 23) * Math.cos(z * 37 - x * 11)
      p.setXYZ(i, x * n, y * n * (kind === 1 ? 0.38 : 0.3), z * n)
    }
    geo.computeVertexNormals()
    const mat = kind === 1
      ? new THREE.MeshStandardMaterial({ color: 0xf2f0ea, roughness: 0.85, envMap: env, envMapIntensity: 0.9, transparent: true, opacity: 0.92 })
      : new THREE.MeshStandardMaterial({ color: 0xf0a020, roughness: 0.35, metalness: 0.55, envMap: env, envMapIntensity: 1.2 })
    g.add(new THREE.Mesh(geo, mat))
    g.userData.label = kind === 1 ? 'Plastic bag' : 'Snack wrapper'
  }
  return g
}

// the drone camera's view cone and the spot it lights on the water
function makeCone() {
  const geo = new THREE.ConeGeometry(1, 1, 40, 1, true)
  geo.translate(0, -0.5, 0)
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
    uniforms: { uA: { value: 0.0 } },
    vertexShader: 'varying float vY; void main(){ vY = position.y; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
    fragmentShader: 'uniform float uA; varying float vY; void main(){ float a = uA * (0.25 + 0.75 * (-vY)); gl_FragColor = vec4(vec3(1.0,0.86,0.62) * a, a); }',
  })
  const cone = new THREE.Mesh(geo, mat)
  cone.frustumCulled = false
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.92, 1, 64),
    new THREE.MeshBasicMaterial({ color: 0xffe2b0, transparent: true, opacity: 0.0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }),
  )
  ring.rotation.x = -Math.PI / 2
  return { cone, ring }
}

function makeHud(root) {
  const hud = document.createElement('div')
  hud.className = 'vs-hud'
  hud.innerHTML = `
    <svg class="vs-hud-link"><line x1="0" y1="0" x2="0" y2="0"/></svg>
    <div class="vs-hud-lock"><i></i><i></i><i></i><i></i><span class="vs-hud-lab"><b></b><em></em></span></div>
    <div class="vs-hud-tag is-drone"><span class="dot"></span><b>AI drone</b><em>Scanning the river</em></div>
    <div class="vs-hud-tag is-boat"><span class="dot"></span><b>AI boat</b><em>Standing by</em></div>`
  root.appendChild(hud)
  const q = (s) => hud.querySelector(s)
  return {
    el: hud,
    line: q('line'), link: q('.vs-hud-link'),
    lock: q('.vs-hud-lock'), lockName: q('.vs-hud-lab b'), lockPct: q('.vs-hud-lab em'),
    drone: q('.is-drone'), droneSay: q('.is-drone em'),
    boat: q('.is-boat'), boatSay: q('.is-boat em'),
  }
}

export function createStage({ canvas, hudRoot, drop, mobile }) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: !mobile, powerPreference: 'high-performance' })
  renderer.setClearColor(0x000000, 0)
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 0.95
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.localClippingEnabled = false
  const dprCap = mobile ? 1.25 : 1.5
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, dprCap))

  const scene = new THREE.Scene()
  const env = sunsetEnv(renderer)
  scene.environment = env
  scene.fog = new THREE.Fog(0x3a2320, 18, 70)
  scene.add(new THREE.HemisphereLight(0x8a6f9a, 0x2a1a12, 1.1))
  const sun = new THREE.DirectionalLight(0xffb27a, 2.6)
  sun.position.copy(SUN).multiplyScalar(30)
  scene.add(sun)
  const fill = new THREE.DirectionalLight(0xffd9b8, 0.9) // the low sun bouncing back off the water toward us
  fill.position.set(-3, 2, 8)
  scene.add(fill)

  const world = new THREE.Group() // everything that reflects in the river
  scene.add(world)

  // the boat
  const jal = buildJalDhara(env)
  jal.group.scale.setScalar(BOAT_SCALE)
  world.add(jal.group)
  const bowFoot = jal.rampFoot.clone()
  const boat = { pos: new THREE.Vector3(0, 0, -15), heading: Math.PI, speed: 0, target: null, carrying: null, collected: 0, splash: false }

  // the drone
  // the same X-frame quadcopter as the VARUNA GCS app intro (nose +z)
  const D = buildDrone(makeTextures(), env)
  D.drone.updateMatrixWorld(true)
  const dBox = new THREE.Box3().setFromObject(D.drone).getSize(new THREE.Vector3())
  D.drone.scale.setScalar(1.25 / Math.max(dBox.x, dBox.z))
  D.mats.navFront.color.setScalar(4)
  D.mats.accentCyan.color.setRGB(0.45, 2.9, 3.25)
  D.mats.accentPurple.color.setRGB(1.65, 1.08, 2.9)
  D.mats.led.color.setScalar(3)
  D.mats.ledBrow.color.setScalar(3)
  D.mats.prop.opacity = 0.22
  D.mats.discMat.opacity = 0.9
  for (const m of D.mats.envMats) m.envMapIntensity = 1.1 * m.userData.envK
  const quad = { group: D.drone }
  world.add(D.drone)
  const drone = { pos: new THREE.Vector3(0, DRONE_ALT, -17.5), vel: new THREE.Vector3(), heading: Math.PI / 2, look: new THREE.Vector3(), way: null }

  const { cone, ring } = makeCone()
  scene.add(cone, ring) // not mirrored: light in the air doesn't reflect like a solid

  // plastic in the water
  const plastics = []
  const spawn = (x, z, grow = true) => {
    const m = makePlastic(plastics.length % 3, env)
    m.position.set(x, 0.02, z)
    m.userData.phase = rnd() * 6.28
    m.userData.spin = (rnd() - 0.5) * 0.4
    m.rotation.y = rnd() * 6.28
    world.add(m)
    plastics.push({ mesh: m, state: 'float', born: grow ? -1 : 0, pct: 86 + Math.round(rnd() * 12) })
  }
  ;[[4.6, -19.4], [5.6, -16.8], [3.0, -21.0], [6.4, -15.4], [2.6, -18.0]].forEach(([x, z]) => spawn(x, z, false))

  const hud = makeHud(hudRoot)
  let width = 2, height = 2
  const camera = new THREE.PerspectiveCamera(36, 1, 0.04, 300)
  camera.rotation.order = 'YXZ'

  // reflections: the world mirrored under y = 0, drawn soft and rippled
  const rt = new THREE.WebGLRenderTarget(2, 2, { samples: 0 })
  const mirrorQuad = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.ShaderMaterial({
      transparent: true, depthTest: false, depthWrite: false,
      uniforms: { tMap: { value: rt.texture }, uT: { value: 0 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: `uniform sampler2D tMap; uniform float uT; varying vec2 vUv;
        void main(){
          vec2 uv = vUv;
          uv.x += sin(uv.y * 160.0 + uT * 2.6) * 0.0025 + sin(uv.y * 47.0 - uT * 1.3) * 0.002;
          vec4 c = texture2D(tMap, uv);
          gl_FragColor = vec4(c.rgb * vec3(0.62, 0.56, 0.52), c.a * 0.55);
        }`,
    }),
  )
  mirrorQuad.frustumCulled = false
  const mirrorScene = new THREE.Scene()
  mirrorScene.add(mirrorQuad)
  const orthoCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  const clipUp = [new THREE.Plane(new THREE.Vector3(0, 1, 0), 0.015)]
  const clipDown = [new THREE.Plane(new THREE.Vector3(0, -1, 0), 0.015)]

  const tmp = new THREE.Vector3(), tmp2 = new THREE.Vector3()
  let found = null // the piece the drone has locked
  let focusAt = -10 // when the view last pushed in
  let lastWake = 0
  let refillAt = -1

  function project(v, out) {
    tmp2.copy(v).project(camera)
    out.x = (tmp2.x * 0.5 + 0.5) * width
    out.y = (0.5 - tmp2.y * 0.5) * height
    out.z = tmp2.z
    return out
  }

  function resize(w, h) {
    width = w; height = h
    renderer.setSize(w, h, false)
    const pr = renderer.getPixelRatio()
    rt.setSize(Math.round(w * pr * 0.5), Math.round(h * pr * 0.5))
    camera.aspect = w / h
    camera.updateProjectionMatrix()
  }

  // ---- the opening ----
  // the camera starts down at the water and rises as the boat sails off
  function camHeight(t) { return t < INTRO_END ? 0.12 + 1.23 * smooth((t - 3.4) / 4.0) : 1.35 }
  let introWake = 0
  function intro(t) {
    // the boat sails out of the screen into the river: its stern fills the view, then it pulls away
    // distance grows geometrically, so it shrinks away at a steady, unhurried pace
    const k = clamp(t / 7.2, 0, 1)
    const e = smooth(k)
    const z = -1.3 * Math.pow(15 / 1.3, e)
    const x = 0
    jal.group.position.set(x, Math.sin(t * 1.1) * 0.012, z)
    const turn = 0
    jal.group.rotation.set(-0.035 + Math.sin(t * 0.8) * 0.015, Math.PI + turn, Math.sin(t * 0.95) * 0.025, 'YXZ')
    boat.pos.set(x, 0, z)
    if (k < 1 && t - introWake > 0.2) {
      introWake = t
      const sx = x - Math.sin(Math.PI + turn) * 0.95, sz = z - Math.cos(Math.PI + turn) * 0.95
      drop(sx, sz, 0.009)
    }
    // the drone flies in over your head
    const kd = smooth((t - 2.8) / 4.4)
    drone.pos.set(0, 1.1 + (DRONE_ALT - 1.1) * kd, 0.6 + (-17.5 - 0.6) * kd)
    quad.group.position.copy(drone.pos)
    quad.group.rotation.set(0.28 * Math.sin(kd * Math.PI), Math.PI, 0, 'YXZ')
  }

  // ---- the work ----
  function work(t, dt) {
    // plastic bobs and drifts down to us; grows in when new
    for (const p of plastics) {
      const m = p.mesh
      if (p.state === 'float' || p.state === 'found') {
        if (p.born < 0) p.born = t
        const g = clamp((t - p.born) / 0.8, 0, 1)
        m.scale.setScalar(p.born === 0 ? 1 : ease3(g))
        m.position.z += dt * 0.025
        m.position.y = 0.015 + Math.sin(t * 1.4 + m.userData.phase) * 0.018
        m.rotation.y += dt * m.userData.spin
      }
    }

    // drone: fly toward a point beside the nearest unseen piece so the cone sweeps across it
    const left = plastics.filter((p) => p.state === 'float')
    if (!drone.way || drone.pos.distanceTo(tmp.set(drone.way.x, DRONE_ALT, drone.way.z)) < 0.4) {
      let best = null, bd = 1e9
      for (const p of left) { const d = p.mesh.position.distanceTo(drone.pos); if (d < bd) { bd = d; best = p } }
      // stop short of it, so the camera cone (1.1 ahead of the drone) sweeps onto it
      drone.aim = best
      if (best) {
        const a = tmp.set(best.mesh.position.x - drone.pos.x, 0, best.mesh.position.z - drone.pos.z)
        const l = Math.max(0.001, a.length())
        drone.way = new THREE.Vector3(best.mesh.position.x - (a.x / l) * 1.3, DRONE_ALT, best.mesh.position.z - (a.z / l) * 1.3)
      } else drone.way = new THREE.Vector3(AREA.x0 + rnd() * (AREA.x1 - AREA.x0), DRONE_ALT, AREA.z0 + rnd() * (AREA.z1 - AREA.z0))
    }
    if (drone.way && found) drone.way.copy(drone.pos) // hover over the find
    const want = tmp.set(drone.way.x - drone.pos.x, 0, drone.way.z - drone.pos.z)
    const dist = want.length()
    const sp = found ? 0 : Math.min(1.7, 0.3 + dist * 0.9)
    want.normalize().multiplyScalar(sp)
    drone.vel.lerp(want, Math.min(1, dt * 1.6))
    drone.pos.addScaledVector(drone.vel, dt)
    drone.pos.y = DRONE_ALT + Math.sin(t * 1.3) * 0.05
    const aimAt = drone.aim && drone.aim.state === 'float' ? drone.aim.mesh.position : null
    if (aimAt || drone.vel.lengthSq() > 0.01) {
      const hd = aimAt ? Math.atan2(-(aimAt.z - drone.pos.z), aimAt.x - drone.pos.x) : Math.atan2(-drone.vel.z, drone.vel.x)
      drone.heading += wrapAngle(hd - drone.heading) * Math.min(1, dt * 2.5)
    }
    if (drone.aim && drone.aim.state !== 'float') { drone.aim = null; drone.way = null }
    quad.group.position.copy(drone.pos)
    // lean into the flight, as a quad does
    const fwd = drone.vel.length()
    quad.group.rotation.set(0.22 * fwd, drone.heading - Math.PI / 2, 0, 'YXZ')

    // camera looks down and ahead
    const lookDir = tmp2.set(Math.cos(drone.heading), 0, -Math.sin(drone.heading))
    drone.look.set(drone.pos.x + lookDir.x * 1.3, 0, drone.pos.z + lookDir.z * 1.3)
    if (found) drone.look.lerp(found.mesh.position, 0.8)
    const coneLen = drone.look.distanceTo(drone.pos)
    const radius = 0.85
    cone.position.copy(drone.pos)
    cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), tmp.copy(drone.look).sub(drone.pos).normalize())
    cone.scale.set(radius, coneLen, radius)
    ring.position.set(drone.look.x, 0.012, drone.look.z)
    ring.scale.setScalar(radius * (1 + 0.06 * Math.sin(t * 6)))

    // detection
    if (!found) {
      for (const p of left) {
        const m = p.mesh.position
        if (Math.hypot(m.x - drone.look.x, m.z - drone.look.z) < radius * 0.95 && t > INTRO_END + 0.6) {
          found = p
          p.state = 'found'
          p.foundAt = t
          focusAt = t
          break
        }
      }
    }

    // the boat goes for the oldest found piece
    if (!boat.target) {
      const next = plastics.find((p) => p.state === 'found' && t - p.foundAt > 1.1)
      if (next) boat.target = next
    }
    const g = jal.group
    let tx = 0, tz = -15
    if (boat.target) { tx = boat.target.mesh.position.x; tz = boat.target.mesh.position.z }
    const dx = tx - boat.pos.x, dz = tz - boat.pos.z
    const d = Math.hypot(dx, dz)
    const wantH = Math.atan2(dx, dz)
    const err = wrapAngle(wantH - boat.heading)
    if (boat.target || d > 0.6) {
      boat.heading += clamp(err, -1, 1) * Math.min(1, dt * 1.4)
      const reach = boat.target ? 0.8 : 0.15
      const v = Math.max(0, Math.cos(err)) * Math.min(0.95, Math.max(0, d - reach) * 0.55 + (boat.target ? 0.25 : 0))
      boat.speed += (v - boat.speed) * Math.min(1, dt * 1.5)
    } else {
      boat.speed += (0 - boat.speed) * Math.min(1, dt * 1.5)
      boat.heading += wrapAngle(Math.PI - boat.heading) * Math.min(1, dt * 0.4)
    }
    boat.pos.x += Math.sin(boat.heading) * boat.speed * dt
    boat.pos.z += Math.cos(boat.heading) * boat.speed * dt
    g.position.set(boat.pos.x, Math.sin(t * 1.1) * 0.012, boat.pos.z)
    g.rotation.set(-0.05 * boat.speed + Math.sin(t * 0.8) * 0.018, boat.heading, Math.sin(t * 0.95) * 0.03 - clamp(err, -1, 1) * 0.06 * boat.speed, 'YXZ')

    // wake: rings off the stern while it moves
    if (boat.speed > 0.12 && t - lastWake > 0.22) {
      lastWake = t
      const sx = boat.pos.x - Math.sin(boat.heading) * 0.95, sz = boat.pos.z - Math.cos(boat.heading) * 0.95
      drop(sx, sz, 0.004 + 0.007 * boat.speed)
    }

    // pick up: the piece meets the foot of the ramp, then rides it up into the bin
    g.updateMatrixWorld()
    if (boat.target && boat.target.state === 'found') {
      const foot = tmp.copy(bowFoot).applyMatrix4(g.matrixWorld)
      if (Math.hypot(foot.x - boat.target.mesh.position.x, foot.z - boat.target.mesh.position.z) < 0.45) {
        const p = boat.target
        p.state = 'collecting'
        p.pickAt = t
        g.attach(p.mesh)
        if (found === p) found = null
        drop(p.mesh.position.x, p.mesh.position.z, 0.012)
      }
    }
    const riding = plastics.find((p) => p.state === 'collecting')
    jal.update(t, dt, riding ? 1 : 0.35)
    if (riding) {
      const k = clamp((t - riding.pickAt) / 1.5, 0, 1)
      jal.rampPoint(k, 0.08 / BOAT_SCALE, riding.mesh.position)
      if (k >= 1) {
        riding.state = 'gone'
        riding.mesh.visible = false
        boat.collected++
        boat.target = null
      }
    }
    if (boat.target && boat.target.state !== 'found') boat.target = null

    // when the river is clean, more drifts in from upstream
    const active = plastics.some((p) => p.state !== 'gone')
    if (!active && refillAt < 0) refillAt = t + 2.5
    if (refillAt > 0 && t > refillAt) {
      refillAt = -1
      for (const p of plastics) p.mesh.parent?.remove(p.mesh)
      plastics.length = 0
      for (let i = 0; i < 5; i++) spawn(AREA.x0 + rnd() * (AREA.x1 - AREA.x0), AREA.z0 + rnd() * 5)
    }
    // anything that drifted past the boat's patch comes back upstream
    for (const p of plastics) if (p.state === 'float' && p.mesh.position.z > -12.5) p.mesh.position.z = AREA.z0

    for (const p of D.props) { p.angle += p.dir * dt * 46; p.blades.rotation.y = p.angle }
  }

  // the push-in when the drone locks on: returns how far in (0..1) and where to look
  function focus(t) {
    const k = t - focusAt
    if (k < 0 || k > 2.6) return null
    const amt = smooth(k / 0.55) * (1 - smooth((k - 1.7) / 0.9))
    const target = found ? found.mesh.position : drone.look
    return { amt, x: (drone.pos.x + target.x) / 2, y: (drone.pos.y * 0.45), z: (drone.pos.z + target.z) / 2 }
  }

  function hudFrame(t, introDone) {
    const s = new THREE.Vector3()
    const show = introDone
    hud.el.classList.toggle('is-on', show)
    if (!show) return
    project(tmp.copy(drone.pos).setY(drone.pos.y + 0.5), s)
    hud.drone.style.transform = `translate3d(${s.x.toFixed(1)}px, ${s.y.toFixed(1)}px, 0)`
    hud.droneSay.textContent = found ? 'Plastic found' : 'Scanning the river'
    hud.drone.classList.toggle('is-alert', !!found)
    project(tmp.copy(boat.pos).setY(1.0), s)
    hud.boat.style.transform = `translate3d(${s.x.toFixed(1)}px, ${s.y.toFixed(1)}px, 0)`
    const riding = plastics.some((p) => p.state === 'collecting')
    hud.boatSay.textContent = riding ? 'Collecting' : boat.target ? 'On its way' : boat.collected ? `${boat.collected} collected` : 'Standing by'
    hud.boat.classList.toggle('is-alert', riding || !!boat.target)

    const lockP = found || boat.target
    if (lockP && lockP.state === 'found') {
      const m = lockP.mesh.position
      project(m, s)
      const dist = camera.position.distanceTo(m)
      const size = clamp((0.34 / dist) * (height / (2 * Math.tan((camera.fov * Math.PI) / 360))), 26, 140)
      const since = t - lockP.foundAt
      const snap = 1 + 0.9 * Math.exp(-since * 7)
      hud.lock.style.transform = `translate3d(${s.x.toFixed(1)}px, ${s.y.toFixed(1)}px, 0) scale(${snap.toFixed(3)})`
      hud.lock.style.setProperty('--sz', `${size.toFixed(1)}px`)
      hud.lock.classList.add('is-on')
      hud.lockName.textContent = lockP.mesh.userData.label
      hud.lockPct.textContent = `${Math.min(lockP.pct, Math.round(40 + since * 160))}%`
      const a = project(tmp.copy(drone.pos), new THREE.Vector3())
      hud.line.setAttribute('x1', a.x.toFixed(1)); hud.line.setAttribute('y1', a.y.toFixed(1))
      hud.line.setAttribute('x2', s.x.toFixed(1)); hud.line.setAttribute('y2', s.y.toFixed(1))
      hud.link.classList.add('is-on')
    } else {
      hud.lock.classList.remove('is-on')
      hud.link.classList.remove('is-on')
    }
  }

  let introDone = false
  return {
    INTRO_END,
    resize,
    /** compile every shader now, so the opening doesn't stutter on its first frames */
    warm() {
      intro(0)
      renderer.compile(scene, camera)
      renderer.compile(mirrorScene, orthoCam)
    },
    /** advance the story; returns a camera push-in for the water to match, or null */
    update(t, dt) {
      if (t < INTRO_END) intro(t)
      else {
        if (!introDone) { introDone = true; boat.pos.copy(jal.group.position); boat.heading = Math.PI; drone.heading = Math.PI / 2 }
        work(t, dt)
      }
      if (t < INTRO_END) { for (const p of D.props) { p.angle += p.dir * dt * 46; p.blades.rotation.y = p.angle }; jal.update(t, dt, 0.5) }
      cone.material.uniforms.uA.value = 0.3 * smooth((t - INTRO_END + 0.4) / 0.8)
      ring.material.opacity = 0.55 * smooth((t - INTRO_END + 0.4) / 0.8)
      const f = focus(t)
      return { h: camHeight(t), f, intro: t < INTRO_END }
    },
    render(cam, t) {
      const [h, pitch, yaw, focal] = cam
      camera.position.set(0, h, 0)
      camera.rotation.set(pitch, -yaw, 0)
      const fov = (2 * Math.atan(0.5 / focal) * 180) / Math.PI
      if (Math.abs(camera.fov - fov) > 1e-3) { camera.fov = fov; camera.updateProjectionMatrix() }
      camera.updateMatrixWorld()
      // 1) the mirrored world into the reflection buffer
      world.scale.y = -1
      cone.visible = ring.visible = false
      renderer.clippingPlanes = clipDown
      renderer.setRenderTarget(rt)
      renderer.setClearColor(0x000000, 0)
      renderer.clear()
      renderer.render(scene, camera)
      // 2) the reflection onto the screen, then the world itself
      world.scale.y = 1
      cone.visible = ring.visible = true
      renderer.setRenderTarget(null)
      renderer.clippingPlanes = []
      renderer.autoClear = false
      renderer.clear()
      mirrorQuad.material.uniforms.uT.value = t
      renderer.render(mirrorScene, orthoCam)
      renderer.clippingPlanes = clipUp
      renderer.render(scene, camera)
      renderer.clippingPlanes = []
      renderer.autoClear = true
      hudFrame(t, introDone)
    },
    /** a click on the water throws in another piece */
    addPlastic(x, z) {
      if (z > -6 || z < -30 || plastics.filter((p) => p.state !== 'gone').length > 9) return false
      spawn(x, z)
      return true
    },
    dispose() {
      hud.el.remove()
      jal.dispose()
      rt.dispose()
      env.dispose()
      renderer.dispose()
    },
  }
}
