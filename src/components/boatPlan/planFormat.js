// Boat mission plans: distances, the MAVLink items the boat hub builds, and the
// Mission Planner / QGroundControl ".waypoints" file (QGC WPL 110) both apps open.

export const NAV_WAYPOINT = 16
export const NAV_LOITER_TIME = 19
export const NAV_RTL = 20
export const DO_JUMP = 177
export const DO_CHANGE_SPEED = 178
export const DO_SET_RELAY = 181

export function distM(a, b) {
  const R = 6371000
  const toR = Math.PI / 180
  const dLat = (b[0] - a[0]) * toR
  const dLng = (b[1] - a[1]) * toR
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * toR) * Math.cos(b[0] * toR) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)))
}

export function bearingDeg(a, b) {
  const toR = Math.PI / 180
  const y = Math.sin((b[1] - a[1]) * toR) * Math.cos(b[0] * toR)
  const x = Math.cos(a[0] * toR) * Math.sin(b[0] * toR) - Math.sin(a[0] * toR) * Math.cos(b[0] * toR) * Math.cos((b[1] - a[1]) * toR)
  return (Math.atan2(y, x) / toR + 360) % 360
}

/** A waypoint as the hub wants it (and as it sends it back). */
export function cleanWp(w) {
  return {
    lat: Number(w.lat), lng: Number(w.lng),
    type: w.type === 'loiter' ? 'loiter' : 'waypoint',
    hold_s: Math.max(0, Math.min(3600, Math.round(Number(w.hold_s) || 0))),
    speed_mps: Math.max(0, Math.min(5, Number(w.speed_mps) || 0)),
    brushes: w.brushes === 'on' || w.brushes === 'off' ? w.brushes : '',
  }
}

export function cleanOptions(o) {
  return {
    speed_mps: Math.max(0, Math.min(5, Number(o.speed_mps) || 0)),
    end: o.end === 'rtl' ? 'rtl' : 'hold',
    repeat: Math.max(0, Math.min(50, Math.round(Number(o.repeat) || 0))),
    brushes_all: !!o.brushes_all,
  }
}

/** Same plan? (what is on the screen vs what the Pixhawk has) */
export function samePlan(wpsA, optsA, wpsB, optsB) {
  if (!wpsB || !optsB || wpsA.length !== wpsB.length) return false
  const a = cleanOptions(optsA)
  const b = cleanOptions(optsB)
  if (a.end !== b.end || a.repeat !== b.repeat || a.brushes_all !== b.brushes_all || Math.abs(a.speed_mps - b.speed_mps) > 0.01) return false
  return wpsA.every((w0, i) => {
    const w = cleanWp(w0)
    const v = cleanWp(wpsB[i])
    return Math.abs(w.lat - v.lat) < 1e-6 && Math.abs(w.lng - v.lng) < 1e-6 && w.type === v.type
      && w.hold_s === v.hold_s && Math.abs(w.speed_mps - v.speed_mps) < 0.01 && w.brushes === v.brushes
  })
}

/** Length (m) and time (s) of the plan, from the boat (if known). */
export function planStats(wps, opts, boat, cruiseMps = 0.5) {
  let len = 0
  let secs = 0
  let speed = Number(opts.speed_mps) || cruiseMps
  let prev = boat ? [boat[0], boat[1]] : null
  const legs = []
  for (const w of wps) {
    const p = [w.lat, w.lng]
    const d = prev ? distM(prev, p) : 0
    legs.push(d)
    len += d
    secs += d / Math.max(0.1, speed)
    secs += Number(w.hold_s) || 0
    if (Number(w.speed_mps) > 0) speed = Number(w.speed_mps)
    prev = p
  }
  const loops = 1 + (Number(opts.repeat) || 0)
  if (loops > 1 && wps.length > 1) {
    const lap = len - legs[0] + distM([wps[wps.length - 1].lat, wps[wps.length - 1].lng], [wps[0].lat, wps[0].lng])
    len += lap * (loops - 1)
    secs += (lap / Math.max(0.1, speed) + wps.reduce((s, w) => s + (Number(w.hold_s) || 0), 0)) * (loops - 1)
  }
  if (opts.end === 'rtl' && boat && wps.length) {
    const back = distM([wps[wps.length - 1].lat, wps[wps.length - 1].lng], boat)
    len += back
    secs += back / Math.max(0.1, speed)
  }
  return { len, secs, legs }
}

/** The MAVLink items (same as boat_hub.py PlannedMission.build). */
export function planItems(wps, opts, home) {
  const o = cleanOptions(opts)
  const ws = wps.map(cleanWp)
  const h = home || (ws[0] ? [ws[0].lat, ws[0].lng] : [0, 0])
  const it = (command, p = {}) => ({ command, p1: 0, p2: 0, p3: 0, p4: 0, lat: 0, lng: 0, ...p })
  const items = [it(NAV_WAYPOINT, { lat: h[0], lng: h[1] })]
  if (o.speed_mps > 0) items.push(it(DO_CHANGE_SPEED, { p1: 1, p2: o.speed_mps, p3: -1 }))
  if (o.brushes_all) items.push(it(DO_SET_RELAY, { p2: 1 }))
  const firstNav = items.length
  for (const w of ws) {
    items.push(w.type === 'loiter'
      ? it(NAV_LOITER_TIME, { p1: Math.max(1, w.hold_s), lat: w.lat, lng: w.lng })
      : it(NAV_WAYPOINT, { p1: w.hold_s, lat: w.lat, lng: w.lng }))
    if (w.speed_mps > 0) items.push(it(DO_CHANGE_SPEED, { p1: 1, p2: w.speed_mps, p3: -1 }))
    if (w.brushes) items.push(it(DO_SET_RELAY, { p2: w.brushes === 'on' ? 1 : 0 }))
  }
  if (o.repeat > 0) items.push(it(DO_JUMP, { p1: firstNav, p2: o.repeat }))
  if (o.brushes_all) items.push(it(DO_SET_RELAY, { p2: 0 }))
  if (o.end === 'rtl') items.push(it(NAV_RTL))
  return items
}

/** Mission Planner / QGroundControl waypoint file. */
export function toWaypointsFile(wps, opts, home) {
  const lines = ['QGC WPL 110']
  planItems(wps, opts, home).forEach((m, i) => {
    const frame = i === 0 ? 0 : 3
    const f = (v) => (Number.isInteger(v) ? String(v) : Number(v).toFixed(8))
    lines.push([i, i === 0 ? 1 : 0, frame, m.command, f(m.p1), f(m.p2), f(m.p3), f(m.p4),
      m.lat.toFixed(8), m.lng.toFixed(8), '0.000000', 1].join('\t'))
  })
  return lines.join('\r\n') + '\r\n'
}

/** Items (from a file or the Pixhawk) -> { waypoints, options }. Item 0 is home. */
export function itemsToPlan(items) {
  const navs = [NAV_WAYPOINT, NAV_LOITER_TIME]
  const navIdx = items.map((m, k) => (k > 0 && navs.includes(m.command) ? k : -1)).filter((k) => k >= 0)
  const firstNav = navIdx.length ? navIdx[0] : items.length
  const lastNav = navIdx.length ? navIdx[navIdx.length - 1] : items.length
  const wps = []
  const opts = { speed_mps: 0, end: 'hold', repeat: 0, brushes_all: false }
  let last = null
  items.forEach((m, k) => {
    if (k === 0) return
    const c = m.command
    if (navs.includes(c)) {
      if (!(Math.abs(m.lat) > 0 || Math.abs(m.lng) > 0)) return
      last = { lat: m.lat, lng: m.lng, type: c === NAV_LOITER_TIME ? 'loiter' : 'waypoint', hold_s: Math.round(m.p1 || 0), speed_mps: 0, brushes: '' }
      wps.push(last)
    } else if (c === DO_CHANGE_SPEED) {
      if (k < firstNav) opts.speed_mps = Number(m.p2) || 0
      else if (last) last.speed_mps = Number(m.p2) || 0
    } else if (c === DO_SET_RELAY) {
      const on = Number(m.p2) > 0.5
      if (k < firstNav) opts.brushes_all = opts.brushes_all || on
      else if (k > lastNav && opts.brushes_all && !on) { /* mission-end brushes off */ }
      else if (last) last.brushes = on ? 'on' : 'off'
    } else if (c === DO_JUMP) {
      opts.repeat = Math.max(0, Math.round(Number(m.p2) || 0))
    } else if (c === NAV_RTL) {
      opts.end = 'rtl'
    }
  })
  return { waypoints: wps, options: opts }
}

export function parseWaypointsFile(text) {
  const rows = String(text).split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  if (!rows.length || !/^QGC WPL/i.test(rows[0])) throw new Error('Not a Mission Planner / QGC .waypoints file (no "QGC WPL" header)')
  const items = rows.slice(1).map((l) => l.split(/\s+/)).filter((c) => c.length >= 12).map((c) => ({
    command: Number(c[3]), p1: Number(c[4]), p2: Number(c[5]), p3: Number(c[6]), p4: Number(c[7]),
    lat: Number(c[8]), lng: Number(c[9]),
  }))
  if (!items.length) throw new Error('The file has no mission items')
  return itemsToPlan(items)
}

/** The hub's read-back items -> the same shape. */
export function hubItemsToPlan(items) {
  return itemsToPlan((items || []).map((m) => ({ command: m.command, p1: m.param1, p2: m.param2, p3: m.param3, p4: m.param4, lat: m.lat, lng: m.lng })))
}

export function fmtDist(m) {
  if (!Number.isFinite(m)) return '-'
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`
}

export function fmtTime(s) {
  if (!Number.isFinite(s)) return '-'
  const m = Math.floor(s / 60)
  const r = Math.round(s % 60)
  return m ? `${m} min ${r} s` : `${r} s`
}
