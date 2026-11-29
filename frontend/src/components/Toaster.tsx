import { AnimatePresence, motion } from 'motion/react'
import { CheckCircle2, AlertTriangle, Info } from 'lucide-react'
import { useSyncExternalStore } from 'react'
import clsx from 'clsx'

type Tone = 'ok' | 'error' | 'info'
interface T { id: number; tone: Tone; text: string }

let items: T[] = []
let nextId = 1
const subs = new Set<() => void>()
const emit = () => subs.forEach((s) => s())

export function toast(text: string, tone: Tone = 'ok') {
  const id = nextId++
  items = [...items, { id, tone, text }]
  emit()
  setTimeout(() => { items = items.filter((t) => t.id !== id); emit() }, tone === 'error' ? 7000 : 4000)
}

export function Toaster() {
  const list = useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb) }, () => items)
  return (
    <div className="pointer-events-none fixed bottom-5 right-5 z-[60] flex w-[360px] flex-col gap-2">
      <AnimatePresence>
        {list.map((t) => (
          <motion.div key={t.id} layout
            initial={{ opacity: 0, x: 40, scale: 0.95 }} animate={{ opacity: 1, x: 0, scale: 1 }} exit={{ opacity: 0, x: 40 }}
            className={clsx('glass pointer-events-auto flex items-start gap-3 rounded-xl px-4 py-3 text-sm',
              t.tone === 'error' ? 'border-stop/40' : t.tone === 'ok' ? 'border-go/30' : 'border-cyan/30')}>
            {t.tone === 'ok' ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-go" />
              : t.tone === 'error' ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-stop" />
                : <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan" />}
            <span className="text-ink">{t.text}</span>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
