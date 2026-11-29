import { motion } from 'motion/react'
import { CalendarDays, CalendarPlus, Clock, ListTodo, Plus, Sun, Sunrise, Wand2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApprovalCard } from '../components/ApprovalCard'
import { Page } from '../components/fx/Motion'
import { PlanView } from '../components/results'
import { TaskList } from '../components/TaskList'
import { Badge, Button, Empty, ErrorBox, Field, PageHeader, Panel, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDay } from '../lib/format'
import type { Approval, DayPlan, Priority, Task } from '../lib/types'

const todayIso = () => new Date().toLocaleDateString('en-CA')
const tomorrowIso = () => { const d = new Date(); d.setDate(d.getDate() + 1); return d.toLocaleDateString('en-CA') }

export function TasksPage() {
  const [scope, setScope] = useState('active')
  const [planDay, setPlanDay] = useState<'today' | 'tomorrow'>('today')
  const { data: tasks } = useApi<Task[]>(`/api/tasks?scope=${scope}`)
  const { data: plan } = useApi<DayPlan>(`/api/tasks/plan?day=${planDay === 'today' ? todayIso() : tomorrowIso()}`)
  return (
    <Page>
      <PageHeader eyebrow="Module E · Organiser" title={<>Tasks & <span className="text-gradient">Calendar</span></>}
        subtitle="Type tasks the way you'd say them. ATLAS works out dates, priorities and reminders, then plans your day around your calendar." />
      <div className="grid gap-5 xl:grid-cols-[1fr_440px]">
        <div className="space-y-5">
          <QuickAdd />
          <Panel title="Tasks" icon={<ListTodo className="h-4 w-4" />} action={
            <Tabs id="tscope" value={scope} onChange={setScope} tabs={[{ value: 'active', label: 'Open' }, { value: 'overdue', label: 'Overdue' }, { value: 'done', label: 'Done' }, { value: 'all', label: 'All' }]} />}>
            {tasks ? <Grouped tasks={tasks} /> : null}
          </Panel>
        </div>
        <div className="space-y-5">
          <Panel title="Day plan" icon={planDay === 'today' ? <Sun className="h-4 w-4" /> : <Sunrise className="h-4 w-4" />}
            action={<Tabs id="pday" value={planDay} onChange={setPlanDay} tabs={[{ value: 'today', label: 'Today' }, { value: 'tomorrow', label: 'Tomorrow' }]} />}>
            {plan && <><div className="mb-4 text-sm text-mute">{plan.summary}</div><PlanView plan={plan} /></>}
          </Panel>
          <CalendarPanel />
        </div>
      </div>
    </Page>
  )
}

function QuickAdd() {
  const [text, setText] = useState('')
  const [preview, setPreview] = useState<{ date: string | null; time: string | null } | null>(null)
  const [advanced, setAdvanced] = useState(false)
  const [form, setForm] = useState({ title: '', notes: '', priority: 'medium' as Priority, due_date: '', due_time: '' })
  const quick = useAction(() => api.post<Task>('/api/tasks/quick', { text }))
  const create = useAction(() => api.post<Task>('/api/tasks', { ...form, due_date: form.due_date || null, due_time: form.due_time || null }))
  useEffect(() => {
    if (!text.trim()) { setPreview(null); return }
    const id = setTimeout(() => api.get<{ date: string | null; time: string | null }>(`/api/tasks/parse?text=${encodeURIComponent(text)}`).then(setPreview).catch(() => setPreview(null)), 250)
    return () => clearTimeout(id)
  }, [text])
  return (
    <Panel glow active>
      <div className="flex gap-3">
        <div className="relative flex-1">
          <Wand2 className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-cyan" />
          <input className="input pl-9 text-base" value={text} onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Call the bank tomorrow at 3pm urgent · Submit tax return by 31/10"
            onKeyDown={async (e) => { if (e.key === 'Enter' && text.trim()) { const t = await quick.run(); if (t) { toast(`Added “${t.title}”`); setText('') } } }} />
        </div>
        <Button variant="primary" icon={<Plus className="h-4 w-4" />} busy={quick.busy} disabled={!text.trim()}
          onClick={async () => { const t = await quick.run(); if (t) { toast(`Added “${t.title}”`); setText('') } }}>Add</Button>
      </div>
      {preview && (preview.date || preview.time) && (
        <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="mt-2 flex items-center gap-2 text-xs text-cyan">
          <Clock className="h-3.5 w-3.5" />Understood: {preview.date ? fmtDay(preview.date) : 'today'}{preview.time ? ` at ${preview.time}` : ''}
          {preview.time && <span className="text-faint">· reminder 30 min before</span>}
        </motion.div>
      )}
      <button className="mt-3 text-xs text-faint hover:text-cyan" onClick={() => setAdvanced((a) => !a)}>{advanced ? 'Hide' : 'Show'} detailed form</button>
      {advanced && (
        <div className="mt-3 grid gap-3 md:grid-cols-4">
          <div className="md:col-span-2"><Field label="Title"><input className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field></div>
          <Field label="Due date"><input type="date" className="input" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} /></Field>
          <Field label="Time"><input type="time" className="input" value={form.due_time} onChange={(e) => setForm({ ...form, due_time: e.target.value })} /></Field>
          <div className="md:col-span-3"><Field label="Notes"><input className="input" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field></div>
          <Field label="Priority"><select className="input" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as Priority })}>
            {['low', 'medium', 'high', 'urgent'].map((p) => <option key={p} className="bg-abyss">{p}</option>)}</select></Field>
          <Button variant="primary" busy={create.busy} disabled={!form.title.trim()}
            onClick={async () => { const t = await create.run(); if (t) { toast('Task created'); setForm({ title: '', notes: '', priority: 'medium', due_date: '', due_time: '' }) } }}>Create task</Button>
        </div>
      )}
      <ErrorBox error={quick.error || create.error} className="mt-3" />
    </Panel>
  )
}

function Grouped({ tasks }: { tasks: Task[] }) {
  if (!tasks.length) return <Empty title="No tasks here" />
  const t = todayIso()
  const groups: [string, Task[]][] = [
    ['Overdue', tasks.filter((x) => x.overdue)],
    ['Today', tasks.filter((x) => !x.overdue && x.due_date === t)],
    ['Upcoming', tasks.filter((x) => !x.overdue && x.due_date && x.due_date > t)],
    ['No date', tasks.filter((x) => !x.due_date)],
    ['Earlier', tasks.filter((x) => !x.overdue && x.due_date && x.due_date < t)],
  ]
  return (
    <div className="space-y-5">
      {groups.filter(([, l]) => l.length).map(([name, l]) => (
        <div key={name}>
          <div className="mb-1 flex items-center gap-2 px-3"><span className="label">{name}</span><Badge tone={name === 'Overdue' ? 'stop' : 'mute'}>{l.length}</Badge></div>
          <TaskList tasks={l} onDelete />
        </div>
      ))}
    </div>
  )
}

interface CalEvent { id: string; date: string; start_time: string | null; end_time: string | null; all_day: boolean; title: string; location: string; link: string }

function CalendarPanel() {
  const { data } = useApi<{ connected: boolean; events: CalEvent[] }>('/api/calendar/events?days=7', { poll: 300000 })
  const [form, setForm] = useState({ title: '', date: todayIso(), start_time: '', duration_minutes: 60, location: '' })
  const [approval, setApproval] = useState<Approval | null>(null)
  const propose = useAction(() => api.post<{ status: string; approval_id: number; summary: string }>('/api/calendar/propose',
    { ...form, start_time: form.start_time || null }))
  if (data && !data.connected) {
    return <Panel title="Calendar" icon={<CalendarDays className="h-4 w-4" />}><Empty title="Google Calendar not connected">Connect Google in Settings to see events and plan around them.</Empty></Panel>
  }
  const byDay = (data?.events ?? []).reduce<Record<string, CalEvent[]>>((acc, e) => { (acc[e.date] ||= []).push(e); return acc }, {})
  return (
    <Panel title="Next 7 days" icon={<CalendarDays className="h-4 w-4" />}>
      {Object.keys(byDay).length ? (
        <div className="space-y-3">
          {Object.entries(byDay).map(([d, evs]) => (
            <div key={d}>
              <div className="label mb-1">{fmtDay(d)}</div>
              {evs.map((e) => (
                <a key={e.id} href={e.link} target="_blank" rel="noreferrer noopener" className="flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm hover:bg-white/[0.03]">
                  <span className="w-24 shrink-0 font-mono text-xs text-violet">{e.all_day ? 'all day' : `${e.start_time}–${e.end_time}`}</span>
                  <span className="truncate text-ink">{e.title}</span>
                </a>
              ))}
            </div>
          ))}
        </div>
      ) : <Empty title="No events this week" />}
      <div className="mt-5 border-t border-line pt-4">
        <div className="label mb-2 flex items-center gap-2"><CalendarPlus className="h-3.5 w-3.5" />Propose an event</div>
        <div className="grid grid-cols-2 gap-2">
          <input className="input col-span-2 !py-1.5 text-sm" placeholder="Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <input type="date" className="input !py-1.5 text-sm" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
          <input type="time" className="input !py-1.5 text-sm" value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} />
        </div>
        <Button size="sm" className="mt-2" busy={propose.busy} disabled={!form.title}
          onClick={async () => { const o = await propose.run(); if (o?.approval_id) setApproval(await api.get<Approval>(`/api/approvals/${o.approval_id}`)) }}>Propose (needs approval)</Button>
        <ErrorBox error={propose.error} className="mt-2" />
        {approval && <div className="mt-3"><ApprovalCard a={approval} /></div>}
      </div>
    </Panel>
  )
}
