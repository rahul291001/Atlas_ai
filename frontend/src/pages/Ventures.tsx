import clsx from 'clsx'
import { motion } from 'motion/react'
import {
  Building2, Calculator, CheckCircle2, Circle, Download, ExternalLink, FileText, Globe, Lightbulb, ListPlus, Plus,
  Receipt, Rocket, Send, Sparkles, Users,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, Field, Modal, PageHeader, Panel, Stat, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDate, fmtMoney, titleCase } from '../lib/format'
import type { Opp } from './Income'

interface Lead { id: number; name: string; company: string; email: string; stage: string; value: number | null; next_action: string; next_date: string | null; notes: string; overdue: boolean }
interface Invoice { id: number; number: string; client_name: string; total: number; subtotal: number; gst: number; status: string; issue_date: string; due_date: string; overdue: boolean }
interface Venture {
  id: number; name: string; tagline: string; stage: string; description: string; target_customers: string
  offer: { name: string; price: number; includes: string }[]; canvas: Record<string, string>
  checklist: { id: number; area: string; title: string; detail: string; link: string; done: boolean }[]
  names: { name: string; domains: Record<string, string> }[]; pricing: Record<string, any>; business: Record<string, any>
  has_site: boolean; progress: number; next_steps: string[]; pipeline_value: number
  revenue: { paid_this_month: number; paid_total: number; outstanding: number; turnover_12m: number; overdue: Invoice[] }
  leads?: Lead[]; invoices?: Invoice[]
}

export function VenturesPage() {
  const { data: list, reload } = useApi<Venture[]>('/api/ventures')
  const [sel, setSel] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  useEffect(() => { if (!sel && list?.length) setSel(list[0].id) }, [list, sel])
  return (
    <Page>
      <PageHeader eyebrow="Venture Studio" title={<>Make it <span className="text-gradient">real</span></>}
        subtitle="Turn an income idea into a running business: plan, name, launch checklist, pricing, website, clients and invoices."
        actions={<Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)}>New venture</Button>} />
      {!list?.length ? (
        <Panel><Empty icon={<Rocket className="h-5 w-5" />} title="No ventures yet">Start from one of your researched income ideas, or describe your own.
          <div className="mt-4"><Button variant="primary" onClick={() => setCreating(true)}>Start a venture</Button></div></Empty></Panel>
      ) : (
        <>
          <div className="mb-5 flex flex-wrap gap-2">
            {list.map((v) => (
              <button key={v.id} onClick={() => setSel(v.id)}
                className={clsx('glass flex items-center gap-3 rounded-2xl px-4 py-2.5 text-left transition-all', sel === v.id ? 'border-cyan/50 shadow-[0_0_24px_-10px_rgb(34_211_238)]' : 'opacity-70 hover:opacity-100')}>
                <ProgressRing value={v.progress} />
                <div><div className="text-sm font-medium text-white">{v.name}</div><div className="text-[11px] text-faint">{titleCase(v.stage)} · {fmtMoney(v.revenue.paid_this_month, true)} this month</div></div>
              </button>
            ))}
          </div>
          {sel && <VentureDetail id={sel} onChange={reload} />}
        </>
      )}
      <CreateModal open={creating} onClose={() => setCreating(false)} onCreated={(id) => { setCreating(false); reload(); setSel(id) }} />
    </Page>
  )
}

function ProgressRing({ value, size = 38 }: { value: number; size?: number }) {
  const r = 15, c = 2 * Math.PI * r
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
        <circle cx="18" cy="18" r={r} fill="none" stroke="rgb(148 163 255 / 0.12)" strokeWidth="3" />
        <motion.circle cx="18" cy="18" r={r} fill="none" stroke="url(#vg)" strokeWidth="3" strokeLinecap="round" strokeDasharray={c}
          initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - value) }} transition={{ duration: 1 }} />
        <defs><linearGradient id="vg"><stop offset="0" stopColor="#22d3ee" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient></defs>
      </svg>
      <span className="font-mono text-[10px] text-ink">{Math.round(value * 100)}%</span>
    </div>
  )
}

function CreateModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: number) => void }) {
  const { data: ideas } = useApi<Opp[]>(open ? '/api/income/opportunities?kind=idea' : null)
  const [name, setName] = useState('')
  const [desc, setDesc] = useState('')
  const create = useAction((body: object) => api.post<Venture>('/api/ventures', body))
  return (
    <Modal open={open} onClose={onClose} title="Start a venture" wide>
      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          <div className="label mb-2">From a researched idea</div>
          {ideas?.length ? ideas.map((o) => (
            <button key={o.id} onClick={async () => { const v = await create.run({ opportunity_id: o.id }); if (v) { toast(`Venture “${v.name}” started`); onCreated(v.id) } }}
              className="mb-2 block w-full rounded-xl border border-line bg-white/[0.02] p-3 text-left transition-colors hover:border-cyan/40">
              <div className="flex items-center gap-2 text-sm text-ink"><Lightbulb className="h-4 w-4 text-warn" />{o.title}</div>
              <div className="mt-1 text-xs text-faint">{fmtMoney(o.evaluation?.monthly_revenue_estimate_aud?.conservative, true)}–{fmtMoney(o.evaluation?.monthly_revenue_estimate_aud?.optimistic, true)}/month est.</div>
            </button>
          )) : <div className="text-sm text-faint">No ideas yet — run “Research ideas” on the Income page, or describe your own.</div>}
        </div>
        <div className="space-y-3">
          <div className="label">Or your own idea</div>
          <Field label="Name"><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Shieldwise" /></Field>
          <Field label="What does it do, for whom?"><textarea className="input h-32" value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
          <Button variant="primary" busy={create.busy} disabled={!name.trim()}
            onClick={async () => { const v = await create.run({ name, description: desc }); if (v) onCreated(v.id) }}>Create venture</Button>
          <ErrorBox error={create.error} />
        </div>
      </div>
    </Modal>
  )
}

type Tab = 'plan' | 'launch' | 'brand' | 'pricing' | 'leads' | 'invoices' | 'business'

function VentureDetail({ id, onChange }: { id: number; onChange: () => void }) {
  const { data: v, reload } = useApi<Venture>(`/api/ventures/${id}`)
  const [tab, setTab] = useState<Tab>('plan')
  const patch = useAction((body: Partial<Venture>) => api.patch<Venture>(`/api/ventures/${id}`, body))
  if (!v) return null
  const save = async (body: Partial<Venture>) => { await patch.run(body); reload(); onChange() }
  return (
    <div className="space-y-5">
      <Stagger className="grid gap-5 md:grid-cols-4">
        <Stat label="Launch progress" tone="cyan" value={`${Math.round(v.progress * 100)}%`} sub={`${v.checklist.filter((c) => c.done).length}/${v.checklist.length} steps`} />
        <Stat label="Paid this month" tone="go" value={fmtMoney(v.revenue.paid_this_month, true)} sub={`${fmtMoney(v.revenue.paid_total, true)} all-time`} />
        <Stat label="Outstanding" tone="warn" value={fmtMoney(v.revenue.outstanding, true)} sub={v.revenue.overdue.length ? `${v.revenue.overdue.length} overdue` : 'nothing overdue'} />
        <Stat label="Pipeline" tone="violet" value={fmtMoney(v.pipeline_value, true)} sub={`${v.leads?.filter((l) => !['won', 'lost'].includes(l.stage)).length ?? 0} open leads`} />
      </Stagger>
      {v.next_steps.length > 0 && (
        <Panel glow active>
          <div className="flex flex-wrap items-center gap-3"><span className="label">Next steps</span>
            {v.next_steps.map((s, i) => <Badge key={i} tone={i === 0 ? 'cyan' : 'mute'}>{s}</Badge>)}
            <select className="input ml-auto !w-auto !py-1 text-xs" value={v.stage} onChange={(e) => save({ stage: e.target.value })}>
              {['idea', 'validating', 'launching', 'operating', 'paused'].map((s) => <option key={s} value={s} className="bg-abyss">{titleCase(s)}</option>)}
            </select>
          </div>
        </Panel>
      )}
      <Tabs id="vtab" value={tab} onChange={setTab} tabs={[
        { value: 'plan', label: 'Plan' }, { value: 'launch', label: 'Launch' }, { value: 'brand', label: 'Brand & site' },
        { value: 'pricing', label: 'Pricing' }, { value: 'leads', label: 'Clients', count: v.leads?.length }, { value: 'invoices', label: 'Invoices', count: v.invoices?.length },
        { value: 'business', label: 'Business details' },
      ]} />
      {tab === 'plan' && <PlanTab v={v} save={save} reload={reload} />}
      {tab === 'launch' && <LaunchTab v={v} save={save} />}
      {tab === 'brand' && <BrandTab v={v} reload={reload} />}
      {tab === 'pricing' && <PricingTab v={v} reload={reload} save={save} />}
      {tab === 'leads' && <LeadsTab v={v} reload={reload} />}
      {tab === 'invoices' && <InvoicesTab v={v} reload={reload} />}
      {tab === 'business' && <BusinessTab v={v} save={save} />}
    </div>
  )
}

const CANVAS: [string, string][] = [["problem", "Problem"], ["customer_segments", "Customers"], ["unique_value", "Unique value"], ["solution", "Solution"],
  ["channels", "Channels"], ["revenue_streams", "Revenue"], ["cost_structure", "Costs"], ["key_metrics", "Key metrics"], ["unfair_advantage", "Unfair advantage"]]

function PlanTab({ v, save, reload }: { v: Venture; save: (b: Partial<Venture>) => Promise<void>; reload: () => void }) {
  const [canvas, setCanvas] = useState(v.canvas)
  const [tagline, setTagline] = useState(v.tagline)
  useEffect(() => { setCanvas(v.canvas); setTagline(v.tagline) }, [v.canvas, v.tagline])
  const refine = useAction(() => api.post(`/api/ventures/${v.id}/canvas/refine`))
  return (
    <div className="space-y-4">
      <Panel>
        <Field label="Tagline (one sentence a customer understands)"><input className="input" value={tagline} onChange={(e) => setTagline(e.target.value)} onBlur={() => tagline !== v.tagline && save({ tagline })} /></Field>
      </Panel>
      <Stagger className="grid gap-4 md:grid-cols-3">
        {CANVAS.map(([k, label]) => (
          <Panel key={k} title={label}>
            <textarea className="input h-32 text-sm" value={canvas[k] ?? ''} onChange={(e) => setCanvas({ ...canvas, [k]: e.target.value })}
              onBlur={() => canvas[k] !== v.canvas[k] && save({ canvas })} />
          </Panel>
        ))}
      </Stagger>
      <div className="flex gap-2">
        <Button icon={<Sparkles className="h-4 w-4" />} busy={refine.busy} onClick={async () => { await refine.run(); reload() }}>Refine with local AI</Button>
        <ErrorBox error={refine.error} />
      </div>
      <Panel title="Packages">
        <div className="grid gap-3 md:grid-cols-3">
          {v.offer.map((p, i) => (
            <div key={i} className="rounded-xl border border-line bg-white/[0.02] p-3">
              <input className="input mb-2 !py-1 font-display" value={p.name} onChange={(e) => { const o = [...v.offer]; o[i] = { ...p, name: e.target.value }; save({ offer: o }) }} />
              <input type="number" className="input mb-2 !py-1" value={p.price} onChange={(e) => { const o = [...v.offer]; o[i] = { ...p, price: Number(e.target.value) }; save({ offer: o }) }} />
              <textarea className="input h-20 text-xs" value={p.includes} onChange={(e) => { const o = [...v.offer]; o[i] = { ...p, includes: e.target.value }; save({ offer: o }) }} />
            </div>
          ))}
          <button onClick={() => save({ offer: [...v.offer, { name: 'New package', price: 500, includes: '' }] })}
            className="grid min-h-32 place-items-center rounded-xl border border-dashed border-line text-sm text-faint hover:border-cyan/40 hover:text-cyan"><Plus className="h-5 w-5" /></button>
        </div>
      </Panel>
    </div>
  )
}

function LaunchTab({ v, save }: { v: Venture; save: (b: Partial<Venture>) => Promise<void> }) {
  const toTask = useAction((itemId: number) => api.post(`/api/ventures/${v.id}/checklist/${itemId}/task`))
  const areas = [...new Set(v.checklist.map((c) => c.area))]
  return (
    <Stagger className="grid gap-4 md:grid-cols-2">
      {areas.map((a) => (
        <Panel key={a} title={titleCase(a)}>
          <div className="space-y-2">
            {v.checklist.filter((c) => c.area === a).map((c) => (
              <div key={c.id} className="group flex items-start gap-3 rounded-xl p-2 hover:bg-white/[0.02]">
                <button onClick={() => save({ checklist: v.checklist.map((x) => x.id === c.id ? { ...x, done: !x.done } : x) })}
                  className={clsx('mt-0.5 shrink-0', c.done ? 'text-go' : 'text-faint hover:text-cyan')}>{c.done ? <CheckCircle2 className="h-5 w-5" /> : <Circle className="h-5 w-5" />}</button>
                <div className="min-w-0 flex-1">
                  <div className={clsx('text-sm', c.done ? 'text-mute line-through' : 'text-ink')}>{c.title}</div>
                  <div className="text-xs text-faint">{c.detail}</div>
                  {c.link && <a href={c.link} target="_blank" rel="noreferrer noopener" className="mt-1 inline-flex items-center gap-1 text-[11px] text-cyan hover:underline">Official guide <ExternalLink className="h-3 w-3" /></a>}
                </div>
                {!c.done && <button title="Add as task" onClick={async () => { await toTask.run(c.id); toast('Added to your tasks') }} className="opacity-0 transition-opacity group-hover:opacity-100 text-faint hover:text-cyan"><ListPlus className="h-4 w-4" /></button>}
              </div>
            ))}
          </div>
        </Panel>
      ))}
    </Stagger>
  )
}

function BrandTab({ v, reload }: { v: Venture; reload: () => void }) {
  const names = useAction(() => api.post(`/api/ventures/${v.id}/names`))
  const site = useAction(() => api.post<{ missing_email: boolean }>(`/api/ventures/${v.id}/site`))
  const [nonce, setNonce] = useState(0)
  return (
    <div className="grid gap-5 xl:grid-cols-[420px_1fr]">
      <Panel title="Name & domain" icon={<Globe className="h-4 w-4" />} action={<Button size="sm" busy={names.busy} onClick={async () => { await names.run(); reload() }}>Generate ideas</Button>}>
        {names.busy && <div className="mb-3 text-xs text-cyan">Checking domain registries…</div>}
        {v.names.length ? v.names.map((n) => (
          <div key={n.name} className="flex items-center gap-2 border-b border-line/50 py-2 text-sm last:border-0">
            <span className="flex-1 text-ink">{n.name}</span>
            {Object.entries(n.domains).map(([d, s]) => <Badge key={d} tone={s === 'available' ? 'go' : s === 'taken' ? 'stop' : 'mute'}>{d.replace(/^[^.]+/, '')} {s}</Badge>)}
          </div>
        )) : <Empty title="No names yet">Generate ideas — each is checked live against the .com.au and .com registries.</Empty>}
      </Panel>
      <Panel title="Landing page" icon={<Building2 className="h-4 w-4" />} action={
        <div className="flex gap-2">
          <Button size="sm" variant="primary" busy={site.busy} onClick={async () => { const r = await site.run(); if (r) { if (r.missing_email) toast('Add a contact email in Business details for the buttons to work', 'info'); reload(); setNonce((x) => x + 1) } }}>{v.has_site ? 'Regenerate' : 'Generate site'}</Button>
          {v.has_site && <a href={`/api/ventures/${v.id}/site?download=true`}><Button size="sm" icon={<Download className="h-3.5 w-3.5" />}>index.html</Button></a>}
        </div>}>
        {v.has_site ? (
          <iframe key={nonce} title="site preview" src={`/api/ventures/${v.id}/site`} sandbox="" className="h-[620px] w-full rounded-xl border border-line bg-void" />
        ) : <Empty title="No site yet">Generates a polished one-page site from your plan and packages. Publish free on Netlify, Cloudflare Pages or GitHub Pages.</Empty>}
      </Panel>
    </div>
  )
}

function PricingTab({ v, reload }: { v: Venture; reload: () => void; save: (b: Partial<Venture>) => Promise<void> }) {
  const i = v.pricing.inputs ?? {}
  const [f, setF] = useState({ target_monthly: i.target_monthly ?? 4000, hours_per_week: i.hours_per_week ?? 10, utilisation: i.utilisation ?? 0.6, tax_set_aside: i.tax_set_aside ?? 0.25, monthly_costs: i.monthly_costs ?? 150, gst_registered: i.gst_registered ?? false })
  const calc = useAction(() => api.post(`/api/ventures/${v.id}/pricing`, f))
  const p = v.pricing
  return (
    <div className="grid gap-5 xl:grid-cols-[380px_1fr]">
      <Panel title="Inputs" icon={<Calculator className="h-4 w-4" />}>
        <div className="space-y-3">
          <Field label="Take-home you want per month (AUD)"><input type="number" className="input" value={f.target_monthly} onChange={(e) => setF({ ...f, target_monthly: Number(e.target.value) })} /></Field>
          <Field label="Hours per week you can give it"><input type="number" className="input" value={f.hours_per_week} onChange={(e) => setF({ ...f, hours_per_week: Number(e.target.value) })} /></Field>
          <Field label={`Billable share: ${Math.round(f.utilisation * 100)}%`} hint="The rest goes on sales, admin and learning"><input type="range" min={0.2} max={0.9} step={0.05} value={f.utilisation} onChange={(e) => setF({ ...f, utilisation: Number(e.target.value) })} className="w-full accent-cyan" /></Field>
          <Field label={`Tax set-aside: ${Math.round(f.tax_set_aside * 100)}%`}><input type="range" min={0} max={0.45} step={0.01} value={f.tax_set_aside} onChange={(e) => setF({ ...f, tax_set_aside: Number(e.target.value) })} className="w-full accent-cyan" /></Field>
          <Field label="Monthly costs (insurance, tools…)"><input type="number" className="input" value={f.monthly_costs} onChange={(e) => setF({ ...f, monthly_costs: Number(e.target.value) })} /></Field>
          <label className="flex items-center gap-2 text-sm text-mute"><input type="checkbox" checked={f.gst_registered} onChange={(e) => setF({ ...f, gst_registered: e.target.checked })} />Registered for GST</label>
          <Button variant="primary" busy={calc.busy} onClick={async () => { await calc.run(); reload() }}>Calculate</Button>
          <ErrorBox error={calc.error} />
        </div>
      </Panel>
      {p.hourly_rate_ex_gst && (
        <div className="space-y-5">
          <Stagger className="grid gap-5 md:grid-cols-3">
            <Stat label="Hourly rate (ex GST)" tone="cyan" value={fmtMoney(p.hourly_rate_ex_gst)} sub={p.hourly_rate_inc_gst ? `${fmtMoney(p.hourly_rate_inc_gst)} inc GST` : undefined} />
            <Stat label="Day rate" tone="violet" value={fmtMoney(p.day_rate_ex_gst, true)} sub="7.5 hours" />
            <Stat label="Billable hours / month" tone="go" value={String(p.billable_hours_per_month)} sub={`${fmtMoney(p.gross_revenue_needed_monthly, true)} revenue needed`} />
          </Stagger>
          <Panel title="What this means">
            <div className="space-y-2 text-sm text-mute">
              <div>To take home <span className="text-ink">{fmtMoney(p.inputs.target_monthly, true)}</span> a month from {p.inputs.hours_per_week} hours a week, you need about <span className="text-ink">{fmtMoney(p.annual_revenue, true)}</span> revenue a year.</div>
              {p.gst_required && <div className="text-warn">That's above the $75,000 GST threshold — you'd need to register for GST.</div>}
              {v.offer.map((o) => <div key={o.name}>{o.name} at {fmtMoney(o.price, true)} ≈ <span className="text-ink">{(o.price / p.hourly_rate_ex_gst).toFixed(1)} hours</span> of your time at this rate.</div>)}
              {p.notes?.map((n: string, k: number) => <div key={k} className="text-xs text-faint">• {n}</div>)}
            </div>
          </Panel>
        </div>
      )}
    </div>
  )
}

const STAGES = ['new', 'contacted', 'conversation', 'proposal', 'won', 'lost']

function LeadsTab({ v, reload }: { v: Venture; reload: () => void }) {
  const nav = useNavigate()
  const [form, setForm] = useState({ name: '', company: '', email: '', value: '', next_action: '', next_date: '' })
  const add = useAction(() => api.post(`/api/ventures/${v.id}/leads`, { ...form, value: form.value ? Number(form.value) : null, next_date: form.next_date || null }))
  const move = useAction((id: number, stage: string) => api.patch(`/api/ventures/leads/${id}`, { stage }))
  const outreach = useAction((id: number) => api.post<{ id: number }>(`/api/ventures/leads/${id}/outreach`, {}))
  return (
    <div className="space-y-5">
      <Panel title="Add a lead" icon={<Users className="h-4 w-4" />}>
        <div className="grid gap-2 md:grid-cols-6">
          <input className="input" placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className="input" placeholder="Company" value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} />
          <input className="input" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <input className="input" placeholder="Deal value $" value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} />
          <input className="input" placeholder="Next action" value={form.next_action} onChange={(e) => setForm({ ...form, next_action: e.target.value })} />
          <div className="flex gap-2"><input type="date" className="input" value={form.next_date} onChange={(e) => setForm({ ...form, next_date: e.target.value })} />
            <Button variant="primary" busy={add.busy} disabled={!form.name} onClick={async () => { await add.run(); setForm({ name: '', company: '', email: '', value: '', next_action: '', next_date: '' }); reload() }}>Add</Button></div>
        </div>
        <ErrorBox error={add.error || outreach.error} className="mt-2" />
      </Panel>
      <div className="grid gap-3 overflow-x-auto md:grid-cols-3 xl:grid-cols-6">
        {STAGES.map((s) => (
          <div key={s} className="min-w-48">
            <div className="mb-2 flex justify-between px-1"><span className="label">{titleCase(s)}</span><span className="font-mono text-xs text-faint">{v.leads?.filter((l) => l.stage === s).length}</span></div>
            <div className="space-y-2">
              {v.leads?.filter((l) => l.stage === s).map((l) => (
                <motion.div layout key={l.id} className={clsx('glass rounded-xl p-3', l.overdue && 'border-stop/40')}>
                  <div className="text-sm text-ink">{l.name}</div>
                  <div className="text-xs text-faint">{l.company}{l.value ? ` · ${fmtMoney(l.value, true)}` : ''}</div>
                  {l.next_action && <div className={clsx('mt-1 text-[11px]', l.overdue ? 'text-stop' : 'text-mute')}>{l.next_action}{l.next_date ? ` · ${fmtDate(l.next_date, { day: '2-digit', month: 'short' })}` : ''}</div>}
                  <div className="mt-2 flex flex-wrap gap-1">
                    <select className="rounded-md border border-line bg-transparent px-1 py-0.5 text-[10px] text-mute" value={l.stage} onChange={async (e) => { await move.run(l.id, e.target.value); reload() }}>
                      {STAGES.map((x) => <option key={x} value={x} className="bg-abyss">{x}</option>)}
                    </select>
                    {l.email && <button title="Draft outreach email (not sent)" className="rounded-md border border-line px-1.5 text-[10px] text-cyan hover:border-cyan/50"
                      onClick={async () => { const d = await outreach.run(l.id); if (d) { toast('Draft ready in Email Manager — sending needs your approval'); nav('/email') } }}>
                      <Send className="inline h-3 w-3" /> draft</button>}
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function InvoicesTab({ v, reload }: { v: Venture; reload: () => void }) {
  const [client, setClient] = useState({ client_name: '', client_email: '', client_address: '' })
  const [items, setItems] = useState([{ description: v.offer[0]?.name ?? 'Services', quantity: 1, unit_price: v.offer[0]?.price ?? 0 }])
  const create = useAction(() => api.post<Invoice>(`/api/ventures/${v.id}/invoices`, { ...client, items }))
  const setStatus = useAction((id: number, status: string) => api.patch(`/api/ventures/invoices/${id}`, { status }))
  const subtotal = items.reduce((a, i) => a + i.quantity * i.unit_price, 0)
  const gst = v.business.gst_registered ? subtotal * 0.1 : 0
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
      <Panel title="New invoice" icon={<Receipt className="h-4 w-4" />}>
        <div className="space-y-2">
          <input className="input" placeholder="Client name" value={client.client_name} onChange={(e) => setClient({ ...client, client_name: e.target.value })} />
          <div className="grid grid-cols-2 gap-2">
            <input className="input" placeholder="Client email" value={client.client_email} onChange={(e) => setClient({ ...client, client_email: e.target.value })} />
            <input className="input" placeholder="Client address" value={client.client_address} onChange={(e) => setClient({ ...client, client_address: e.target.value })} />
          </div>
          {items.map((it, k) => (
            <div key={k} className="grid grid-cols-[1fr_70px_110px] gap-2">
              <input className="input !py-1.5 text-sm" value={it.description} onChange={(e) => setItems(items.map((x, j) => j === k ? { ...x, description: e.target.value } : x))} />
              <input type="number" className="input !py-1.5 text-sm" value={it.quantity} onChange={(e) => setItems(items.map((x, j) => j === k ? { ...x, quantity: Number(e.target.value) } : x))} />
              <input type="number" className="input !py-1.5 text-sm" value={it.unit_price} onChange={(e) => setItems(items.map((x, j) => j === k ? { ...x, unit_price: Number(e.target.value) } : x))} />
            </div>
          ))}
          <button className="text-xs text-cyan" onClick={() => setItems([...items, { description: '', quantity: 1, unit_price: 0 }])}>+ line</button>
          <div className="space-y-0.5 pt-2 text-right text-sm text-mute">
            <div>Subtotal {fmtMoney(subtotal)}</div>{v.business.gst_registered && <div>GST {fmtMoney(gst)}</div>}<div className="font-display text-lg text-white">Total {fmtMoney(subtotal + gst)}</div>
          </div>
          <Button variant="primary" busy={create.busy} disabled={!client.client_name} onClick={async () => { const r = await create.run(); if (r) { toast(`${r.number} created`); reload() } }}>Create invoice</Button>
          <ErrorBox error={create.error} />
          {!v.business.abn && <div className="text-xs text-warn">Add your ABN and payment details under Business details before sending invoices.</div>}
        </div>
      </Panel>
      <Panel title="Invoices" icon={<FileText className="h-4 w-4" />}>
        {v.invoices?.length ? v.invoices.map((i) => (
          <div key={i.id} className="flex flex-wrap items-center gap-2 border-b border-line/50 py-2 text-sm last:border-0">
            <span className="font-mono text-xs text-cyan">{i.number}</span><span className="flex-1 truncate text-ink">{i.client_name}</span>
            <span className="tabular-nums text-ink">{fmtMoney(i.total)}</span>
            <Badge tone={i.status === 'paid' ? 'go' : i.overdue ? 'stop' : i.status === 'sent' ? 'warn' : 'mute'}>{i.overdue ? 'overdue' : i.status}</Badge>
            <a href={`/api/ventures/invoices/${i.id}/html`} target="_blank" rel="noreferrer" className="text-xs text-faint hover:text-cyan">open / print</a>
            {i.status === 'draft' && <button className="text-xs text-cyan" onClick={async () => { await setStatus.run(i.id, 'sent'); reload() }}>mark sent</button>}
            {i.status === 'sent' && <button className="text-xs text-go" onClick={async () => { await setStatus.run(i.id, 'paid'); reload(); toast('Payment recorded') }}>mark paid</button>}
          </div>
        )) : <Empty title="No invoices yet" />}
      </Panel>
    </div>
  )
}

function BusinessTab({ v, save }: { v: Venture; save: (b: Partial<Venture>) => Promise<void> }) {
  const [b, setB] = useState<Record<string, any>>(v.business)
  const fields: [string, string][] = [["legal_name", "Trading / legal name"], ["abn", "ABN"], ["email", "Contact email (shown on site & invoices)"],
    ["address", "Business address"], ["payment_name", "Account name"], ["bsb", "BSB"], ["account", "Account number"], ["payid", "PayID"]]
  return (
    <Panel title="Business details" icon={<Building2 className="h-4 w-4" />}>
      <div className="grid gap-3 md:grid-cols-2">
        {fields.map(([k, label]) => <Field key={k} label={label}><input className="input" value={b[k] ?? ''} onChange={(e) => setB({ ...b, [k]: e.target.value })} /></Field>)}
      </div>
      <label className="mt-3 flex items-center gap-2 text-sm text-mute"><input type="checkbox" checked={!!b.gst_registered} onChange={(e) => setB({ ...b, gst_registered: e.target.checked })} />Registered for GST (invoices become Tax Invoices with 10% GST)</label>
      <Button className="mt-4" variant="primary" onClick={async () => { await save({ business: b }); toast('Saved') }}>Save</Button>
      <div className="mt-3 text-xs text-faint">Stored only in your local ATLAS database; used to fill invoices and your site. ATLAS never initiates payments.</div>
    </Panel>
  )
}
