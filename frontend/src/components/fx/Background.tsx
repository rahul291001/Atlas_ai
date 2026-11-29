import { useEffect, useRef } from 'react'

/**
 * Living backdrop: drifting aurora blobs, a perspective grid, a slow scan line
 * and a canvas "neural field" of particles that link when close and lean
 * toward the cursor. Pauses when the tab is hidden; static when the user
 * prefers reduced motion.
 */
export function Background() {
  return (
    <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-void">
      <div className="absolute -left-[20%] -top-[30%] h-[80vh] w-[80vh] rounded-full bg-violet/25 blur-[120px] animate-aurora" />
      <div className="absolute -right-[15%] top-[10%] h-[70vh] w-[70vh] rounded-full bg-cyan/15 blur-[130px] animate-aurora [animation-delay:-8s]" />
      <div className="absolute bottom-[-35%] left-[25%] h-[75vh] w-[75vh] rounded-full bg-magenta/10 blur-[140px] animate-aurora [animation-delay:-15s]" />
      <div className="grid-floor absolute inset-0" />
      <NeuralField />
      <div className="absolute inset-x-0 top-0 h-40 bg-gradient-to-b from-cyan/[0.04] to-transparent animate-scan" />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_40%,rgb(3_4_11/0.85)_100%)]" />
    </div>
  )
}

interface P { x: number; y: number; vx: number; vy: number; r: number; hue: number }

function NeuralField() {
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current!
    const ctx = canvas.getContext('2d')!
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let w = 0, h = 0, raf = 0
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const mouse = { x: -9999, y: -9999 }
    let pts: P[] = []

    const resize = () => {
      w = canvas.clientWidth
      h = canvas.clientHeight
      canvas.width = w * dpr
      canvas.height = h * dpr
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const n = Math.round(Math.min(110, (w * h) / 16000))
      pts = Array.from({ length: n }, () => ({
        x: Math.random() * w,
        y: Math.random() * h,
        vx: (Math.random() - 0.5) * 0.25,
        vy: (Math.random() - 0.5) * 0.25,
        r: Math.random() * 1.4 + 0.4,
        hue: Math.random() < 0.5 ? 190 : 265,
      }))
    }

    const draw = () => {
      ctx.clearRect(0, 0, w, h)
      const link = 130
      for (const p of pts) {
        const dx = mouse.x - p.x, dy = mouse.y - p.y
        const d2 = dx * dx + dy * dy
        if (d2 < 200 * 200) { p.vx += dx * 0.000012; p.vy += dy * 0.000012 }
        p.vx *= 0.995; p.vy *= 0.995
        p.x += p.vx; p.y += p.vy
        if (p.x < 0 || p.x > w) p.vx *= -1
        if (p.y < 0 || p.y > h) p.vy *= -1
      }
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i]
        for (let j = i + 1; j < pts.length; j++) {
          const b = pts[j]
          const dx = a.x - b.x, dy = a.y - b.y
          const d = Math.sqrt(dx * dx + dy * dy)
          if (d < link) {
            ctx.strokeStyle = `hsla(${(a.hue + b.hue) / 2}, 90%, 65%, ${(1 - d / link) * 0.16})`
            ctx.lineWidth = 0.6
            ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke()
          }
        }
      }
      for (const p of pts) {
        ctx.fillStyle = `hsla(${p.hue}, 95%, 72%, 0.7)`
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fill()
      }
      if (!reduce && !document.hidden) raf = requestAnimationFrame(draw)
    }

    const onMove = (e: PointerEvent) => { mouse.x = e.clientX; mouse.y = e.clientY }
    const onVis = () => { if (!document.hidden && !reduce) { cancelAnimationFrame(raf); raf = requestAnimationFrame(draw) } }
    resize()
    draw()
    window.addEventListener('resize', resize)
    window.addEventListener('pointermove', onMove)
    document.addEventListener('visibilitychange', onVis)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
      window.removeEventListener('pointermove', onMove)
      document.removeEventListener('visibilitychange', onVis)
    }
  }, [])

  return <canvas ref={ref} className="absolute inset-0 h-full w-full opacity-80" />
}
