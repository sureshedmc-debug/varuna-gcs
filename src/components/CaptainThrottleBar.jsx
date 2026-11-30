import { useEffect, useState } from 'react'
import { LIMIT_MAX, LIMIT_MIN, captainState, setThrottleLimit, subscribeCaptain } from '../lib/laptopCaptain'

const YELLOW = '#FACC15'
const GREEN = '#32D74B'
const RED = '#FF453A'

/**
 * The highlighted throttle limit for the app's AI captain (lib/laptopCaptain.js):
 * the highest throttle it may ever use. Shown on the Boat tab under Start / Stop
 * when the boat link is the boat hub (the boat with no brain, since 2026-12-01).
 */
export default function CaptainThrottleBar() {
  const [cap, setCap] = useState(captainState)
  useEffect(() => subscribeCaptain((s) => setCap((p) => (p.limit === s.limit && p.thr === s.thr && p.on === s.on ? p : s))), [])
  const pct = Math.round(cap.limit * 100)
  const maxPct = Math.round(LIMIT_MAX * 100)
  return (
    <div className="rounded-[14px] p-3.5" style={{ background: `${YELLOW}14`, border: `2px solid ${YELLOW}` }}>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <label htmlFor="captain-thr-limit" className="text-[13px] font-bold uppercase tracking-[0.07em]" style={{ color: YELLOW }}>
          ⚡ Captain throttle limit
        </label>
        <div className="flex flex-wrap items-center gap-1.5">
          {[15, 25, 35, 45].map((v) => (
            <button key={v} type="button" onClick={() => setThrottleLimit(v / 100)}
              className="rounded-lg px-3 py-1 text-[12.5px] font-bold"
              style={pct === v ? { background: YELLOW, color: '#000' } : { background: 'var(--sx-card)', color: 'var(--sx-ink)', border: '1px solid var(--sx-line2)' }}>{v}%</button>
          ))}
          <span className="ml-2 font-mono text-[30px] font-bold leading-none tnum" style={{ color: YELLOW }}>{pct}%</span>
        </div>
      </div>
      <div className="relative mt-2.5 h-6">
        <div className="absolute inset-x-0 top-1/2 h-3 -translate-y-1/2 rounded-full" style={{ background: 'var(--sx-line2)' }} />
        <div className="absolute left-0 top-1/2 h-3 -translate-y-1/2 rounded-full"
          style={{ width: `${(pct / maxPct) * 100}%`, background: `linear-gradient(90deg, ${GREEN}, ${YELLOW}${pct > 40 ? `, ${RED}` : ''})` }} />
        {cap.on && (
          <div className="absolute top-0 h-6 w-[4px] -translate-x-1/2 rounded bg-white" title="throttle now"
            style={{ left: `${Math.min(100, ((cap.thr * 100) / maxPct) * 100)}%`, boxShadow: '0 0 0 2px rgba(0,0,0,0.5)' }} />
        )}
        <input id="captain-thr-limit" type="range" min={Math.round(LIMIT_MIN * 100)} max={maxPct} step={1} value={pct}
          onChange={(e) => setThrottleLimit(Number(e.target.value) / 100)}
          className="absolute inset-0 h-6 w-full cursor-pointer opacity-0"
          aria-label="Highest throttle the AI captain may use" />
      </div>
      <div className="mt-1 flex justify-between gap-2 text-[11.5px] font-semibold text-muted">
        <span>{Math.round(LIMIT_MIN * 100)}% gentle</span>
        <span className="text-center">the AI captain never goes above this · white mark = now · Esc stops it</span>
        <span>{maxPct}% max</span>
      </div>
    </div>
  )
}
