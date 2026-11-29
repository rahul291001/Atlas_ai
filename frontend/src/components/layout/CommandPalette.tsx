import { AnimatePresence, motion } from 'motion/react'
import { ArrowRight, CornerDownLeft, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { NAV } from './Sidebar'

const SUGGESTIONS = [
  'Prepare my priorities for tomorrow',
  'Summarise important emails',
  'Find five suitable cybersecurity jobs',
  'Analyse my latest bank statement',
  'Find realistic freelance projects I could complete',
  'Give me my daily briefing',
]

/** Ctrl/Cmd+K: send an instruction to the assistant or jump to a section. */
export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(0)
  const ref = useRef<HTMLInputElement>(null)
  const nav = useNavigate()

  useEffect(() => { if (open) { setQ(''); setSel(0); setTimeout(() => ref.current?.focus(), 30) } }, [open])

  const pages = NAV.filter((n) => !q || n.label.toLowerCase().includes(q.toLowerCase()))
  const prompts = SUGGESTIONS.filter((s) => !q || s.toLowerCase().includes(q.toLowerCase()))
  const items = [
    ...(q ? [{ kind: 'ask' as const, label: q }] : []),
    ...prompts.map((p) => ({ kind: 'ask' as const, label: p })),
    ...pages.map((p) => ({ kind: 'go' as const, label: p.label, to: p.to })),
  ]

  const choose = (i: number) => {
    const it = items[i]
    if (!it) return
    onClose()
    if (it.kind === 'go') nav(it.to!)
    else nav('/assistant', { state: { prompt: it.label } })
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[55] flex items-start justify-center pt-[14vh]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-void/70 backdrop-blur-md" onClick={onClose} />
          <motion.div initial={{ opacity: 0, y: -20, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -10 }}
            transition={{ type: 'spring', stiffness: 380, damping: 32 }}
            className="glass glow-border is-active relative w-full max-w-2xl overflow-hidden rounded-2xl">
            <div className="flex items-center gap-3 border-b border-line px-5 py-4">
              <Sparkles className="h-5 w-5 text-cyan" />
              <input ref={ref} value={q} onChange={(e) => { setQ(e.target.value); setSel(0) }}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(s + 1, items.length - 1)) }
                  if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)) }
                  if (e.key === 'Enter') choose(sel)
                  if (e.key === 'Escape') onClose()
                }}
                placeholder="Tell ATLAS what to do, or jump to a section…"
                className="flex-1 bg-transparent text-lg text-ink outline-none placeholder:text-faint" />
              <kbd className="rounded border border-line px-1.5 font-mono text-[10px] text-faint">ESC</kbd>
            </div>
            <div className="max-h-[50vh] overflow-y-auto p-2">
              {items.map((it, i) => (
                <button key={`${it.kind}-${it.label}-${i}`} onMouseEnter={() => setSel(i)} onClick={() => choose(i)}
                  className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition-colors ${sel === i ? 'bg-gradient-to-r from-cyan/15 to-violet/10 text-white' : 'text-mute'}`}>
                  {it.kind === 'ask' ? <Sparkles className="h-4 w-4 text-violet" /> : <ArrowRight className="h-4 w-4 text-cyan" />}
                  <span className="flex-1 truncate">{it.kind === 'ask' ? <>Ask ATLAS: <span className="text-ink">{it.label}</span></> : <>Go to {it.label}</>}</span>
                  {sel === i && <CornerDownLeft className="h-3.5 w-3.5 text-faint" />}
                </button>
              ))}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
