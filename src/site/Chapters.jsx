// Cinematic scroll chapters.
//   Each chapter pins to the screen while real footage, pre-rendered as a WebP
//   frame set, plays forward and backward with the scroll. Frames load only
//   when the chapter is close, and are let go when it is far away.
//   With reduced motion nothing pins: each chapter is a plain section showing
//   its first frame and all of its text.
import { useEffect, useRef, useState } from 'react'
import { motion, useMotionValueEvent, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import { M } from './content'

// name, how many frames, and the shape of the footage
export const SETS = {
  detect: { n: 105, w: 1100, h: 618, mw: 660, mh: 372 },
  match: { n: 105, w: 1100, h: 470, mw: 660, mh: 282 },
  scoop: { n: 72, w: 560, h: 996, mw: 400, mh: 712 },
  night: { n: 84, w: 960, h: 540, mw: 600, mh: 338 },
}

const pad = (i) => String(i).padStart(3, '0')
const src = (name, i, phone) => M(`seq/${name}${phone ? '-m' : ''}/f${pad(i)}.webp`)
export const poster = (name, phone) => src(name, 1, phone)

const isPhone = () => typeof window !== 'undefined' && window.matchMedia('(max-width: 860px)').matches

// Loads a frame set in order of distance from the frame on screen.
function useFrames(name, near) {
  const [phone] = useState(isPhone)
  const store = useRef({ imgs: [], done: 0 })
  const [, bump] = useState(0)

  useEffect(() => {
    if (!near) return
    const set = SETS[name]
    const imgs = new Array(set.n + 1)
    let killed = false
    let queue = []
    for (let i = 1; i <= set.n; i++) queue.push(i)
    store.current = { imgs, done: 0, phone }

    const load = (i) =>
      new Promise((done) => {
        const img = new Image()
        img.decoding = 'async'
        img.onload = img.onerror = () => {
          if (!killed) {
            imgs[i] = img.naturalWidth ? img : null
            store.current.done += 1
            if (store.current.done % 8 === 0 || store.current.done === set.n) bump((v) => v + 1)
          }
          done()
        }
        img.src = src(name, i, phone)
      })

    ;(async () => {
      await load(1)
      bump((v) => v + 1)
      // a few workers at a time, so the browser keeps up with other work
      const next = async () => {
        while (queue.length && !killed) {
          const i = queue.shift()
          if (!imgs[i]) await load(i)
        }
      }
      await Promise.all([next(), next(), next(), next()])
    })()

    return () => {
      killed = true
      queue = []
      store.current = { imgs: [], done: 0 }
    }
  }, [name, near, phone])

  return store
}

// Paints the frame for the current scroll position onto a canvas.
function ScrubCanvas({ name, progress, near, fit = 'cover', label, active = true }) {
  const set = SETS[name]
  const store = useFrames(name, near)
  const cv = useRef(null)
  const want = useRef(0)
  const on = useRef(true)
  const raf = useRef(0)

  useEffect(() => {
    const draw = () => {
      raf.current = 0
      const c = cv.current
      if (!on.current) return
      const { imgs, phone } = store.current
      if (!c || !imgs?.length) return
      const i = Math.max(1, Math.min(set.n, Math.round(want.current * (set.n - 1)) + 1))
      let img = imgs[i]
      if (!img) for (let d = 1; d < set.n && !img; d++) img = imgs[i - d] || imgs[i + d]
      if (!img) return

      const dpr = Math.min(2, window.devicePixelRatio || 1)
      const box = c.getBoundingClientRect()
      const w = Math.round(box.width * dpr)
      const h = Math.round(box.height * dpr)
      if (c.width !== w || c.height !== h) {
        c.width = w
        c.height = h
      }
      const ctx = c.getContext('2d')
      const iw = img.naturalWidth || (phone ? set.mw : set.w)
      const ih = img.naturalHeight || (phone ? set.mh : set.h)
      const s = fit === 'contain' ? Math.min(w / iw, h / ih) : Math.max(w / iw, h / ih)
      const dw = iw * s
      const dh = ih * s
      ctx.clearRect(0, 0, w, h)
      ctx.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh)
    }

    const ask = () => {
      if (!raf.current) raf.current = requestAnimationFrame(draw)
    }
    const stop = progress.on('change', (v) => {
      want.current = v
      ask()
    })
    window.addEventListener('resize', ask)
    ask()
    const t = setInterval(ask, 400) // keeps painting as more frames arrive
    return () => {
      stop()
      window.removeEventListener('resize', ask)
      clearInterval(t)
      cancelAnimationFrame(raf.current)
      raf.current = 0
    }
  }, [name, progress, set, fit, store])

  useEffect(() => {
    on.current = active
  }, [active])

  return <canvas ref={cv} className="vs-scrub-cv" aria-hidden="true" data-label={label} />
}

// One pinned chapter: outer box scrolls, inner stage stays.
function Chapter({ id, tall, name, fit, children, className = '', poster: alt }) {
  const box = useRef(null)
  const [near, setNear] = useState(false)
  const { scrollYProgress } = useScroll({ target: box, offset: ['start start', 'end end'] })
  const eased = useSpring(scrollYProgress, { stiffness: 120, damping: 30, restDelta: 0.001 })

  useEffect(() => {
    const el = box.current
    if (!el) return
    const io = new IntersectionObserver(([e]) => setNear(e.isIntersecting), { rootMargin: '150% 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  return (
    <section id={id} ref={box} className={`vs-ch ${className}`} style={{ '--tall': tall }}>
      <div className="vs-ch-stage">
        <div className={`vs-ch-media ${fit === 'contain' ? 'is-contain' : ''}`}>
          <img className="vs-ch-poster" src={poster(name, isPhone())} alt={alt} />
          <ScrubCanvas name={name} progress={eased} near={near} fit={fit} label={id} />
        </div>
        <div className="vs-ch-vignette" aria-hidden="true" />
        {children(eased, near)}
      </div>
    </section>
  )
}

// A headline whose words rise out of masks as the chapter is scrolled into.
function Rise({ text, className = '', grad, p, from = 0.01, to = 0.22 }) {
  const words = text.split(' ')
  const step = (to - from) / Math.max(1, words.length)
  return (
    <h2 className={`vs-ch-h ${className}`} aria-label={text}>
      {words.map((w, i) => (
        <RiseWord key={`${w}-${i}`} word={w} p={p} grad={grad != null && i >= grad}
          from={from + i * step * 0.8} to={from + i * step * 0.8 + step * 2.2} />
      ))}
    </h2>
  )
}

function RiseWord({ word, p, grad, from, to }) {
  const y = useTransform(p, [from, to], ['110%', '0%'], { clamp: true })
  const soft = useSpring(y, { stiffness: 150, damping: 26 })
  return (
    <span className="vs-ch-word" aria-hidden="true">
      <motion.span className={grad ? 'vs-grad' : ''} style={{ y: soft }}>{word}</motion.span>
    </span>
  )
}

// Reduced motion: no pinning, just the still and the words.
function Still({ id, name, alt, children, fit }) {
  return (
    <section id={id} className="vs-ch vs-ch-still">
      <div className={`vs-ch-media ${fit === 'contain' ? 'is-contain' : ''}`}>
        <img src={poster(name, isPhone())} alt={alt} />
      </div>
      <div className="vs-ch-body">{children}</div>
    </section>
  )
}

const BEATS = [
  { n: '01', k: 'Detect', t: 'The AI drone spots plastic on the water.', set: 'detect', fit: 'cover' },
  { n: '02', k: 'Locate', t: 'The app matches it and sends the boat its position.', set: 'match', fit: 'cover' },
  { n: '03', k: 'Collect', t: 'The AI boat scoops it into its own bin.', set: 'scoop', fit: 'contain' },
]

export default function Chapters() {
  const still = useReducedMotion()

  if (still) {
    return (
      <>
        <Still id="ch-problem" name="detect" alt="The drone's camera marking a plastic bag floating on the water">
          <h2 className="vs-ch-h">Plastic is choking <span className="vs-grad">our rivers.</span></h2>
          <p>Floating waste is hard to find from a bank and harder to collect by hand. The AI drone finds it from the air.</p>
        </Still>
        {BEATS.map((b) => (
          <Still key={b.n} name={b.set} fit={b.fit} alt={b.t}>
            <span className="vs-ch-k">{b.n} · {b.k}</span>
            <h2 className="vs-ch-h">{b.t}</h2>
          </Still>
        ))}
        <Still id="ch-night" name="night" alt="The AI drone taking off at night under floodlights">
          <h2 className="vs-ch-h">Built, flown and floated.</h2>
          <p>Flown after dark at Science Centre No. 4, with the AI boat working the water below.</p>
        </Still>
      </>
    )
  }

  return (
    <div className="vs-chapters">
      {/* ── the problem ── */}
      <Chapter id="ch-problem" tall="300vh" name="detect" fit="cover"
        poster="The drone's camera marking a plastic bag floating on the water">
        {(p) => <Problem p={p} />}
      </Chapter>

      {/* ── detect · locate · collect ── */}
      <Chapter id="ch-steps" tall="360vh" name="detect" fit="cover" className="vs-ch-steps"
        poster="The AI drone, the app and the AI boat working one after the other">
        {(p, near) => <Steps p={p} near={near} />}
      </Chapter>

      {/* ── night mission ── */}
      <Chapter id="ch-night" tall="250vh" name="night" fit="cover"
        poster="The AI drone taking off at night under floodlights">
        {(p) => <Night p={p} />}
      </Chapter>
    </div>
  )
}

function Problem({ p }) {
  const headOut = useTransform(p, [0, 0.62, 0.8], [1, 1, 0])
  const headUp = useTransform(p, [0, 0.8], ['0px', '-60px'])
  const dark = useTransform(p, [0.62, 1], [0, 0.72])
  const tailIn = useTransform(p, [0.78, 0.93], [0, 1])
  const tailUp = useTransform(p, [0.78, 0.97], ['24px', '0px'])
  const tagIn = useTransform(p, [0.12, 0.3, 0.86, 1], [0, 1, 1, 0])

  return (
    <>
      <motion.div className="vs-ch-dim" style={{ opacity: dark }} aria-hidden="true" />
      <motion.div className="vs-ch-body left" style={{ opacity: headOut, y: headUp }}>
        <span className="vs-ch-k">The problem</span>
        <Rise text="Plastic is choking our rivers." grad={3} p={p} />
        <p className="vs-ch-lead">Bottles and bags drift down rivers every day. Finding floating plastic by eye is slow, and collecting it by hand is slower.</p>
      </motion.div>
      <motion.span className="vs-ch-tag vs-mono" style={{ opacity: tagIn }}>
        Drone camera · live AI detection
      </motion.span>
      <motion.p className="vs-ch-tail" style={{ opacity: tailIn, y: tailUp }}>
        Found from the sky. Now it has to be collected.
      </motion.p>
    </>
  )
}

function Steps({ p, near }) {
  const [beat, setBeat] = useState(0)
  useMotionValueEvent(p, 'change', (v) => {
    const i = v < 0.34 ? 0 : v < 0.67 ? 1 : 2
    setBeat((b) => (b === i ? b : i))
  })
  const b = BEATS[beat]
  // each beat runs 0→1 inside its own third of the chapter
  const inner = useTransform(p, (v) => Math.min(1, Math.max(0, (v - beat / 3) * 3)))

  return (
    <>
      <div className="vs-ch-dim is-soft" aria-hidden="true" />
      {BEATS.map((x, i) => (
        <motion.div className={`vs-ch-layer ${x.fit === 'contain' ? 'is-contain' : ''}`} key={x.n}
          style={{ opacity: i === beat ? 1 : 0 }} aria-hidden={i !== beat}>
          {i > 0 && <BeatMedia set={x.set} fit={x.fit} on={near} progress={inner} active={i === beat} />}
        </motion.div>
      ))}
      <div className="vs-ch-rail" aria-hidden="true">
        {BEATS.map((x, i) => (
          <span key={x.n} className={i <= beat ? 'on' : ''}><i />{x.k}</span>
        ))}
      </div>
      <div className="vs-ch-body left">
        <span className="vs-ch-n" aria-hidden="true">{b.n}</span>
        <span className="vs-ch-k">{b.k}</span>
        <motion.h2 className="vs-ch-h" key={b.n}
          initial={{ opacity: 0, y: 26 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}>
          {b.t}
        </motion.h2>
      </div>
    </>
  )
}

// The second and third beats bring their own frame set.
function BeatMedia({ set, fit, on, progress, active }) {
  return (
    <div className={`vs-ch-media ${fit === 'contain' ? 'is-contain' : ''}`}>
      <img className="vs-ch-poster" src={poster(set, isPhone())} alt="" />
      <ScrubCanvas name={set} progress={progress} near={on} fit={fit} label={set} active={active} />
    </div>
  )
}

function Night({ p }) {
  const blur = useTransform(p, [0, 0.45], ['14px', '0px'])
  const scale = useTransform(p, [0, 0.5], [0.92, 1])
  const fade = useTransform(p, [0, 0.35, 0.8, 1], [0.35, 1, 1, 0])
  const dark = useTransform(p, [0.75, 1], [0.1, 0.8])

  return (
    <>
      <motion.div className="vs-ch-dim" style={{ opacity: dark }} aria-hidden="true" />
      <motion.div className="vs-ch-body center" style={{ opacity: fade, scale, filter: blur }}>
        <span className="vs-ch-k">Night mission</span>
        <h2 className="vs-ch-h big">Built, flown and floated.</h2>
        <p className="vs-ch-lead">Flown after dark, with the AI boat working the water below — the same night it went on to win first place.</p>
      </motion.div>
    </>
  )
}
