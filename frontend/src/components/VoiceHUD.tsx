import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import { Mic, MicOff, Repeat, Square, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { closeVoice, listen, setContinuous, stopSpeaking, useVoice } from '../lib/voice'

/** Full-screen holographic voice interface. */
export function VoiceHUD() {
  const v = useVoice()
  const log = useRef<HTMLDivElement>(null)
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight, behavior: 'smooth' }) }, [v.history.length])
  useEffect(() => {
    if (!v.open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closeVoice() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [v.open])

  const label = { idle: 'Standing by', listening: 'Listening…', thinking: 'Working on it…', speaking: 'Speaking' }[v.mode]
  return (
    <AnimatePresence>
      {v.open && (
        <motion.div className="fixed inset-0 z-[70] flex flex-col items-center justify-center overflow-hidden"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-void/85 backdrop-blur-xl" onClick={closeVoice} />
          <div className="grid-floor pointer-events-none absolute inset-0 opacity-60" />
          <button onClick={closeVoice} className="app-no-drag absolute right-6 top-20 z-10 rounded-xl border border-line p-2 text-mute hover:text-ink"><X className="h-5 w-5" /></button>

          <div className="relative z-10 flex flex-col items-center">
            <HoloOrb mode={v.mode} level={v.level} />
            <motion.div key={v.mode} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
              className="mt-8 font-mono text-xs uppercase tracking-[0.4em] text-cyan">{label}</motion.div>
            {v.error && <div className="mt-3 max-w-md text-center text-sm text-stop">{v.error}</div>}
          </div>

          <div ref={log} className="relative z-10 mt-8 max-h-[30vh] w-full max-w-3xl space-y-3 overflow-y-auto px-6">
            {v.history.map((h, i) => (
              <motion.div key={i} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                className={clsx('rounded-2xl px-4 py-3 text-sm leading-relaxed', h.who === 'you' ? 'ml-auto max-w-[80%] border border-violet/30 bg-violet/10 text-ink' : 'mr-auto max-w-[90%] border border-cyan/20 bg-cyan/[0.06] text-ink')}>
                <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-faint">{h.who === 'you' ? 'You' : 'ATLAS'}</div>
                <div className="whitespace-pre-wrap">{h.text}</div>
              </motion.div>
            ))}
          </div>

          <div className="relative z-10 mt-8 flex items-center gap-3">
            {v.mode === 'listening' ? (
              <HudButton onClick={() => closeVoice()} icon={<MicOff className="h-5 w-5" />}>Stop</HudButton>
            ) : v.mode === 'speaking' ? (
              <HudButton onClick={stopSpeaking} icon={<Square className="h-5 w-5" />}>Interrupt</HudButton>
            ) : (
              <HudButton primary onClick={() => listen()} icon={<Mic className="h-5 w-5" />} disabled={v.mode === 'thinking'}>Talk</HudButton>
            )}
            <button onClick={() => setContinuous(!v.continuous)}
              className={clsx('flex items-center gap-2 rounded-xl border px-3 py-2 text-xs transition-colors', v.continuous ? 'border-cyan/40 text-cyan' : 'border-line text-mute')}>
              <Repeat className="h-4 w-4" />Conversation mode {v.continuous ? 'on' : 'off'}
            </button>
          </div>
          <div className="relative z-10 mt-4 text-xs text-faint">Say “thanks ATLAS” to finish · Esc to close · everything stays on this computer</div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function HudButton({ children, icon, onClick, primary, disabled }: { children: React.ReactNode; icon: React.ReactNode; onClick: () => void; primary?: boolean; disabled?: boolean }) {
  return (
    <motion.button whileTap={{ scale: 0.94 }} onClick={onClick} disabled={disabled}
      className={clsx('flex items-center gap-2 rounded-2xl px-6 py-3 font-medium transition-all disabled:opacity-40',
        primary ? 'bg-gradient-to-r from-cyan to-violet text-void shadow-[0_0_40px_-8px_rgb(34_211_238)]' : 'border border-line-strong text-ink hover:border-cyan/50')}>
      {icon}{children}
    </motion.button>
  )
}

/** Holographic orb: rings spin faster while thinking; the core and halo breathe with the live audio level. */
export function HoloOrb({ mode, level, size = 300 }: { mode: string; level: number; size?: number }) {
  const active = mode !== 'idle'
  const speed = mode === 'thinking' ? 3 : mode === 'speaking' ? 9 : mode === 'listening' ? 12 : 24
  const tint = mode === 'listening' ? '#e879f9' : mode === 'speaking' ? '#22d3ee' : '#8b5cf6'
  const scale = 1 + level * 0.35
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      <motion.div className="absolute rounded-full" style={{ width: size * 0.9, height: size * 0.9, background: `radial-gradient(circle, ${tint}33 0%, transparent 65%)` }}
        animate={{ scale: active ? [1, 1.08, 1] : 1 }} transition={{ duration: 2, repeat: Infinity }} />
      {[0, 1, 2].map((i) => (
        <motion.span key={i} className="absolute rounded-full border" style={{ width: size * 0.42, height: size * 0.42, borderColor: `${tint}88` }}
          animate={{ scale: [0.9, 2.1], opacity: [0.7, 0] }} transition={{ duration: 2.6, repeat: Infinity, delay: i * 0.85, ease: 'easeOut' }} />
      ))}
      <motion.svg className="absolute inset-0" viewBox="0 0 200 200" animate={{ rotate: 360 }} transition={{ duration: speed, repeat: Infinity, ease: 'linear' }}>
        <defs><linearGradient id="hud-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#22d3ee" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient></defs>
        <circle cx="100" cy="100" r="94" fill="none" stroke="url(#hud-g)" strokeWidth="0.8" strokeDasharray="3 6" />
        <circle cx="100" cy="100" r="86" fill="none" stroke="url(#hud-g)" strokeWidth="2" strokeDasharray="120 420" strokeLinecap="round" />
        {Array.from({ length: 36 }).map((_, i) => {
          const a = (i * 10 * Math.PI) / 180
          const len = 4 + (i % 3) * 2
          return <line key={i} x1={100 + 78 * Math.cos(a)} y1={100 + 78 * Math.sin(a)} x2={100 + (78 - len) * Math.cos(a)} y2={100 + (78 - len) * Math.sin(a)} stroke="#7dd3fc" strokeOpacity="0.35" strokeWidth="1" />
        })}
      </motion.svg>
      <motion.svg className="absolute inset-[14%]" viewBox="0 0 200 200" animate={{ rotate: -360 }} transition={{ duration: speed * 0.7, repeat: Infinity, ease: 'linear' }}>
        <circle cx="100" cy="100" r="92" fill="none" stroke="#e879f9" strokeOpacity="0.6" strokeWidth="1.5" strokeDasharray="30 18 6 18" />
      </motion.svg>
      {/* audio bars */}
      <div className="absolute inset-[24%] grid place-items-center">
        <svg viewBox="0 0 200 200" className="absolute inset-0">
          {Array.from({ length: 48 }).map((_, i) => {
            const a = (i * 7.5 * Math.PI) / 180
            const h = 6 + level * (18 + ((i * 37) % 23))
            return <line key={i} x1={100 + 62 * Math.cos(a)} y1={100 + 62 * Math.sin(a)} x2={100 + (62 + h) * Math.cos(a)} y2={100 + (62 + h) * Math.sin(a)}
              stroke={tint} strokeOpacity={0.35 + level * 0.6} strokeWidth="2.2" strokeLinecap="round" />
          })}
        </svg>
      </div>
      <motion.div className="relative rounded-full"
        style={{ width: size * 0.3, height: size * 0.3, background: 'radial-gradient(circle at 35% 30%, #e0f7ff 0%, #22d3ee 35%, #8b5cf6 75%, #3b0764 100%)',
          boxShadow: `0 0 ${50 + level * 80}px ${12 + level * 20}px ${tint}66, 0 0 120px 30px rgb(139 92 246 / 0.3)` }}
        animate={{ scale: mode === 'thinking' ? [1, 1.12, 1] : scale }} transition={mode === 'thinking' ? { duration: 0.8, repeat: Infinity } : { type: 'spring', stiffness: 300, damping: 18 }} />
    </div>
  )
}
