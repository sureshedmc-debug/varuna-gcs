// The Water Quality tab: the turbidity probe on the boat ESP32 (D34, on the boat phone's USB hub),
// read live through the boat hub (boat-hub/water_quality.py). Every reading is
// stored by the hub (a CSV per day in boat-hub/water/), with the GPS position when
// the phone has a fix; "Save a reading here" stores an averaged spot reading.
import { useEffect, useMemo, useState } from 'react'
import { MapContainer, CircleMarker, Tooltip, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { Page, Pill, TabHeader, Section, Kpi, EmptyState } from '../components/simple/Simple'
import CachedTileLayer from '../components/CachedTileLayer'
import { SAT_URL } from '../components/MapCanvas'
import { boatApi, getBoatBase } from '../api/boatClient'
import { usePolling } from '../hooks/usePolling'
import { useToast } from '../components/Toast'

const HINT = 'Live water clarity from the turbidity probe on the boat. Every reading is saved with the boat’s position.'

// NTU bands (lower = clearer) - the same words the hub uses.
function band(ntu) {
  if (ntu == null) return { word: '—', color: 'var(--sx-muted)' }
  if (ntu < 10) return { word: 'Clear', color: '#32D74B' }
  if (ntu < 50) return { word: 'Slightly cloudy', color: '#D6C21F' }
  if (ntu < 150) return { word: 'Cloudy', color: '#FF9F0A' }
  return { word: 'Murky', color: '#FF453A' }
}

const fmtTime = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const fmtDateTime = (t) => new Date(t * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
const fileUrl = (path) => getBoatBase() + path

/** NTU over time: a plain SVG line with the band colours behind it. */
function NtuChart({ points }) {
  const W = 720
  const H = 180
  if (points.length < 2) {
    return <div className="grid h-[180px] place-items-center text-[13px] text-muted">The graph starts after a few readings.</div>
  }
  const t0 = points[0].t
  const t1 = points[points.length - 1].t
  const maxN = Math.max(60, ...points.map((p) => p.ntu || 0)) * 1.1
  const x = (t) => ((t - t0) / Math.max(1, t1 - t0)) * W
  const y = (n) => H - (Math.min(n, maxN) / maxN) * H
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.ntu || 0).toFixed(1)}`).join(' ')
  const bands = [[0, 10, '#32D74B'], [10, 50, '#D6C21F'], [50, 150, '#FF9F0A'], [150, maxN, '#FF453A']]
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-[180px] w-full" role="img" aria-label="Turbidity over time">
        {bands.filter(([a]) => a < maxN).map(([a, b, c]) => (
          <rect key={a} x="0" width={W} y={y(Math.min(b, maxN))} height={y(a) - y(Math.min(b, maxN))} fill={c} opacity="0.08" />
        ))}
        <path d={d} fill="none" stroke="var(--sx-accent, #3B9EFF)" strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      </svg>
      <div className="mt-1 flex justify-between text-[11.5px] text-muted tnum">
        <span>{fmtTime(t0)}</span><span>top of graph {Math.round(maxN)} NTU</span><span>{fmtTime(t1)}</span>
      </div>
    </div>
  )
}

function FitTrack({ pts }) {
  const map = useMap()
  const [done, setDone] = useState(false)
  useEffect(() => {
    if (done || !pts.length) return
    map.fitBounds(pts.map((p) => [p.lat, p.lng]), { padding: [24, 24], maxZoom: 19 })
    setDone(true)
  }, [pts, done, map])
  return null
}

function WaterMap({ track }) {
  const pts = useMemo(() => track.filter((p) => p.lat != null && p.lng != null), [track])
  if (!pts.length) {
    return <EmptyState icon="water" title="No positions yet">Readings get a map position once the boat phone has a GPS fix (outdoors).</EmptyState>
  }
  return (
    <div className="relative isolate h-[320px] overflow-hidden rounded-xl">
      <MapContainer center={[pts[0].lat, pts[0].lng]} zoom={18} attributionControl={false} scrollWheelZoom={false} style={{ height: '100%', width: '100%', background: '#0A0C0F' }}>
        <CachedTileLayer url={SAT_URL} maxZoom={19} />
        <FitTrack pts={pts} />
        {pts.map((p) => {
          const b = band(p.ntu)
          return (
            <CircleMarker key={p.t} center={[p.lat, p.lng]} radius={5} pathOptions={{ color: b.color, fillColor: b.color, fillOpacity: 0.85, weight: 1 }}>
              <Tooltip>{p.ntu} NTU · {b.word} · {fmtTime(p.t)}</Tooltip>
            </CircleMarker>
          )
        })}
      </MapContainer>
    </div>
  )
}

export default function WaterQualityScreen() {
  const toast = useToast()
  const { data: st, refresh } = usePolling(boatApi.waterStatus, 1000)
  const { data: trackRaw } = usePolling(() => boatApi.waterTrack(900), 3000)
  const { data: readingsRaw, refresh: refreshReadings } = usePolling(() => boatApi.waterReadings(30), 5000)
  const [busy, setBusy] = useState('')
  const [refNtu, setRefNtu] = useState('')

  const track = Array.isArray(trackRaw) ? trackRaw : []
  const readings = Array.isArray(readingsRaw) ? readingsRaw : []
  const live = !!st?.connected
  const b = band(live ? st.ntu : null)
  const measuring = st?.measuring
  const recent = track.slice(-300)   // about the last 10 minutes (a point every 2 s)
  const today = new Date().toISOString().slice(0, 10)
  const todayRows = (st?.days || []).find((d) => d.day === today)?.rows || 0

  async function act(key, fn, okTitle) {
    setBusy(key)
    try {
      const r = await fn()
      toast.fromResult(r, okTitle)
      refresh()
      refreshReadings()
    } finally {
      setBusy('')
    }
  }

  // When a spot measurement finishes, show its result.
  const [wasMeasuring, setWasMeasuring] = useState(false)
  useEffect(() => {
    if (measuring && !wasMeasuring) setWasMeasuring(true)
    if (!measuring && wasMeasuring) {
      setWasMeasuring(false)
      refreshReadings()
    }
  }, [measuring, wasMeasuring, refreshReadings])

  return (
    <Page>
      <TabHeader icon="water" title="Water Quality" hint={HINT}>
        {!st ? <Pill>Connecting…</Pill>
          : live ? <Pill tone="ok" pulse>Sensor live</Pill>
            : <Pill tone="warn">No sensor reading</Pill>}
      </TabHeader>

      {st && !live && (
        <Section title="The turbidity probe isn’t sending a reading" sub={st.error || 'Waiting for the boat hub…'}>
          <ol className="list-decimal space-y-1 pl-5 text-[13.5px] text-muted">
            <li>Probe wires to the <b className="text-ink">ESP32</b>: red → VIN (5 V), black → GND, blue (OUT) → 10 kΩ → <b className="text-ink">D34</b>, and D34 → 20 kΩ → GND.</li>
            <li>The switch on the probe’s little board on <b className="text-ink">A</b> (analog).</li>
            <li>ESP32 and Pixhawk both on the <b className="text-ink">USB OTG hub</b> on the boat phone; allow USB access on the phone.</li>
            <li><b className="text-ink">VARUNA Boat Link 4.1</b> open on the phone (it shows an “ESP32: OK” line), Start VARUNA running.</li>
          </ol>
        </Section>
      )}

      <div className="sx-kpis">
        <Kpi label="Turbidity" value={live ? st.ntu : '—'} unit="NTU" color={b.color} note="lower = clearer water" />
        <Kpi label="Water" value={<span style={{ color: b.color }}>{b.word}</span>} note="clear < 10 · cloudy 50+ · murky 150+" />
        <Kpi label="Probe voltage" value={live && st.volts != null ? st.volts.toFixed(2) : '—'} unit="V" note={st?.calibrated ? 'calibrated' : 'not calibrated (maker’s curve)'} />
        <Kpi label="Saved today" value={todayRows} unit="readings" note={(st?.gps_fix || 0) >= 2 ? 'with GPS position' : 'no GPS fix: saved without position'} />
      </div>

      <Section title="Turbidity, last 10 minutes" sub="One point every 2 seconds, smoothed over a few seconds so bubbles don’t spike it.">
        <NtuChart points={recent} />
      </Section>

      <Section title="Where it was measured" sub="Each dot is a saved reading, coloured by how clear the water was.">
        <WaterMap track={track} />
      </Section>

      <Section title="Take a reading" sub="Holds the boat’s probe reading for a few seconds and saves the average as one sample at this spot."
        actions={
          <button type="button" className="sx-btn" disabled={!live || !!measuring || !!busy}
            onClick={() => act('measure', boatApi.waterMeasure, 'Measuring')}>
            {measuring ? `Measuring… ${Math.max(0, Math.round(measuring.seconds - measuring.elapsed))} s` : 'Save a reading here'}
          </button>
        }>
        {readings.length === 0 ? (
          <p className="text-[13px] text-muted">No saved samples yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="text-muted">
                <tr><th className="py-1 pr-3 font-semibold">When</th><th className="pr-3 font-semibold">NTU</th><th className="pr-3 font-semibold">Water</th><th className="pr-3 font-semibold">Range</th><th className="font-semibold">Position</th></tr>
              </thead>
              <tbody>
                {readings.slice(0, 15).map((r) => {
                  const rb = band(r.ntu)
                  return (
                    <tr key={r.id} className="border-t" style={{ borderColor: 'var(--sx-line)' }}>
                      <td className="py-1.5 pr-3 tnum">{fmtDateTime(r.t)}</td>
                      <td className="pr-3 font-semibold tnum">{r.ntu}</td>
                      <td className="pr-3" style={{ color: rb.color }}>{rb.word}</td>
                      <td className="pr-3 tnum text-muted">{r.min}–{r.max}</td>
                      <td className="tnum text-muted">{r.lat != null ? `${r.lat.toFixed(5)}, ${r.lng.toFixed(5)}` : 'no GPS'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title="Calibrate" sub="Each probe differs a little. Put it in clean (bottled) water and press the first button; a second sample of known NTU makes it more exact.">
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="sx-btn" disabled={!live || !!busy} onClick={() => act('clear', () => boatApi.waterCalibrate('clear'), 'Calibrated')}>
            Probe is in clear water
          </button>
          <input className="sx-input" style={{ width: 140, minWidth: 0, flex: '0 0 140px' }} type="number" min="1" step="any" placeholder="known NTU" aria-label="Reference sample NTU"
            value={refNtu} onChange={(e) => setRefNtu(e.target.value)} />
          <button type="button" className="sx-btn ghost" disabled={!live || !!busy || !(Number(refNtu) > 0)}
            onClick={() => act('ref', () => boatApi.waterCalibrate('reference', Number(refNtu)), 'Reference set')}>
            Probe is in this sample
          </button>
          <button type="button" className="sx-btn ghost" disabled={!!busy || !st?.calibrated} onClick={() => act('reset', () => boatApi.waterCalibrate('reset'), 'Calibration cleared')}>
            Reset
          </button>
        </div>
        {st?.clear_volts && (
          <p className="mt-2 text-[12.5px] text-muted tnum">
            Clear water = {st.clear_volts} V{st.ref_ntu ? ` · reference ${st.ref_ntu} NTU = ${st.ref_volts} V` : ''}
          </p>
        )}
      </Section>

      <Section title="Stored data" sub="Every reading is kept on this laptop (boat-hub/water/), one spreadsheet per day.">
        {(st?.days || []).length === 0 ? (
          <p className="text-[13px] text-muted">Nothing stored yet: data is saved as soon as the probe sends readings.</p>
        ) : (
          <ul className="divide-y" style={{ borderColor: 'var(--sx-line)' }}>
            {st.days.map((d) => (
              <li key={d.day} className="flex items-center justify-between gap-3 py-2 text-[13.5px]">
                <span><b className="text-ink">{d.day}</b> <span className="text-muted tnum">· {d.rows} readings · {d.kb} KB</span></span>
                <a className="sx-btn ghost sm" href={fileUrl(`/api/water/csv/${d.day}`)} download={`varuna-water-${d.day}.csv`}>Download CSV</a>
              </li>
            ))}
          </ul>
        )}
        {readings.length > 0 && (
          <a className="sx-btn ghost sm mt-3 inline-flex" href={fileUrl('/api/water/readings.csv')} download="varuna-water-readings.csv">Download saved samples (CSV)</a>
        )}
      </Section>
    </Page>
  )
}
