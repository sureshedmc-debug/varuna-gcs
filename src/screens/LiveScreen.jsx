import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useMap } from 'react-leaflet'
import './LiveScreen.css'
import { api } from '../api/client'
import { useSystem } from '../components/SystemContext'
import { usePolling } from '../hooks/usePolling'
import { useToast } from '../components/Toast'
import { StaleBadge, CommandButton, CommandPanel } from '../components/ui'
import VideoHUD from '../components/VideoHUD'
import MapCanvas from '../components/MapCanvas'
import LiveDetectionMarkers from '../components/LiveDetectionMarkers'
import LiveBoatMarkers from '../components/LiveBoatMarkers'
import WasteLocationsPanel from '../components/WasteLocationsPanel'
import LatestDetectionBanner from '../components/LatestDetectionBanner'
import { BoatLiveCollectCard } from '../components/BoatLiveCollectCard'
import DroneMiniMap, { DroneGpsLayer, readDroneGps, useDroneTrail } from '../components/DroneMiniMap'
import { useBoat } from '../components/BoatContext'
import { useRecommendedConf } from '../components/BackgroundDetect'
import { pick, bool, num } from '../lib/format'
import { cmd } from '../lib/commands'

const WebcamDetect = lazy(() => import('../components/WebcamDetect'))

const VIEWS = [['video', 'Drone camera'], ['map', 'Map'], ['webcam', 'Laptop AI cam']]

// The side panels can change the viewport without a browser resize event.
function LiveMapSize() {
  const map = useMap()
  useEffect(() => {
    const observer = new ResizeObserver(() => map.invalidateSize({ debounceMoveend: true }))
    observer.observe(map.getContainer())
    return () => observer.disconnect()
  }, [map])
  return null
}

function useCameraStage() {
  const stage = useRef(null)
  useEffect(() => {
    const screen = stage.current.closest('.vrl-glass')
    const observer = new ResizeObserver(() => {
      const canvas = screen.querySelector('.cam-stage > canvas:not(.hidden)')
      if (!canvas) return
      const width = canvas.clientWidth
      const height = canvas.clientHeight
      if (!width || !height) return
      if (canvas.width !== width) canvas.width = width
      if (canvas.height !== height) canvas.height = height
    })
    observer.observe(screen)
    return () => observer.disconnect()
  }, [])
  return stage
}

function BatteryDial({ percent, voltage }) {
  const valid = percent != null && Number.isFinite(+percent) && +percent >= 0 && +percent <= 100
  const value = valid ? num(percent) : voltage != null ? num(voltage, 1) : '—'
  return (
    <div className="vrl-dial">
      <svg viewBox="0 0 100 100" aria-hidden="true">
        {Array.from({ length: 34 }, (_, i) => (
          <path key={i} d="M50 2v8" strokeWidth="4.3" strokeLinecap="round"
            transform={`rotate(${-132 + i * 8} 50 50)`}
            stroke={valid && i < Math.round(+percent * .34) ? 'var(--foam)' : 'currentColor'} />
        ))}
      </svg>
      <strong>{value}</strong>
      <span>{valid ? '% left' : voltage != null ? 'volts' : 'no data'}</span>
    </div>
  )
}

// Keep at most one altitude reading per second, without a second telemetry subscription.
function AltitudeProfile({ altitude, timestamp, connected }) {
  const [points, setPoints] = useState([])
  const second = Math.floor(timestamp / 1000)
  const reading = useRef()
  reading.current = altitude
  useEffect(() => {
    if (!connected || !second) {
      setPoints([])
      return
    }
    const value = reading.current
    if (value == null || !Number.isFinite(+value)) return
    setPoints(old => [...old.filter(p => second - p.time < 60 && p.time < second), { time: second, value: +value }])
  }, [second, connected])

  const heights = points.map(p => p.value)
  const low = Math.min(0, ...heights)
  const span = Math.max(1, Math.max(...heights) - low)
  const path = points.map((p, i) => {
    const start = !i || p.time - points[i - 1].time > 4
    return `${start ? 'M' : 'L'} ${236 - (second - p.time) * 4} ${60 - 54 * (p.value - low) / span}`
  }).join(' ')
  return (
    <section className="vrl-card vrl-profile">
      <div className="vrl-label">Altitude · 60 seconds</div>
      <div className="vrl-readout">{altitude != null ? num(altitude, 1) : '—'} <small>m</small>
        {points.length > 1 && <span>Peak {num(Math.max(...heights), 1)} m</span>}
      </div>
      <div className="vrl-plot">
        <svg viewBox="0 0 236 64" preserveAspectRatio="none" aria-hidden="true">
          <path d="M0 6H236 M0 33H236 M0 60H236" stroke="currentColor" strokeDasharray="3 3" />
          <path d={path} stroke="var(--foam)" strokeWidth="1.5" fill="none" vectorEffect="non-scaling-stroke" />
          {points.length > 1 && <circle cx={236 - (second - points.at(-1).time) * 4}
            cy={60 - 54 * (points.at(-1).value - low) / span} r="2.5" fill="var(--foam)" />}
        </svg>
        {points.length < 2 && <span>{points.length ? 'Sampling…' : 'Awaiting telemetry'}</span>}
      </div>
      <div className="vrl-axis"><span>−60 s</span><span>−30 s</span><span>Now</span></div>
    </section>
  )
}

function LiveIcon({ photo }) {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {photo ? <><path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" /></>
        : <path d="M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5" />}
    </svg>
  )
}

function readTelemetry(t) {
  if (!t) return {}
  return {
    armed:   bool(pick(t, ['armed', 'is_armed'])),
    mode:    pick(t, ['flight_mode', 'mode', 'custom_mode']),
    lat:     pick(t, ['lat', 'latitude']),
    lng:     pick(t, ['lng', 'lon', 'longitude']),
    sats:    pick(t, ['satellites', 'satellites_visible', 'num_sats', 'sats']),
    volt:    pick(t, ['battery_voltage', 'voltage', 'battery']),
    alt:     pick(t, ['altitude', 'alt', 'relative_alt', 'rel_alt']),
    speed:   pick(t, ['speed', 'groundspeed', 'ground_speed']),
    heading: pick(t, ['heading', 'yaw', 'hdg']),
  }
}

export default function LiveScreen() {
  const stage = useCameraStage()
  const { telemetry, simulated } = useSystem()
  const toast   = useToast()
  const ai      = usePolling(api.aiStatus, 5000)
  const [busy, setBusy]               = useState(null)
  // "Full view" hides the side panel; remembered across restarts.
  const [hideWidgets, setHideRaw]     = useState(() => { try { return localStorage.getItem('varuna.live.full') === '1' } catch { return false } })
  const setHideWidgets = (f) => setHideRaw((v) => {
    const n = typeof f === 'function' ? f(v) : f
    try { localStorage.setItem('varuna.live.full', n ? '1' : '0') } catch { /* private window */ }
    return n
  })
  const [mainView, setMainView]       = useState('video') // 'video' | 'map' | 'webcam'
  // The slider starts at the confidence the model's training run found best.
  const [conf, setConf]               = useRecommendedConf()
  // The boat's live collect, on the same screen as the drone's finds.
  const boat     = useBoat()
  const boatLive = boat.reachable === true && !!boat.telemetry.data && !!boat.live

  const t         = readTelemetry(telemetry.data)
  const connected = telemetry.status === 'live' || telemetry.status === 'polling'
  const aiOn      = bool(pick(ai.data, ['ai_enabled', 'enabled', 'live_boxes'])) ?? false

  // The drone's live position (its Pixhawk's GPS, or the VARUNA Cam phone's on it).
  const gps       = readDroneGps(telemetry.data)
  const trail     = useDroneTrail(gps.pos)
  // Arm / take-off / land only mean something with a flight controller on the link.
  const fcUp      = telemetry.data?.fc_connected !== false

  const hasFix = t.lat != null && t.lng != null && Number(t.lat) !== 0
  const cLat   = hasFix ? Number(t.lat) : null
  const cLng   = hasFix ? Number(t.lng) : null
  // No drone fix: follow the boat, so the map still shows the collecting.
  const bt     = boat.reachable === true ? boat.telemetry.data : null
  const bLat   = !hasFix && bt && Number.isFinite(bt.lat) && bt.lat !== 0 ? bt.lat : null
  const bLng   = bLat != null && Number.isFinite(bt.lng) ? bt.lng : null
  const center = useMemo(
    () => (cLat != null && cLng != null ? [cLat, cLng] : bLat != null && bLng != null ? [bLat, bLng] : null),
    [cLat, cLng, bLat, bLng],
  )

  async function run(key, fn, okMsg) {
    setBusy(key)
    try { toast.fromResult(await fn(), okMsg) }
    catch (e) { toast.push({ level: 'bad', title: `Command failed: ${e?.message || e}` }) }
    finally   { setBusy(null) }
  }

  async function toggleAI() {
    setBusy('ai')
    try {
      toast.fromResult(await api.aiToggle(!aiOn), aiOn ? 'AI disabled' : 'AI enabled')
      ai.refresh()
    } catch { toast.push({ level: 'bad', title: 'AI toggle failed' }) }
    finally   { setBusy(null) }
  }

  function takeoff() {
    const v = window.prompt('Takeoff altitude (meters)?', '5')
    if (v == null) return
    const alt = Number(v)
    if (Number.isNaN(alt) || alt <= 0) return toast.push({ level: 'warn', title: 'Enter a valid altitude' })
    run('takeoff', () => cmd.takeoff(alt), 'Taking off')
  }

  const swap = () => setMainView((v) => (v === 'video' ? 'map' : 'video'))
  const batt = pick(telemetry.data, ['battery_percent', 'battery_remaining'])
  const metrics = [
    ['Mode', t.mode ?? '—'],
    ['Motors', t.armed == null ? '—' : t.armed ? 'Armed' : 'Disarmed'],
    ['Speed', t.speed != null ? <>{num(t.speed, 1)} <small>m/s</small></> : '—'],
    ['Satellites', t.sats != null ? num(t.sats) : '—'],
  ]

  return (
    <div className="vrl-console sx-keepdark">
      <div className="vrl-glass">
        <header className="vrl-header">
          <div className="vrl-id">
            <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
              <circle cx="16" cy="16" r="16" fill="#112f33" />
              <path d="M16 26V15l-6-5V6m6 12 6-6V8m-6 14-6-4-3-5m15-1 4-1m-10 4V8m-6 2-4-1m10 13 7-4 2-3" stroke="#fb9278" fill="none" strokeLinecap="round" strokeWidth="1.7" />
            </svg>
            <h1>Varuna Live</h1>
            <div className="vrl-link" data-up={connected}>
              <span>{connected ? 'Drone connected' : 'Drone offline'}</span>
              <small>{simulated ? 'Simulator' : gps.hasFix ? 'GPS acquired' : 'Waiting for GPS'}</small>
            </div>
          </div>
          <div className="vrl-modes" role="group" aria-label="View">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={mainView === key} onClick={() => setMainView(key)}>{label}</button>
            ))}
          </div>
          <div className="vrl-tools">
            {mainView === 'webcam' ? (
              <label className="vrl-conf">Confidence
                <input type="range" min={0.1} max={0.9} step={0.05} value={conf} onChange={(e) => setConf(Number(e.target.value))} />
                <span>{Math.round(conf * 100)}%</span>
              </label>
            ) : (
              <>
                <button type="button" disabled={busy === 'ai'} onClick={toggleAI} aria-pressed={aiOn}>
                  <span className="vrl-dot" />Plastic finder {aiOn ? 'on' : 'off'}
                </button>
                <button type="button" onClick={() => window.open(api.snapshotUrl(), '_blank')} aria-label="Photo" title="Photo">
                  <LiveIcon photo /><span>Photo</span>
                </button>
              </>
            )}
            <button type="button" aria-pressed={hideWidgets} onClick={() => setHideWidgets(v => !v)}
              aria-label={hideWidgets ? 'Show panel' : 'Full view'} title={hideWidgets ? 'Show the side panel' : 'Hide the side panel'}>
              <LiveIcon /><span>{hideWidgets ? 'Show panel' : 'Full view'}</span>
            </button>
          </div>
        </header>

        <div className="vrl-workspace" data-full={hideWidgets}>
          <div className="vrl-center">
            <div className="vrl-stage" ref={stage} data-map={mainView === 'map'}>
              {mainView === 'webcam' ? (
                <Suspense fallback={<div className="flex h-full w-full items-center justify-center text-sm text-white/60">Loading AI detector…</div>}>
                  <WebcamDetect confThr={conf} cover={!hideWidgets} />
                </Suspense>
              ) : (
                <>
                  {/* The feed stays mounted under the map, so detection keeps running in Map view
                      and new plastic keeps appearing on the map. */}
                  <Suspense fallback={<div className="flex h-full w-full items-center justify-center text-sm text-white/60">Loading feed…</div>}>
                    <WebcamDetect confThr={conf} defaultSource="stream" autoStart cover={!hideWidgets} />
                  </Suspense>
                  {mainView === 'map' && (
                    <div className="vrl-map">
                      <MapCanvas center={center} hasFix={hasFix}
                        droneMarker={<DroneGpsLayer pos={gps.pos} heading={gps.heading} acc={gps.acc} trail={trail} home={gps.home} />}>
                        <LiveMapSize />
                        <LiveDetectionMarkers />
                        <LiveBoatMarkers />
                      </MapCanvas>
                    </div>
                  )}
                </>
              )}

              {/* Latest detection + its GPS, big, over the video */}
              {mainView !== 'map' && <LatestDetectionBanner />}

              {/* Map view: the video in a thumbnail */}
              {mainView === 'map' && (
                <button type="button" onClick={swap} title="Back to the drone camera"
                  className="isolate absolute bottom-3 left-3 z-20 h-28 w-44 overflow-hidden rounded-xl"
                  style={{ border: '1px solid rgba(255,255,255,0.18)', boxShadow: '0 4px 20px rgba(0,0,0,0.45)' }}>
                  <VideoHUD speed={t.speed} altitude={t.alt} heading={t.heading} aiOn={aiOn} fill />
                  <span className="absolute inset-x-0 bottom-0 py-1 text-center text-[10px] font-semibold tracking-wide text-white" style={{ background: 'rgba(0,0,0,0.6)' }}>
                    Drone camera
                  </span>
                </button>
              )}
            </div>
            {mainView !== 'webcam' && (
              <section className="vrl-card vrl-commands" aria-label="Flight controls">
                <div className="vrl-label">Flight controls <span>{fcUp ? 'Swipe to confirm' : 'No flight controller connected'}</span></div>
                {fcUp && (
                  <CommandPanel title={null} className="vrl-command-panel">
                    <CommandButton cmd={t.armed ? 'disarm' : 'arm'} disabled={busy === 'arm'}
                      onConfirm={() => run('arm', () => cmd.arm(!t.armed), t.armed ? 'Motors disarmed' : 'Motors armed')} />
                    <CommandButton cmd="takeoff" disabled={busy === 'takeoff'} onConfirm={takeoff} />
                    <CommandButton cmd="rth"     disabled={busy === 'rtl'}
                      onConfirm={() => run('rtl', cmd.rtl, 'Returning to Home')} />
                    <CommandButton cmd="land"    disabled={busy === 'land'}
                      onConfirm={() => run('land', cmd.land, 'Landing')} />
                    <CommandButton cmd="stop"    disabled={busy === 'stop'}
                      onConfirm={() => run('stop', cmd.emergencyStop, 'Emergency stop sent')} />
                  </CommandPanel>
                )}
              </section>
            )}
          </div>

          {!hideWidgets && (
            <div className="vrl-widgets">
              <aside className="vrl-column vrl-left" aria-label="Flight telemetry">
                <section className="vrl-card">
                    <div className="vrl-label">Flight status
                    {telemetry.status !== 'live'
                      ? <StaleBadge connected={connected} lastUpdate={telemetry.lastUpdate} />
                      : <span className="vrl-state" data-sim={simulated}>{simulated ? 'Simulator' : 'Live'}</span>}
                  </div>
                  <div className="vrl-summary">
                    <div><BatteryDial percent={batt} voltage={t.volt} /><div className="vrl-caption">Battery</div></div>
                    <dl>{metrics.map(([label, value]) => (
                      <div key={label}><dt>{label}</dt><dd data-armed={label === 'Motors' && t.armed}>{value}</dd></div>
                    ))}</dl>
                  </div>
                </section>
                <AltitudeProfile altitude={t.alt} connected={connected} timestamp={telemetry.lastUpdate} />
                <section className="vrl-card vrl-systems">
                  <div className="vrl-label">Navigation</div>
                  <dl>
                    <div><dt>Heading</dt><dd>{t.heading != null ? `${num(t.heading)}°` : '—'}</dd></div>
                    <div><dt>GPS fix</dt><dd>{gps.hasFix ? 'Acquired' : 'Waiting'}</dd></div>
                    <div><dt>Accuracy</dt><dd>{gps.acc != null ? `±${num(gps.acc, 1)} m` : '—'}</dd></div>
                    <div><dt>Flight controller</dt><dd>{!connected || !fcUp ? 'Offline' : telemetry.data?.fc_connected ? 'Connected' : '—'}</dd></div>
                  </dl>
                </section>
              </aside>
              <aside className="vrl-column vrl-right" aria-label="Location and detections">
                {mainView !== 'webcam' && <DroneMiniMap embedded g={gps} trail={trail} onOpenMap={mainView === 'video' ? swap : undefined} />}
                {boatLive && <section className="vrl-card vrl-boat"><BoatLiveCollectCard /></section>}
                <WasteLocationsPanel show inline />
              </aside>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
