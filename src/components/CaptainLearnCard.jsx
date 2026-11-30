import { useEffect, useState } from 'react'
import { boatApi } from '../api/boatClient'
import { usePolling } from '../hooks/usePolling'
import { useToast } from './Toast'
import { startLearnWatch, stopLearnWatch } from '../lib/laptopCaptain'

const GREEN = '#32D74B'
const AMBER = '#FF9F0A'
const BLUE = '#3B9EFF'
const RED = '#FF453A'

/**
 * The pool captain learns THIS boat before it drives (boat-hub/pool_pilot.py):
 * 1. you drive it by hand (CH6 UP) with "Learning" on - it records how the boat
 *    turns at each throttle, the delays and what the camera sees;
 * 2. Train captain - it fits the boat's turning and trains its steering on it;
 * 3. CH6 DOWN + Start collecting - it drives straight at the plastic.
 */
export default function CaptainLearnCard() {
  const toast = useToast()
  const { data: st, refresh } = usePolling(boatApi.captainLearnStatus, 1000)
  const [busy, setBusy] = useState('')
  const [forgetArmed, setForgetArmed] = useState(false)
  const on = !!st?.on

  // While learning, send the camera AI's sightings to the hub (any tab).
  useEffect(() => {
    if (on) startLearnWatch()
    else stopLearnWatch()
  }, [on])

  if (!st || st.success === false) return null
  const cov = st.coverage || { items: [] }
  const m = st.model
  const recording = !!st.recording

  async function act(key, fn, okTitle) {
    setBusy(key)
    try {
      const r = await fn()
      toast.fromResult(r, okTitle)
      refresh()
    } finally {
      setBusy('')
    }
  }

  const color = st.training ? BLUE : on ? (recording ? GREEN : AMBER) : m ? GREEN : AMBER
  const word = st.training ? 'TRAINING…' : on ? (recording ? 'RECORDING' : 'LEARNING') : m ? 'TRAINED' : 'NOT LEARNED YET'
  const sub = st.training ? 'fitting the boat and trying steering settings'
    : on ? (recording ? 'you are driving - keep going'
      : st.who !== 'manual' ? 'flip CH6 UP and drive it by hand'
        : !st.armed ? 'arm the boat (fin stick right, throttle down) and drive it by hand'
          : st.flight_mode && st.flight_mode !== 'MANUAL' ? `the Pixhawk is in ${st.flight_mode}, not MANUAL - check MODE1 / the CH6 switch`
            : 'drive it by hand (throttle up)')
      : m ? `learned ${m.created} from ${Math.round((m.learned_s || 0) / 60 * 10) / 10} min of driving`
        : 'it already drives on starter settings - learning makes it sharper'

  return (
    <div className="rounded-[14px] px-4 py-3" style={{ background: 'var(--sx-card)', border: '1px solid var(--sx-line)', borderLeft: `4px solid ${color}` }}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 text-[15px] font-semibold leading-tight text-ink">
            Captain learns the boat
            <span className={`rounded-full px-2 py-0.5 text-[11px] font-bold uppercase tracking-wider ${recording ? 'animate-pulse' : ''}`} style={{ background: `${color}1f`, color }}>{word}</span>
            <span className="text-[13px] font-normal text-muted">{sub}</span>
          </div>
          <div className="mt-0.5 text-[12.5px] text-muted">
            1. CH6 <b className="text-ink">UP</b>, arm, <b className="text-ink">Start learning</b>, drive 2–3 min: straight runs, gentle and hard turns both ways, slow and fast, a bottle in view while turning ·
            2. <b className="text-ink">Train captain</b> · 3. CH6 <b className="text-ink">DOWN</b> + Start collecting
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={!!busy || st.training} onClick={() => act('learn', () => boatApi.captainLearn(!on), on ? 'Learning stopped' : 'Learning: drive the boat by hand')}
            className="rounded-xl px-4 py-2.5 text-[14px] font-semibold disabled:opacity-50"
            style={on ? { background: AMBER, color: '#1a0f00' } : { background: `${GREEN}22`, color: GREEN, border: `1px solid ${GREEN}77` }}>
            {busy === 'learn' ? '…' : on ? 'Stop learning' : 'Start learning'}
          </button>
          <button type="button" disabled={!!busy || st.training || !cov.ready} onClick={() => act('train', boatApi.captainTrain, 'Captain trained')}
            title={cov.ready ? 'Fit the boat and train the steering' : 'Drive more first (see the bars)'}
            className="rounded-xl px-4 py-2.5 text-[14px] font-semibold disabled:opacity-50"
            style={{ background: BLUE, color: '#fff' }}>
            {busy === 'train' || st.training ? 'Training…' : 'Train captain'}
          </button>
          {(m || cov.recorded_s > 0) && (
            <button type="button" disabled={!!busy || st.training}
              onClick={() => (forgetArmed ? act('forget', boatApi.captainForget, 'Forgotten').then(() => setForgetArmed(false)) : setForgetArmed(true))}
              onBlur={() => setForgetArmed(false)}
              className="rounded-xl px-3 py-2.5 text-[13px] font-semibold disabled:opacity-50"
              style={{ background: forgetArmed ? RED : 'transparent', color: forgetArmed ? '#fff' : RED, border: `1px solid ${RED}66` }}>
              {forgetArmed ? 'Sure? Forget' : 'Forget'}
            </button>
          )}
        </div>
      </div>

      {(on || !m) && (
        <div className="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-3 lg:grid-cols-6">
          {cov.items.map((i) => (
            <div key={i.key} className="min-w-0">
              <div className="flex justify-between gap-2 text-[11.5px] font-semibold">
                <span className="truncate text-muted">{i.label}</span>
                <span className="tnum shrink-0 whitespace-nowrap" style={{ color: i.done ? GREEN : 'var(--sx-ink)' }}>{Math.min(i.need_s, Math.round(i.have_s))}/{i.need_s} s</span>
              </div>
              <div className="mt-0.5 h-1.5 rounded-full" style={{ background: 'var(--sx-line2)' }}>
                <div className="h-1.5 rounded-full" style={{ width: `${Math.min(100, (i.have_s / i.need_s) * 100)}%`, background: i.done ? GREEN : AMBER }} />
              </div>
            </div>
          ))}
          <div className="col-span-full text-[11.5px] text-muted">
            camera saw plastic {cov.sightings} times (for its field of view and delay - optional)
            {st.link_rtt_s != null && <> · link round trip {Math.round(st.link_rtt_s * 1000)} ms</>}
            {st.gyro === false && <b style={{ color: AMBER }}> · no gyro from the Pixhawk yet</b>}
          </div>
        </div>
      )}

      {m && !on && (
        <div className="mt-2 text-[12.5px] text-muted">
          Turns up to <b className="text-ink tnum">{m.turn_rates?.['30']}°/s</b> at 30 % throttle (<span className="tnum">{m.turn_rates?.['20']}</span> at 20 %, <span className="tnum">{m.turn_rates?.['45']}</span> at 45 %)
          {' '}· reacts after <b className="text-ink tnum">{((m.react_s ?? m.delay_s) + (m.link_rtt_s || 0)).toFixed(2)} s</b> (link included)
          {' '}· a 40° turn settles in <b className="text-ink tnum">{m.turn40_s ?? '>10'} s</b>
          {' '}· fits <span className="tnum">{Math.round(m.fit_pct)}%</span>
          {' '}· camera {m.camera_learned ? <>view <span className="tnum">{m.fov_deg}°</span>, delay <span className="tnum">{m.cam_lag_s} s</span></> : <>not learned ({m.camera_note}) - using {m.fov_deg}°</>}
          {m.fins_reversed && <b style={{ color: AMBER }}> · fins work reversed (it copes)</b>}
        </div>
      )}
      {st.last_train && !st.last_train.ok && (
        <div className="mt-1.5 text-[12.5px] font-semibold" style={{ color: AMBER }}>{st.last_train.message}</div>
      )}
    </div>
  )
}
