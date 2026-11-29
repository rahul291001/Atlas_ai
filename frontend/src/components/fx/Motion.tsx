import { animate, motion, useInView, useMotionValue, useTransform, type Variants } from 'motion/react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

/** Number that counts up to its value when it scrolls into view / changes. */
export function CountUp({ value, format = (n: number) => Math.round(n).toLocaleString('en-AU'), duration = 1.2 }:
  { value: number; format?: (n: number) => string; duration?: number }) {
  const ref = useRef<HTMLSpanElement>(null)
  const inView = useInView(ref, { once: true })
  const mv = useMotionValue(0)
  const text = useTransform(mv, (v) => format(v))
  useEffect(() => {
    if (!inView) return
    const c = animate(mv, value, { duration, ease: [0.16, 1, 0.3, 1] })
    return () => c.stop()
  }, [inView, value, duration, mv])
  return <motion.span ref={ref}>{text}</motion.span>
}

/** Text that types itself out, with a blinking caret while typing. */
export function Typewriter({ text, speed = 14, className }: { text: string; speed?: number; className?: string }) {
  const [n, setN] = useState(0)
  useEffect(() => {
    setN(0)
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setN(text.length); return }
    const id = setInterval(() => setN((x) => { if (x >= text.length) { clearInterval(id); return x } return x + 1 }), speed)
    return () => clearInterval(id)
  }, [text, speed])
  return (
    <span className={className}>
      {text.slice(0, n)}
      {n < text.length && <span className="ml-0.5 inline-block h-[1em] w-[2px] translate-y-[2px] bg-cyan animate-blink" />}
    </span>
  )
}

export const stagger: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06, delayChildren: 0.05 } },
}

export const rise: Variants = {
  hidden: { opacity: 0, y: 18, filter: 'blur(6px)' },
  show: { opacity: 1, y: 0, filter: 'blur(0px)', transition: { duration: 0.55, ease: [0.16, 1, 0.3, 1] } },
}

/** Container that staggers the reveal of its <Reveal.Item> children. */
export function Stagger({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <motion.div className={className} variants={stagger} initial="hidden" animate="show">
      {children}
    </motion.div>
  )
}

export function Item({ children, className }: { children: ReactNode; className?: string }) {
  return <motion.div className={className} variants={rise}>{children}</motion.div>
}

/** Page wrapper: fades/blurs in and out on route change. */
export function Page({ children }: { children: ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 14, filter: 'blur(10px)' }}
      animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
      exit={{ opacity: 0, y: -10, filter: 'blur(8px)' }}
      transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}
      className="mx-auto w-full max-w-[1500px] px-6 pb-16 pt-6 lg:px-10"
    >
      {children}
    </motion.div>
  )
}
