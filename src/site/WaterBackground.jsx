// The living river behind the home page (see waterSim.js). It sits under every
// section; your pointer drags ripples through it, scrolling rolls a swell
// across it and roughens the surface, and each section's heading drops a
// ripple as it arrives. With reduced motion it is one still frame.
import { useEffect, useRef } from 'react'

export default function WaterBackground() {
  const ref = useRef(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const mobile = window.matchMedia('(max-width: 760px), (pointer: coarse)').matches
    let water = null
    let raf = 0
    let dead = false
    let io = null
    let lastY = window.scrollY
    let lastT = performance.now()
    let speed = 0
    let chop = 1
    let lastSwell = 0
    let frameMs = 16.7 // smoothed time between frames while the water draws
    let slowSince = 0
    let trail = null // last pointer point that dropped a ripple
    const t0 = performance.now()

    const tick = (ms) => {
      raf = requestAnimationFrame(tick)
      const dt = Math.min(0.1, (ms - lastT) / 1000)
      lastT = ms
      const y = window.scrollY
      const v = dt > 0 ? (y - lastY) / dt : 0
      lastY = y
      speed += (v - speed) * Math.min(1, dt * 8)
      chop += (1 + Math.min(1.4, Math.abs(speed) / 1400) - chop) * Math.min(1, dt * (Math.abs(speed) > 200 ? 4 : 1.2))
      if (Math.abs(speed) > 350 && ms - lastSwell > 450) {
        lastSwell = ms
        water.swell(Math.sign(speed), 0.0025 + Math.min(0.008, Math.abs(speed) / 400000))
      }
      // the hero video covers the whole screen at the top; nothing to draw yet
      if (document.hidden || y < 2) return
      water.frame({ now: (ms - t0) / 1000, scrollY: y, chop })
      // a GPU that can't keep up gets a lower resolution, a notch at a time
      frameMs += (dt * 1000 - frameMs) * 0.05
      if (frameMs > 21) {
        if (!slowSince) slowSince = ms
        else if (ms - slowSince > 1500) { slowSince = 0; frameMs = 16.7; water.degrade() }
      } else slowSince = 0
    }

    const onMove = (e) => {
      if (!water) return
      const x = e.clientX, y = e.clientY
      if (!trail) { trail = [x, y]; return }
      const d = Math.hypot(x - trail[0], y - trail[1])
      if (d < 16) return
      trail = [x, y]
      water.drop(x, y, mobile ? 0.04 : 0.03, Math.min(0.03, 0.01 + d * 0.0002))
    }
    const onDown = (e) => water?.drop(e.clientX, e.clientY, 0.06, 0.06)
    const onResize = () => {
      if (!water) return
      water.resize(window.innerWidth, window.innerHeight)
      if (still) water.frame({ now: 4, scrollY: window.scrollY })
    }

    import('./waterSim').then(({ createWater }) => {
      if (dead) return
      water = createWater(canvas, { mobile, still })
      if (!water) return // no WebGL2: the page keeps its plain dark background
      water.resize(window.innerWidth, window.innerHeight)
      canvas.classList.add('on')
      window.addEventListener('resize', onResize)
      if (still) {
        water.frame({ now: 4, scrollY: window.scrollY })
        return
      }
      window.addEventListener('pointermove', onMove, { passive: true })
      window.addEventListener('pointerdown', onDown, { passive: true })
      // every section heading drops a ripple as it scrolls into view
      io = new IntersectionObserver((entries) => {
        for (const en of entries) {
          if (!en.isIntersecting) continue
          io.unobserve(en.target)
          const r = en.target.getBoundingClientRect()
          const centered = en.target.classList.contains('center')
          const x = centered ? r.left + r.width / 2 : r.left + Math.min(140, r.width * 0.2)
          water.drop(x, r.top + Math.min(r.height, 120) * 0.5, 0.08, 0.07)
        }
      }, { rootMargin: '0px 0px -25% 0px' })
      document.querySelectorAll('.vs .vs-sec-head').forEach((el) => io.observe(el))
      raf = requestAnimationFrame(tick)
    })

    return () => {
      dead = true
      cancelAnimationFrame(raf)
      io?.disconnect()
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerdown', onDown)
      window.removeEventListener('resize', onResize)
      water?.dispose()
    }
  }, [])

  return <canvas ref={ref} className="vs-water-bg" aria-hidden="true" />
}
