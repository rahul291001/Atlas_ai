import { CalendarClock, Clock, Flame, Sparkles } from 'lucide-react'
import type { ComponentType } from 'react'
import { fmtDay, titleCase } from '../lib/format'
import type { Briefing, DayPlan, MemoryItem, Task } from '../lib/types'
import { TaskList } from './TaskList'
import { Badge, LevelBadge, PriorityBadge } from './ui'

/** Renders verified tool output inside the assistant chat, keyed by result kind. */
export const resultRenderers: Record<string, ComponentType<{ data: unknown }>> = {}

export function registerResult(kind: string, c: ComponentType<{ data: unknown }>) {
  resultRenderers[kind] = c
}

registerResult('tasks', ({ data }) => <TaskList tasks={data as Task[]} compact empty="No tasks." />)

registerResult('plan', ({ data }) => <PlanView plan={data as DayPlan} />)

export function PlanView({ plan }: { plan: DayPlan }) {
  return (
    <div className="space-y-4">
      {plan.fixed.length > 0 && (
        <div>
          <div className="label mb-2 flex items-center gap-2"><Clock className="h-3.5 w-3.5" />Fixed commitments</div>
          <div className="relative space-y-2 border-l border-cyan/30 pl-4">
            {plan.fixed.map((f, i) => (
              <div key={i} className="relative">
                <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-cyan bg-void shadow-[0_0_10px_rgb(34_211_238)]" />
                <div className="flex items-center gap-2 text-sm">
                  <span className="font-mono text-cyan">{f.time}{f.end ? `–${f.end}` : ''}</span>
                  <span className="text-ink">{f.title}</span>
                  <Badge tone={f.type === 'event' ? 'violet' : 'mute'}>{f.type}</Badge>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      {plan.flexible.length > 0 && (
        <div>
          <div className="label mb-2 flex items-center gap-2"><Flame className="h-3.5 w-3.5" />Work through, in this order</div>
          <ol className="space-y-1.5">
            {plan.flexible.map((f, i) => (
              <li key={i} className="flex items-center gap-3 rounded-lg border border-line bg-white/[0.02] px-3 py-2 text-sm">
                <span className="grid h-5 w-5 place-items-center rounded-full bg-gradient-to-br from-cyan/30 to-violet/30 font-mono text-[10px]">{i + 1}</span>
                <span className="flex-1 text-ink">{f.title}</span>
                <span className="text-xs text-faint">{f.reason}</span>
                <PriorityBadge priority={f.priority} />
              </li>
            ))}
          </ol>
        </div>
      )}
      {plan.upcoming.length > 0 && (
        <div>
          <div className="label mb-2 flex items-center gap-2"><CalendarClock className="h-3.5 w-3.5" />Coming up this week</div>
          <div className="flex flex-wrap gap-2">
            {plan.upcoming.map((t) => <Badge key={t.id} tone="mute">{fmtDay(t.due_date)} · {t.title}</Badge>)}
          </div>
        </div>
      )}
      {!plan.fixed.length && !plan.flexible.length && <div className="text-sm text-mute">Nothing scheduled — a clear day.</div>}
      {plan.calendar_note && <div className="text-xs text-faint">{plan.calendar_note}</div>}
    </div>
  )
}

registerResult('briefing', ({ data }) => {
  const b = data as Briefing
  return (
    <div className="space-y-3">
      {b.sections.map((s) => (
        <div key={s.key} className="rounded-xl border border-line bg-white/[0.02] p-3">
          <div className="mb-1 flex items-center justify-between">
            <span className="font-display text-sm font-semibold">{s.title}</span>
            {s.status !== 'ok' && <Badge tone="warn">{titleCase(s.status)}</Badge>}
          </div>
          <div className="text-sm text-mute">{s.headline ?? (s.note || `${s.items.length} item(s)`)}</div>
        </div>
      ))}
    </div>
  )
})

registerResult('memory', ({ data }) => (
  <div className="space-y-1.5">
    {(data as MemoryItem[]).map((m) => (
      <div key={m.id} className="flex items-start gap-2 text-sm">
        <Badge tone="violet">{m.kind}</Badge>
        <span className="text-ink">{m.value}</span>
      </div>
    ))}
  </div>
))

registerResult('capabilities', ({ data }) => {
  const tools = data as { name: string; module: string; level: string; description: string }[]
  const byModule = tools.reduce<Record<string, typeof tools>>((acc, t) => { (acc[t.module] ||= []).push(t); return acc }, {})
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {Object.entries(byModule).map(([mod, ts]) => (
        <div key={mod} className="rounded-xl border border-line bg-white/[0.02] p-3">
          <div className="mb-2 flex items-center gap-2 font-display text-sm font-semibold"><Sparkles className="h-3.5 w-3.5 text-cyan" />{titleCase(mod)}</div>
          <div className="space-y-1.5">
            {ts.map((t) => (
              <div key={t.name} className="flex items-start justify-between gap-2 text-xs">
                <span className="text-mute"><span className="font-mono text-ink">{t.name}</span> — {t.description}</span>
                <LevelBadge level={t.level} />
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
})
