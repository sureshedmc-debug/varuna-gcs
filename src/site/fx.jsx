// Motion details for the home page, each one small and self-contained:
//   DetectOverlay  an AI box that locks onto the plastic, confidence counting up
//   StepsRail      a glowing line beside "How it works" that fills 01 → 02 → 03
//   MissionMap     a GPS route drawing itself from the boat to each find
//   RiseText       headline words rise out of a mask; gradient words shimmer
//   Roll           numbers roll up like an odometer
//   Cursor         a soft ring that says View / Play over photos and videos
//   useMagnetic    the main buttons lean toward the pointer
//   Marquee        two rows of the tech strip, opposite ways, faster on scroll
//   useFooterWater the big VARUNA at the bottom fills with moving water
//   DroneProgress  a small drone flying down a line shows how far you've read
// Everything sits still with reduced motion.
import { Fragment, isValidElement, useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { EASE } from './parts'

const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
const finePointer = () => window.matchMedia('(hover: hover) and (pointer: fine)').matches
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v))

/** Runs once, the first time the element is well into view. */
function useSeen(ref, threshold = 0.35) {
  const [seen, setSeen] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (reduced()) { setSeen(true); return }
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { setSeen(true); io.disconnect() }
    }, { threshold })
    io.observe(el)
    return () => io.disconnect()
  }, [ref, threshold])
  return seen
}

/** Counts 0 → to once `go` turns true. */
function useCount(go, to, ms = 1200, wait = 0) {
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!go) return
    if (reduced()) { setN(to); return }
    let raf = 0
    const t0 = performance.now() + wait
    const tick = (t) => {
      const k = clamp((t - t0) / ms)
      setN(Math.round(to * (1 - Math.pow(1 - k, 3))))
      if (k < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [go, to, ms, wait])
  return n
}

// ── 1. detection box ───────────────────────────────────────────────────────
// Drawn in the photo's own pixel space; "slice" matches the photo's object-fit: cover.
export function DetectOverlay({ box, label, score, w = 1280, h = 720 }) {
  const ref = useRef(null)
  const seen = useSeen(ref, 0.45)
  const n = useCount(seen, score, 1100, 950)
  const [x0, y0, x1, y1] = box
  const c = 30
  const corners = [[x0, y0, 1, 1], [x1, y0, -1, 1], [x0, y1, 1, -1], [x1, y1, -1, -1]]
  return (
    <svg ref={ref} className={`vs-detect${seen ? ' on' : ''}`} viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <g className="vs-detect-box">
        <rect className="vs-detect-fill" x={x0} y={y0} width={x1 - x0} height={y1 - y0} rx="6" />
        {corners.map(([x, y, sx, sy], i) => <path key={i} d={`M${x} ${y + sy * c}V${y}H${x + sx * c}`} />)}
        <path className="vs-detect-cross" d={`M${(x0 + x1) / 2 - 10} ${(y0 + y1) / 2}h20M${(x0 + x1) / 2} ${(y0 + y1) / 2 - 10}v20`} />
      </g>
      <g className="vs-detect-tag" transform={`translate(${x1 - 250} ${y1 + 16})`}>
        <rect x="0" y="0" width="250" height="42" rx="12" />
        <circle cx="22" cy="21" r="6" />
        <text x="38" y="28">{label} {n}%</text>
      </g>
    </svg>
  )
}

// ── 2. steps rail ──────────────────────────────────────────────────────────
export function StepsRail({ labels }) {
  const ref = useRef(null)
  const [nodes, setNodes] = useState([])
  useEffect(() => {
    const rail = ref.current
    const box = rail?.parentElement
    if (!box) return
    const steps = [...box.querySelectorAll(':scope > .vs-step')]
    const measure = () => setNodes(steps.map((s) => s.offsetTop + s.offsetHeight / 2))
    measure()
    const fill = rail.querySelector('.vs-rail-fill')
    let raf = 0
    const paint = () => {
      raf = 0
      const r = box.getBoundingClientRect()
      const line = window.innerHeight * 0.55
      fill.style.transform = `scaleY(${clamp((line - r.top) / r.height).toFixed(4)})`
      steps.forEach((s, i) => {
        const sr = s.getBoundingClientRect()
        const on = sr.top + sr.height / 2 < line
        s.classList.toggle('vs-step-on', on)
        rail.children[i + 2]?.classList.toggle('on', on)
      })
    }
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(paint) }
    const onResize = () => { measure(); onScroll() }
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onResize)
    paint()
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onResize)
    }
  }, [])
  return (
    <div ref={ref} className="vs-rail" aria-hidden="true">
      <span className="vs-rail-line" />
      <span className="vs-rail-fill" />
      {nodes.map((top, i) => (
        <span key={i} className="vs-rail-node" style={{ top }}><i /><em>{labels[i]}</em></span>
      ))}
    </div>
  )
}

// ── 3. mission map ─────────────────────────────────────────────────────────
const ROUTE = 'M18 112 L62 90 L104 66 L150 44 L184 24'
const PINS = [[62, 90], [104, 66], [150, 44]]
export function MissionMap() {
  const ref = useRef(null)
  const seen = useSeen(ref, 0.4)
  const motionRef = useRef(null)
  const [lat, setLat] = useState(28.65512)
  const [lon, setLon] = useState(77.30411)
  useEffect(() => {
    if (!seen) return
    motionRef.current?.beginElement?.()
    if (reduced()) { setLat(28.65748); setLon(77.30830); return }
    const t0 = performance.now()
    const id = setInterval(() => {
      const k = clamp((performance.now() - t0 - 600) / 4200)
      setLat(28.65512 + 0.00236 * k)
      setLon(77.30411 + 0.00419 * k)
      if (k >= 1) clearInterval(id)
    }, 80)
    return () => clearInterval(id)
  }, [seen])
  return (
    <div ref={ref} className={`vs-map${seen ? ' on' : ''}`} aria-hidden="true">
      <svg viewBox="0 0 200 130">
        <defs>
          <pattern id="vs-map-grid" width="20" height="20" patternUnits="userSpaceOnUse">
            <path d="M20 0H0V20" fill="none" stroke="rgba(103,232,249,0.08)" strokeWidth="1" />
          </pattern>
        </defs>
        <rect width="200" height="130" fill="url(#vs-map-grid)" />
        <path className="vs-map-river" d="M-10 126 C 50 104 86 82 118 62 S 176 22 214 6" />
        <path className="vs-map-route" d={ROUTE} pathLength="1" />
        {PINS.map(([x, y], i) => (
          <g key={i} className="vs-map-pin" style={{ '--i': i }} transform={`translate(${x} ${y})`}>
            <circle className="ring" r="7" />
            <circle className="dot" r="3" />
          </g>
        ))}
        <g className="vs-map-boat" transform={reduced() ? 'translate(184 24)' : undefined}>
          <circle r="4.5" />
          {!reduced() && <animateMotion ref={motionRef} begin="indefinite" dur="4.6s" fill="freeze" path={ROUTE} keyPoints="0;1" keyTimes="0;1" calcMode="spline" keySplines="0.45 0 0.25 1" />}
        </g>
      </svg>
      <div className="vs-map-foot">
        <b>WP {seen ? 3 : 0}/3</b>
        <span>{lat.toFixed(5)}, {lon.toFixed(5)}</span>
      </div>
    </div>
  )
}

// ── 4. headline words ──────────────────────────────────────────────────────
const LINE = { hidden: {}, show: { transition: { staggerChildren: 0.05 } } }
const WORD = { hidden: { y: '115%', rotate: 5 }, show: { y: '0%', rotate: 0, transition: { duration: 0.95, ease: EASE } } }

// Splits a title into words; a gradient span hands its class to each of its words.
function words(node, cls, key) {
  if (typeof node === 'string') {
    return node.split(/(\s+)/).map((p, i) => (!p || /^\s+$/.test(p) ? p : (
      <span className="vs-word" key={`${key}.${i}`}>
        <motion.span className={`vs-word-in${cls ? ` ${cls}` : ''}`} variants={WORD}>{p}</motion.span>
      </span>
    )))
  }
  if (Array.isArray(node)) return node.map((n, i) => words(n, cls, `${key}.${i}`))
  if (isValidElement(node)) {
    const c = node.props.className || ''
    return <Fragment key={key}>{words(node.props.children, /vs-(grad|gold)/.test(c) ? c : cls, `${key}c`)}</Fragment>
  }
  return node
}

export function RiseText({ as = 'h2', className, children }) {
  const C = motion[as]
  if (reduced()) return <C className={className}>{children}</C>
  return (
    <C className={`${className} vs-rise-text`} variants={LINE} initial="hidden" whileInView="show" viewport={{ once: true, margin: '0px 0px -12% 0px' }}>
      {words(children, '', 'w')}
    </C>
  )
}

// ── 5. odometer numbers ────────────────────────────────────────────────────
export function Roll({ value, className = '' }) {
  const ref = useRef(null)
  const seen = useSeen(ref, 0.6)
  let d = 0
  return (
    <b ref={ref} className={`${className} vs-roll${seen ? ' on' : ''}`} aria-label={value}>
      {[...value].map((ch, i) => (/\d/.test(ch) ? (
        <span key={i} className="vs-roll-d" aria-hidden="true">
          <span style={{ '--n': ch, '--i': d++ }}>{'0123456789'.split('').map((x) => <i key={x}>{x}</i>)}</span>
        </span>
      ) : <span key={i} className="vs-roll-c" aria-hidden="true">{ch}</span>))}
    </b>
  )
}

// ── 6. media cursor ────────────────────────────────────────────────────────
// The normal pointer stays. Over a photo or a video a soft ring follows it and
// says View or Play; everywhere else there is nothing extra on screen.
const VIEW = '.vs-tile, .vs-award-hero, .vs-b2-frame, .vs-problem-media'
const PLAY = '.vs-film, .vs-reel'

export function Cursor() {
  const ref = useRef(null)
  const [on, setOn] = useState(false)
  useEffect(() => {
    if (reduced() || !finePointer()) return
    setOn(true)
    const el = ref.current
    const ring = el.querySelector('.vs-cur-ring')
    const label = el.querySelector('.vs-cur-label')
    let x = -200, y = -200, rx = -200, ry = -200, raf = 0, mode = ''
    const tick = () => {
      raf = requestAnimationFrame(tick)
      rx += (x - rx) * 0.22
      ry += (y - ry) * 0.22
      ring.style.transform = `translate(${rx}px, ${ry}px)`
    }
    const setMode = (t) => {
      const v = t && t.closest(VIEW)
      const next = !t ? '' : t.closest(PLAY) || (v && v.querySelector('video')) ? 'play' : v ? 'view' : ''
      if (next === mode) return
      if (!mode && next) { rx = x; ry = y }
      mode = next
      el.dataset.mode = next
      if (next) label.textContent = next === 'play' ? 'Play' : 'View'
    }
    const move = (e) => { x = e.clientX; y = e.clientY; setMode(e.target instanceof Element ? e.target : null) }
    // the page moves under a still mouse: look again at what is under it
    const scroll = () => setMode(document.elementFromPoint(x, y))
    const leave = () => setMode(null)
    window.addEventListener('pointermove', move, { passive: true })
    window.addEventListener('scroll', scroll, { passive: true })
    document.documentElement.addEventListener('pointerleave', leave)
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('pointermove', move)
      window.removeEventListener('scroll', scroll)
      document.documentElement.removeEventListener('pointerleave', leave)
    }
  }, [])
  return (
    <div ref={ref} className="vs-cursor" aria-hidden="true" style={on ? undefined : { display: 'none' }}>
      <span className="vs-cur-ring"><em className="vs-cur-label" /></span>
    </div>
  )
}

// ── 7. magnetic buttons ────────────────────────────────────────────────────
export function useMagnetic(selector) {
  useEffect(() => {
    if (reduced() || !finePointer()) return
    const els = [...document.querySelectorAll(selector)]
    const off = []
    els.forEach((el) => {
      el.classList.add('vs-mag')
      const move = (e) => {
        const r = el.getBoundingClientRect()
        const dx = clamp((e.clientX - (r.left + r.width / 2)) * 0.14, -6, 6)
        const dy = clamp((e.clientY - (r.top + r.height / 2)) * 0.2, -4, 4)
        el.style.translate = `${dx.toFixed(1)}px ${dy.toFixed(1)}px`
      }
      const leave = () => { el.style.translate = '' }
      el.addEventListener('pointermove', move)
      el.addEventListener('pointerleave', leave)
      off.push(() => {
        el.removeEventListener('pointermove', move)
        el.removeEventListener('pointerleave', leave)
        el.classList.remove('vs-mag')
        el.style.translate = ''
      })
    })
    return () => off.forEach((f) => f())
  }, [selector])
}

// ── 8. two-way tech strip ──────────────────────────────────────────────────
export function Marquee({ items, reverse = false, speed = 38 }) {
  const ref = useRef(null)
  useEffect(() => {
    const track = ref.current
    if (!track || reduced()) return
    let x = 0, raf = 0, last = performance.now(), lastY = window.scrollY, boost = 0, visible = false
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting })
    io.observe(track)
    const tick = (t) => {
      raf = requestAnimationFrame(tick)
      const dt = Math.min(0.05, (t - last) / 1000)
      last = t
      const y = window.scrollY
      const v = dt > 0 ? Math.abs(y - lastY) / dt : 0
      lastY = y
      boost += (Math.min(1.5, v / 600) - boost) * Math.min(1, dt * 4)
      if (!visible) return
      const half = track.scrollWidth / 2
      x -= speed * (1 + boost) * dt * (reverse ? -1 : 1)
      if (x <= -half) x += half
      if (x > 0) x -= half
      track.style.transform = `translate3d(${x.toFixed(2)}px, 0, 0)`
    }
    raf = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(raf); io.disconnect() }
  }, [reverse, speed])
  return (
    <div ref={ref} className="vs-marquee-track">
      {[0, 1].map((k) => items.map((s) => <span key={`${k}-${s}`} aria-hidden={k === 1}>{s}</span>))}
    </div>
  )
}

// ── 10. team card depth ────────────────────────────────────────────────────
/** Mouse depth for a card: children read --px / --py (-1 … 1). */
export function depth(e) {
  if (e.pointerType !== 'mouse') return
  const el = e.currentTarget
  const r = el.getBoundingClientRect()
  el.style.setProperty('--px', (((e.clientX - r.left) / r.width) * 2 - 1).toFixed(3))
  el.style.setProperty('--py', (((e.clientY - r.top) / r.height) * 2 - 1).toFixed(3))
}
export function flatten(e) {
  e.currentTarget.style.setProperty('--px', '0')
  e.currentTarget.style.setProperty('--py', '0')
}

// ── 11. water inside the footer wordmark ───────────────────────────────────
export function useFooterWater() {
  useEffect(() => {
    const el = document.querySelector('.vs .vs-foot-big')
    if (!el) return
    el.classList.add('vs-water-text')
    if (reduced()) {
      el.style.setProperty('--lvl', `${el.offsetHeight * 0.62}px`)
      return () => el.classList.remove('vs-water-text')
    }
    let visible = false, raf = 0, lvl = 0
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting })
    io.observe(el)
    const t0 = performance.now()
    const tick = (t) => {
      raf = requestAnimationFrame(tick)
      if (!visible) return
      const r = el.getBoundingClientRect()
      const vh = window.innerHeight
      // 0 as the word comes into view, 1 at the very bottom of the page
      const left = document.documentElement.scrollHeight - vh - window.scrollY
      const k = clamp((vh - r.top) / Math.max(1, vh - r.top + left))
      const target = r.height * (0.08 + 0.8 * k)
      lvl += (target - lvl) * 0.06
      const s = (t - t0) / 1000
      el.style.setProperty('--lvl', `${(lvl + Math.sin(s * 1.3) * 3).toFixed(1)}px`)
      el.style.setProperty('--wx', `${(s * 46).toFixed(1)}px`)
      el.style.setProperty('--wx2', `${(-s * 30).toFixed(1)}px`)
    }
    raf = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(raf); io.disconnect(); el.classList.remove('vs-water-text') }
  }, [])
}

// ── 12. drone scroll indicator ─────────────────────────────────────────────
export function DroneProgress() {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    let raf = 0
    const paint = () => {
      raf = 0
      const max = document.documentElement.scrollHeight - window.innerHeight
      const p = max > 0 ? clamp(window.scrollY / max) : 0
      el.style.setProperty('--p', p.toFixed(4))
      el.classList.toggle('show', window.scrollY > window.innerHeight * 0.6)
    }
    const on = () => { if (!raf) raf = requestAnimationFrame(paint) }
    window.addEventListener('scroll', on, { passive: true })
    window.addEventListener('resize', on)
    paint()
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('scroll', on)
      window.removeEventListener('resize', on)
    }
  }, [])
  return (
    <div ref={ref} className="vs-dprog" aria-hidden="true">
      <span className="vs-dprog-line" />
      <span className="vs-dprog-fill" />
      <svg className="vs-dprog-drone" viewBox="-16 -16 32 32">
        <path d="M-9 -9L9 9M9 -9L-9 9" />
        <rect x="-4" y="-4" width="8" height="8" rx="2" />
        {[[-9, -9], [9, -9], [-9, 9], [9, 9]].map(([cx, cy]) => (
          <g key={`${cx}${cy}`} transform={`translate(${cx} ${cy})`}><circle className="rotor" r="5.5" /></g>
        ))}
      </svg>
    </div>
  )
}
