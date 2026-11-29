import clsx from 'clsx'
import { motion } from 'motion/react'
import { AlertTriangle, Coins, ExternalLink, GitCompare, Lightbulb, ListChecks, PenLine, Radar, Search, Star, X } from 'lucide-react'
import { useState } from 'react'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, Modal, PageHeader, Panel, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtMoney, fmtPct, timeAgo, titleCase } from '../lib/format'
import type { Status } from '../lib/types'
import { ScoreRing } from './Overview'

export interface Opp {
  id: number; kind: string; source: string; title: string; description: string; url: string; currency: string
  budget_min: number | null; budget_max: number | null; budget_aud_min: number | null; budget_aud_max: number | null; budget_type: string
  skills: string[]; bids: number | null; posted_at: string | null; score: number | null; status: string; notes: string
  evaluation: Record<string, any>; plan: { steps?: { title: string; days: number }[]; ai_suggestions?: string[] }
}

export function IncomePage() {
  const [tab, setTab] = useState<'freelance' | 'ideas' | 'pipeline'>('freelance')
  return (
    <Page>
      <PageHeader eyebrow="Module D · Income" title={<>Income <span className="text-gradient">opportunities</span></>}
        subtitle="Live projects and skill-matched ideas, evaluated with real budgets, competition and risk. ATLAS never bids or contacts clients."
        actions={<Tabs id="inc" value={tab} onChange={setTab} tabs={[{ value: 'freelance', label: 'Freelance projects' }, { value: 'ideas', label: 'Income ideas' }, { value: 'pipeline', label: 'Shortlist' }]} />} />
      {tab === 'freelance' ? <Freelance /> : tab === 'ideas' ? <Ideas /> : <Shortlist />}
    </Page>
  )
}

function Freelance() {
  const [q, setQ] = useState('')
  const [compare, setCompare] = useState<number[]>([])
  const [showCompare, setShowCompare] = useState(false)
  const { data, reload } = useApi<Opp[]>('/api/income/opportunities?kind=freelance')
  const search = useAction(() => api.post<{ searched: number; realistic: number; sources: string[]; errors: string[] }>('/api/income/freelance/search', { query: q || null, count: 20 }))
  const list = (data ?? []).filter((o) => o.status !== 'dismissed')
  return (
    <div className="space-y-5">
      <Panel>
        <div className="flex flex-wrap gap-3">
          <div className="relative min-w-64 flex-1"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
            <input className="input pl-9" placeholder="Skill or topic (blank = based on your resume)" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <Button variant="primary" icon={<Radar className="h-4 w-4" />} busy={search.busy}
            onClick={async () => { const r = await search.run(); if (r) { toast(`Evaluated ${r.searched} live projects · ${r.realistic} realistic`); reload() } }}>Scan live projects</Button>
          <Button icon={<GitCompare className="h-4 w-4" />} disabled={compare.length < 2} onClick={() => setShowCompare(true)}>Compare ({compare.length})</Button>
        </div>
        <ErrorBox error={search.error} className="mt-3" />
        {search.busy && <div className="shimmer mt-4 h-1.5 rounded-full" />}
      </Panel>
      {list.length ? (
        <Stagger className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
          {list.map((o) => <OppCard key={o.id} o={o} reload={reload} selected={compare.includes(o.id)}
            onSelect={() => setCompare((c) => c.includes(o.id) ? c.filter((x) => x !== o.id) : [...c, o.id].slice(-6))} />)}
        </Stagger>
      ) : <Panel><Empty icon={<Coins className="h-5 w-5" />} title="No projects yet">Scan live projects from Freelancer.com and Hacker News.</Empty></Panel>}
      <CompareModal open={showCompare} onClose={() => setShowCompare(false)} items={(data ?? []).filter((o) => compare.includes(o.id))} />
    </div>
  )
}

const REC_TONE = { pursue: 'go', consider: 'warn', skip: 'stop' } as const

function OppCard({ o, reload, selected, onSelect }: { o: Opp; reload: () => void; selected?: boolean; onSelect?: () => void }) {
  const e = o.evaluation
  const [open, setOpen] = useState(false)
  const patch = useAction((status: string) => api.patch(`/api/income/opportunities/${o.id}`, { status }))
  return (
    <Panel active={e.recommendation === 'pursue'}>
      <div className="flex items-start gap-4">
        <ScoreRing score={o.score ?? 0} size={52} />
        <div className="min-w-0 flex-1">
          <button onClick={() => setOpen(true)} className="line-clamp-2 text-left font-display text-[15px] font-semibold leading-snug text-white hover:text-cyan">{o.title}</button>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge tone={REC_TONE[e.recommendation as 'pursue'] ?? 'mute'}>{e.recommendation}</Badge>
            <Badge tone="mute">{o.source}</Badge>
            {o.posted_at && <span className="text-[10px] text-faint">{timeAgo(o.posted_at)}</span>}
          </div>
        </div>
        {onSelect && <input type="checkbox" checked={selected} onChange={onSelect} className="mt-1 accent-cyan" title="Select to compare" />}
      </div>
      <div className="mt-4 grid grid-cols-3 gap-2 text-center">
        <Metric label="Budget" value={o.budget_aud_min ? `${fmtMoney(o.budget_aud_min, true)}${o.budget_aud_max && o.budget_aud_max !== o.budget_aud_min ? `–${fmtMoney(o.budget_aud_max, true)}` : ''}` : '—'} sub={o.budget_type === 'hourly' ? 'per hour' : o.currency !== 'AUD' ? `from ${o.currency}` : ''} />
        <Metric label="Effective" value={e.effective_hourly_aud ? `${fmtMoney(e.effective_hourly_aud, true)}/h` : '—'} sub={`~${e.estimated_hours?.mid ?? '?'}h · ${e.complexity}`} />
        <Metric label="Win chance" value={e.win_likelihood !== undefined ? fmtPct(e.win_likelihood) : '—'} sub={o.bids !== null ? `${o.bids} bids` : 'direct'} />
      </div>
      <div className="mt-3 flex flex-wrap gap-1">
        {(e.skills_matched ?? []).slice(0, 4).map((s: string) => <span key={s} className="rounded-md bg-go/10 px-1.5 py-0.5 text-[10px] text-go">{s}</span>)}
        {(e.skills_missing ?? []).slice(0, 3).map((s: string) => <span key={s} className="rounded-md bg-warn/10 px-1.5 py-0.5 text-[10px] text-warn">{s}</span>)}
      </div>
      {e.risks?.[0] && <div className="mt-3 flex gap-1.5 text-xs text-mute"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" />{e.risks[0]}</div>}
      <div className="mt-4 flex gap-2">
        <Button size="sm" onClick={() => setOpen(true)}>Details</Button>
        <Button size="sm" variant="ghost" icon={<Star className="h-3.5 w-3.5" />} onClick={async () => { await patch.run('shortlisted'); reload(); toast('Shortlisted') }}>Shortlist</Button>
        <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} onClick={async () => { await patch.run('dismissed'); reload() }}>Dismiss</Button>
      </div>
      <OppModal o={o} open={open} onClose={() => { setOpen(false); reload() }} />
    </Panel>
  )
}

function Metric({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl border border-line bg-black/20 px-2 py-2">
      <div className="text-[9px] uppercase tracking-widest text-faint">{label}</div>
      <div className="mt-0.5 truncate font-display text-sm text-white">{value}</div>
      {sub && <div className="truncate text-[10px] text-faint">{sub}</div>}
    </div>
  )
}

function OppModal({ o, open, onClose }: { o: Opp; open: boolean; onClose: () => void }) {
  const e = o.evaluation
  const { data: status } = useApi<Status>('/api/status')
  const llmOk = !!status?.llm.available && !!status?.llm.model_available
  const [proposal, setProposal] = useState<{ text: string; issues: string[]; note: string } | null>(null)
  const plan = useAction((tasks: boolean) => api.post<{ plan: Opp['plan']; tasks_created: number }>(`/api/income/opportunities/${o.id}/plan?create_tasks=${tasks}`))
  const prop = useAction(() => api.post<{ text: string; issues: string[]; note: string }>(`/api/income/opportunities/${o.id}/proposal`))
  const [p, setP] = useState(o.plan)
  return (
    <Modal open={open} onClose={onClose} title={o.title} wide>
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-4">
          <div className="rounded-xl border border-line bg-black/20 p-4 text-sm"><div className="mb-1 text-xs text-faint">{e.next_action}</div>
            {o.url && <a href={o.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-xs text-cyan hover:underline">Open listing <ExternalLink className="h-3 w-3" /></a>}</div>
          {e.risks?.length > 0 && <div className="space-y-1">{e.risks.map((r: string, i: number) => <div key={i} className="flex gap-2 text-xs text-warn"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{r}</div>)}</div>}
          <div className="max-h-72 overflow-y-auto whitespace-pre-wrap rounded-xl border border-line bg-black/20 p-4 text-sm text-mute">{o.description || 'No description.'}</div>
          {p?.steps && (
            <div className="rounded-xl border border-cyan/20 bg-cyan/[0.04] p-4">
              <div className="label mb-2">Execution plan</div>
              <ol className="space-y-1.5 text-sm">{p.steps.map((s, i) => <li key={i} className="flex gap-2"><span className="font-mono text-cyan">{i + 1}.</span><span className="text-ink">{s.title}</span><span className="ml-auto text-xs text-faint">day {s.days}</span></li>)}</ol>
              {p.ai_suggestions?.length ? <div className="mt-3 text-xs text-mute">AI suggestions: {p.ai_suggestions.join(' · ')}</div> : null}
            </div>
          )}
          {proposal && (
            <div className="space-y-2">
              <div className="label">Proposal draft (not submitted anywhere)</div>
              <textarea className="input h-56 text-sm" defaultValue={proposal.text} />
              {proposal.issues.length > 0 && <div className="text-xs text-warn">Fact check flagged: {proposal.issues.join('; ')}</div>}
              <div className="text-xs text-faint">{proposal.note}</div>
            </div>
          )}
        </div>
        <div className="space-y-3">
          <div className="rounded-xl border border-line bg-white/[0.02] p-4 text-xs">
            {[
              ['Score', `${o.score?.toFixed(0)} / 100`], ['Recommendation', e.recommendation], ['Skill fit', fmtPct(e.fit)],
              ['Complexity', `${e.complexity} · ${e.estimated_hours?.low}-${e.estimated_hours?.high}h`],
              ['Budget (AUD)', o.budget_aud_min ? `${fmtMoney(o.budget_aud_min)} – ${fmtMoney(o.budget_aud_max ?? o.budget_aud_min)} ${o.budget_type}` : '—'],
              ['Original', o.budget_min ? `${o.currency} ${o.budget_min}–${o.budget_max ?? ''}` : '—'],
              ['Platform fee', fmtPct(e.platform_fee)], ['Effective rate', e.effective_hourly_aud ? `${fmtMoney(e.effective_hourly_aud)}/h` : '—'],
              ['Your target', `${fmtMoney(e.target_hourly_aud)}/h`], ['Competition', `${e.competition}${o.bids !== null ? ` (${o.bids} bids)` : ''}`],
              ['Win likelihood', fmtPct(e.win_likelihood)],
            ].map(([k, v]) => <div key={k} className="flex justify-between py-1"><span className="text-faint">{k}</span><span className="text-ink">{titleCase(String(v))}</span></div>)}
            <div className="mt-2 space-y-1 border-t border-line pt-2 text-[11px] text-faint">{e.assumptions?.map((a: string, i: number) => <div key={i}>• {a}</div>)}</div>
          </div>
          <Button className="w-full" icon={<ListChecks className="h-4 w-4" />} busy={plan.busy}
            onClick={async () => { const r = await plan.run(false); if (r) setP(r.plan) }}>Build execution plan</Button>
          <Button className="w-full" variant="primary" busy={plan.busy} disabled={!p?.steps}
            onClick={async () => { const r = await plan.run(true); if (r) toast(`${r.tasks_created} tasks added to your list`) }}>Add plan to my tasks</Button>
          <Button className="w-full" icon={<PenLine className="h-4 w-4" />} busy={prop.busy} disabled={!llmOk}
            onClick={async () => { const r = await prop.run(); if (r) setProposal(r) }}>Draft proposal (for review)</Button>
          <ErrorBox error={plan.error || prop.error} />
        </div>
      </div>
    </Modal>
  )
}

function CompareModal({ open, onClose, items }: { open: boolean; onClose: () => void; items: Opp[] }) {
  const rows: [string, (o: Opp) => string][] = [
    ['Score', (o) => `${o.score?.toFixed(0)}`], ['Recommendation', (o) => o.evaluation.recommendation],
    ['Budget (AUD)', (o) => o.budget_aud_min ? `${fmtMoney(o.budget_aud_min, true)}${o.budget_type === 'hourly' ? '/h' : ''}` : '—'],
    ['Effective rate', (o) => o.evaluation.effective_hourly_aud ? `${fmtMoney(o.evaluation.effective_hourly_aud, true)}/h` : '—'],
    ['Effort', (o) => `~${o.evaluation.estimated_hours?.mid}h (${o.evaluation.complexity})`], ['Skill fit', (o) => fmtPct(o.evaluation.fit)],
    ['Competition', (o) => `${o.evaluation.competition}${o.bids !== null ? ` · ${o.bids}` : ''}`], ['Win chance', (o) => fmtPct(o.evaluation.win_likelihood)],
    ['Main risk', (o) => o.evaluation.risks?.[0] ?? '—'],
  ]
  const sorted = [...items].sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
  return (
    <Modal open={open} onClose={onClose} title="Compare opportunities" wide>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr><th className="p-2" />{sorted.map((o, i) => <th key={o.id} className={clsx('p-2 text-left align-top font-medium', i === 0 ? 'text-cyan' : 'text-ink')}>{i === 0 && <Badge tone="go" className="mb-1">best</Badge>}<div className="line-clamp-2">{o.title}</div></th>)}</tr></thead>
          <tbody>{rows.map(([k, f]) => <tr key={k} className="border-t border-line/60"><td className="whitespace-nowrap p-2 text-xs text-faint">{k}</td>{sorted.map((o) => <td key={o.id} className="p-2 text-xs text-mute">{f(o)}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </Modal>
  )
}

function Ideas() {
  const run = useAction(() => api.post<{ ideas: Opp[]; narrative: string; target_hourly_aud: number }>('/api/income/ideas'))
  const { data: stored } = useApi<Opp[]>('/api/income/opportunities?kind=idea')
  const [narrative, setNarrative] = useState('')
  const ideas = run.busy ? [] : (stored ?? [])
  return (
    <div className="space-y-5">
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm text-mute">Ideas matched to your resume, with live demand and competition from Freelancer.com. All money figures are estimates with stated assumptions.</div>
          <Button variant="primary" icon={<Lightbulb className="h-4 w-4" />} busy={run.busy} onClick={async () => { const r = await run.run(); if (r) setNarrative(r.narrative) }}>Research ideas</Button>
        </div>
        <ErrorBox error={run.error} className="mt-3" />
        {narrative && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-4 rounded-xl border border-violet/25 bg-violet/[0.06] p-4 text-sm leading-relaxed text-ink">{narrative}</motion.div>}
      </Panel>
      {ideas.length ? (
        <Stagger className="grid gap-4 xl:grid-cols-2">
          {ideas.map((o) => {
            const e = o.evaluation
            return (
              <Panel key={o.id}>
                <div className="flex items-start gap-4">
                  <ScoreRing score={o.score ?? 0} size={52} />
                  <div className="min-w-0 flex-1">
                    <div className="font-display text-base font-semibold text-white">{o.title}</div>
                    <div className="mt-1 text-xs text-mute">{e.target_customers}</div>
                  </div>
                </div>
                <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                  <Metric label="Price / job" value={`${fmtMoney(e.pricing_aud.min, true)}–${fmtMoney(e.pricing_aud.max, true)}`} />
                  <Metric label="Monthly (est.)" value={`${fmtMoney(e.monthly_revenue_estimate_aud.conservative, true)}–${fmtMoney(e.monthly_revenue_estimate_aud.optimistic, true)}`} sub={`~${e.monthly_hours_estimate}h`} />
                  <Metric label="Demand" value={e.demand_signal?.active_projects ? `${e.demand_signal.active_projects} live` : '—'} sub={e.demand_signal?.median_bids ? `median ${e.demand_signal.median_bids} bids` : ''} />
                </div>
                <div className="mt-3 flex flex-wrap gap-1">{e.skills_used.map((s: string) => <Badge key={s} tone="go">{s}</Badge>)}{e.skills_to_add.map((s: string) => <Badge key={s} tone="warn">+ {s}</Badge>)}</div>
                <details className="mt-3 text-xs">
                  <summary className="cursor-pointer text-ink">Costs, risks and first steps</summary>
                  <div className="mt-2 space-y-2 text-mute">
                    <div>Setup ≈ {fmtMoney(e.setup_costs_aud, true)}. {e.costs_note}</div>
                    <div>{e.risks.map((r: string, i: number) => <div key={i}>⚠ {r}</div>)}</div>
                    <ol className="list-decimal pl-4">{e.first_steps.map((s: string, i: number) => <li key={i}>{s}</li>)}</ol>
                    <div className="text-faint">{e.assumptions.join(' ')}</div>
                  </div>
                </details>
                <IdeaPlanButton id={o.id} />
              </Panel>
            )
          })}
        </Stagger>
      ) : !run.busy && <Panel><Empty icon={<Lightbulb className="h-5 w-5" />} title="No ideas yet">Click Research ideas.</Empty></Panel>}
      {run.busy && <div className="grid gap-4 xl:grid-cols-2">{[0, 1, 2, 3].map((i) => <div key={i} className="shimmer h-64 rounded-2xl" />)}</div>}
    </div>
  )
}

function IdeaPlanButton({ id }: { id: number }) {
  const plan = useAction(() => api.post<{ tasks_created: number }>(`/api/income/opportunities/${id}/plan?create_tasks=true`))
  return <Button size="sm" className="mt-4" busy={plan.busy} icon={<ListChecks className="h-3.5 w-3.5" />}
    onClick={async () => { const r = await plan.run(); if (r) toast(`${r.tasks_created} first-step tasks added`) }}>Turn first steps into tasks</Button>
}

function Shortlist() {
  const { data, reload } = useApi<Opp[]>('/api/income/opportunities')
  const items = (data ?? []).filter((o) => ['shortlisted', 'pursuing', 'won', 'lost'].includes(o.status))
  if (!items.length) return <Panel><Empty icon={<Star className="h-5 w-5" />} title="Nothing shortlisted" /></Panel>
  return <Stagger className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">{items.map((o) => <OppCard key={o.id} o={o} reload={reload} />)}</Stagger>
}
