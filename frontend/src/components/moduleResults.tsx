// Verified-result renderers and approval previews for the feature modules.
import { AlertTriangle, CalendarClock, ExternalLink, FileText, MapPin } from 'lucide-react'
import { useEffect, useState } from 'react'
import { fmtDate, fmtMoney, fmtPct } from '../lib/format'
import type { EmailItem, Draft } from '../pages/Email'
import type { JobItem } from '../pages/Career'
import type { Opp } from '../pages/Income'
import { ScoreRing } from '../pages/Overview'
import { registerPreview } from './previews'
import { registerResult } from './results'
import { Badge } from './ui'

// ---------------------------------------------------------------- finance
registerResult('finance_summary', ({ data }) => {
  const s = data as { totals: { income: number; spending: number; net: number; savings_rate: number | null }; categories: { category: string; amount: number; share: number }[]; insights: { title: string; severity: string }[] }
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2 text-center">
        {[['Income', fmtMoney(s.totals.income, true)], ['Spending', fmtMoney(s.totals.spending, true)], ['Net', fmtMoney(s.totals.net, true)], ['Savings', s.totals.savings_rate === null ? '—' : fmtPct(s.totals.savings_rate)]].map(([k, v]) => (
          <div key={k} className="rounded-lg border border-line bg-black/20 p-2"><div className="text-[9px] uppercase tracking-widest text-faint">{k}</div><div className="font-display text-sm text-white">{v}</div></div>
        ))}
      </div>
      <Bars rows={s.categories.slice(0, 6).map((c) => ({ label: c.category, value: c.amount, share: c.share }))} />
      {s.insights.slice(0, 3).map((i, k) => <div key={k} className="flex gap-2 text-xs text-mute"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" />{i.title}</div>)}
    </div>
  )
})

registerResult('finance_statement', ({ data }) => {
  const s = data as { import: { filename: string; reconciled: boolean; reconcile_note: string }; categories: { category: string; amount: number }[]; insights: { title: string }[] }
  const total = s.categories.reduce((a, c) => a + c.amount, 0) || 1
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-xs"><FileText className="h-3.5 w-3.5 text-cyan" /><span className="text-ink">{s.import.filename}</span>
        <Badge tone={s.import.reconciled ? 'go' : 'warn'}>{s.import.reconciled ? 'reconciled' : 'unreconciled'}</Badge></div>
      <Bars rows={s.categories.slice(0, 7).map((c) => ({ label: c.category, value: c.amount, share: c.amount / total }))} />
      {s.insights.slice(0, 3).map((i, k) => <div key={k} className="text-xs text-mute">• {i.title}</div>)}
    </div>
  )
})

registerResult('finance_month', ({ data }) => {
  const r = data as { label: string; categories: { category: string; amount: number }[] }
  const total = r.categories.reduce((a, c) => a + c.amount, 0) || 1
  return <Bars rows={r.categories.slice(0, 8).map((c) => ({ label: c.category, value: c.amount, share: c.amount / total }))} />
})

registerResult('transactions', ({ data }) => (
  <div className="max-h-64 space-y-1 overflow-y-auto">
    {(data as { id: number; date: string; merchant: string; amount: number; category: string }[]).slice(0, 25).map((t) => (
      <div key={t.id} className="flex items-center gap-3 text-xs">
        <span className="w-14 font-mono text-faint">{fmtDate(t.date, { day: '2-digit', month: 'short' })}</span>
        <span className="flex-1 truncate text-ink">{t.merchant}</span><Badge tone="mute">{t.category}</Badge>
        <span className="w-20 text-right font-mono text-mute">{fmtMoney(t.amount)}</span>
      </div>
    ))}
  </div>
))

registerResult('finance_recurring', ({ data }) => {
  const d = data as { subscriptions: { merchant: string; average: number; cadence: string }[]; upcoming_bills: { merchant: string; date: string; amount: number }[] }
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div><div className="label mb-1">Subscriptions</div>{d.subscriptions.map((s, i) => <div key={i} className="flex justify-between text-xs"><span className="text-ink">{s.merchant}</span><span className="text-mute">{fmtMoney(s.average)} · {s.cadence}</span></div>)}</div>
      <div><div className="label mb-1">Next 30 days</div>{d.upcoming_bills.slice(0, 8).map((b, i) => <div key={i} className="flex justify-between text-xs"><span className="text-ink">{fmtDate(b.date, { day: '2-digit', month: 'short' })} · {b.merchant}</span><span className="text-mute">{fmtMoney(b.amount)}</span></div>)}</div>
    </div>
  )
})

function Bars({ rows }: { rows: { label: string; value: number; share: number }[] }) {
  return (
    <div className="space-y-1.5">
      {rows.map((r) => (
        <div key={r.label} title={`${r.label}: ${fmtMoney(r.value)}`}>
          <div className="flex justify-between text-[11px]"><span className="text-ink">{r.label}</span><span className="text-mute">{fmtMoney(r.value, true)}</span></div>
          <div className="mt-0.5 h-1.5 rounded-full bg-white/5"><div className="h-full rounded-full bg-[#0891b2]" style={{ width: `${Math.max(2, r.share * 100)}%` }} /></div>
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- career
function JobRow({ j }: { j: JobItem }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-white/[0.02] p-2.5">
      <ScoreRing score={j.analysis?.score ?? 0} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm text-ink">{j.title}</div>
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-faint"><span>{j.company}</span><MapPin className="h-3 w-3" />{j.location}{j.salary_text && <Badge tone="go">{j.salary_text}</Badge>}</div>
        {j.analysis?.concerns[0] && <div className="truncate text-[11px] text-warn">{j.analysis.concerns[0]}</div>}
      </div>
      {j.url && <a href={j.url} target="_blank" rel="noreferrer noopener" className="text-faint hover:text-cyan"><ExternalLink className="h-3.5 w-3.5" /></a>}
      <span className="font-mono text-[10px] text-faint">#{j.id}</span>
    </div>
  )
}
registerResult('jobs', ({ data }) => (
  <div className="space-y-2">
    {((data as { results: JobItem[] }).results ?? []).map((j) => <JobRow key={j.id} j={j} />)}
    <div className="text-[11px] text-faint">Say “tailor my resume for job #ID” to prepare an application.</div>
  </div>
))
registerResult('jobs_detail', ({ data }) => {
  const j = (data as JobItem[])[0]
  return (
    <div className="space-y-2"><JobRow j={j} />
      {j.analysis && <div className="text-xs text-mute">{j.analysis.explanation}</div>}
      <div className="flex flex-wrap gap-1">{j.analysis?.matching_skills.map((s) => <Badge key={s} tone="go">{s}</Badge>)}{j.analysis?.missing_skills.map((s) => <Badge key={s} tone="warn">{s}</Badge>)}</div>
    </div>
  )
})
registerResult('document', ({ data }) => {
  const d = data as { id: number; title: string; content: string; changes: { what: string }[] }
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between"><span className="text-sm text-ink">{d.title}</span>
        <a href={`/api/career/documents/${d.id}/download?format=docx`} className="text-xs text-cyan hover:underline">Download DOCX</a></div>
      {d.changes?.length > 0 && <div className="text-[11px] text-faint">{d.changes.slice(0, 4).map((c) => c.what).join(' · ')}</div>}
      <pre className="max-h-64 overflow-y-auto whitespace-pre-wrap rounded-lg bg-black/30 p-3 text-[11px] text-mute">{d.content}</pre>
    </div>
  )
})
registerResult('applications', ({ data }) => (
  <div className="space-y-1">{(data as { job_id: number; status: string; follow_up_due: boolean; job: JobItem }[]).map((a) => (
    <div key={a.job_id} className="flex items-center gap-2 text-xs"><span className="flex-1 truncate text-ink">{a.job.title} · {a.job.company}</span><Badge tone="violet">{a.status}</Badge>{a.follow_up_due && <Badge tone="warn">follow up</Badge>}</div>))}</div>
))

// ---------------------------------------------------------------- email
function EmailRow({ e }: { e: EmailItem }) {
  return (
    <div className="flex items-center gap-2 rounded-lg border border-line bg-white/[0.02] px-3 py-2 text-xs">
      {e.urgent && <span className="h-1.5 w-1.5 rounded-full bg-stop" />}
      <div className="min-w-0 flex-1"><div className="truncate text-ink">{e.subject}</div><div className="truncate text-faint">{e.from_name} · {e.category_label}</div></div>
      {e.needs_reply && <Badge tone="warn">reply</Badge>}
      {e.deadline && <Badge tone="stop">{fmtDate(e.deadline, { day: '2-digit', month: 'short' })}</Badge>}
      <span className="font-mono text-[10px] text-faint">#{e.id}</span>
    </div>
  )
}
registerResult('email_briefing', ({ data }) => {
  const b = data as { important: EmailItem[]; awaiting_reply: EmailItem[]; deadlines: EmailItem[] }
  return (
    <div className="space-y-3">
      {b.important.length > 0 && <div className="space-y-1"><div className="label">Important</div>{b.important.slice(0, 6).map((e) => <EmailRow key={e.id} e={e} />)}</div>}
      {b.awaiting_reply.length > 0 && <div className="space-y-1"><div className="label">Awaiting your reply</div>{b.awaiting_reply.slice(0, 5).map((e) => <EmailRow key={e.id} e={e} />)}</div>}
      <div className="text-[11px] text-faint">Say “draft a reply to email #ID” — drafts are never sent without approval.</div>
    </div>
  )
})
registerResult('emails', ({ data }) => <div className="space-y-1">{(data as EmailItem[]).map((e) => <EmailRow key={e.id} e={e} />)}</div>)
registerResult('email', ({ data }) => <EmailRow e={data as EmailItem} />)
registerResult('email_draft', ({ data }) => {
  const { draft, email } = data as { draft: Draft; email: EmailItem & { body: string } }
  return (
    <div className="grid gap-2 md:grid-cols-2">
      <div><div className="label mb-1">Original</div><pre className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded-lg bg-black/30 p-2 text-[11px] text-mute">{email.body}</pre></div>
      <div><div className="label mb-1">Draft #{draft.id}</div><pre className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded-lg border border-cyan/20 bg-cyan/[0.04] p-2 text-[11px] text-ink">{draft.body}</pre></div>
      {draft.checks.issues?.length > 0 && <div className="text-[11px] text-warn md:col-span-2">⚠ {draft.checks.issues.join(' ')}</div>}
    </div>
  )
})

// ---------------------------------------------------------------- calendar
registerResult('events', ({ data }) => (
  <div className="space-y-1">{(data as { id: string; date: string; start_time: string | null; end_time: string | null; title: string }[]).map((e) => (
    <div key={e.id} className="flex gap-3 text-xs"><CalendarClock className="h-3.5 w-3.5 text-violet" /><span className="w-28 font-mono text-mute">{fmtDate(e.date, { weekday: 'short', day: 'numeric' })} {e.start_time ?? 'all day'}</span><span className="text-ink">{e.title}</span></div>))}</div>
))

// ---------------------------------------------------------------- income
function OppRow({ o }: { o: Opp }) {
  const e = o.evaluation
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-white/[0.02] p-2.5">
      <ScoreRing score={o.score ?? 0} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm text-ink">{o.title}</div>
        <div className="text-[11px] text-faint">{o.budget_aud_min ? fmtMoney(o.budget_aud_min, true) : '—'}{o.budget_type === 'hourly' ? '/h' : ''} · ~{e.estimated_hours?.mid}h · {e.effective_hourly_aud ? `${fmtMoney(e.effective_hourly_aud, true)}/h` : ''} · {o.bids ?? '?'} bids</div>
      </div>
      <Badge tone={e.recommendation === 'pursue' ? 'go' : e.recommendation === 'consider' ? 'warn' : 'stop'}>{e.recommendation}</Badge>
    </div>
  )
}
registerResult('opportunities', ({ data }) => <div className="space-y-2">{((data as { results: Opp[] }).results ?? []).map((o) => <OppRow key={o.id} o={o} />)}</div>)
registerResult('opportunities_detail', ({ data }) => <OppRow o={(data as Opp[])[0]} />)
registerResult('opportunities_compare', ({ data }) => <div className="space-y-2">{(data as Opp[]).map((o) => <OppRow key={o.id} o={o} />)}</div>)
registerResult('ideas', ({ data }) => (
  <div className="space-y-2">{(data as { ideas: Opp[] }).ideas.map((o) => (
    <div key={o.id} className="flex items-center gap-3 rounded-xl border border-line bg-white/[0.02] p-2.5">
      <ScoreRing score={o.score ?? 0} />
      <div className="min-w-0 flex-1"><div className="truncate text-sm text-ink">{o.title}</div>
        <div className="text-[11px] text-faint">{fmtMoney(o.evaluation.monthly_revenue_estimate_aud.conservative, true)}–{fmtMoney(o.evaluation.monthly_revenue_estimate_aud.optimistic, true)}/month est. · {o.evaluation.demand_signal?.active_projects ?? '?'} live projects</div></div>
    </div>))}</div>
))

// ---------------------------------------------------------------- approval previews
registerPreview('send_email', ({ approval, editing, onChange, args }) => {
  const p = approval.preview as { draft?: Draft; original?: EmailItem & { body: string }; error?: string }
  const [body, setBody] = useState(p.draft?.body ?? '')
  useEffect(() => { setBody(p.draft?.body ?? '') }, [p.draft?.body])
  if (!p.draft) return <div className="text-sm text-stop">{p.error ?? 'Draft not found'}</div>
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <div><div className="label mb-1">Replying to</div>
        <div className="rounded-xl border border-line bg-black/20 p-3 text-xs"><div className="mb-1 text-faint">{p.original?.from_name} · {p.original?.subject}</div>
          <div className="max-h-56 overflow-y-auto whitespace-pre-wrap text-mute">{p.original?.body}</div></div></div>
      <div><div className="label mb-1">Will be sent to {p.draft.to}</div>
        <div className="rounded-xl border border-stop/30 bg-stop/[0.04] p-3 text-xs"><div className="mb-1 text-faint">{p.draft.subject}</div>
          {editing ? <div className="text-warn">Edit the draft in the Email Manager, then approve — the saved draft is what gets sent.</div> : null}
          <div className="max-h-56 overflow-y-auto whitespace-pre-wrap text-ink">{body}</div></div>
        {p.draft.checks?.issues?.length > 0 && <div className="mt-2 text-[11px] text-warn">⚠ {p.draft.checks.issues.join(' ')}</div>}
        {editing && <button className="mt-1 text-[11px] text-cyan" onClick={() => onChange(args)}>Keep these arguments</button>}
      </div>
    </div>
  )
})

registerPreview('submit_application', ({ approval }) => {
  const j = (approval.preview as { job?: JobItem }).job
  return j ? <div className="rounded-xl border border-line bg-black/20 p-3 text-sm"><div className="text-ink">{j.title}</div><div className="text-xs text-mute">{j.company} · {j.location}</div>
    <div className="mt-2 text-xs text-faint">Approving records that you submitted this application yourself and schedules a follow-up in 7 days.</div></div> : null
})

registerPreview('create_calendar_event', ({ approval }) => {
  const p = approval.preview as { event: { title: string; date: string; start_time: string | null; duration_minutes: number; location: string }; clashes: { title: string; start_time: string }[] }
  return (
    <div className="rounded-xl border border-line bg-black/20 p-3 text-sm">
      <div className="text-ink">{p.event.title}</div>
      <div className="text-xs text-mute">{fmtDate(p.event.date, { weekday: 'long', day: 'numeric', month: 'long' })} · {p.event.start_time ? `${p.event.start_time} for ${p.event.duration_minutes} min` : 'all day'}{p.event.location ? ` · ${p.event.location}` : ''}</div>
      {p.clashes?.length > 0 && <div className="mt-2 text-xs text-warn">⚠ Clashes with: {p.clashes.map((c) => `${c.start_time} ${c.title}`).join(', ')}</div>}
    </div>
  )
})
