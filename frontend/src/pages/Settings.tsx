import clsx from 'clsx'
import { motion } from 'motion/react'
import { Brain, Cpu, Database, KeyRound, Link2, Pencil, Plus, Shield, ShieldAlert, ShieldCheck, Trash2, Unplug } from 'lucide-react'
import { useState } from 'react'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, LevelBadge, PageHeader, Panel, StatusDot, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDateTime, titleCase } from '../lib/format'
import type { MemoryItem, Status } from '../lib/types'
import { ConnectGoogle } from './Email'
import { HealthAndBackups, VoiceSettings } from './SettingsExtra'

export function SettingsPage() {
  const [tab, setTab] = useState<'integrations' | 'voice' | 'memory' | 'permissions' | 'data'>('integrations')
  return (
    <Page>
      <PageHeader eyebrow="Control" title={<>System <span className="text-gradient">settings</span></>}
        subtitle="Connections, the local AI model, what ATLAS remembers, what it is allowed to do, and your data."
        actions={<Tabs id="set" value={tab} onChange={setTab} tabs={[{ value: 'integrations', label: 'Integrations & AI' }, { value: 'voice', label: 'Voice' }, { value: 'memory', label: 'Memory' }, { value: 'permissions', label: 'Permissions' }, { value: 'data', label: 'Data & backups' }]} />} />
      {tab === 'integrations' ? <Integrations /> : tab === 'voice' ? <VoiceSettings /> : tab === 'memory' ? <Memory /> : tab === 'permissions' ? <Permissions /> : <DataTab />}
    </Page>
  )
}

function Integrations() {
  const { data: s, reload } = useApi<Status>('/api/status', { poll: 10000 })
  const { data: g } = useApi<{ connected: boolean; client_configured: boolean; account?: string; detail: string; gmail?: boolean; calendar?: boolean; login: { status: string; error: string | null } }>('/api/google/status', { poll: 5000 })
  const setModel = useAction((model: string) => api.put('/api/settings/llm', { model }))
  const disconnect = useAction(() => api.post('/api/google/disconnect'))
  const llm = s?.llm
  return (
    <Stagger className="grid gap-5 xl:grid-cols-2">
      <Panel title="Local AI (Ollama)" icon={<Cpu className="h-4 w-4" />}>
        {llm && (
          <div className="space-y-4">
            <StatusDot ok={llm.available && llm.model_available} warn={llm.available} label={llm.available ? (llm.model_available ? `Running ${llm.model}` : llm.detail) : llm.detail} />
            <div className="text-sm text-mute">Runs entirely on this computer — no paid API, nothing leaves your machine. ATLAS uses it for planning free-form requests, summaries and drafts; numbers and scores are always computed in code.</div>
            {llm.models.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {llm.models.map((m) => (
                  <button key={m} onClick={async () => { await setModel.run(m); reload(); toast(`Model set to ${m}`) }}
                    className={clsx('rounded-xl border px-3 py-1.5 font-mono text-xs transition-all', m === llm.model ? 'border-cyan/60 bg-cyan/15 text-white shadow-[0_0_16px_-6px_rgb(34_211_238)]' : 'border-line text-mute hover:text-ink')}>{m}</button>
                ))}
              </div>
            )}
            <div className="text-xs text-faint">Add more models with <span className="font-mono">ollama pull &lt;model&gt;</span>; they appear here automatically. Optional hosted providers can be configured via environment variables (off by default).</div>
            <ErrorBox error={setModel.error} />
          </div>
        )}
      </Panel>
      <Panel title="Google (Gmail & Calendar)" icon={<Link2 className="h-4 w-4" />}>
        {g?.connected ? (
          <div className="space-y-3">
            <StatusDot ok label={`Connected as ${g.account}`} />
            <div className="flex gap-2"><Badge tone={g.gmail ? 'go' : 'mute'}>Gmail</Badge><Badge tone={g.calendar ? 'go' : 'mute'}>Calendar</Badge></div>
            <div className="text-sm text-mute">Token encrypted with Windows DPAPI under your user account. Sending email and creating events always require approval.</div>
            <Button variant="danger" icon={<Unplug className="h-4 w-4" />} busy={disconnect.busy}
              onClick={async () => { if (confirm('Disconnect Google and revoke ATLAS access?')) { await disconnect.run(); toast('Google disconnected') } }}>Disconnect & revoke</Button>
          </div>
        ) : g ? <ConnectGoogle status={g} /> : null}
      </Panel>
      <Panel title="Job & opportunity sources" icon={<KeyRound className="h-4 w-4" />}>
        <div className="space-y-2 text-sm">
          <div className="flex items-center justify-between"><span className="text-ink">Adzuna (jobs, AU)</span><StatusDot ok={!!s?.integrations.adzuna?.connected} label={String(s?.integrations.adzuna?.detail ?? '')} /></div>
          <div className="flex items-center justify-between"><span className="text-ink">Remotive (remote jobs)</span><StatusDot ok label="public API, no key" /></div>
          <div className="flex items-center justify-between"><span className="text-ink">Freelancer.com (projects)</span><StatusDot ok label="public read-only API" /></div>
          <div className="flex items-center justify-between"><span className="text-ink">Hacker News (freelance thread)</span><StatusDot ok label="Algolia public API" /></div>
          <div className="flex items-center justify-between"><span className="text-ink">Frankfurter (ECB FX rates)</span><StatusDot ok label="public API" /></div>
        </div>
        <div className="mt-3 text-xs text-faint">Only official APIs and pages you ask ATLAS to open are used. No scraping, no logins, no bidding.</div>
      </Panel>
      <Panel title="Background automation" icon={<Shield className="h-4 w-4" />}>
        <StatusDot ok={!!s?.worker.running} label={s?.worker.running ? 'Worker running' : 'Worker stopped'} />
        <div className="mt-2 text-sm text-mute">Manage schedules, run jobs now and see run history in Automation History.</div>
        <div className="mt-3 text-xs text-faint">Locale: {s?.locale.timezone} · {s?.locale.currency} · dates {s?.locale.date_order}</div>
      </Panel>
    </Stagger>
  )
}

const KINDS = ['profile', 'preference', 'project', 'event', 'context', 'correction'] as const
const KIND_HELP: Record<string, string> = {
  profile: 'Stable facts about you', preference: 'How you like things done', project: 'Ongoing projects and goals',
  event: 'Things that happened', context: 'Temporary context (expires after 24h)', correction: 'Corrections ATLAS has learned',
}

function Memory() {
  const [kind, setKind] = useState<string>('')
  const { data } = useApi<MemoryItem[]>(`/api/memory${kind ? `?kind=${kind}` : ''}`)
  const [adding, setAdding] = useState({ kind: 'preference', key: '', value: '' })
  const [editing, setEditing] = useState<number | null>(null)
  const [editVal, setEditVal] = useState('')
  const add = useAction(() => api.post('/api/memory', { ...adding, key: adding.key || null }))
  const edit = useAction((id: number) => api.patch(`/api/memory/${id}`, { value: editVal }))
  const del = useAction((id: number) => api.del(`/api/memory/${id}`))
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
      <Panel title="What ATLAS remembers" icon={<Brain className="h-4 w-4" />} action={
        <select className="input !w-auto !py-1 text-xs" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All kinds</option>{KINDS.map((k) => <option key={k} value={k} className="bg-abyss">{titleCase(k)}</option>)}</select>}>
        {data?.length ? (
          <div className="space-y-1.5">
            {data.map((m) => (
              <motion.div layout key={m.id} className="group flex items-start gap-3 rounded-xl border border-transparent px-3 py-2 hover:border-line hover:bg-white/[0.02]">
                <Badge tone="violet" className="mt-0.5">{m.kind}</Badge>
                <div className="min-w-0 flex-1">
                  <div className="text-[11px] text-faint">{m.key.replace(/_/g, ' ')} · {m.source} · {fmtDateTime(m.updated_at)}</div>
                  {editing === m.id ? (
                    <div className="mt-1 flex gap-2"><input className="input !py-1 text-sm" value={editVal} onChange={(e) => setEditVal(e.target.value)} />
                      <Button size="sm" onClick={async () => { await edit.run(m.id); setEditing(null) }}>Save</Button></div>
                  ) : <div className="text-sm text-ink">{m.value}</div>}
                </div>
                <div className="flex gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                  <button className="rounded p-1 text-faint hover:text-cyan" onClick={() => { setEditing(m.id); setEditVal(m.value) }}><Pencil className="h-3.5 w-3.5" /></button>
                  <button className="rounded p-1 text-faint hover:text-stop" onClick={async () => { if (confirm('Delete this memory?')) await del.run(m.id) }}><Trash2 className="h-3.5 w-3.5" /></button>
                </div>
              </motion.div>
            ))}
          </div>
        ) : <Empty icon={<Brain className="h-5 w-5" />} title="Nothing remembered yet" />}
        <ErrorBox error={edit.error || del.error} className="mt-3" />
      </Panel>
      <Panel title="Teach ATLAS" icon={<Plus className="h-4 w-4" />}>
        <div className="space-y-3">
          <select className="input" value={adding.kind} onChange={(e) => setAdding({ ...adding, kind: e.target.value })}>
            {KINDS.map((k) => <option key={k} value={k} className="bg-abyss">{titleCase(k)} — {KIND_HELP[k]}</option>)}</select>
          <input className="input" placeholder="Short label (optional)" value={adding.key} onChange={(e) => setAdding({ ...adding, key: e.target.value })} />
          <textarea className="input h-24" placeholder="e.g. I prefer concise replies; never schedule meetings before 9am" value={adding.value} onChange={(e) => setAdding({ ...adding, value: e.target.value })} />
          <ErrorBox error={add.error} />
          <Button variant="primary" busy={add.busy} disabled={!adding.value.trim()} onClick={async () => { if (await add.run()) { setAdding({ ...adding, key: '', value: '' }); toast('Remembered') } }}>Remember</Button>
          <div className="text-xs text-faint">ATLAS refuses to store passwords, PINs and card numbers. You can also say “remember that…” in the assistant.</div>
        </div>
      </Panel>
    </div>
  )
}

function Permissions() {
  const { data } = useApi<{ levels: Record<string, string>; tools: { name: string; module: string; level: string; description: string }[] }>('/api/capabilities')
  if (!data) return null
  const icons = { green: <ShieldCheck className="h-5 w-5" />, amber: <Shield className="h-5 w-5" />, red: <ShieldAlert className="h-5 w-5" /> }
  return (
    <div className="space-y-5">
      <Stagger className="grid gap-4 md:grid-cols-3">
        {(['green', 'amber', 'red'] as const).map((l) => (
          <Panel key={l} active={l === 'red'}>
            <div className={clsx('mb-2 flex items-center gap-2 font-display text-lg', l === 'green' ? 'text-go' : l === 'amber' ? 'text-warn' : 'text-stop')}>{icons[l]}{titleCase(l)}</div>
            <div className="text-sm text-mute">{data.levels[l]}</div>
            <div className="mt-3 font-mono text-xs text-faint">{data.tools.filter((t) => t.level === l).length} actions</div>
          </Panel>
        ))}
      </Stagger>
      <Panel title="Every action ATLAS can take" padded={false}>
        <table className="w-full text-sm">
          <tbody>
            {data.tools.map((t) => (
              <tr key={t.name} className="border-t border-line/50">
                <td className="px-4 py-2 font-mono text-xs text-ink">{t.name}</td>
                <td className="px-2 text-xs text-faint">{t.module}</td>
                <td className="px-2 text-xs text-mute">{t.description}</td>
                <td className="px-4"><LevelBadge level={t.level} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <div className="text-xs text-faint">Permission levels are enforced on the backend for every action, whoever asks for it. Payments, transfers, purchases and signing agreements are not available to ATLAS at all.</div>
    </div>
  )
}

function DataTab() {
  return <div className="space-y-5"><HealthAndBackups /><LocalData /></div>
}

function LocalData() {
  const { data: backups } = useApi<{ name: string; size: number; created: string }[]>('/api/backups')
  const make = useAction(() => api.post<{ name: string }>('/api/backups'))
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="Backups" icon={<Database className="h-4 w-4" />} action={
        <Button size="sm" variant="primary" busy={make.busy} onClick={async () => { const r = await make.run(); if (r) toast(`Backup ${r.name} created`) }}>Back up now</Button>}>
        {backups?.length ? (
          <div className="space-y-1.5">{backups.map((b) => (
            <div key={b.name} className="flex justify-between text-sm"><span className="font-mono text-xs text-ink">{b.name}</span><span className="text-xs text-faint">{(b.size / 1024).toFixed(0)} KB · {fmtDateTime(b.created)}</span></div>))}</div>
        ) : <Empty title="No backups yet" />}
        <div className="mt-3 text-xs text-faint">A snapshot is taken automatically every night at 3:00; the last 14 are kept in data/backups.</div>
      </Panel>
      <Panel title="Privacy & security" icon={<Shield className="h-4 w-4" />}>
        <ul className="space-y-2 text-sm text-mute">
          <li>• Runs only on this computer (127.0.0.1); not reachable from the network.</li>
          <li>• Your database, statements, resume and tokens live in the local <span className="font-mono">data/</span> folder, excluded from git.</li>
          <li>• Emails, web pages and job ads are treated as untrusted data and can't change what ATLAS is allowed to do.</li>
          <li>• Every action is written to the audit log (Automation History).</li>
          <li>• No bank passwords are ever requested or stored; finance works from statements you import.</li>
        </ul>
      </Panel>
    </div>
  )
}
