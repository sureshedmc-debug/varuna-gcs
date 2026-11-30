// VARUNA boat API client — talks to the boat's Raspberry Pi (boat-pi/ backend).
//
// The boat is a second vehicle with its own backend and its own address, so
// it has its own base URL, resolved at runtime like the drone's (client.js):
//   1. localStorage 'varuna.boatBase'  (browser: set from System → Boat connection)
//   2. build-time VITE_BOAT_BASE       (the hosted web build: Render's /boat)
//   3. '/boat'                         (default: same-origin proxy)
//
// The default goes through a proxy that strips the '/boat' prefix: the desktop
// app's built-in server (electron/server.cjs, address saved in its settings)
// and the Vite dev server (VITE_DEV_BOAT_TARGET). So the browser only ever
// talks to its own origin — no CORS, no hardcoded host in the bundle.
//
// Every reply from a real boat carries `vehicle: "boat"`. The app checks it
// before enabling any boat command, so a mistyped address that points at the
// drone's Pi can never receive boat commands.

import { requestUrl, testConnection } from './client'

export const BOAT_PROXY_BASE = '/boat'
const KEY = 'varuna.boatBase'

function trimSlash(s) {
  return String(s || '').replace(/\/+$/, '')
}

export function getBoatBase() {
  try {
    const o = localStorage.getItem(KEY)
    if (o) return trimSlash(o)
  } catch {
    /* private mode */
  }
  // The hosted web build (Vercel) sets this to the Render backend's /boat, so
  // the boat's WebSocket and video go straight there (Vercel can't proxy them).
  if (import.meta.env && import.meta.env.VITE_BOAT_BASE) return trimSlash(import.meta.env.VITE_BOAT_BASE)
  return BOAT_PROXY_BASE
}

/** '' (or the proxy path) = use the same-origin '/boat' proxy. */
export function setBoatBase(v) {
  try {
    const clean = trimSlash(v)
    if (!clean || clean === BOAT_PROXY_BASE) localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, clean)
  } catch {
    /* private mode */
  }
}

function boatUrl(path) {
  return getBoatBase() + path
}

const req = (path, opts) => requestUrl(boatUrl(path), opts)
const post = (path, body, timeout) => req(path, { method: 'POST', body, timeout })

// Since 2026-12-01 the boat link can be the boat hub on this laptop (boat-hub/,
// replies carry `hub: true`): the boat has no brain, and the AI captain runs in
// this app (lib/laptopCaptain.js). The Boat tab's and the assistant's drive
// commands below then start / stop that captain instead of calling the old boat.
let hubMode = false
export const isBoatHub = () => hubMode
function noteHub(r) {
  if (r && typeof r === 'object' && !r._httpError && r.vehicle === 'boat') hubMode = r.hub === true
  return r
}

export const boatApi = {
  ping: () => req('/api/ping', { timeout: 8000 }).then(noteHub),
  health: () => req('/api/health'),
  info: () => req('/api/boat/info'),
  piMetrics: () => req('/api/system/pi'),
  telemetry: () => req('/api/telemetry').then(noteHub),
  track: (limit = 300) => req(`/api/telemetry/history?limit=${limit}`),

  // Boat control. The backend answers {success, message}; a rejected command
  // (e.g. a Pixhawk pre-arm failure) comes back with success:false + reason.
  arm: (arm) => post('/api/mavlink/arm', { arm }, 15000),
  setMode: (mode) => post('/api/mavlink/mode', { mode }, 15000),
  hold: () => post('/api/mavlink/hold', undefined, 15000),
  rtl: () => post('/api/mavlink/rtl', undefined, 15000),
  emergencyStop: () => post('/api/mavlink/stop', undefined, 20000),
  // Instant brake (L1 + R1): force-disarm first, then roller off and HOLD.
  brake: () => post('/api/mavlink/brake', undefined, 15000),

  // Live collect: the boat goes after the drone's finds as they come, in GUIDED,
  // with no planned mission (boat-pi/live_collect.py).
  liveStatus: () => req('/api/live/status', { timeout: 10000 }),
  // Boat Ops (boat_extras.py): phone GPS + Pixhawk, banners, automatic scoop, event log
  // The boat hub (boat-hub/boat_hub.py): the Pixhawk's MAVLink through the boat phone (TCP 5760) + its camera.
  trainerStatus: () => req('/api/trainer/status', { timeout: 5000 }),
  trainerStop: () => post('/api/trainer/stop', undefined, 5000),
  trainerSettings: () => req('/api/trainer/settings', { timeout: 5000 }),
  setTrainerSettings: (patch) => post('/api/trainer/settings', patch, 8000),
  // The pool captain learns the boat (boat-hub/pool_pilot.py): learn while you drive, then train.
  captainLearnStatus: () => req('/api/captain/learn', { timeout: 5000 }),
  captainLearn: (on) => post('/api/captain/learn', { on }, 8000),
  captainSeen: (items) => post('/api/captain/seen', { items }, 5000),
  captainTrain: () => post('/api/captain/train', {}, 120000),
  captainForget: () => post('/api/captain/forget', {}, 8000),
  opsStatus: () => req('/api/ops/status', { timeout: 5000 }),
  opsSettings: (patch) => post('/api/ops/settings', patch, 10000),
  opsScoop: (action) => post('/api/ops/scoop', { action }, 10000),
  // The camera saw plastic come into the scoop: the Pixhawk lifts it (Auto scoop ON).
  scoopAuto: (label) => post('/api/scoop/auto', { label }, 5000),
  opsMotor: (action) => post('/api/ops/motor', { action }, 10000),
  opsAlert: (action) => post('/api/ops/alert', { action }, 10000),
  // The AI captain on the boat phone: the laptop can only STOP it (full control is switched on at the phone).
  opsCaptainStop: () => post('/api/ops/captain', { action: 'stop' }, 10000),
  liveTargets: (targets) => post('/api/live/targets', { targets }, 15000),
  liveStart: ({ whenEmpty = 'wait', speedMps } = {}) => post('/api/live/start', { when_empty: whenEmpty, speed_mps: speedMps }, 30000),
  livePause: () => post('/api/live/pause', undefined, 15000),
  liveStop: (rtl = false) => post('/api/live/stop', { rtl }, 15000),
  liveSkip: (id) => post('/api/live/skip', { id }, 10000),
  liveClear: () => post('/api/live/clear', undefined, 10000),
  liveRetry: (id) => post('/api/live/retry', { id }, 10000),

  // The intake roller: on = true / false, or no argument to toggle (R1 on the controller).
  collector: (on) => post('/api/collector', on === undefined ? {} : { on }, 10000),

  // The two extra servos (1 or 2): on = true / false, or no argument to toggle
  // (D-pad left / right). With a transmitter, the app holds a servo it moved
  // until it is given back (servoRelease, D-pad down).
  servo: (n, on) => post('/api/servo', on === undefined ? { servo: n } : { servo: n, on }, 10000),
  servoRelease: (n) => post('/api/servo/release', n === undefined ? {} : { servo: n }, 10000),
  servosSetup: () => req('/api/servos/setup', { timeout: 15000 }),
  fixServosSetup: () => post('/api/servos/setup', undefined, 20000),

  // Motor matching: spin one thruster at an exact signal (the Pixhawk stops it
  // itself), then save where it starts turning.
  motors: () => req('/api/pixhawk/motors', { timeout: 30000 }),
  motorTest: (motor, pwm, seconds = 2) => post('/api/pixhawk/motor_test', { motor, pwm, seconds }, 15000),
  motorStart: (motor, pwm) => post('/api/pixhawk/motor_start', { motor, pwm }, 30000),

  // Collection missions. Upload runs the MAVLink mission protocol on the Pi,
  // which can take a few seconds over a 57600-baud telemetry link.
  missionUpload: ({ name, waypoints, holdS, speedMps, homing = true, measureAtFirst = false }) =>
    post('/api/mission/upload', {
      name, waypoints, hold_s: holdS, speed_mps: speedMps, rtl: true,
      homing, measure_at_first: measureAtFirst,
    }, 45000),
  missionStart: () => post('/api/mission/start', undefined, 25000),
  missionPause: () => post('/api/mission/pause', undefined, 15000),
  missionClear: () => post('/api/mission/clear', undefined, 10000),
  missionStatus: () => req('/api/mission/status'),

  // Mission tab -> Boat: a planned mission in YOUR order (like Mission Planner), driven
  // by the Pixhawk in AUTO. Upload reads it back from the Pixhawk to check it.
  planStatus: () => req('/api/plan/status', { timeout: 5000 }),
  planUpload: (name, waypoints, options) => post('/api/plan/upload', { name, waypoints, options }, 60000),
  planStart: (fromWp) => post('/api/plan/start', fromWp ? { from_wp: fromWp } : {}, 20000),
  planPause: () => post('/api/plan/pause', undefined, 15000),
  planRtl: () => post('/api/plan/rtl', undefined, 15000),
  planRead: () => req('/api/plan/read', { timeout: 45000 }),
  missionList: () => req('/api/mission/list'),

  // Boat camera. The AI runs in this app; the boat decides what to do with it.
  cameraStatus: () => req('/api/camera/status'),
  visionStatus: () => req('/api/vision/status'),
  visionConfig: () => req('/api/vision/config'),
  setVisionConfig: (patch) => post('/api/vision/config', patch, 10000),
  observe: (body) => req('/api/vision/observe', { method: 'POST', body, timeout: 3000 }),

  // Catch counter
  catchSummary: (limit = 40) => req(`/api/catch?limit=${limit}`),
  catchItem: (item) => post('/api/catch/item', item, 8000),
  emptyBin: () => post('/api/catch/empty', undefined, 8000),

  // Wildlife-safe mode
  wildlife: (limit = 30) => req(`/api/wildlife?limit=${limit}`),
  wildlifeAction: (action) => post('/api/wildlife/action', { action }, 15000),

  // Water quality (turbidity)
  waterStatus: () => req('/api/water/status'),
  waterTrack: (limit = 4000) => req(`/api/water/track?limit=${limit}`),
  waterReadings: (limit = 100) => req(`/api/water/readings?limit=${limit}`),
  waterMeasure: () => post('/api/water/measure', undefined, 15000),
  waterCalibrate: (action, ntu) => post('/api/water/calibrate', { action, ntu }, 10000),

  // Driving by game controller: the Pixhawk's radio failsafe (what stops the
  // boat if its Pi dies, with no RC transmitter).
  failsafe: () => req('/api/pixhawk/failsafe', { timeout: 15000 }),
  fixFailsafe: () => post('/api/pixhawk/failsafe/fix', undefined, 20000),

  // Simulator only
  simDetections: (frameTime) => req(`/api/sim/detections?frame_time=${frameTime}`, { timeout: 3000 }),
  simDuck: (aheadM = 9) => post(`/api/sim/duck?ahead_m=${aheadM}`, undefined, 5000),
}

// With the boat hub (Pixhawk boat, 2026-12-02): in the pool the app's own camera
// captain drives (RC override through the hub); outdoors the hub hands the drone's
// GPS finds to the Pixhawk as an AUTO mission. Start asks the hub which one; every
// stop stops BOTH (the captain here at once, then the hub puts the Pixhawk in HOLD).
// Loaded on first use (laptopCaptain imports this file, so not at the top).
const captain = () => import('../lib/laptopCaptain')
function viaCaptain(name, fn) {
  const orig = boatApi[name]
  boatApi[name] = (...args) => (hubMode ? fn(orig, ...args) : orig(...args))
}
async function stopBoth(orig, why, opts, ...args) {
  try {
    ;(await captain()).stopCaptain(why, opts)
  } catch {
    /* the hub stop below still runs */
  }
  return orig(...args)
}
viaCaptain('liveStart', async (orig, ...args) => {
  const r = await orig(...args)
  if (r?.use_captain) return (await captain()).startCaptain()
  return r
})
viaCaptain('livePause', (orig) => stopBoth(orig, 'Pause pressed', { paused: true }))
viaCaptain('hold', (orig) => stopBoth(orig, 'Stop pressed'))
viaCaptain('brake', (orig) => stopBoth(orig, 'Brake pressed'))
viaCaptain('emergencyStop', (orig) => stopBoth(orig, 'Emergency stop'))
viaCaptain('opsCaptainStop', (orig) => stopBoth(orig, 'Stop captain pressed'))
viaCaptain('liveStop', (orig, rtl) => stopBoth(orig, rtl ? 'Home pressed' : 'Stop pressed', undefined, rtl))
viaCaptain('rtl', (orig) => stopBoth(orig, 'Home pressed'))

/** URLs the browser loads directly (stream, photos). */
export const boatUrls = {
  video: () => boatUrl('/video_feed'),
  snapshot: () => boatUrl(`/api/camera/snapshot?t=${Date.now()}`),
  catchPhoto: (id) => boatUrl(`/api/catch/photo/${encodeURIComponent(id)}`),
  wildlifePhoto: (id) => boatUrl(`/api/wildlife/photo/${encodeURIComponent(id)}`),
  liveReference: (id) => boatUrl(`/api/live/reference?id=${encodeURIComponent(id)}`),
}

/** WebSocket URL for live boat telemetry, following the configured base. */
export function boatWsUrl() {
  const base = getBoatBase()
  if (/^https?:\/\//i.test(base)) return base.replace(/^http/i, 'ws') + '/api/ws'
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}${base}/api/ws`
}

/** The game controller's socket (sticks → boat), next to the telemetry one. */
export function boatDriveUrl() {
  return boatWsUrl().replace(/\/api\/ws$/, '/api/drive')
}

/** True only when a reply really came from a VARUNA boat backend. */
export function isBoatReply(res) {
  return !!res && !res._httpError && res.vehicle === 'boat'
}

/**
 * Diagnose the boat link for System → Boat connection (browser mode; the
 * desktop app tests through its own IPC). Reuses the drone link diagnosis,
 * then also checks that the address really is the boat and not the drone.
 */
export async function testBoatConnection(base) {
  const b = trimSlash(base) || BOAT_PROXY_BASE
  const r = await testConnection(b)
  if (!r.ok) return r
  try {
    const ping = await requestUrl(b + '/api/ping', { timeout: 8000 })
    if (!isBoatReply(ping)) {
      return {
        ok: false,
        ms: r.ms,
        title: 'That address is not the boat',
        detail: 'A VARUNA backend answered, but it is not the boat backend (it may be the drone\'s Pi). Enter the boat program\'s address (use the "Boat on this computer" button when Start VARUNA Boat runs on this PC).',
      }
    }
  } catch {
    /* testConnection already proved it answers; keep its verdict */
  }
  return { ...r, detail: `The boat answered /api/ping in ${r.ms} ms.` }
}
