// Mission tab -> BOAT: plan a GPS mission for the boat anywhere (the boat phone gives
// the Pixhawk its GPS), like Mission Planner / QGroundControl:
//   click the map = add a waypoint, drag = move it, "+" on a leg = insert one there,
//   per waypoint: waypoint / hold-position (loiter), hold time, new speed, brushes on/off,
//   for the mission: speed, repeat, brushes all the way, end = hold or come home,
//   Write to the boat (read back and checked by the hub), Read from the boat, Start
//   (from any waypoint), Pause, Home, STOP. Saved plans + .waypoints import / export.
// The Pixhawk drives the mission itself in AUTO; CH6 UP on the FS-i6 takes the boat back.

import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { MapContainer, Marker, Polyline, Circle, useMap, useMapEvents } from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import CachedTileLayer from '../CachedTileLayer'
import { TabHeader, Pill } from '../simple/Simple'
import { useToast } from '../Toast'
import { usePolling } from '../../hooks/usePolling'
import { boatApi } from '../../api/boatClient'
import {
  cleanOptions, cleanWp, distM, fmtDist, fmtTime, parseWaypointsFile, planStats, samePlan, toWaypointsFile,
} from './planFormat'
import './boatPlan.css'

const SAT_URL = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'
const DEFAULT_CENTER = [17.385, 78.4867]
const DRAFT_KEY = 'varuna.boatPlan.draft'
const SAVED_KEY = 'varuna.boatPlan.saved'
const FAR_M = 3000
const PATH = { color: '#FFD60A', weight: 3, opacity: 0.95 }
const PATH_TO_FIRST = { color: '#FFD60A', weight: 2, opacity: 0.6, dashArray: '6 8' }
const TRAIL = { color: '#30D158', weight: 2.5, opacity: 0.8 }
const RADIUS = { color: '#FFD60A', weight: 1, opacity: 0.5, fillOpacity: 0.06 }

let uid = 1
const withId = (w) => ({ id: uid++, ...cleanWp(w) })

function readJson(key, fallback) {
  try {
    const v = JSON.parse(localStorage.getItem(key))
    return v ?? fallback
  } catch {
    return fallback
  }
}
function writeJson(key, v) {
  try {
    localStorage.setItem(key, JSON.stringify(v))
  } catch {
    /* private mode / full */
  }
}

const iconCache = new Map()
function wpIcon(n, look) {
  const key = `${n}|${look}`
  if (!iconCache.has(key)) {
    iconCache.set(key, L.divIcon({
      className: '',
      html: `<div class="bmp-wp ${look}">${n}</div>`,
      iconSize: [28, 28], iconAnchor: [14, 14],
    }))
  }
  return iconCache.get(key)
}
const plusIcon = L.divIcon({ className: '', html: '<div class="bmp-plus">+</div>', iconSize: [20, 20], iconAnchor: [10, 10] })
function boatIcon(heading) {
  const h = Math.round(Number(heading) || 0)
  return L.divIcon({
    className: '',
    html: `<div class="bmp-boat" style="transform:rotate(${h}deg)"><svg viewBox="0 0 24 24" width="30" height="30"><path d="M12 2 L19 21 L12 17 L5 21 Z" fill="#30D158" stroke="#04121F" stroke-width="1.5"/></svg></div>`,
    iconSize: [30, 30], iconAnchor: [15, 15],
  })
}
const homeIcon = L.divIcon({ className: '', html: '<div class="bmp-home">H</div>', iconSize: [24, 24], iconAnchor: [12, 12] })

function ClickToAdd({ onAdd }) {
  useMapEvents({ click: (e) => onAdd(e.latlng) })
  return null
}

/** Fly to the boat once, when it is first seen and there is no plan yet. */
function FlyOnce({ to, enabled }) {
  const map = useMap()
  const done = useRef(false)
  useEffect(() => {
    if (done.current || !to || !enabled) return
    done.current = true
    map.setView(to, Math.max(map.getZoom(), 17), { animate: true })
  }, [to, enabled, map])
  return null
}

function MapHandle({ setMap }) {
  const map = useMap()
  useEffect(() => setMap(map), [map, setMap])
  return null
}

function download(name, text) {
  const blob = new Blob([text], { type: 'text/plain' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  document.body.appendChild(a)
  a.click()
  setTimeout(() => {
    URL.revokeObjectURL(a.href)
    a.remove()
  }, 500)
}

const WHO_TEXT = {
  offline: ['bad', 'Pixhawk not connected (boat phone + USB + Tailscale)'],
  radio_lost: ['bad', 'No FS-i6 signal: turn the radio on'],
  manual: ['warn', 'CH6 UP: you drive. Flip CH6 DOWN to let the Pixhawk drive'],
  disarmed: ['warn', 'Disarmed: arm with the FS-i6 (CH6 UP, throttle down, fin stick right 2 s)'],
  gps_mission: ['info', 'The Pixhawk is driving a mission'],
  ai: ['ok', 'Ready: CH6 DOWN, armed'],
}

// ── Waypoint list ───────────────────────────────────────────────────────────
const WpList = memo(function WpList({ wps, legs, sel, setSel, patch, move, remove, current, reached }) {
  if (!wps.length) {
    return (
      <div className="mp-empty">
        <b>Click the map to add the first waypoint</b>
        <span>The boat drives them in this order. Drag a point to move it, click “+” on a line to insert one.</span>
      </div>
    )
  }
  return (
    <div className="bmp-list">
      {wps.map((w, i) => {
        const look = current === i + 1 ? 'cur' : reached.includes(i + 1) ? 'done' : ''
        return (
          <div key={w.id} className={`bmp-row ${sel === w.id ? 'sel' : ''}`} onClick={() => setSel(w.id)}>
            <div className="bmp-row-top">
              <span className={`bmp-num ${look}`}>{i + 1}</span>
              <select value={w.type} onChange={(e) => patch(w.id, { type: e.target.value, hold_s: e.target.value === 'loiter' && !w.hold_s ? 10 : w.hold_s })}
                className="bmp-in" title="Waypoint: pass / stop there. Hold position: stay on the spot, holding against wind and current">
                <option value="waypoint">Waypoint</option>
                <option value="loiter">Hold position</option>
              </select>
              <span className="bmp-leg" title="Distance from the point before (from the boat for no. 1)">{fmtDist(legs[i])}</span>
              <button type="button" className="bmp-ic" onClick={(e) => { e.stopPropagation(); move(w.id, -1) }} title="Move up">↑</button>
              <button type="button" className="bmp-ic" onClick={(e) => { e.stopPropagation(); move(w.id, 1) }} title="Move down">↓</button>
              <button type="button" className="bmp-ic bad" onClick={(e) => { e.stopPropagation(); remove(w.id) }} title="Delete">✕</button>
            </div>
            {sel === w.id && (
              <div className="bmp-row-edit" onClick={(e) => e.stopPropagation()}>
                <label>Hold (s)
                  <input type="number" min={0} max={3600} value={w.hold_s} className="bmp-in"
                    onChange={(e) => patch(w.id, { hold_s: e.target.value })} />
                </label>
                <label>New speed (m/s)
                  <input type="number" min={0} max={5} step={0.1} value={w.speed_mps || ''} placeholder="same" className="bmp-in"
                    onChange={(e) => patch(w.id, { speed_mps: e.target.value })} />
                </label>
                <label>Brushes
                  <select value={w.brushes} onChange={(e) => patch(w.id, { brushes: e.target.value })} className="bmp-in">
                    <option value="">no change</option>
                    <option value="on">turn ON</option>
                    <option value="off">turn OFF</option>
                  </select>
                </label>
                <label>Lat
                  <input type="number" step="0.000001" value={w.lat} className="bmp-in" onChange={(e) => patch(w.id, { lat: e.target.value })} />
                </label>
                <label>Lng
                  <input type="number" step="0.000001" value={w.lng} className="bmp-in" onChange={(e) => patch(w.id, { lng: e.target.value })} />
                </label>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
})

// ── Main ────────────────────────────────────────────────────────────────────
export default function BoatMissionPlanner() {
  const toast = useToast()
  const draft0 = useMemo(() => readJson(DRAFT_KEY, null), [])
  const [name, setName] = useState(draft0?.name || 'Boat mission')
  const [wps, setWps] = useState(() => (draft0?.waypoints || []).map(withId))
  const [opts, setOpts] = useState(() => ({ speed_mps: 0, end: 'hold', repeat: 0, brushes_all: false, ...(draft0?.options || {}) }))
  const [sel, setSel] = useState(null)
  const [busy, setBusy] = useState(null)
  const [confirm, setConfirm] = useState(null) // { fromWp }
  const [saved, setSaved] = useState(() => readJson(SAVED_KEY, []))
  const [map, setMap] = useState(null)
  const [fromWp, setFromWp] = useState(1)
  const [clearArm, setClearArm] = useState(false)
  const fileRef = useRef(null)
  const trail = useRef([])
  const [, bump] = useState(0)

  const st = usePolling(boatApi.planStatus, 1000)
  const s = st.data && st.data.success !== false ? st.data : null
  const boat = s?.boat
  const boatPos = boat?.lat != null && boat?.gps_fix >= 3 ? [boat.lat, boat.lng] : null
  const hubDown = !!st.error && !s
  const running = s?.state === 'running'

  // Draft kept across reloads / tab switches.
  useEffect(() => {
    writeJson(DRAFT_KEY, { name, waypoints: wps.map(cleanWp), options: cleanOptions(opts) })
  }, [name, wps, opts])

  // The boat's track while it moves.
  useEffect(() => {
    if (!boatPos) return
    const t = trail.current
    const last = t[t.length - 1]
    if (!last || distM(last, boatPos) > 0.7) {
      t.push(boatPos)
      if (t.length > 800) t.shift()
      bump((x) => x + 1)
    }
  }, [boatPos?.[0], boatPos?.[1]]) // eslint-disable-line react-hooks/exhaustive-deps

  // Delete key removes the selected waypoint.
  useEffect(() => {
    const onKey = (e) => {
      if ((e.key === 'Delete' || e.key === 'Backspace') && sel != null && !/INPUT|SELECT|TEXTAREA/.test(e.target?.tagName)) {
        setWps((ws) => ws.filter((w) => w.id !== sel))
        setSel(null)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sel])

  useEffect(() => {
    if (!clearArm) return undefined
    const t = setTimeout(() => setClearArm(false), 3000)
    return () => clearTimeout(t)
  }, [clearArm])

  const add = useCallback((ll) => {
    const w = withId({ lat: ll.lat, lng: ll.lng })
    setWps((ws) => [...ws, w])
    setSel(w.id)
  }, [])
  const insertAfter = useCallback((i, ll) => {
    const w = withId({ lat: ll[0], lng: ll[1] })
    setWps((ws) => [...ws.slice(0, i + 1), w, ...ws.slice(i + 1)])
    setSel(w.id)
  }, [])
  const patch = useCallback((id, p) => setWps((ws) => ws.map((w) => (w.id === id ? { ...w, ...p } : w))), [])
  const remove = useCallback((id) => setWps((ws) => ws.filter((w) => w.id !== id)), [])
  const move = useCallback((id, d) => setWps((ws) => {
    const i = ws.findIndex((w) => w.id === id)
    const j = i + d
    if (i < 0 || j < 0 || j >= ws.length) return ws
    const c = [...ws]
    ;[c[i], c[j]] = [c[j], c[i]]
    return c
  }), [])

  const clean = useMemo(() => wps.map(cleanWp).filter((w) => Number.isFinite(w.lat) && Number.isFinite(w.lng)), [wps])
  const stats = useMemo(() => planStats(clean, opts, boatPos), [clean, opts, boatPos?.[0], boatPos?.[1]]) // eslint-disable-line react-hooks/exhaustive-deps
  const inBoat = s && ['ready', 'running', 'paused', 'done'].includes(s.state) && samePlan(clean, opts, s.waypoints, s.options)
  const far = boatPos ? clean.map((w, i) => (distM(boatPos, [w.lat, w.lng]) > FAR_M ? i + 1 : 0)).filter(Boolean) : []
  const current = running ? s?.current : null
  const reached = s && inBoat ? s.reached || [] : []

  useEffect(() => {
    if (fromWp > Math.max(1, clean.length)) setFromWp(1)
  }, [clean.length, fromWp])

  async function run(key, fn, okTitle) {
    setBusy(key)
    try {
      const r = await fn()
      toast.fromResult(r, okTitle)
      st.refresh()
      return r
    } catch (e) {
      toast.push({ level: 'bad', title: `${okTitle} failed`, msg: String(e?.message || e) })
      return null
    } finally {
      setBusy(null)
    }
  }

  const write = () => run('write', () => boatApi.planUpload(name, clean, cleanOptions(opts)), 'Mission written to the boat')
  async function readBoat() {
    const r = await run('read', () => boatApi.planRead(), 'Mission read from the boat')
    if (r?.success) {
      if (!r.waypoints?.length) return toast.push({ level: 'warn', title: 'The boat has no waypoints stored' })
      setWps(r.waypoints.map(withId))
      setOpts({ speed_mps: r.speed_mps || 0, end: r.end || 'hold', repeat: r.repeat || 0, brushes_all: !!r.brushes_all })
      setSel(null)
      if (map) map.fitBounds(L.latLngBounds(r.waypoints.map((w) => [w.lat, w.lng])).pad(0.3))
    }
  }
  const askStart = (from) => setConfirm({ fromWp: from })
  async function doStart() {
    const from = confirm?.fromWp
    setConfirm(null)
    await run('start', () => boatApi.planStart(from), 'Mission started')
  }
  const pause = () => run('pause', () => boatApi.planPause(), 'Paused')
  const home = () => run('home', () => boatApi.planRtl(), 'Coming home')
  const stop = () => run('stop', () => boatApi.hold(), 'Stopped')

  function savePlan() {
    if (!clean.length) return toast.push({ level: 'warn', title: 'Add waypoints first' })
    const list = [{ name, waypoints: clean, options: cleanOptions(opts), t: Date.now() }, ...saved.filter((p) => p.name !== name)].slice(0, 40)
    setSaved(list)
    writeJson(SAVED_KEY, list)
    toast.push({ level: 'ok', title: `Saved “${name}”`, msg: 'Saved on this computer.' })
  }
  function loadPlan(p) {
    setName(p.name)
    setWps(p.waypoints.map(withId))
    setOpts({ speed_mps: 0, end: 'hold', repeat: 0, brushes_all: false, ...p.options })
    setSel(null)
    if (map && p.waypoints.length) map.fitBounds(L.latLngBounds(p.waypoints.map((w) => [w.lat, w.lng])).pad(0.3))
  }
  function deletePlan(p) {
    const list = saved.filter((x) => x !== p)
    setSaved(list)
    writeJson(SAVED_KEY, list)
  }
  function exportFile() {
    if (!clean.length) return toast.push({ level: 'warn', title: 'Add waypoints first' })
    download(`${name.replace(/[^\w-]+/g, '_') || 'boat_mission'}.waypoints`, toWaypointsFile(clean, opts, boatPos))
  }
  function importFile(e) {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    const rd = new FileReader()
    rd.onload = () => {
      try {
        const p = parseWaypointsFile(rd.result)
        if (!p.waypoints.length) throw new Error('No waypoints in the file')
        setName(f.name.replace(/\.[^.]+$/, ''))
        setWps(p.waypoints.map(withId))
        setOpts(p.options)
        setSel(null)
        if (map) map.fitBounds(L.latLngBounds(p.waypoints.map((w) => [w.lat, w.lng])).pad(0.3))
        toast.push({ level: 'ok', title: `Loaded ${p.waypoints.length} waypoints`, msg: f.name })
      } catch (err) {
        toast.push({ level: 'bad', title: 'Could not read the file', msg: String(err?.message || err) })
      }
    }
    rd.readAsText(f)
  }
  function clearAll() {
    if (!clearArm) return setClearArm(true)
    setClearArm(false)
    setWps([])
    setSel(null)
  }

  const line = clean.map((w) => [w.lat, w.lng])
  const loopBack = opts.repeat > 0 && line.length > 1 ? [line[line.length - 1], line[0]] : null
  const who = s?.who ? WHO_TEXT[s.who] : null
  const center = boatPos || line[0] || DEFAULT_CENTER

  return (
    <div className="relative" style={{ height: 'calc(100vh - 66px)' }}>
      <div className="absolute inset-0 z-0 isolate overflow-hidden rounded-2xl border border-line">
        <MapContainer center={center} zoom={17} zoomControl={false} attributionControl={false}
          style={{ height: '100%', width: '100%', background: '#0E1116' }}>
          <CachedTileLayer url={SAT_URL} maxZoom={20} />
          <MapHandle setMap={setMap} />
          <ClickToAdd onAdd={add} />
          <FlyOnce to={boatPos} enabled={!wps.length} />
          {trail.current.length > 1 && <Polyline positions={trail.current} pathOptions={TRAIL} interactive={false} />}
          {boatPos && line.length > 0 && <Polyline positions={[boatPos, line[0]]} pathOptions={PATH_TO_FIRST} interactive={false} />}
          {line.length > 1 && <Polyline positions={line} pathOptions={PATH} interactive={false} />}
          {loopBack && <Polyline positions={loopBack} pathOptions={PATH_TO_FIRST} interactive={false} />}
          {line.slice(0, -1).map((p, i) => {
            const q = line[i + 1]
            const mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]
            return <Marker key={`p${wps[i].id}`} position={mid} icon={plusIcon} title={`Insert a waypoint between ${i + 1} and ${i + 2}`}
              eventHandlers={{ click: () => insertAfter(i, mid) }} />
          })}
          {wps.map((w, i) => {
            const look = current === i + 1 ? 'cur' : reached.includes(i + 1) ? 'done' : sel === w.id ? 'sel' : w.type === 'loiter' ? 'loiter' : ''
            return (
              <div key={w.id}>
                {sel === w.id && <Circle center={[clean[i]?.lat ?? 0, clean[i]?.lng ?? 0]} radius={3} pathOptions={RADIUS} interactive={false} />}
                <Marker position={[Number(w.lat), Number(w.lng)]} icon={wpIcon(i + 1, look)} draggable
                  title={`Waypoint ${i + 1}${w.hold_s ? ` · hold ${w.hold_s} s` : ''}`}
                  eventHandlers={{
                    click: () => setSel(w.id),
                    dragend: (e) => { const ll = e.target.getLatLng(); patch(w.id, { lat: ll.lat, lng: ll.lng }) },
                  }} />
              </div>
            )
          })}
          {boat?.home && <Marker position={boat.home} icon={homeIcon} interactive={false} />}
          {boatPos && <Marker position={boatPos} icon={boatIcon(boat.heading)} interactive={false} zIndexOffset={1000} />}
        </MapContainer>
      </div>

      <TabHeader floating icon="mission" title="Boat mission" className="mission-head"
        hint="Click the map to add waypoints. Drag to move, + to insert. Write to boat, then Start.">
        {hubDown ? <Pill tone="bad">Boat hub off</Pill>
          : !boat?.connected ? <Pill tone="warn">Pixhawk not linked</Pill>
            : <Pill tone={boatPos ? 'ok' : 'warn'}>{boatPos ? `GPS ${boat.satellites ?? '?'} sats` : 'No GPS fix'}</Pill>}
      </TabHeader>

      {/* ── Editor (right) ── */}
      <div className="absolute right-3 top-3 z-30 w-[380px] max-w-[calc(100vw-24px)]">
        <div className="mp-panel bmp-panel">
          <div className="mp-panel-head">
            <div>
              <div className="mp-title">Boat mission plan</div>
              <div className="mp-sub">{clean.length} waypoint{clean.length === 1 ? '' : 's'} · {fmtDist(stats.len)} · about {fmtTime(stats.secs)}</div>
            </div>
            <span className={`sx-pill ${inBoat ? 'ok' : clean.length ? 'warn' : ''}`}>
              {inBoat ? 'In the boat' : clean.length ? 'Not written' : 'Empty'}
            </span>
          </div>

          <label className="mp-field">
            <span className="sx-label">Mission name</span>
            <input value={name} onChange={(e) => setName(e.target.value)} className="sx-input" />
          </label>

          <div className="bmp-opts sx-well">
            <label>Speed (m/s)
              <input type="number" min={0} max={5} step={0.1} value={opts.speed_mps || ''} placeholder="Pixhawk's"
                onChange={(e) => setOpts((o) => ({ ...o, speed_mps: e.target.value }))} className="bmp-in" />
            </label>
            <label>At the end
              <select value={opts.end} onChange={(e) => setOpts((o) => ({ ...o, end: e.target.value }))} className="bmp-in">
                <option value="hold">Stop & hold</option>
                <option value="rtl">Come home</option>
              </select>
            </label>
            <label>Repeat
              <input type="number" min={0} max={50} value={opts.repeat} onChange={(e) => setOpts((o) => ({ ...o, repeat: e.target.value }))} className="bmp-in" />
            </label>
            <label className="bmp-check">
              <input type="checkbox" checked={!!opts.brushes_all} onChange={(e) => setOpts((o) => ({ ...o, brushes_all: e.target.checked }))} />
              Brushes on the whole way
            </label>
          </div>

          <div className="bmp-tools">
            <span className="sx-label">Waypoints</span>
            <div>
              <button type="button" className="sx-btn ghost sm" disabled={clean.length < 2} onClick={() => setWps((ws) => [...ws].reverse())}>Reverse</button>
              <button type="button" className="sx-btn ghost sm" disabled={!boatPos} onClick={() => map && boatPos && map.setView(boatPos, 18)}>Boat</button>
              <button type="button" className={`sx-btn sm ${clearArm ? 'danger' : 'ghost'}`} disabled={!wps.length} onClick={clearAll}>
                {clearArm ? `Delete all ${wps.length}?` : 'Clear'}
              </button>
            </div>
          </div>

          <WpList wps={wps} legs={stats.legs} sel={sel} setSel={setSel} patch={patch} move={move} remove={remove} current={current} reached={reached} />

          {far.length > 0 && (
            <div className="bmp-warn">⚠ Waypoint{far.length > 1 ? 's' : ''} {far.join(', ')} {far.length > 1 ? 'are' : 'is'} more than {FAR_M / 1000} km from the boat: the boat will refuse to start.</div>
          )}

          <div className="bmp-actions">
            <button type="button" className="sx-btn" disabled={!clean.length || busy || running || hubDown} onClick={write}>
              {busy === 'write' ? 'Writing…' : inBoat ? 'Write again' : 'Write to boat'}
            </button>
            <button type="button" className="sx-btn ghost" disabled={busy || hubDown || !boat?.connected} onClick={readBoat}>
              {busy === 'read' ? 'Reading…' : 'Read from boat'}
            </button>
          </div>

          <div className="bmp-start sx-well">
            {running ? (
              <>
                <div className="bmp-run">Driving waypoint <b>{s?.current ?? '…'}</b> of {s?.waypoints?.length}</div>
                <button type="button" className="sx-btn ghost" disabled={!!busy} onClick={pause}>Pause</button>
              </>
            ) : (
              <>
                <label className="bmp-from">From waypoint
                  <select value={fromWp} onChange={(e) => setFromWp(Number(e.target.value))} className="bmp-in">
                    {clean.map((_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
                  </select>
                </label>
                {s?.state === 'paused' && inBoat && (
                  <button type="button" className="sx-btn ok" disabled={!!busy} onClick={() => askStart(null)}>Carry on</button>
                )}
                <button type="button" className="sx-btn ok" disabled={!inBoat || !!busy || s?.who !== 'ai'} onClick={() => askStart(fromWp)}
                  title={!inBoat ? 'Write the plan to the boat first' : s?.who !== 'ai' ? 'The boat is not ready (see the line below)' : ''}>
                  Start
                </button>
              </>
            )}
          </div>
          {who && <div className={`bmp-who ${who[0]}`}>{who[1]}</div>}
          {s?.message && <div className="bmp-msg">{s.message}</div>}
        </div>
      </div>

      {/* ── Saved plans + files (bottom-left) ── */}
      <div className="absolute bottom-3 left-3 z-20 w-[280px] max-w-[calc(100vw-24px)]">
        <div className="mp-panel">
          <div className="mb-2 flex items-center justify-between">
            <span className="mp-title" style={{ fontSize: 14 }}>Saved boat plans</span>
            <span className="sx-pill">{saved.length}</span>
          </div>
          <div className="bmp-files">
            <button type="button" className="sx-btn ghost sm" onClick={savePlan}>Save</button>
            <button type="button" className="sx-btn ghost sm" onClick={exportFile} title="Mission Planner / QGroundControl .waypoints file">Export</button>
            <button type="button" className="sx-btn ghost sm" onClick={() => fileRef.current?.click()} title="Open a .waypoints file from Mission Planner / QGroundControl">Import</button>
            <input ref={fileRef} type="file" accept=".waypoints,.txt,.mission" hidden onChange={importFile} />
          </div>
          {saved.length === 0 ? (
            <div className="text-[13px] text-muted">Plans you save appear here.</div>
          ) : (
            <div className="bmp-saved">
              {saved.map((p) => (
                <div key={`${p.name}${p.t}`} className="bmp-saved-row">
                  <button type="button" onClick={() => loadPlan(p)} title="Open this plan">
                    <b>{p.name}</b><span>{p.waypoints.length} wp</span>
                  </button>
                  <button type="button" className="bmp-ic bad" onClick={() => deletePlan(p)} title="Delete this saved plan">✕</button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* ── Pause / Home / STOP (bottom-centre) ── */}
      <div className="absolute bottom-3 left-1/2 z-20 -translate-x-1/2">
        <div className="mp-panel bmp-stopbar">
          <button type="button" className="sx-btn ghost" disabled={!!busy || hubDown} onClick={home} title="The Pixhawk drives back to where it was armed">Home</button>
          <button type="button" className="sx-btn danger lg" disabled={busy === 'stop' || hubDown} onClick={stop}>STOP</button>
        </div>
      </div>

      {/* ── Start confirmation ── */}
      {confirm && (
        <div className="bmp-modal" onClick={() => setConfirm(null)}>
          <div className="mp-panel" onClick={(e) => e.stopPropagation()}>
            <div className="mp-title">Start the boat mission?</div>
            <div className="bmp-sum sx-well">
              <div><span>Mission</span><b>{s?.name || name}</b></div>
              <div><span>Start at</span><b>{confirm.fromWp ? `waypoint ${confirm.fromWp}` : 'where it paused'}</b></div>
              <div><span>Waypoints</span><b>{clean.length}{opts.repeat > 0 ? ` × ${1 + Number(opts.repeat)}` : ''}</b></div>
              <div><span>Distance / time</span><b>{fmtDist(stats.len)} · {fmtTime(stats.secs)}</b></div>
              <div><span>At the end</span><b>{opts.end === 'rtl' ? 'come home' : 'stop & hold'}</b></div>
            </div>
            <p className="bmp-note">The Pixhawk drives the boat by itself (AUTO), also if this laptop loses the link. Keep the FS-i6 in your hand: <b>CH6 UP takes the boat back at once</b>. STOP here holds it.</p>
            <div className="bmp-actions">
              <button type="button" className="sx-btn ghost" onClick={() => setConfirm(null)}>Cancel</button>
              <button type="button" className="sx-btn ok" onClick={doStart}>Start</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

