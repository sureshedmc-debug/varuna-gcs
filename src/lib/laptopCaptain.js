// The AI captain for the pool, running in this app. Since 2026-12-02 the boat's
// brain is a Pixhawk: this captain drives it by RC override through the boat hub
// in the pool; outdoors the Pixhawk drives GPS missions by itself.
//
// It drives the boat straight at the plastic its camera AI sees (lib/boatVision.js):
//   1. pick the target: the box that MATCHES the drone's picture, else the
//      verified plastic the camera AI locked onto;
//   2. tell the boat hub WHERE it is: its place across the picture + the time the
//      picture was taken. The hub's heading pilot (boat-hub/pool_pilot.py) turns that
//      into a direction in the world and steers the fins by the Pixhawk's gyro, with
//      gains it trained on this boat - so the camera's and the link's delays can't
//      make it weave, and it keeps going straight by itself;
//   3. throttle = the operator's limit (the hub boosts it for at most 1 s on a big
//      turn, because the single rudder only bites with the propeller blowing hard);
//   4. close in: once the target reaches the bottom of the picture it is under
//      the bow - lower the scoop, hold the heading for a moment, stop, scoop up;
//   5. nothing in sight: throttle off, wait - unless the DRONE just saw plastic: then
//      the boat turns slowly on the spot (SWEEP_S at most) until its own camera finds
//      it, and goes for it. No picture matching needed: any plastic counts.
// Not trained yet: the hub's pilot drives on starter settings (pool_pilot.py STARTER)
// and finds the fin direction by itself; "Train captain" makes it sharper.
// Commands go out 20 times a second through lib/trainerLink.js. It runs from
// START (the Boat tab's "Start collecting", or "go collect" to the VARUNA
// Assistant) until Stop / Pause / Esc. It reports what it does to the boat hub,
// which shows it on the Boat tab and gives the assistant its lines to say
// (telemetry `captain.say`), so the assistant talks as if it drives the boat.

import { getVisionState } from './boatVision'
import { closeTrainer, openTrainer, sendTrainer, trainerState } from './trainerLink'
import { boatApi } from '../api/boatClient'
import { onLatestDroneCrop } from './droneTargets'

const TICK_MS = 50
const LOST_MS = 700 // target gone this long: stop
const CAMERA_STALE_S = 1.2 // no new frame for this long: stop
// When the Pixhawk won't let the laptop drive (hub status.mode), what to show and say.
const BOAT_MODE_HELP = {
  offline: { why: 'no Pixhawk link (boat phone + USB)', say: 'I can’t reach the boat’s Pixhawk. Check the boat phone is on, plugged into the Pixhawk, and on Tailscale.' },
  disarmed: { why: 'the boat is disarmed', say: 'The boat is disarmed. Arm it with the FS-i6: CH6 up, throttle down, fin stick full right for two seconds, then CH6 down.' },
  gps_mission: { why: 'the Pixhawk is on a GPS mission', say: 'The Pixhawk is driving a GPS mission right now. Stop it first if you want me to drive by camera.' },
  manual: { why: 'FS-i6 CH6 switch is on MANUAL', say: 'Your radio has the boat. Flip the AI switch down so I can drive.' },
  override: { why: 'you are moving the throttle or fin stick', say: 'You’re steering with the radio. I’ll take over when you let go of the sticks.' },
  radio_lost: { why: 'no signal from the FS-i6', say: 'I can’t hear your FS-i6 radio, so the boat stays stopped. Turn the radio on.' },
  untrained: { why: 'no heading pilot on the boat hub', say: 'The boat program has no heading pilot running. Close the VARUNA boat window and start VARUNA again.' },
  no_gyro: { why: 'no gyro from the Pixhawk', say: 'I’m not getting the Pixhawk’s gyro, so I can’t steer. Check the boat phone’s USB link to the Pixhawk.' },
}
const SCOOP_DOWN_Y = 0.62 // target's bottom edge below this (fraction of the picture): lower the scoop
// Scoop timing: the scoop takes ~1.3 s end to end (scoop.lua at the Boat tab's scoop speed),
// so it starts going down when the bottle will reach the bow in SCOOP_LEAD_S - worked out
// from how fast its box comes down the picture - and is fully down when the bottle arrives.
// Once down for a bottle it STAYS down (a jittery box never sends it half way up again)
// until that bottle is collected, or gone for SCOOP_KEEP_MS.
const SCOOP_LEAD_S = 1.8
const SCOOP_EARLIEST_Y = 0.4 // never lower it for a bottle still this far up the picture
const SCOOP_KEEP_MS = 2000
const AIM_FRESH_MS = 700 // a lock this fresh is still steered at (passes come every ~0.2-0.5 s)
const FINAL_Y = 0.85 // ... below this: it is under the bow, drive through it
const FINAL_MS = 1800
const SETTLE_MS = 2500
const LIMIT_KEY = 'varuna.captainThrottleLimit'
const SWEEP_S = 30 // the drone saw plastic: turn and look for it this long
const SWEEP_OFF = 0.55 // how hard it turns while looking (as if the plastic were this far right)
const SWEEP_THR = 0.7 // ... at this share of the throttle limit
export const LIMIT_MIN = 0.05
export const LIMIT_MAX = 0.6

const subs = new Set()
const events = []
let timer = null
let st = initial()

function initial() {
  return {
    on: false, // START pressed
    phase: 'off', // off | starting | no_link | no_camera | search | approach | final | settle
    why: '',
    thr: 0,
    steer: 0,
    scoop: 'up',
    target: null, // { box: [x1,y1,x2,y2] fractions, matched, match, label, offX }
    collected: 0,
    limit: readLimit(),
    matchedOnly: false,
  }
}

function readLimit() {
  try {
    const v = Number(localStorage.getItem(LIMIT_KEY))
    if (Number.isFinite(v) && v >= LIMIT_MIN && v <= LIMIT_MAX) return v
  } catch {
    /* private mode */
  }
  return 0.25
}

function publish(patch) {
  st = { ...st, ...patch }
  for (const fn of subs) fn(st)
}

function log(text, level = 'info', toHub = false) {
  events.push({ t: Date.now() / 1000, text, level })
  if (events.length > 80) events.shift()
  for (const fn of subs) fn(st)
  if (toHub) sendTrainer({ type: 'event', text, level })
}

// The VARUNA Assistant's lines (first person: it speaks for the captain).
let lastSay = ''
function say(text, level = 'info') {
  if (ctl?.quiet && level === 'info') return // a warning is standing: don't talk over it
  if (text === lastSay) return
  lastSay = text
  sendTrainer({ type: 'say', text, level })
}

let reportAt = 0
function report(force = false) {
  const now = performance.now()
  if (!force && now - reportAt < 400) return
  reportAt = now
  const t = st.target
  sendTrainer({
    type: 'report', on: st.on, paused: !!st.paused, phase: st.phase, why: st.why, thr: st.thr, steer: st.steer,
    scoop: st.scoop, collected: st.collected, limit: st.limit,
    target: t ? { label: t.label, matched: t.matched, match: t.match } : null,
  })
}

export function subscribeCaptain(fn) {
  subs.add(fn)
  fn(st)
  return () => subs.delete(fn)
}
export const captainState = () => st
export const captainEvents = () => events

export function setThrottleLimit(v) {
  const lim = Math.round(Math.min(LIMIT_MAX, Math.max(LIMIT_MIN, Number(v) || 0)) * 100) / 100
  try {
    localStorage.setItem(LIMIT_KEY, String(lim))
  } catch {
    /* private mode */
  }
  publish({ limit: lim })
}

export function setMatchedOnly(on) {
  publish({ matchedOnly: !!on })
}

let opts = { threshold: 0.55, brushes: true }
export function setCaptainOptions(o) {
  opts = { ...opts, ...o }
}

// ------------------------------------------------------------------ control loop
let ctl = null
let offDrone = null

// Esc stops the captain from anywhere in the app while it runs.
function onKey(e) {
  if (e.key === 'Escape') stopCaptain('Esc pressed')
}

/** START. Resolves like a boat command: { success, message }. */
export function startCaptain() {
  if (st.on) return { success: true, message: 'The AI captain is already driving' }
  ctl = { lastSeen: 0, lastOff: null, lastT: performance.now(), finalUntil: 0, settleUntil: 0, lastSteer: 0, lastPhase: '', lastTargetId: null,
    droneAt: 0, droneLabel: '', starterSaid: false, scoopFor: null, scoopSeen: 0, bot: null }
  lastSay = ''
  // The drone's plastic: every new detection (any plastic, no matching) sends the boat looking.
  offDrone?.()
  offDrone = onLatestDroneCrop((d) => {
    if (!d || !ctl) return
    ctl.droneAt = performance.now()
    ctl.droneLabel = d.cls || 'plastic'
    log(`Drone saw ${ctl.droneLabel}: the boat goes for it`, 'info', true)
  })
  openTrainer()
  publish({ on: true, paused: false, phase: 'starting', why: 'connecting to the trainer link', thr: 0, steer: 0, scoop: 'up', target: null })
  log(`Captain started (throttle limit ${Math.round(st.limit * 100)}%)`)
  timer = setInterval(tick, TICK_MS)
  try { window.addEventListener('keydown', onKey) } catch { /* no window */ }
  return { success: true, message: `AI captain started - throttle limit ${Math.round(st.limit * 100)}%. Esc or Stop stops it.` }
}

/** STOP (or Pause): outputs safe at once, link closed. Always works. */
export function stopCaptain(why = 'STOP pressed', { paused = false } = {}) {
  clearInterval(timer)
  timer = null
  offDrone?.()
  offDrone = null
  try { window.removeEventListener('keydown', onKey) } catch { /* no window */ }
  const was = st.on
  if (ctl) ctl.quiet = false
  if (was) {
    sendTrainer({ drive: false })
    boatApi.trainerStop().catch(() => {}) // belt and braces: the hub goes SAFE even if the socket lags
    publish({ on: false, paused, phase: 'off', why: '', thr: 0, steer: 0, scoop: 'up', target: null })
    report(true)
    say(paused ? 'Paused. The motors are off. Say go collect when you want me to carry on.' : `Stopped. Motors off. ${st.collected} collected so far.`, paused ? 'info' : 'warn')
    log(`Captain ${paused ? 'paused' : 'stopped'}: ${why}`, 'warn', true)
  } else {
    publish({ on: false, paused: paused || st.paused, phase: 'off', why: '', thr: 0, steer: 0, scoop: 'up', target: null })
  }
  // let the last report / line reach the hub before the socket closes
  setTimeout(() => { if (!st.on) closeTrainer() }, was ? 300 : 0)
  return { success: true, message: paused ? 'Paused - motors off' : 'Stopped - throttle off, fins centred' }
}

function pickTarget(v) {
  const f = v.frame
  if (!f?.w || !f?.h) return null
  const W = f.w, H = f.h
  const matched = (v.targets || []).filter((b) => Number.isFinite(b.match) && b.match >= opts.threshold && b.rl !== 'explore')
  if (matched.length) {
    const b = matched.reduce((a, c) => (c.match > a.match ? c : a))
    return { box: [b.x1 / W, b.y1 / H, b.x2 / W, b.y2 / H], matched: true, match: b.match, label: b.label || 'plastic', id: String(b.id) }
  }
  if (st.matchedOnly) return null
  const l = v.lock
  if (l && l.confirmed && (l.visible !== false || (l.age_ms ?? Infinity) <= AIM_FRESH_MS) && Array.isArray(l.box)) {
    return { box: l.box, matched: false, match: null, label: l.label || 'plastic', id: l.id }
  }
  return null
}

function phaseLog(phase, text) {
  if (ctl.lastPhase === phase) return
  ctl.lastPhase = phase
  if (text) log(text)
}

function tick() {
  const now = performance.now()
  ctl.lastT = now
  const out = { thr: 0, steer: 0, scoop: 'up', phase: st.phase, why: '', target: st.target }
  const link = trainerState()
  if (link.state !== 'open') {
    if (link.state === 'closed') openTrainer()
    return finish({ ...out, phase: 'no_link', why: 'boat hub not answering (is Start VARUNA Boat running?)' }, false)
  }
  // The Pixhawk (through the boat phone) decides who drives: the FS-i6's CH6
  // switch DOWN = the laptop, UP = the sticks. Keep sending either way (the hub and
  // the phone drop it), so the moment the link or the switch is right, the boat drives.
  const bs = link.status
  const blocked = bs?.connected === false ? 'offline' : bs?.mode in BOAT_MODE_HELP ? bs.mode
    : bs?.pilot?.block in BOAT_MODE_HELP ? bs.pilot.block : ''
  if (!blocked && bs?.pilot?.starter && !ctl.starterSaid && st.phase === 'approach') {
    ctl.starterSaid = true
    log('Captain not trained yet: driving on starter settings (Train captain makes it sharper)', 'warn', true)
  }
  ctl.quiet = !!blocked
  if (blocked) {
    out.phase = 'no_link'
    out.why = BOAT_MODE_HELP[blocked].why
    say(BOAT_MODE_HELP[blocked].say, 'warn')
  }
  const hs = link.status?.settings || {}
  ctl.settings = hs
  if (Number.isFinite(link.status?.match_threshold)) opts.threshold = link.status.match_threshold
  if (typeof hs.require_match === 'boolean' && hs.require_match !== st.matchedOnly) publish({ matchedOnly: hs.require_match })
  const v = getVisionState()
  const frameAge = v.frame?.time ? Date.now() / 1000 - v.frame.time : Infinity
  if (v.status !== 'running' || frameAge > CAMERA_STALE_S) {
    phaseLog('no_camera', 'Camera stopped: captain waits with the motors off')
    say('I can’t see through the boat camera right now, so I’ve stopped the motors.', 'warn')
    return finish({ ...out, phase: 'no_camera', why: v.status === 'running' ? 'camera picture is late' : 'camera AI not running' }, true)
  }

  // Closing in on a target: finish the run even if it slips out of the picture under the bow.
  if (now < ctl.finalUntil) {
    phaseLog('final', 'Under the bow: scooping it')
    return finish({ ...out, phase: 'final', thr: st.limit, hold: true, scoop: 'down', why: 'driving through the plastic, straight' }, true)
  }
  if (ctl.finalUntil && now >= ctl.finalUntil) {
    ctl.finalUntil = 0
    ctl.settleUntil = now + SETTLE_MS
    publish({ collected: st.collected + 1 })
    ctl.droneAt = 0 // that drone find is (most likely) this one: a NEW drone detection sends it looking again
    log(`Collected ${st.collected} so far - scoop up, looking for the next one`, 'ok', true)
    ctl.lastTargetId = null
    ctl.scoopFor = null
    ctl.bot = null
  }
  if (now < ctl.settleUntil) {
    return finish({ ...out, phase: 'settle', thr: 0, steer: 0, scoop: 'up', target: null, why: 'scoop up, settling' }, true)
  }

  const t = pickTarget(v)
  if (t) {
    ctl.lastSeen = now
    const cx = (t.box[0] + t.box[2]) / 2
    const off = Math.max(-1, Math.min(1, (cx - 0.5) * 2)) // -1 left .. 1 right
    ctl.lastOff = off
    // where it is + WHEN the picture was taken: the hub turns that into a direction
    const aim = { off, ft: v.frame.time, id: t.id }
    const bottom = t.box[3]
    if (t.id !== ctl.lastTargetId) {
      ctl.lastTargetId = t.id
      ctl.scoopSaid = false
      ctl.bot = null
      // (the assistant already says "<item> ahead, going for it" from the hub's homing state)
      if (t.matched) {
        sendTrainer({ type: 'event', text: `Image match confirmed — ${Math.round(t.match * 100)}%`, level: 'ok' })
        say(`That’s the same ${t.label} the drone found: ${Math.round(t.match * 100)} percent match.`)
      }
    }
    const lower = scoopNow(t.id, bottom, now)
    if (lower && !ctl.scoopSaid && ctl.settings?.auto_collect !== false) {
      ctl.scoopSaid = true
      say('Almost there. Lowering the scoop.')
    }
    if (bottom >= FINAL_Y && Math.abs(off) < 0.6) {
      ctl.finalUntil = now + FINAL_MS
      log(`${t.matched ? 'Matched' : 'Plastic'} ${t.label} reached the bow`)
      return finish({ ...out, phase: 'final', thr: st.limit, aim, scoop: 'down', target: t }, true)
    }
    phaseLog('approach', `Going for ${t.matched ? `the MATCHED ${t.label} (${Math.round(t.match * 100)}%)` : `the ${t.label}`}`)
    return finish({ ...out, phase: 'approach', thr: st.limit, aim, scoop: lower ? 'down' : 'up', target: t,
      why: `${off >= 0 ? 'right' : 'left'} ${Math.abs(off).toFixed(2)}` }, true)
  }
  ctl.lastOff = null
  if (ctl.lastSeen && now - ctl.lastSeen < LOST_MS) {
    // a blind frame or two: keep going straight on the same heading, ease off
    return finish({ ...out, phase: 'approach', thr: st.limit * 0.6, hold: true, scoop: scoopKept(now), why: 'lost it for a moment: holding the heading' }, true)
  }
  if (ctl.droneAt && now - ctl.droneAt < SWEEP_S * 1000) {
    // The drone saw plastic the boat's camera doesn't see yet: turn slowly and look for it.
    phaseLog('sweep', `The drone saw ${ctl.droneLabel}: turning to find it with the boat camera`)
    say(`The drone found ${ctl.droneLabel}. I’m turning to find it.`)
    return finish({ ...out, phase: 'search', thr: st.limit * SWEEP_THR, aim: { off: SWEEP_OFF, ft: v.frame.time, id: 'sweep' },
      scoop: scoopKept(now), target: null, why: `drone saw ${ctl.droneLabel}: turning to find it` }, true)
  }
  phaseLog('search', st.matchedOnly ? 'Waiting for the matched plastic to be in view' : 'Looking for plastic: motors off')
  return finish({ ...out, phase: 'search', scoop: scoopKept(now), target: null, why: st.matchedOnly ? 'no matched plastic in view' : 'no plastic in view' }, true)
}

// The scoop for the bottle the boat is going for: down when the bottle is close (bottom
// edge past SCOOP_DOWN_Y) or will reach the bow within SCOOP_LEAD_S, and then latched.
function scoopNow(id, bottom, now) {
  if (ctl.scoopFor === id) {
    ctl.scoopSeen = now
    return true
  }
  // how fast the box's bottom edge comes down the picture (per second, smoothed) - only
  // when a new AI pass moved the box (between passes the box is the same old one)
  const b = ctl.bot
  const ts = now / 1000
  if (!b || b.id !== id) ctl.bot = { id, y: bottom, ts, rate: 0 }
  else if (bottom !== b.y && ts > b.ts + 0.05) {
    const r = (bottom - b.y) / (ts - b.ts)
    ctl.bot = { id, y: bottom, ts, rate: b.rate ? b.rate + (r - b.rate) * 0.4 : r }
  }
  const rate = ctl.bot.rate
  const eta = rate > 0.01 ? (FINAL_Y - bottom) / rate : Infinity
  if (bottom >= SCOOP_DOWN_Y || (bottom >= SCOOP_EARLIEST_Y && eta <= SCOOP_LEAD_S)) {
    ctl.scoopFor = id
    ctl.scoopSeen = now
    log(`Scoop down: ${bottom >= SCOOP_DOWN_Y ? 'plastic close' : `plastic at the bow in ${eta.toFixed(1)} s`}`)
    return true
  }
  return false
}

// No target this tick: a lowered scoop stays down a little while (a lost frame or two).
function scoopKept(now) {
  if (ctl.scoopFor != null && now - ctl.scoopSeen < SCOOP_KEEP_MS) return 'down'
  ctl.scoopFor = null
  return 'up'
}

function finish(o, drive) {
  // The Boat tab's switches: Auto motor OFF = the captain steers but never drives;
  // Auto scoop OFF = the scoop stays up.
  if (ctl?.settings?.motor_on_signal === false) o = { ...o, thr: 0 }
  if (ctl?.settings?.auto_collect === false) o = { ...o, scoop: 'up' }
  const lights = !!o.target
  const brushes = opts.brushes && (o.phase === 'approach' || o.phase === 'final')
  // pilot: the hub's heading pilot steers - aim (where the plastic is) or hold (keep the heading)
  sendTrainer(drive ? { drive: true, pilot: true, thr: o.thr, aim: o.aim || null, hold: !!o.hold, scoop: o.scoop, brushes, lights } : { drive: false })
  const p = trainerState().status?.pilot
  if (p && Number.isFinite(p.fin)) o = { ...o, steer: p.fin }
  const r = (x) => Math.round(x * 100) / 100
  const tKey = (t) => (t ? `${t.id}|${t.box.map((x) => Math.round(x * 100)).join(',')}|${t.matched}` : '')
  if (st.phase !== o.phase || st.why !== o.why || r(st.thr) !== r(o.thr) || r(st.steer) !== r(o.steer) || st.scoop !== o.scoop || tKey(st.target) !== tKey(o.target)) {
    publish({ phase: o.phase, why: o.why, thr: o.thr, steer: o.steer, scoop: o.scoop, target: o.target })
  }
  report()
}

// ------------------------------------------------------------------ learning
// While the captain LEARNS the boat (you drive it by hand, CH6 UP), the hub needs to
// know where the camera AI sees plastic in each picture: from that and the gyro it
// works out the camera's field of view and its delay. Sent once a second.
let watch = null
export function startLearnWatch() {
  if (watch) return
  watch = { seq: null, items: [], timer: null, sendAt: 0 }
  watch.timer = setInterval(() => {
    const v = getVisionState()
    const f = v.frame
    if (v.status === 'running' && f?.w && f.time && f.seq !== watch.seq) {
      watch.seq = f.seq
      const t = pickTarget(v) || pickAny(v)
      if (t) {
        const cx = (t.box[0] + t.box[2]) / 2
        watch.items.push({ ft: f.time, off: Math.max(-1, Math.min(1, (cx - 0.5) * 2)), id: t.id })
      }
    }
    const now = performance.now()
    if (watch.items.length && now - watch.sendAt > 1000) {
      watch.sendAt = now
      const items = watch.items.splice(0, 300)
      boatApi.captainSeen(items).catch(() => {})
    }
  }, 50)
}

export function stopLearnWatch() {
  if (!watch) return
  clearInterval(watch.timer)
  if (watch.items.length) boatApi.captainSeen(watch.items).catch(() => {})
  watch = null
}

// Any plastic the camera AI has a box on (for learning the camera; no match needed).
function pickAny(v) {
  const f = v.frame
  const l = v.lock
  if (l && Array.isArray(l.box)) return { box: l.box, id: l.id }
  const bs = (v.targets || []).filter((b) => Number.isFinite(b.x1))
  if (!bs.length) return null
  const b = bs.reduce((a, c) => ((c.x2 - c.x1) * (c.y2 - c.y1) > (a.x2 - a.x1) * (a.y2 - a.y1) ? c : a))
  return { box: [b.x1 / f.w, b.y1 / f.h, b.x2 / f.w, b.y2 / f.h], id: String(b.id) }
}
