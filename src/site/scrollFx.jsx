// Scroll motion for the home page.
//   Shine: an achievement card rises out of the page in 3D, blurred and tilted
//         back, snaps sharp, then a gold light sweeps across it once; on a
//         desktop it tilts toward the mouse with a soft gold glare.
//   usePhotoReveal: photos rise in behind a curtain wipe, settle from a zoom,
//         and drift with a soft parallax as the page scrolls.
// Both stand still with reduced motion.
import { useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { EASE } from './parts'

export function Shine({ as = 'div', delay = 0, className = '', children, ...rest }) {
  const still = useReducedMotion()
  const [lit, setLit] = useState(false)
  const ref = useRef(null)
  const Tag = as
  if (still) return <Tag className={className} {...rest}>{children}</Tag>

  // desktop: the card tilts toward the mouse and a gold glare follows it
  const onMove = (e) => {
    if (e.pointerType !== 'mouse' || !ref.current) return
    const r = ref.current.getBoundingClientRect()
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height
    const st = ref.current.style
    st.setProperty('--rx', `${((0.5 - y) * 7).toFixed(2)}deg`)
    st.setProperty('--ry', `${((x - 0.5) * 9).toFixed(2)}deg`)
    st.setProperty('--gx', `${(x * 100).toFixed(1)}%`)
    st.setProperty('--gy', `${(y * 100).toFixed(1)}%`)
  }
  const onLeave = () => {
    const st = ref.current?.style
    if (!st) return
    st.setProperty('--rx', '0deg')
    st.setProperty('--ry', '0deg')
  }

  return (
    <motion.div className="vs-rise"
      initial={{ opacity: 0, y: 90, rotateX: -32, scale: 0.92, filter: 'blur(12px)' }}
      whileInView={{ opacity: 1, y: 0, rotateX: 0, scale: 1, filter: 'blur(0px)' }}
      viewport={{ once: true, margin: '0px 0px -10% 0px' }}
      transition={{ duration: 1.15, ease: EASE, delay }}
      style={{ transformPerspective: 1100, transformOrigin: '50% 100%' }}
      onAnimationComplete={() => setLit(true)}>
      <Tag ref={ref} className={`${className} vs-tilt${lit ? ' vs-lit' : ''}`} onPointerMove={onMove} onPointerLeave={onLeave} {...rest}>
        {children}
        <span className="vs-sheen" aria-hidden="true" />
      </Tag>
    </motion.div>
  )
}

const WIPE = '.vs-tile:not(.vs-award-tile), .vs-film, .vs-frame-in, .vs-reel-in'
const ZOOM = '.vs-tile:not(.vs-award-tile), .vs-film'

export function usePhotoReveal() {
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const root = document.querySelector('.vs')
    if (!root) return
    const wipes = [...root.querySelectorAll(WIPE)]
    const zooms = new Set(root.querySelectorAll(ZOOM))
    wipes.forEach((el) => {
      el.classList.add('vs-unveil')
      if (zooms.has(el)) el.classList.add('vs-zoom')
    })
    const done = (e) => {
      if (e.propertyName === 'clip-path') e.currentTarget.classList.add('vs-unveiled')
    }
    const io = new IntersectionObserver((entries) => {
      let k = 0
      for (const en of entries) {
        if (!en.isIntersecting) continue
        io.unobserve(en.target)
        en.target.style.setProperty('--d', `${Math.min(k++, 5) * 0.09}s`)
        en.target.addEventListener('transitionend', done)
        en.target.classList.add('vs-in')
      }
    }, { rootMargin: '0px 0px -10% 0px' })
    wipes.forEach((el) => io.observe(el))

    // parallax: the picture drifts a little slower than its frame
    const visible = new Set()
    const vio = new IntersectionObserver((entries) => {
      for (const en of entries) (en.isIntersecting ? visible.add(en.target) : visible.delete(en.target))
    })
    zooms.forEach((el) => vio.observe(el))
    let raf = 0
    const paint = () => {
      raf = 0
      const vh = window.innerHeight
      for (const el of visible) {
        const r = el.getBoundingClientRect()
        const off = (r.top + r.height / 2 - vh / 2) / vh // -1 … 1 across the screen
        el.style.setProperty('--par', `${(-off * 5).toFixed(2)}%`)
      }
    }
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(paint) }
    window.addEventListener('scroll', onScroll, { passive: true })
    paint()

    return () => {
      io.disconnect()
      vio.disconnect()
      cancelAnimationFrame(raf)
      window.removeEventListener('scroll', onScroll)
      wipes.forEach((el) => {
        el.removeEventListener('transitionend', done)
        el.classList.remove('vs-unveil', 'vs-zoom', 'vs-in', 'vs-unveiled')
      })
    }
  }, [])
}
