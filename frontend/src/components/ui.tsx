import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import { AlertTriangle, Loader2, ShieldAlert, ShieldCheck, Shield, X, Inbox } from 'lucide-react'
import { useRef, type ButtonHTMLAttributes, type MouseEvent, type ReactNode } from 'react'
import type { Level, Priority } from '../lib/types'
import { Item } from './fx/Motion'

/* ------------------------------------------------------------------ Panel */

/** Glass panel with an animated border on hover and a cursor-following spotlight. */
export function Panel({ children, className, title, icon, action, glow = true, active, padded = true }: {
  children: ReactNode; className?: string; title?: ReactNode; icon?: ReactNode; action?: ReactNode
  glow?: boolean; active?: boolean; padded?: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  const onMove = (e: MouseEvent) => {
    const el = ref.current
    if (!el) return
    const r = el.getBoundingClientRect()
    el.style.setProperty('--mx', `${e.clientX - r.left}px`)
    el.style.setProperty('--my', `${e.clientY - r.top}px`)
  }
  return (
    <Item className={clsx('h-full', className)}>
      <div ref={ref} onMouseMove={onMove}
        className={clsx('glass group relative h-full overflow-hidden rounded-2xl', glow && 'glow-border', active && 'is-active')}>
        <div className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-500 group-hover:opacity-100"
          style={{ background: 'radial-gradient(420px circle at var(--mx) var(--my), rgb(34 211 238 / 0.07), transparent 45%)' }} />
        {(title || action) && (
          <div className="relative flex items-center justify-between gap-3 px-5 pt-4">
            <div className="flex items-center gap-2.5">
              {icon && <span className="text-cyan">{icon}</span>}
              <h3 className="font-display text-[13px] font-semibold uppercase tracking-[0.16em] text-mute">{title}</h3>
            </div>
            {action}
          </div>
        )}
        <div className={clsx('relative', padded && 'p-5', padded && (title || action) && 'pt-3')}>{children}</div>
      </div>
    </Item>
  )
}

/* ----------------------------------------------------------------- Button */

type Variant = 'primary' | 'ghost' | 'outline' | 'danger' | 'success'

export function Button({ variant = 'outline', busy, icon, children, className, size = 'md', ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; icon?: ReactNode; size?: 'sm' | 'md' }) {
  const base = 'relative inline-flex items-center justify-center gap-2 rounded-xl font-medium transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-45 select-none overflow-hidden'
  const sizes = { sm: 'px-3 py-1.5 text-xs', md: 'px-4 py-2 text-sm' }
  const variants: Record<Variant, string> = {
    primary: 'text-void bg-gradient-to-r from-cyan to-violet hover:brightness-110 shadow-[0_0_24px_-6px_rgb(34_211_238/0.7)] hover:shadow-[0_0_34px_-4px_rgb(139_92_246/0.8)] font-semibold',
    outline: 'border border-line-strong bg-white/[0.02] text-ink hover:border-cyan/50 hover:bg-cyan/[0.06] hover:text-white',
    ghost: 'text-mute hover:text-ink hover:bg-white/5',
    danger: 'border border-stop/40 bg-stop/10 text-stop hover:bg-stop/20 hover:shadow-[0_0_20px_-6px_rgb(251_113_133/0.7)]',
    success: 'border border-go/40 bg-go/10 text-go hover:bg-go/20 hover:shadow-[0_0_20px_-6px_rgb(52_211_153/0.7)]',
  }
  return (
    <motion.button whileTap={{ scale: 0.96 }} className={clsx(base, sizes[size], variants[variant], className)}
      disabled={busy || rest.disabled} {...(rest as object)}>
      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      {children}
    </motion.button>
  )
}

/* ----------------------------------------------------------------- Badges */

export function Badge({ children, tone = 'default', className, pulse }: {
  children: ReactNode; tone?: 'default' | 'cyan' | 'violet' | 'go' | 'warn' | 'stop' | 'mute'; className?: string; pulse?: boolean
}) {
  const tones = {
    default: 'border-line-strong text-ink bg-white/[0.03]',
    cyan: 'border-cyan/30 text-cyan bg-cyan/10',
    violet: 'border-violet/30 text-violet bg-violet/10',
    go: 'border-go/30 text-go bg-go/10',
    warn: 'border-warn/30 text-warn bg-warn/10',
    stop: 'border-stop/30 text-stop bg-stop/10',
    mute: 'border-line text-mute bg-transparent',
  }
  return (
    <span className={clsx('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium', tones[tone], className)}>
      {pulse && <span className="relative flex h-1.5 w-1.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-current opacity-60" /><span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-current" /></span>}
      {children}
    </span>
  )
}

export function LevelBadge({ level }: { level: Level | string }) {
  const map = {
    green: { tone: 'go' as const, icon: <ShieldCheck className="h-3 w-3" />, label: 'Green' },
    amber: { tone: 'warn' as const, icon: <Shield className="h-3 w-3" />, label: 'Amber' },
    red: { tone: 'stop' as const, icon: <ShieldAlert className="h-3 w-3" />, label: 'Red' },
  }
  const m = map[level as Level] ?? map.amber
  return <Badge tone={m.tone}>{m.icon}{m.label}</Badge>
}

export function PriorityBadge({ priority }: { priority: Priority }) {
  const tone = { urgent: 'stop', high: 'warn', medium: 'cyan', low: 'mute' }[priority] as 'stop' | 'warn' | 'cyan' | 'mute'
  return <Badge tone={tone} pulse={priority === 'urgent'}>{priority}</Badge>
}

export function StatusDot({ ok, label, warn }: { ok: boolean; label?: string; warn?: boolean }) {
  const color = ok ? 'bg-go' : warn ? 'bg-warn' : 'bg-stop'
  return (
    <span className="inline-flex items-center gap-2 text-xs text-mute">
      <span className="relative flex h-2 w-2">
        {ok && <span className={clsx('absolute inline-flex h-full w-full animate-ping rounded-full opacity-60', color)} />}
        <span className={clsx('relative inline-flex h-2 w-2 rounded-full', color)} />
      </span>
      {label}
    </span>
  )
}

/* --------------------------------------------------------- States & layout */

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={clsx('h-5 w-5 animate-spin text-cyan', className)} />
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx('shimmer rounded-lg', className)} />
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 px-6 py-10 text-center">
      <div className="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-white/[0.02] text-faint animate-float">
        {icon ?? <Inbox className="h-5 w-5" />}
      </div>
      <div className="font-display text-sm font-semibold text-ink">{title}</div>
      {children && <div className="max-w-md text-sm text-mute">{children}</div>}
    </div>
  )
}

export function ErrorBox({ error, className }: { error: string | null | undefined; className?: string }) {
  return (
    <AnimatePresence>
      {error && (
        <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}
          className={clsx('flex items-start gap-2 overflow-hidden rounded-xl border border-stop/30 bg-stop/10 px-3 py-2 text-sm text-stop', className)}>
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span className="break-words">{error}</span>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

export function PageHeader({ eyebrow, title, subtitle, actions }: {
  eyebrow?: string; title: ReactNode; subtitle?: ReactNode; actions?: ReactNode
}) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && (
          <motion.div initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.05 }}
            className="mb-2 flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.3em] text-cyan/80">
            <span className="h-px w-6 bg-gradient-to-r from-cyan to-transparent" />{eyebrow}
          </motion.div>
        )}
        <h1 className="font-display text-3xl font-semibold tracking-tight text-white md:text-[2.4rem]">{title}</h1>
        {subtitle && <p className="mt-2 max-w-2xl text-sm text-mute">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Tabs<T extends string>({ value, onChange, tabs, id }: {
  value: T; onChange: (v: T) => void; tabs: { value: T; label: ReactNode; count?: number }[]; id: string
}) {
  return (
    <div className="inline-flex rounded-xl border border-line bg-black/20 p-1">
      {tabs.map((t) => (
        <button key={t.value} onClick={() => onChange(t.value)}
          className={clsx('relative rounded-lg px-3.5 py-1.5 text-sm transition-colors', value === t.value ? 'text-white' : 'text-mute hover:text-ink')}>
          {value === t.value && (
            <motion.span key={`tab-${id}-${t.value}`} initial={{ opacity: 0, scale: 0.85 }} animate={{ opacity: 1, scale: 1 }}
              className="absolute inset-0 rounded-lg border border-cyan/30 bg-gradient-to-r from-cyan/15 to-violet/15 shadow-[0_0_18px_-8px_rgb(34_211_238)]"
              transition={{ type: 'spring', stiffness: 420, damping: 28 }} />
          )}
          <span className="relative flex items-center gap-2">
            {t.label}
            {t.count !== undefined && <span className="rounded-md bg-white/10 px-1.5 text-[10px]">{t.count}</span>}
          </span>
        </button>
      ))}
    </div>
  )
}

export function Modal({ open, onClose, title, children, wide }: {
  open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean
}) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 grid place-items-center p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-void/70 backdrop-blur-sm" onClick={onClose} />
          <motion.div
            initial={{ opacity: 0, scale: 0.94, y: 20, filter: 'blur(8px)' }}
            animate={{ opacity: 1, scale: 1, y: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, scale: 0.96, y: 10 }}
            transition={{ type: 'spring', stiffness: 320, damping: 30 }}
            className={clsx('glass glow-border is-active relative max-h-[88vh] w-full overflow-hidden rounded-2xl', wide ? 'max-w-5xl' : 'max-w-xl')}>
            <div className="flex items-center justify-between border-b border-line px-5 py-4">
              <div className="font-display text-lg font-semibold">{title}</div>
              <button onClick={onClose} className="rounded-lg p-1 text-mute hover:bg-white/5 hover:text-ink"><X className="h-5 w-5" /></button>
            </div>
            <div className="max-h-[calc(88vh-64px)] overflow-y-auto p-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="block text-xs text-faint">{hint}</span>}
    </label>
  )
}

export function Stat({ label, value, sub, icon, tone = 'cyan' }: {
  label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; tone?: 'cyan' | 'violet' | 'go' | 'warn' | 'stop'
}) {
  const glow = { cyan: 'from-cyan/25', violet: 'from-violet/25', go: 'from-go/25', warn: 'from-warn/25', stop: 'from-stop/25' }[tone]
  const text = { cyan: 'text-cyan', violet: 'text-violet', go: 'text-go', warn: 'text-warn', stop: 'text-stop' }[tone]
  return (
    <Panel>
      <div className={clsx('pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full bg-gradient-to-br to-transparent blur-2xl', glow)} />
      <div className="flex items-start justify-between">
        <span className="label">{label}</span>
        {icon && <span className={text}>{icon}</span>}
      </div>
      <div className="mt-3 font-display text-3xl font-semibold tracking-tight text-white">{value}</div>
      {sub && <div className="mt-1 text-xs text-mute">{sub}</div>}
    </Panel>
  )
}

export function KeyValue({ k, v }: { k: ReactNode; v: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 py-1.5 text-sm">
      <span className="text-mute">{k}</span>
      <span className="text-right text-ink">{v}</span>
    </div>
  )
}
