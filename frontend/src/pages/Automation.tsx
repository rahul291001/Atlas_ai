import clsx from 'clsx'
import { motion } from 'motion/react'
import { Play, Search, ShieldAlert } from 'lucide-react'
import { Fragment, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApprovalCard } from '../components/ApprovalCard'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, LevelBadge, PageHeader, Panel, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api, qs } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDateTime, timeAgo, timeUntil, titleCase } from '../lib/format'
import type { Approval, AuditEvent, Job, JobRun } from '../lib/types'

type Tab = 'activity' | 'approvals' | 'jobs' | 'runs'

export function AutomationPage() {
  const [params, setParams] = useSearchParams()
  const tab = (params.get('tab') as Tab) || 'activity'
  const { data: pending } = useApi<Approval[]>('/api/approvals?status=pending', { poll: 10000 })
  return (
    <Page>
      <PageHeader eyebrow="Control centre" title={<>Automation <span className="text-gradient">History</span></>}
        subtitle="Every action ATLAS takes is logged here: what was requested, what ran, what data it touched and whether you approved it." />
      <div className="mb-6">
        <Tabs id="auto" value={tab} onChange={(v) => setParams({ tab: v })} tabs={[
          { value: 'activity', label: 'Audit log' },
          { value: 'approvals', label: 'Approvals', count: pending?.length },
          { value: 'jobs', label: 'Scheduled jobs' },
          { value: 'runs', label: 'Run history' },
        ]} />
      </div>
      {tab === 'activity' && <AuditLog />}
      {tab === 'approvals' && <Approvals />}
      {tab === 'jobs' && <Jobs />}
      {tab === 'runs' && <Runs />}
    </Page>
  )
}

function AuditLog() {
  const [q, setQ] = useState('')
  const [level, setLevel] = useState('')
  const [result, setResult] = useState('')
  const [open, setOpen] = useState<number | null>(null)
  const { data } = useApi<{ total: number; items: AuditEvent[] }>(`/api/audit${qs({ q, level, result, limit: 200 })}`, { poll: 15000 })
  return (
    <Panel padded={false}>
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-4">
        <div className="relative min-w-60 flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
          <input className="input pl-9" placeholder="Search actions, details, requests…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select className="input w-36" value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">All levels</option><option value="green">Green</option><option value="amber">Amber</option><option value="red">Red</option>
        </select>
        <select className="input w-36" value={result} onChange={(e) => setResult(e.target.value)}>
          <option value="">All results</option><option value="ok">OK</option><option value="error">Error</option><option value="pending">Pending</option><option value="rejected">Rejected</option>
        </select>
        <span className="text-xs text-faint">{data?.total ?? 0} events</span>
      </div>
      <div className="max-h-[65vh] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-abyss/95 text-left backdrop-blur">
            <tr className="text-[10px] uppercase tracking-widest text-faint">
              <th className="px-4 py-2.5">When</th><th className="px-2">Actor</th><th className="px-2">Action</th><th className="px-2">Level</th>
              <th className="px-2">Approval</th><th className="px-2">Result</th><th className="px-2">Detail</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((e) => (
              <Fragment key={e.id}>
                <tr onClick={() => setOpen(open === e.id ? null : e.id)}
                  className={clsx('cursor-pointer border-t border-line/50 transition-colors hover:bg-white/[0.02]', open === e.id && 'bg-cyan/[0.04]')}>
                  <td className="whitespace-nowrap px-4 py-2 font-mono text-xs text-mute">{fmtDateTime(e.ts)}</td>
                  <td className="px-2"><Badge tone={e.actor === 'user' ? 'violet' : e.actor === 'worker' ? 'mute' : 'cyan'}>{e.actor}</Badge></td>
                  <td className="px-2 font-mono text-xs text-ink">{e.action}</td>
                  <td className="px-2"><LevelBadge level={e.level} /></td>
                  <td className="px-2 text-xs text-mute">{e.approval_status.replace('_', ' ')}</td>
                  <td className="px-2"><Badge tone={e.result === 'ok' ? 'go' : e.result === 'pending' ? 'warn' : e.result === 'rejected' ? 'mute' : 'stop'}>{e.result}</Badge></td>
                  <td className="max-w-md truncate px-2 text-xs text-mute">{e.error ?? e.detail}</td>
                </tr>
                {open === e.id && (
                  <tr className="bg-black/20">
                    <td colSpan={7} className="px-4 py-3">
                      <div className="grid gap-3 text-xs md:grid-cols-2">
                        <div><div className="label mb-1">Request</div><div className="text-mute">{e.request || '—'}</div></div>
                        <div><div className="label mb-1">Data accessed</div><div className="text-mute">{e.data_accessed.join(', ') || '—'}</div></div>
                        <div><div className="label mb-1">Arguments</div><pre className="overflow-x-auto font-mono text-mute">{JSON.stringify(e.args, null, 2)}</pre></div>
                        <div><div className="label mb-1">Outcome</div><div className="text-mute">{e.detail}</div>{e.error && <div className="mt-1 text-stop">{e.error}</div>}
                          {e.duration_ms !== null && <div className="mt-1 text-faint">{e.duration_ms} ms</div>}</div>
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
        {!data?.items.length && <Empty title="No matching events" />}
      </div>
    </Panel>
  )
}

function Approvals() {
  const [status, setStatus] = useState('pending')
  const { data } = useApi<Approval[]>(`/api/approvals?status=${status}`, { poll: 10000 })
  return (
    <div className="space-y-4">
      <Tabs id="appr" value={status} onChange={setStatus} tabs={[
        { value: 'pending', label: 'Pending' }, { value: 'executed', label: 'Executed' },
        { value: 'rejected', label: 'Rejected' }, { value: 'failed', label: 'Failed' }, { value: 'all', label: 'All' },
      ]} />
      {data?.length ? (
        <Stagger className="space-y-4">{data.map((a) => <Panel key={a.id} glow={false} padded={false}><ApprovalCard a={a} /></Panel>)}</Stagger>
      ) : (
        <Panel><Empty icon={<ShieldAlert className="h-5 w-5" />} title={status === 'pending' ? 'Nothing waiting for approval' : 'Nothing here'}>
          Red-level actions — sending emails, submitting applications, deleting records — always stop here first.
        </Empty></Panel>
      )}
    </div>
  )
}

function Jobs() {
  const { data } = useApi<{ worker: { running: boolean; last_tick: string | null; last_error: string | null }; jobs: Job[] }>('/api/automation/jobs', { poll: 10000 })
  const run = useAction((name: string) => api.post<JobRun>(`/api/automation/jobs/${name}/run`))
  const toggle = useAction((name: string, enabled: boolean) => api.patch(`/api/automation/jobs/${name}`, { enabled }))
  const [editing, setEditing] = useState<string | null>(null)
  const [schedule, setSchedule] = useState('')
  const save = useAction((name: string, s: string) => api.patch(`/api/automation/jobs/${name}`, { schedule: s }))

  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-center gap-6 text-sm">
          <span className="flex items-center gap-2"><span className={clsx('h-2 w-2 rounded-full', data?.worker.running ? 'bg-go shadow-[0_0_10px_rgb(52_211_153)]' : 'bg-stop')} />
            Background worker {data?.worker.running ? 'running' : 'stopped'}</span>
          <span className="text-mute">Last tick: {data?.worker.last_tick ? timeAgo(data.worker.last_tick) : '—'}</span>
          {data?.worker.last_error && <span className="text-stop">{data.worker.last_error}</span>}
        </div>
      </Panel>
      <ErrorBox error={run.error || toggle.error || save.error} />
      <Stagger className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data?.jobs.map((j) => (
          <Panel key={j.name} active={j.enabled}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="font-display font-semibold text-white">{titleCase(j.name)}</div>
                <div className="mt-1 text-xs text-mute">{j.description}</div>
              </div>
              <button onClick={() => toggle.run(j.name, !j.enabled)}
                className={clsx('relative h-6 w-11 shrink-0 rounded-full border transition-colors', j.enabled ? 'border-cyan/50 bg-cyan/20' : 'border-line bg-white/5')}>
                <motion.span layout className={clsx('absolute top-0.5 h-4 w-4 rounded-full', j.enabled ? 'right-0.5 bg-cyan shadow-[0_0_10px_rgb(34_211_238)]' : 'left-0.5 bg-faint')} />
              </button>
            </div>
            <div className="mt-4 space-y-1 text-xs">
              <div className="flex justify-between"><span className="text-faint">Schedule</span>
                {editing === j.name ? (
                  <span className="flex gap-1">
                    <input className="input !py-0.5 !text-xs w-36 font-mono" value={schedule} onChange={(e) => setSchedule(e.target.value)} />
                    <button className="text-cyan" onClick={async () => { if (await save.run(j.name, schedule) !== undefined) setEditing(null) }}>Save</button>
                  </span>
                ) : (
                  <button className="font-mono text-ink hover:text-cyan" onClick={() => { setEditing(j.name); setSchedule(j.schedule) }}>{j.schedule}</button>
                )}
              </div>
              <div className="flex justify-between"><span className="text-faint">Next run</span><span className="text-ink">{j.enabled ? `${fmtDateTime(j.next_run)} (${timeUntil(j.next_run)})` : 'disabled'}</span></div>
              <div className="flex justify-between"><span className="text-faint">Last run</span><span className="text-ink">{j.last_run ? timeAgo(j.last_run) : 'never'}</span></div>
              <div className="flex justify-between"><span className="text-faint">Last status</span>
                <Badge tone={j.last_status === 'ok' ? 'go' : j.last_status === 'error' ? 'stop' : 'mute'}>{j.last_status ?? '—'}</Badge></div>
              {j.attempt > 0 && <div className="text-warn">Retrying (attempt {j.attempt + 1} of {j.max_attempts})</div>}
            </div>
            <Button className="mt-4 w-full" size="sm" icon={<Play className="h-3.5 w-3.5" />} busy={run.busy}
              onClick={async () => { const r = await run.run(j.name); if (r) toast(`${titleCase(j.name)}: ${r.summary}`, r.status === 'error' ? 'error' : 'ok') }}>
              Run now
            </Button>
          </Panel>
        ))}
      </Stagger>
      <div className="text-xs text-faint">Schedules: <span className="font-mono">interval:&lt;seconds&gt;</span>, <span className="font-mono">daily:HH:MM</span> or <span className="font-mono">weekly:&lt;0=Mon…6=Sun&gt;:HH:MM</span> (Melbourne time).</div>
    </div>
  )
}

function Runs() {
  const { data } = useApi<JobRun[]>('/api/automation/runs?limit=200', { poll: 10000 })
  return (
    <Panel padded={false}>
      <div className="max-h-[70vh] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-abyss/95 text-left backdrop-blur">
            <tr className="text-[10px] uppercase tracking-widest text-faint">
              <th className="px-4 py-2.5">Started</th><th className="px-2">Job</th><th className="px-2">Trigger</th><th className="px-2">Attempt</th>
              <th className="px-2">Status</th><th className="px-2">Duration</th><th className="px-2">Summary</th>
            </tr>
          </thead>
          <tbody>
            {data?.map((r) => (
              <tr key={r.id} className="border-t border-line/50 hover:bg-white/[0.02]">
                <td className="whitespace-nowrap px-4 py-2 font-mono text-xs text-mute">{fmtDateTime(r.started_at)}</td>
                <td className="px-2 text-ink">{titleCase(r.job)}</td>
                <td className="px-2 text-xs text-mute">{r.trigger}</td>
                <td className="px-2 text-xs text-mute">{r.attempt}</td>
                <td className="px-2"><Badge tone={r.status === 'ok' ? 'go' : r.status === 'error' ? 'stop' : r.status === 'running' ? 'cyan' : 'mute'}>{r.status}</Badge></td>
                <td className="px-2 font-mono text-xs text-mute">{r.duration_ms !== null ? `${r.duration_ms} ms` : '—'}</td>
                <td className="max-w-lg truncate px-2 text-xs text-mute">{r.error ?? r.summary}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data?.length && <Empty title="No runs yet" />}
      </div>
    </Panel>
  )
}
