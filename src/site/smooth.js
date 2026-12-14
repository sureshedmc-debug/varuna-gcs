// Smooth scrolling for the home page: a long, soft glide on wheel and touch.
// Anchor links go through lenis.scrollTo when it is running, so the nav still
// lands on the right section. Reduced motion keeps the browser's own scrolling.
import { useEffect } from 'react'
import { useReducedMotion } from 'framer-motion'

let lenis = null

// Hands an element to lenis; false when smooth scrolling is not running.
export function smoothTo(el) {
  if (!lenis || !el) return false
  lenis.scrollTo(el, { duration: 1.6 })
  return true
}

export function scrollToId(id) {
  const el = typeof document !== 'undefined' && document.getElementById(id)
  if (!el) return
  if (!smoothTo(el)) el.scrollIntoView({ behavior: 'smooth' })
}

export function scrollToTop(now = false) {
  if (lenis) lenis.scrollTo(0, now ? { immediate: true } : { duration: 1.6 })
  else window.scrollTo({ top: 0, behavior: now ? 'auto' : 'smooth' })
}

export function useSmoothScroll() {
  const still = useReducedMotion()

  useEffect(() => {
    if (still) return
    let live = true
    let raf = 0
    let stop = () => {}

    import('lenis').then(({ default: Lenis }) => {
      if (!live) return
      const it = new Lenis({ lerp: 0.065, smoothWheel: true, wheelMultiplier: 0.85, syncTouch: true, syncTouchLerp: 0.06, touchInertiaExponent: 1.7, touchMultiplier: 1 })
      lenis = it
      const tick = (t) => {
        it.raf(t)
        raf = requestAnimationFrame(tick)
      }
      raf = requestAnimationFrame(tick)
      stop = () => {
        cancelAnimationFrame(raf)
        it.destroy()
        if (lenis === it) lenis = null
      }
    })

    return () => {
      live = false
      stop()
    }
  }, [still])
}
