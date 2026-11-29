import clsx from 'clsx'
import { motion } from 'motion/react'
import { Flame, Plus, Target, Trash2, Trophy, Zap } from 'lucide-react'
import { useState } from 'react'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, PageHeader, Panel, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDate, titleCase } from '../lib/format'

interface Habit { id: number; title: string; target_per_week: number; done_today: boolean; streak: number; best_streak: number; this_week: number; on_track: boolean; last14: Record<string, boolean> }
interface Goal { id: number; title: string; area: string; why: string; target_value: number | null; current_value: number; unit: string; deadline: string | null; status: string; milestones: { title: string; done: boolean }[]; progress: number | null; pace: string | null; days_left: number | null }
interface Review { tasks_completed: number; wins: string[]; focus: string[] }

export function GoalsPage() {
  const [tab, setTab] = useState<'habits' | 'goals' | 'review'>('habits')
  return (
    <Page>
      <PageHeader eyebrow="Growth" title={<>Goals & <span className="text-gradient">Habits</span></>}
        subtitle="Small daily actions, big goals. Check habits off here or just tell ATLAS — “I went to the gym”."
        actions={<Tabs id="gtab" value={tab} onChange={setTab} tabs={[{ value: 'habits', label: 'Habits' }, { value: 'goals', label: 'Goals' }, { value: 'review', label: 'Weekly review' }]} />} />
      {tab === 'habits' ? <Habits /> : tab === 'goals' ? <Goals /> : <ReviewTab />}
    </Page>
  )
}

function Habits() {
  const { data, reload } = useApi<Habit[]>('/api/life/habits')
  const [title, setTitle] = useState('')
  const [target, setTarget] = useState(7)
  const add = useAction(() => api.post('/api/life/habits', { title, target_per_week: target }))
  const toggle = useAction((id: number, day?: string) => api.post(`/api/life/habits/${id}/check${day ? `?day=${day}` : ''}`))
  const archive = useAction((id: number) => api.del(`/api/life/habits/${id}`))
  return (
    <div className="space-y-5">
      <Panel>
        <div className="flex flex-wrap gap-2">
          <input className="input flex-1" placeholder="New habit — e.g. 30 min study, gym, read 10 pages" value={title} onChange={(e) => setTitle(e.target.value)} />
          <select className="input !w-40" value={target} onChange={(e) => setTarget(Number(e.target.value))}>{[1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n} value={n} className="bg-abyss">{n}× per week</option>)}</select>
          <Button variant="primary" icon={<Plus className="h-4 w-4" />} disabled={title.trim().length < 2} busy={add.busy} onClick={async () => { await add.run(); setTitle(''); reload() }}>Add habit</Button>
        </div>
      </Panel>
      {data?.length ? (
        <Stagger className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((h) => (
            <Panel key={h.id} active={h.done_today}>
              <div className="flex items-start gap-4">
                <motion.button whileTap={{ scale: 0.85 }} onClick={async () => { await toggle.run(h.id); reload(); if (!h.done_today) toast(`${h.title} ✓`) }}
                  className={clsx('grid h-14 w-14 shrink-0 place-items-center rounded-2xl border-2 transition-all',
                    h.done_today ? 'border-go bg-go/20 text-go shadow-[0_0_24px_-6px_rgb(52_211_153)]' : 'border-line-strong text-faint hover:border-cyan hover:text-cyan')}>
                  <Zap className="h-6 w-6" />
                </motion.button>
                <div className="min-w-0 flex-1">
                  <div className="font-display text-base text-white">{h.title}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                    <span className={clsx('flex items-center gap-1', h.streak ? 'text-warn' : 'text-faint')}><Flame className="h-3.5 w-3.5" />{h.streak}-day streak</span>
                    <Badge tone={h.on_track ? 'go' : 'warn'}>{h.this_week}/{h.target_per_week} this week</Badge>
                    {h.best_streak > 2 && <span className="text-faint">best {h.best_streak}</span>}
                  </div>
                </div>
                <button className="text-faint hover:text-stop" title="Archive" onClick={async () => { await archive.run(h.id); reload() }}><Trash2 className="h-4 w-4" /></button>
              </div>
              <div className="mt-4 flex gap-1">
                {Object.entries(h.last14).map(([d, on]) => (
                  <button key={d} title={fmtDate(d)} onClick={async () => { await toggle.run(h.id, d); reload() }}
                    className={clsx('h-6 flex-1 rounded-md transition-all', on ? 'bg-gradient-to-t from-cyan/70 to-violet/70 shadow-[0_0_10px_-3px_rgb(34_211_238)]' : 'bg-white/5 hover:bg-white/10')} />
                ))}
              </div>
              <div className="mt-1 flex justify-between text-[10px] text-faint"><span>2 weeks ago</span><span>today</span></div>
            </Panel>
          ))}
        </Stagger>
      ) : <Panel><Empty icon={<Zap className="h-5 w-5" />} title="No habits yet">Start with one small daily habit.</Empty></Panel>}
    </div>
  )
}

function Goals() {
  const { data, reload } = useApi<Goal[]>('/api/life/goals')
  const [f, setF] = useState({ title: '', area: 'career', target_value: '', unit: '', deadline: '', why: '' })
  const add = useAction(() => api.post('/api/life/goals', { ...f, target_value: f.target_value ? Number(f.target_value) : null, deadline: f.deadline || null }))
  const upd = useAction((id: number, body: object) => api.patch(`/api/life/goals/${id}`, body))
  return (
    <div className="space-y-5">
      <Panel title="New goal" icon={<Target className="h-4 w-4" />}>
        <div className="grid gap-2 md:grid-cols-6">
          <input className="input md:col-span-2" placeholder="e.g. Land a SOC analyst role" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
          <select className="input" value={f.area} onChange={(e) => setF({ ...f, area: e.target.value })}>{['career', 'money', 'business', 'health', 'learning', 'personal'].map((a) => <option key={a} className="bg-abyss">{a}</option>)}</select>
          <input className="input" placeholder="Target (optional)" value={f.target_value} onChange={(e) => setF({ ...f, target_value: e.target.value })} />
          <input className="input" placeholder="Unit e.g. AUD" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })} />
          <input type="date" className="input" value={f.deadline} onChange={(e) => setF({ ...f, deadline: e.target.value })} />
          <input className="input md:col-span-5" placeholder="Why it matters (keeps you going)" value={f.why} onChange={(e) => setF({ ...f, why: e.target.value })} />
          <Button variant="primary" disabled={f.title.length < 2} busy={add.busy} onClick={async () => { await add.run(); setF({ title: '', area: 'career', target_value: '', unit: '', deadline: '', why: '' }); reload() }}>Add goal</Button>
        </div>
      </Panel>
      {data?.length ? (
        <Stagger className="grid gap-4 md:grid-cols-2">
          {data.map((g) => <GoalCard key={g.id} g={g} onUpdate={async (b) => { await upd.run(g.id, b); reload() }} />)}
        </Stagger>
      ) : <Panel><Empty icon={<Trophy className="h-5 w-5" />} title="No goals yet" /></Panel>}
    </div>
  )
}

function GoalCard({ g, onUpdate }: { g: Goal; onUpdate: (b: object) => Promise<void> }) {
  const [val, setVal] = useState(String(g.current_value))
  const [ms, setMs] = useState('')
  const pct = g.progress ?? 0
  return (
    <Panel active={g.status === 'done'}>
      <div className="flex items-start gap-4">
        <div className="relative grid h-20 w-20 shrink-0 place-items-center">
          <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
            <circle cx="18" cy="18" r="15" fill="none" stroke="rgb(148 163 255 / 0.12)" strokeWidth="2.5" />
            <motion.circle cx="18" cy="18" r="15" fill="none" stroke="url(#gg)" strokeWidth="2.5" strokeLinecap="round" strokeDasharray={94.2}
              initial={{ strokeDashoffset: 94.2 }} animate={{ strokeDashoffset: 94.2 * (1 - pct) }} transition={{ duration: 1.1 }} />
            <defs><linearGradient id="gg"><stop offset="0" stopColor="#22d3ee" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient></defs>
          </svg>
          <span className="font-display text-lg text-white">{Math.round(pct * 100)}%</span>
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2"><span className="font-display text-base text-white">{g.title}</span>{g.status === 'done' && <Badge tone="go"><Trophy className="h-3 w-3" />done</Badge>}</div>
          <div className="mt-1 flex flex-wrap gap-2 text-xs"><Badge tone="violet">{g.area}</Badge>
            {g.pace && <Badge tone={g.pace === 'behind' ? 'stop' : g.pace === 'ahead' ? 'go' : 'cyan'}>{g.pace}</Badge>}
            {g.days_left !== null && <span className="text-faint">{g.days_left} days left</span>}</div>
          {g.why && <div className="mt-2 text-xs italic text-mute">“{g.why}”</div>}
        </div>
      </div>
      {g.target_value !== null && (
        <div className="mt-4 flex items-center gap-2 text-sm">
          <input className="input !w-32 !py-1" value={val} onChange={(e) => setVal(e.target.value)} />
          <span className="text-mute">/ {g.target_value} {g.unit}</span>
          <Button size="sm" onClick={() => onUpdate({ current_value: Number(val) })}>Update</Button>
        </div>
      )}
      <div className="mt-3 space-y-1">
        {g.milestones.map((m, i) => (
          <label key={i} className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={m.done} onChange={() => onUpdate({ milestones: g.milestones.map((x, j) => j === i ? { ...x, done: !x.done } : x) })} />
            <span className={clsx(m.done && 'text-mute line-through')}>{m.title}</span>
          </label>
        ))}
        <div className="flex gap-2"><input className="input !py-1 text-xs" placeholder="Add milestone" value={ms} onChange={(e) => setMs(e.target.value)}
          onKeyDown={async (e) => { if (e.key === 'Enter' && ms.trim()) { await onUpdate({ milestones: [...g.milestones, { title: ms, done: false }] }); setMs('') } }} /></div>
      </div>
      {g.deadline && <div className="mt-2 text-[11px] text-faint">Deadline {fmtDate(g.deadline)} · {titleCase(g.status)}</div>}
    </Panel>
  )
}

function ReviewTab() {
  const { data: r } = useApi<Review>('/api/life/review')
  if (!r) return null
  return (
    <Stagger className="grid gap-5 md:grid-cols-2">
      <Panel title="Wins this week" icon={<Trophy className="h-4 w-4" />}>
        <div className="font-display text-4xl text-white">{r.tasks_completed}</div><div className="mb-3 text-xs text-mute">tasks completed</div>
        {r.wins.length ? r.wins.map((w, i) => <div key={i} className="py-1 text-sm text-go">✓ {w}</div>) : <div className="text-sm text-faint">Wins will show up here.</div>}
      </Panel>
      <Panel title="Focus for next week" icon={<Target className="h-4 w-4" />}>
        {r.focus.length ? r.focus.map((w, i) => <div key={i} className="py-1 text-sm text-ink">→ {w}</div>) : <div className="text-sm text-faint">No loose ends. Nicely done.</div>}
      </Panel>
      <div className="text-xs text-faint md:col-span-2">ATLAS sends this review automatically every Sunday at 6pm.</div>
    </Stagger>
  )
}
