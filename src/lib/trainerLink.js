// The captain's output: this app -> boat hub (boat-hub/boat_hub.py, port 8001)
// -> MAVLink RC override through the boat phone -> the Pixhawk, which drives the
// ESCs, fins and scoop while the FS-i6's CH6 switch is DOWN (AI).
//
// One WebSocket, opened only while the captain runs (no background traffic
// otherwise). Every message is the whole command; the hub releases the sticks if
// a command is older than 0.3 s or the socket closes, and the Pixhawk drops an
// override by itself after 1 s (RC_OVERRIDE_TIME).

import { boatWsUrl } from '../api/boatClient'

let ws = null
let status = null // the hub's last reply: { connected, port, driving, throttle, steer, channels, error }
let openState = 'closed' // closed | connecting | open
const subs = new Set()

function emit() {
  for (const fn of subs) fn({ state: openState, status })
}

function url() {
  return boatWsUrl().replace(/\/api\/ws$/, '/api/trainer/ws')
}

export function subscribeTrainer(fn) {
  subs.add(fn)
  fn({ state: openState, status })
  return () => subs.delete(fn)
}

export function trainerState() {
  return { state: openState, status }
}

export function openTrainer() {
  if (ws) return
  openState = 'connecting'
  emit()
  let sock
  try {
    sock = new WebSocket(url())
  } catch {
    openState = 'closed'
    emit()
    return
  }
  ws = sock
  sock.onopen = () => {
    if (ws !== sock) return
    openState = 'open'
    emit()
  }
  sock.onmessage = (ev) => {
    try {
      status = JSON.parse(ev.data)
      emit()
    } catch {
      /* not JSON */
    }
  }
  sock.onclose = () => {
    if (ws === sock) ws = null
    openState = 'closed'
    emit()
  }
  sock.onerror = () => {
    try {
      sock.close()
    } catch {
      /* already closed */
    }
  }
}

export function closeTrainer() {
  const s = ws
  ws = null
  openState = 'closed'
  if (s) {
    try {
      if (s.readyState === 1) s.send(JSON.stringify({ drive: false }))
      s.close()
    } catch {
      /* already closed */
    }
  }
  emit()
}

/** { drive, thr 0..1, steer -1..1, scoop 'up'|'down', brushes, lights }. false if not sent. */
export function sendTrainer(cmd) {
  if (!ws || ws.readyState !== 1) return false
  try {
    ws.send(JSON.stringify(cmd))
    return true
  } catch {
    return false
  }
}
