// The opening screen: a real-time river at sunset (riverShader.js) with the
// AI boat and AI drone working on it (riverStage.js, loaded on demand).
// When the page opens the boat comes out of the screen into the river and
// the drone flies in; then the headline and cards arrive (onIntroDone).
// The pointer drags rings across the water, a click throws in a piece of
// plastic for the drone to find and the boat to collect, and scrolling
// lifts the camera. It only draws while on screen, lowers its resolution on
// a GPU that can't keep up, and with reduced motion is one still frame.
import { useEffect, useRef } from 'react'
import { VERT, FRAG, DROPS, screenToWater } from './riverShader'

const FOCAL = 1.55

function compile(gl, type, src) {
  const s = gl.createShader(type)
  gl.shaderSource(s, src)
  gl.compileShader(s)
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || 'shader')
  return s
}

export default function RiverHero({ onIntroDone }) {
  const ref = useRef(null)
  const stageRef = useRef(null)
  const hudRef = useRef(null)
  const doneRef = useRef(onIntroDone)
  doneRef.current = onIntroDone

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    let introSent = false
    const introDone = () => {
      if (introSent) return
      introSent = true
      doneRef.current?.()
    }
    const gl = canvas.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'high-performance' })
    if (!gl) { canvas.dataset.fallback = '1'; introDone(); return }

    let prog
    try {
      prog = gl.createProgram()
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, VERT))
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, FRAG))
      gl.linkProgram(prog)
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) || 'link')
    } catch (e) {
      console.warn('river', e)
      canvas.dataset.fallback = '1'
      introDone()
      return
    }
    gl.useProgram(prog)
    const buf = gl.createBuffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, buf)
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
    const loc = gl.getAttribLocation(prog, 'aPos')
    gl.enableVertexAttribArray(loc)
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0)
    const U = {
      res: gl.getUniformLocation(prog, 'uRes'),
      time: gl.getUniformLocation(prog, 'uTime'),
      cam: gl.getUniformLocation(prog, 'uCam'),
      drop: gl.getUniformLocation(prog, 'uDrop'),
    }

    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const mobile = window.matchMedia('(max-width: 760px), (pointer: coarse)').matches
    let scale = mobile ? 0.5 : 0.72
    const drops = new Float32Array(DROPS * 4)
    let nextDrop = 0
    let visible = true
    let raf = 0
    let dead = false
    let lastT = performance.now()
    let frameMs = 16.7
    let slowSince = 0
    const t0 = performance.now()
    const now = () => (performance.now() - t0) / 1000
    // camera: height, pitch, yaw, lens; it eases toward where scroll, pointer and story want it
    const cam = [still ? 1.35 : 0.12, -0.045, 0, FOCAL]
    const want = [...cam]
    let stageFailed = false
    let pointerYaw = 0
    let lastDropAt = null
    let nextIdle = 4.5
    let stage = null
    let stageT0 = 0

    const size = () => {
      const r = canvas.getBoundingClientRect()
      const k = Math.min(window.devicePixelRatio || 1, 1.5) * scale
      canvas.width = Math.max(2, Math.round(r.width * k))
      canvas.height = Math.max(2, Math.round(r.height * k))
      gl.viewport(0, 0, canvas.width, canvas.height)
      stage?.resize(r.width, r.height)
    }

    const drop = (wx, wz, strength) => {
      drops.set([wx, wz, now(), strength], nextDrop * 4)
      nextDrop = (nextDrop + 1) % DROPS
    }

    if (import.meta.env.DEV) window.__rh = { cam, canvas, gl, get scale() { return scale }, get frameMs() { return frameMs } }
    const draw = () => {
      gl.useProgram(prog)
      gl.bindBuffer(gl.ARRAY_BUFFER, buf)
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0)
      gl.uniform2f(U.res, canvas.width, canvas.height)
      gl.uniform1f(U.time, now())
      gl.uniform4f(U.cam, cam[0], cam[1], cam[2], cam[3])
      gl.uniform4fv(U.drop, drops)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    }

    const tick = (ms) => {
      raf = requestAnimationFrame(tick)
      if (!visible || document.hidden) { lastT = ms; return }
      const dt = Math.min(0.05, (ms - lastT) / 1000)
      lastT = ms
      const r = canvas.getBoundingClientRect()
      const k = Math.min(1, Math.max(0, -r.top / Math.max(1, r.height)))
      const st = stage ? (ms - stageT0) / 1000 : 0
      const story = stage ? stage.update(st, dt) : null
      const f = story?.f
      want[0] = (story ? story.h : stageFailed ? 1.35 : 0.12) + k * 2.6 + Math.sin(ms / 2300) * 0.025
      want[1] = -0.045 - k * 0.2
      want[2] = story && story.intro ? 0 : r.width < r.height ? 0.17 : pointerYaw
      want[3] = FOCAL
      if (f && f.amt > 0) {
        // the drone has locked on: lean in toward it
        const yawF = Math.atan2(f.x, -f.z)
        const pitchF = Math.atan2(f.y - cam[0], Math.hypot(f.x, f.z))
        want[2] += (yawF - want[2]) * f.amt * 0.75
        want[1] += (pitchF - want[1]) * f.amt * 0.7
        want[3] = FOCAL + f.amt * 1.15
      }
      for (let i = 0; i < 4; i++) cam[i] += (want[i] - cam[i]) * Math.min(1, dt * 3)
      // before the story loads, a ring now and then invites a touch
      const t = now()
      if (!stage && t > nextIdle) {
        nextIdle = t + 2.5
        const w = screenToWater(r.width * 0.7, r.height * 0.75, r.width, r.height, cam)
        if (w) drop(w[0], w[1], 0.01)
      }
      // drop resolution before drawing: resizing clears both canvases, so it must not happen after this frame's draw
      frameMs += (dt * 1000 - frameMs) * 0.05
      if (frameMs > 22 && scale > 0.36) {
        if (!slowSince) slowSince = ms
        else if (ms - slowSince > 1200) { slowSince = 0; frameMs = 16.7; scale *= 0.85; size() }
      } else slowSince = 0
      draw()
      if (stage) {
        stage.render(cam, st)
        if (st > stage.INTRO_END - 0.35) introDone()
      }
    }

    const inHero = (e) => {
      const r = canvas.getBoundingClientRect()
      const x = e.clientX - r.left, y = e.clientY - r.top
      return y >= 0 && y <= r.height && x >= 0 && x <= r.width ? [x, y, r] : null
    }
    const onMove = (e) => {
      const p = inHero(e)
      if (!p) return
      const [x, y, r] = p
      pointerYaw = ((x / r.width) - 0.5) * 0.06
      if (lastDropAt && Math.hypot(x - lastDropAt[0], y - lastDropAt[1]) < 26) return
      lastDropAt = [x, y]
      const w = screenToWater(x, y, r.width, r.height, cam)
      if (w) drop(w[0], w[1], 0.012)
    }
    const onDown = (e) => {
      const p = inHero(e)
      if (!p || e.target.closest?.('a, button, input, select, textarea, [role="button"]')) return
      const [x, y, r] = p
      const w = screenToWater(x, y, r.width, r.height, cam)
      if (!w) return
      drop(w[0], w[1], 0.035)
      stage?.addPlastic(w[0], w[1])
    }

    size()
    const ro = new ResizeObserver(() => { size(); if (still) draw() })
    ro.observe(canvas)
    if (still) {
      draw()
      introDone()
      return () => ro.disconnect()
    }

    // the boat, the drone and their story: fetched now, played as soon as they arrive
    const fallback = setTimeout(() => { stageFailed = !stage; introDone() }, 9000)
    import('./riverStage')
      .then(({ createStage }) => {
        if (dead || !stageRef.current) return
        stage = createStage({ canvas: stageRef.current, hudRoot: hudRef.current, drop, mobile })
        const r = canvas.getBoundingClientRect()
        stage.resize(r.width, r.height)
        stage.warm()
        stageT0 = performance.now()
      })
      .catch((e) => { console.warn('river stage', e); stageFailed = true; introDone() })

    const io = new IntersectionObserver(([en]) => { visible = en.isIntersecting })
    io.observe(canvas)
    window.addEventListener('pointermove', onMove, { passive: true })
    window.addEventListener('pointerdown', onDown, { passive: true })
    raf = requestAnimationFrame(tick)
    return () => {
      dead = true
      clearTimeout(fallback)
      cancelAnimationFrame(raf)
      ro.disconnect()
      io.disconnect()
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerdown', onDown)
      stage?.dispose()
      stage = null
    }
  }, [])

  return (
    <>
      <canvas ref={ref} className="vs-river" aria-hidden="true" />
      <canvas ref={stageRef} className="vs-river-3d" aria-hidden="true" />
      <div ref={hudRef} className="vs-hud-root" aria-hidden="true" />
    </>
  )
}
