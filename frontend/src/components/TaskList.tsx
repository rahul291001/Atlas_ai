import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import { CalendarClock, Check, Circle, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { useAction } from '../lib/hooks'
import { fmtDay } from '../lib/format'
import type { Task } from '../lib/types'
import { PriorityBadge } from './ui'
import { toast } from './Toaster'

export function TaskRow({ t, compact, onDelete }: { t: Task; compact?: boolean; onDelete?: boolean }) {
  const done = t.status === 'done'
  const toggle = useAction(() => api.patch(`/api/tasks/${t.id}`, { status: done ? 'open' : 'done' }))
  const del = useAction(() => api.del(`/api/tasks/${t.id}`))
  return (
    <motion.div layout initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20, height: 0 }}
      className={clsx('group flex items-center gap-3 rounded-xl border border-transparent px-3 py-2 transition-colors hover:border-line hover:bg-white/[0.02]', done && 'opacity-50')}>
      <button onClick={() => toggle.run()} disabled={toggle.busy}
        className={clsx('grid h-5 w-5 shrink-0 place-items-center rounded-full border transition-all',
          done ? 'border-go bg-go/20 text-go' : 'border-line-strong text-transparent hover:border-cyan hover:text-cyan/60')}>
        {done ? <Check className="h-3 w-3" /> : <Circle className="h-2 w-2 fill-current" />}
      </button>
      <div className="min-w-0 flex-1">
        <div className={clsx('truncate text-sm', done ? 'text-mute line-through' : 'text-ink')}>{t.title}</div>
        {!compact && t.notes && <div className="truncate text-xs text-faint">{t.notes}</div>}
      </div>
      {(t.due_date || t.due_time) && (
        <span className={clsx('flex shrink-0 items-center gap-1 text-xs', t.overdue ? 'text-stop' : 'text-mute')}>
          <CalendarClock className="h-3.5 w-3.5" />{t.due_date ? fmtDay(t.due_date) : ''}{t.due_time ? ` · ${t.due_time}` : ''}
        </span>
      )}
      <PriorityBadge priority={t.priority} />
      {onDelete && (
        <button onClick={async () => { if (confirm(`Delete "${t.title}"? This cannot be undone.`)) { await del.run(); toast('Task deleted') } }}
          className="rounded-lg p-1 text-faint opacity-0 transition-opacity hover:text-stop group-hover:opacity-100">
          <Trash2 className="h-4 w-4" />
        </button>
      )}
    </motion.div>
  )
}

export function TaskList({ tasks, compact, onDelete, empty = 'Nothing here.' }: { tasks: Task[]; compact?: boolean; onDelete?: boolean; empty?: string }) {
  if (!tasks.length) return <div className="px-3 py-4 text-sm text-faint">{empty}</div>
  return (
    <div className="space-y-0.5">
      <AnimatePresence initial={false}>
        {tasks.map((t) => <TaskRow key={t.id} t={t} compact={compact} onDelete={onDelete} />)}
      </AnimatePresence>
    </div>
  )
}
