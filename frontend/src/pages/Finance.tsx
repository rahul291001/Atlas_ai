import clsx from 'clsx'
import { motion } from 'motion/react'
import {
  AlertTriangle, ArrowDownRight, ArrowUpRight, BadgeCheck, CalendarClock, FileText, Lightbulb, PiggyBank, Repeat,
  Search, Sparkles, Trash2, TrendingUp, Wallet,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Dropzone } from '../components/Dropzone'
import { CountUp, Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, PageHeader, Panel, Stat, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api, qs } from '../lib/api'
import { AXIS, GRID, SERIES, TEXT, tooltipStyle } from '../lib/chart'
import { useAction, useApi } from '../lib/hooks'
import { fmtDate, fmtMoney, fmtPct } from '../lib/format'
import type { Status } from '../lib/types'

export interface FinanceSummary {
  empty: boolean
  range: { from: string; to: string }
  totals: { income: number; spending: number; other_in: number; net: number; transfers_out: number; savings_rate: number | null }
  averages: { income: number; spending: number; months: number }
  series: { month: string; label: string; income: number; spending: number; other_in: number; net: number; complete: boolean; categories: Record<string, number> }[]
  categories: { category: string; amount: number; share: number }[]
  recurring: Recurring[]
  subscriptions: Recurring[]
  upcoming_bills: { merchant: string; category: string; date: string; amount: number; cadence: string }[]
  unusual: { id: number; date: string; merchant: string; amount: number; category: string; reason: string }[]
  changes: { category: string; from: number; to: number; change: number; from_month: string; to_month: string }[]
  forecast: { next_30_days_bills: number; avg_monthly_spending: number; avg_monthly_income: number; estimated_variable_spending: number; basis: string }
  coverage: { accounts: { account: string; kind: string; from: string; to: string; latest_balance: number | null; balance_as_of: string; all_reconciled: boolean }[] }
  insights: { kind: string; severity: 'high' | 'medium' | 'low'; title: string; detail: string; monthly_saving: number }[]
  uncategorised: number
}
interface Recurring { merchant: string; category: string; cadence: string; average: number; last_date: string; next_expected: string | null; direction: string; monthly_equivalent: number; confirmed?: boolean; occurrences: number }
interface Txn { id: number; date: string; description: string; merchant: string; amount: number; category: string; category_source: string; is_transfer: boolean }
interface Import { id: number; filename: string; account: string; period_start: string; period_end: string; txn_count: number; duplicates_skipped: number; reconciled: boolean; reconcile_note: string; imported_at: string }

export function FinancePage() {
  const [tab, setTab] = useState<'overview' | 'budgets' | 'transactions' | 'report' | 'imports'>('overview')
  const { data: s, reload } = useApi<FinanceSummary>('/api/finance/summary')
  const { data: imports } = useApi<Import[]>('/api/finance/imports')
  const [uploading, setUploading] = useState(false)

  const upload = async (f: File) => {
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', f)
      const r = await api.upload<{ added: number; reconciled: boolean; account: string; note: string }>('/api/finance/import', fd)
      toast(`${r.account}: ${r.added} transactions imported${r.reconciled ? ' · reconciled ✓' : ' · NOT reconciled'}`, r.reconciled ? 'ok' : 'error')
      reload()
    } catch (e) {
      toast((e as Error).message, 'error')
    } finally {
      setUploading(false)
    }
  }

  return (
    <Page>
      <PageHeader eyebrow="Module C · Finance" title={<>Money, <span className="text-gradient">decoded</span></>}
        subtitle="Statements are parsed locally and reconciled to the cent against the bank's own totals. ATLAS never moves money."
        actions={<Tabs id="fin" value={tab} onChange={setTab} tabs={[
          { value: 'overview', label: 'Overview' }, { value: 'budgets', label: 'Budgets' }, { value: 'transactions', label: 'Transactions' },
          { value: 'report', label: 'Monthly report' }, { value: 'imports', label: 'Statements', count: imports?.length },
        ]} />} />

      {s?.empty !== false && tab !== 'imports' ? (
        <Panel>
          <div className="mx-auto max-w-xl py-6">
            <Empty icon={<Wallet className="h-5 w-5" />} title="No statements yet">
              Drop a CommBank PDF statement (transaction account or credit card) or a CSV export. Everything stays on this computer.
            </Empty>
            <Dropzone accept=".pdf,.csv" multiple busy={uploading} onFile={upload} title="Drop statements here or click to choose" hint="PDF or CSV · max 15 MB" />
          </div>
        </Panel>
      ) : tab === 'overview' && s ? <Overview s={s} /> : tab === 'budgets' ? <Budgets /> : tab === 'transactions' ? <Transactions />
        : tab === 'report' && s ? <Report s={s} /> : (
          <Imports imports={imports ?? []} uploading={uploading} upload={upload} />
        )}
    </Page>
  )
}

function Overview({ s }: { s: FinanceSummary }) {
  const t = s.totals
  return (
    <Stagger className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-12">
      <div className="xl:col-span-3"><Stat label="Income" tone="cyan" icon={<ArrowUpRight className="h-4 w-4" />}
        value={<CountUp value={t.income} format={(n) => fmtMoney(n, true)} />} sub={`${fmtDate(s.range.from)} – ${fmtDate(s.range.to)}`} /></div>
      <div className="xl:col-span-3"><Stat label="Spending" tone="violet" icon={<ArrowDownRight className="h-4 w-4" />}
        value={<CountUp value={t.spending} format={(n) => fmtMoney(n, true)} />} sub={`avg ${fmtMoney(s.averages.spending, true)}/month`} /></div>
      <div className="xl:col-span-3"><Stat label="Net cash flow" tone={t.net >= 0 ? 'go' : 'stop'} icon={<TrendingUp className="h-4 w-4" />}
        value={<CountUp value={t.net} format={(n) => fmtMoney(n, true)} />} sub={t.other_in ? `incl. ${fmtMoney(t.other_in, true)} other money in (not income)` : 'income − spending'} /></div>
      <div className="xl:col-span-3"><Stat label="Savings rate" tone="warn" icon={<PiggyBank className="h-4 w-4" />}
        value={t.savings_rate === null ? '—' : <CountUp value={t.savings_rate * 100} format={(n) => `${n.toFixed(0)}%`} />} sub="(income − spending) ÷ income" /></div>

      <Panel className="xl:col-span-8" title="Monthly cash flow" icon={<TrendingUp className="h-4 w-4" />}
        action={s.series.some((m) => !m.complete) ? <span className="text-[11px] text-faint">* partial month — not every account covers it</span> : undefined}>
        <div className="h-72">
          <ResponsiveContainer>
            <BarChart data={s.series.map((m) => ({ ...m, label: m.complete ? m.label : `${m.label}*` }))} barGap={2} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="label" stroke={AXIS} tick={{ fill: TEXT, fontSize: 11 }} tickLine={false} axisLine={false} />
              <YAxis stroke={AXIS} tick={{ fill: TEXT, fontSize: 11 }} tickLine={false} axisLine={false} tickFormatter={(v) => `$${Math.round(v / 1000)}k`} width={44} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmtMoney(Number(v))} />
              <Legend wrapperStyle={{ fontSize: 12, color: TEXT }} iconType="circle" />
              <Bar dataKey="income" name="Income" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={22} />
              <Bar dataKey="spending" name="Spending" fill={SERIES[1]} radius={[4, 4, 0, 0]} maxBarSize={22} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Panel>

      <Panel className="xl:col-span-4" title="Where your money goes" icon={<Wallet className="h-4 w-4" />}>
        <div className="space-y-2.5">
          {s.categories.slice(0, 9).map((c, i) => (
            <div key={c.category} className="group" title={`${c.category}: ${fmtMoney(c.amount)} (${fmtPct(c.share, 1)})`}>
              <div className="mb-1 flex justify-between text-xs"><span className="text-ink">{c.category}</span><span className="tabular-nums text-mute">{fmtMoney(c.amount, true)} · {fmtPct(c.share)}</span></div>
              <div className="h-2 overflow-hidden rounded-full bg-white/5">
                <motion.div className="h-full rounded-full bg-[#0891b2] group-hover:brightness-125" initial={{ width: 0 }}
                  animate={{ width: `${Math.max(2, c.share * 100)}%` }} transition={{ duration: 1, delay: i * 0.05, ease: [0.16, 1, 0.3, 1] }} />
              </div>
            </div>
          ))}
        </div>
        {s.uncategorised > 0 && <div className="mt-3 text-xs text-warn">{s.uncategorised} transaction(s) uncategorised — fix them in Transactions.</div>}
      </Panel>

      <Panel className="xl:col-span-7" title="Recommendations" icon={<Lightbulb className="h-4 w-4" />}>
        {s.insights.length ? (
          <div className="space-y-3">
            {s.insights.map((i, k) => (
              <motion.div key={k} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: k * 0.07 }}
                className={clsx('rounded-xl border p-3', i.severity === 'high' ? 'border-stop/30 bg-stop/[0.06]' : i.severity === 'medium' ? 'border-warn/30 bg-warn/[0.05]' : 'border-line bg-white/[0.02]')}>
                <div className="flex items-start justify-between gap-3">
                  <div className="text-sm font-medium text-ink">{i.title}</div>
                  {i.monthly_saving >= 1 && <Badge tone="go">save ~{fmtMoney(i.monthly_saving, true)}/mo</Badge>}
                </div>
                <div className="mt-1 text-xs leading-relaxed text-mute">{i.detail}</div>
              </motion.div>
            ))}
          </div>
        ) : <Empty title="Nothing to flag" />}
      </Panel>

      <Panel className="xl:col-span-5" title="Upcoming bills · next 30 days" icon={<CalendarClock className="h-4 w-4" />}>
        <div className="mb-3 flex items-baseline justify-between">
          <span className="text-xs text-mute">Forecast from recurring payments</span>
          <span className="font-display text-xl text-white">{fmtMoney(s.forecast.next_30_days_bills)}</span>
        </div>
        {s.upcoming_bills.length ? (
          <div className="space-y-1.5">
            {s.upcoming_bills.slice(0, 8).map((b, i) => (
              <div key={i} className="flex items-center gap-3 text-sm">
                <span className="w-20 font-mono text-xs text-cyan">{fmtDate(b.date, { day: '2-digit', month: 'short' })}</span>
                <span className="flex-1 truncate text-ink">{b.merchant}</span>
                <Badge tone="mute">{b.cadence}</Badge>
                <span className="w-20 text-right tabular-nums text-mute">{fmtMoney(b.amount)}</span>
              </div>
            ))}
          </div>
        ) : <Empty title="No recurring bills detected yet">More months of statements make detection more reliable.</Empty>}
        <div className="mt-3 border-t border-line pt-3 text-xs text-faint">Average monthly spending {fmtMoney(s.forecast.avg_monthly_spending, true)} · {s.forecast.basis}</div>
      </Panel>

      <Panel className="xl:col-span-6" title="Subscriptions & recurring" icon={<Repeat className="h-4 w-4" />}>
        <div className="space-y-1.5">
          {[...s.subscriptions, ...s.recurring.filter((r) => !r.monthly_equivalent || !s.subscriptions.some((x) => x.merchant === r.merchant))].slice(0, 10).map((r, i) => (
            <div key={i} className="flex items-center gap-3 text-sm">
              <span className="flex-1 truncate text-ink">{r.merchant}</span>
              <Badge tone={r.direction === 'in' ? 'go' : r.cadence === 'unconfirmed' ? 'warn' : 'violet'}>{r.direction === 'in' ? 'income · ' : ''}{r.cadence}</Badge>
              <span className="w-24 text-right tabular-nums text-mute">{fmtMoney(r.average)}</span>
            </div>
          ))}
          {!s.subscriptions.length && !s.recurring.length && <Empty title="None detected" />}
        </div>
      </Panel>

      <Panel className="xl:col-span-6" title="Unusual spending" icon={<AlertTriangle className="h-4 w-4" />}>
        {s.unusual.length ? (
          <div className="space-y-2">
            {s.unusual.slice(0, 6).map((u) => (
              <div key={u.id} className="flex items-start gap-3 text-sm">
                <span className="w-16 shrink-0 font-mono text-xs text-mute">{fmtDate(u.date, { day: '2-digit', month: 'short' })}</span>
                <div className="min-w-0 flex-1"><div className="truncate text-ink">{u.merchant}</div><div className="text-xs text-faint">{u.reason}</div></div>
                <span className="tabular-nums text-stop">{fmtMoney(u.amount)}</span>
              </div>
            ))}
          </div>
        ) : <Empty title="Nothing unusual" />}
      </Panel>

      {s.changes.length > 0 && (
        <Panel className="xl:col-span-12" title={`Biggest changes · ${s.changes[0].from_month} → ${s.changes[0].to_month}`} icon={<TrendingUp className="h-4 w-4" />}>
          <div className="grid gap-3 md:grid-cols-4">
            {s.changes.slice(0, 8).map((c) => (
              <div key={c.category} className="rounded-xl border border-line bg-white/[0.02] p-3">
                <div className="text-xs text-mute">{c.category}</div>
                <div className={clsx('font-display text-lg', c.change > 0 ? 'text-stop' : 'text-go')}>{c.change > 0 ? '+' : ''}{fmtMoney(c.change, true)}</div>
                <div className="text-[11px] text-faint">{fmtMoney(c.from, true)} → {fmtMoney(c.to, true)}</div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <Panel className="xl:col-span-12" title="Accounts covered" icon={<BadgeCheck className="h-4 w-4" />}>
        <div className="grid gap-3 md:grid-cols-3">
          {s.coverage.accounts.map((a) => (
            <div key={a.account} className="rounded-xl border border-line bg-white/[0.02] p-3 text-sm">
              <div className="flex items-center justify-between"><span className="text-ink">{a.account}</span>
                {a.all_reconciled ? <Badge tone="go"><BadgeCheck className="h-3 w-3" />reconciled</Badge> : <Badge tone="stop">check</Badge>}</div>
              <div className="mt-1 text-xs text-mute">{fmtDate(a.from)} – {fmtDate(a.to)}</div>
              {a.latest_balance !== null && <div className="mt-1 text-xs text-faint">Balance {fmtMoney(a.latest_balance)} as of {fmtDate(a.balance_as_of)}</div>}
            </div>
          ))}
        </div>
        <div className="mt-3 text-xs text-faint">Transfers between your own accounts ({fmtMoney(s.totals.transfers_out, true)} out) are excluded from income and spending. Import every account you use for a complete picture.</div>
      </Panel>
    </Stagger>
  )
}

function Transactions() {
  const [q, setQ] = useState('')
  const [category, setCategory] = useState('')
  const [hideTransfers, setHideTransfers] = useState(false)
  const [offset, setOffset] = useState(0)
  const { data } = useApi<{ total: number; items: Txn[] }>(`/api/finance/transactions${qs({ q, category, include_transfers: !hideTransfers, limit: 100, offset })}`)
  const { data: cats } = useApi<string[]>('/api/finance/categories')
  const { data: status } = useApi<Status>('/api/status')
  const recat = useAction((id: number, c: string) => api.patch<{ updated: number }>(`/api/finance/transactions/${id}`, { category: c, apply_to_merchant: true }))
  const ai = useAction(() => api.post<{ updated: number; merchants: number }>('/api/finance/ai-categorise'))
  const llmOk = !!status?.llm.available && !!status?.llm.model_available

  return (
    <Panel padded={false}>
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-4">
        <div className="relative min-w-60 flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
          <input className="input pl-9" placeholder="Search merchant or description…" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0) }} />
        </div>
        <select className="input w-52" value={category} onChange={(e) => { setCategory(e.target.value); setOffset(0) }}>
          <option value="">All categories</option>
          {cats?.map((c) => <option key={c}>{c}</option>)}
        </select>
        <label className="flex items-center gap-2 text-xs text-mute"><input type="checkbox" checked={hideTransfers} onChange={(e) => setHideTransfers(e.target.checked)} />Hide transfers</label>
        <Button size="sm" variant="primary" icon={<Sparkles className="h-3.5 w-3.5" />} busy={ai.busy} disabled={!llmOk}
          title={llmOk ? 'Ask the local model to categorise uncategorised merchants' : 'Local AI offline'}
          onClick={async () => { const r = await ai.run(); if (r) toast(`AI categorised ${r.updated} transaction(s)`) }}>AI categorise</Button>
      </div>
      <ErrorBox error={recat.error || ai.error} className="m-4" />
      <div className="max-h-[62vh] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-abyss/95 text-left backdrop-blur"><tr className="text-[10px] uppercase tracking-widest text-faint">
            <th className="px-4 py-2.5">Date</th><th className="px-2">Merchant</th><th className="px-2">Category</th><th className="px-4 text-right">Amount</th></tr></thead>
          <tbody>
            {data?.items.map((t) => (
              <tr key={t.id} className="border-t border-line/50 hover:bg-white/[0.02]">
                <td className="whitespace-nowrap px-4 py-2 font-mono text-xs text-mute">{fmtDate(t.date)}</td>
                <td className="max-w-md px-2"><div className="truncate text-ink">{t.merchant}</div><div className="truncate text-[11px] text-faint">{t.description}</div></td>
                <td className="px-2">
                  <select value={t.category} onChange={async (e) => { const r = await recat.run(t.id, e.target.value); if (r) toast(`Learned: ${t.merchant} → ${e.target.value} (${r.updated} updated)`) }}
                    className={clsx('rounded-lg border bg-transparent px-2 py-1 text-xs outline-none', t.category === 'Uncategorised' ? 'border-warn/40 text-warn' : 'border-line text-ink')}>
                    {cats?.map((c) => <option key={c} className="bg-abyss">{c}</option>)}
                  </select>
                  {t.category_source === 'user' && <span className="ml-1 text-[10px] text-violet">you</span>}
                  {t.category_source === 'llm' && <span className="ml-1 text-[10px] text-cyan">AI</span>}
                </td>
                <td className={clsx('whitespace-nowrap px-4 text-right font-mono tabular-nums', t.amount >= 0 ? 'text-go' : 'text-ink', t.is_transfer && 'opacity-50')}>{fmtMoney(t.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data?.items.length && <Empty title="No transactions match" />}
      </div>
      <div className="flex items-center justify-between border-t border-line px-4 py-3 text-xs text-mute">
        <span>{data?.total ?? 0} transactions · changing a category teaches ATLAS that merchant</span>
        <div className="flex gap-2">
          <Button size="sm" variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 100))}>Previous</Button>
          <Button size="sm" variant="ghost" disabled={(data?.total ?? 0) <= offset + 100} onClick={() => setOffset(offset + 100)}>Next</Button>
        </div>
      </div>
    </Panel>
  )
}

interface MonthReport { available: boolean; label: string; income: number; other_in: number; spending: number; net: number; savings_rate: number | null; previous: { label: string; income: number; spending: number; net: number } | null; categories: { category: string; amount: number }[]; top_transactions: { id: number; date: string; merchant: string; amount: number; category: string }[]; top_merchants: { merchant: string; amount: number }[]; transaction_count: number }

function Report({ s }: { s: FinanceSummary }) {
  const months = useMemo(() => [...s.series].reverse(), [s.series])
  const [month, setMonth] = useState(months[0]?.month ?? '')
  const { data: r } = useApi<MonthReport>(month ? `/api/finance/report/${month}` : null)
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        {months.map((m) => (
          <button key={m.month} onClick={() => setMonth(m.month)}
            className={clsx('rounded-full border px-3 py-1 text-xs transition-colors', m.month === month ? 'border-cyan/50 bg-cyan/15 text-white' : 'border-line text-mute hover:text-ink')}>{m.label}</button>
        ))}
      </div>
      {r?.available && (
        <Stagger className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
          <Stat label="Income" tone="cyan" value={fmtMoney(r.income, true)} sub={r.previous ? `prev ${fmtMoney(r.previous.income, true)}` : undefined} />
          <Stat label="Spending" tone="violet" value={fmtMoney(r.spending, true)} sub={r.previous ? `prev ${fmtMoney(r.previous.spending, true)}` : undefined} />
          <Stat label="Net" tone={r.net >= 0 ? 'go' : 'stop'} value={fmtMoney(r.net, true)} sub={`${r.transaction_count} transactions`} />
          <Stat label="Savings rate" tone="warn" value={r.savings_rate === null ? '—' : fmtPct(r.savings_rate)} />
          <Panel className="md:col-span-2" title={`Categories · ${r.label}`}>
            <div className="h-72">
              <ResponsiveContainer>
                <BarChart data={r.categories.slice(0, 10)} layout="vertical" margin={{ left: 10, right: 16 }}>
                  <CartesianGrid stroke={GRID} horizontal={false} />
                  <XAxis type="number" stroke={AXIS} tick={{ fill: TEXT, fontSize: 11 }} tickFormatter={(v) => `$${v}`} axisLine={false} tickLine={false} />
                  <YAxis type="category" dataKey="category" width={130} stroke={AXIS} tick={{ fill: TEXT, fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip {...tooltipStyle} formatter={(v) => fmtMoney(Number(v))} />
                  <Bar dataKey="amount" name="Spent" radius={[0, 4, 4, 0]} maxBarSize={16}>
                    {r.categories.slice(0, 10).map((_, i) => <Cell key={i} fill={SERIES[0]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Panel>
          <Panel className="md:col-span-2" title="Largest payments" icon={<FileText className="h-4 w-4" />}>
            <div className="space-y-1.5">
              {r.top_transactions.map((t) => (
                <div key={t.id} className="flex items-center gap-3 text-sm">
                  <span className="w-16 font-mono text-xs text-mute">{fmtDate(t.date, { day: '2-digit', month: 'short' })}</span>
                  <span className="flex-1 truncate text-ink">{t.merchant}</span><Badge tone="mute">{t.category}</Badge>
                  <span className="w-24 text-right tabular-nums text-mute">{fmtMoney(t.amount)}</span>
                </div>
              ))}
            </div>
          </Panel>
        </Stagger>
      )}
    </div>
  )
}

function Imports({ imports, uploading, upload }: { imports: Import[]; uploading: boolean; upload: (f: File) => Promise<void> }) {
  const del = useAction((id: number) => api.del(`/api/finance/imports/${id}`))
  return (
    <div className="grid gap-5 xl:grid-cols-3">
      <Panel title="Import a statement"><Dropzone accept=".pdf,.csv" multiple busy={uploading} onFile={upload} title="Drop PDF or CSV statements" hint="CommBank PDFs are reconciled against their printed totals" /></Panel>
      <Panel className="xl:col-span-2" title="Imported statements">
        {imports.length ? (
          <div className="space-y-2">
            {imports.map((i) => (
              <div key={i.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-white/[0.02] p-3 text-sm">
                <FileText className="h-4 w-4 text-cyan" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-ink">{i.account}</div>
                  <div className="text-xs text-faint">{i.filename} · {fmtDate(i.period_start)} – {fmtDate(i.period_end)} · {i.txn_count} txns{i.duplicates_skipped ? ` · ${i.duplicates_skipped} duplicates skipped` : ''}</div>
                  <div className={clsx('text-xs', i.reconciled ? 'text-go' : 'text-warn')}>{i.reconcile_note}</div>
                </div>
                {i.reconciled ? <Badge tone="go"><BadgeCheck className="h-3 w-3" />reconciled</Badge> : <Badge tone="warn">unreconciled</Badge>}
                <button className="rounded-lg p-1.5 text-faint hover:bg-stop/10 hover:text-stop" title="Remove this statement and its transactions"
                  onClick={async () => { if (confirm(`Remove ${i.filename} and its ${i.txn_count} transactions?`)) { await del.run(i.id); toast('Statement removed') } }}>
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        ) : <Empty title="No statements imported" />}
      </Panel>
    </div>
  )
}

interface BudgetStatus {
  month: string; is_current_month: boolean; days_elapsed: number; days_in_month: number; total_limit: number; total_spent: number
  budgets: { id: number; category: string; limit: number; spent: number; remaining: number; pct: number; projected: number; hard_limit: boolean; state: string }[]
  suggestions: { category: string; average: number; suggested: number }[]
}

export function Budgets() {
  const { data: s, reload } = useApi<BudgetStatus>('/api/finance/budgets')
  const { data: cats } = useApi<string[]>('/api/finance/categories')
  const [form, setForm] = useState({ category: 'Dining & Takeaway', monthly_limit: '', hard_limit: false })
  const put = useAction((body: object) => api.put('/api/finance/budgets', body))
  const del = useAction((id: number) => api.del(`/api/finance/budgets/${id}`))
  if (!s) return null
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
      <Panel title={`Budgets · ${s.month}${s.is_current_month ? '' : ' (latest data)'}`} icon={<PiggyBank className="h-4 w-4" />}>
        {s.budgets.length ? (
          <div className="space-y-4">
            {s.budgets.map((b) => (
              <div key={b.id} className="group">
                <div className="mb-1 flex items-center justify-between text-sm">
                  <span className="flex items-center gap-2 text-ink">{b.category}{b.hard_limit && <Badge tone="violet">check-in</Badge>}</span>
                  <span className="tabular-nums text-mute">{fmtMoney(b.spent, true)} / {fmtMoney(b.limit, true)}
                    <button className="ml-2 opacity-0 transition-opacity group-hover:opacity-100 hover:text-stop" onClick={async () => { await del.run(b.id); reload() }}><Trash2 className="inline h-3.5 w-3.5" /></button></span>
                </div>
                <div className="relative h-2.5 overflow-hidden rounded-full bg-white/5">
                  <motion.div className={clsx('h-full rounded-full', b.state === 'over' ? 'bg-stop' : b.state === 'warning' ? 'bg-warn' : 'bg-gradient-to-r from-cyan to-violet')}
                    initial={{ width: 0 }} animate={{ width: `${Math.min(100, b.pct * 100)}%` }} transition={{ duration: 0.9 }} />
                  {b.projected > b.spent && <div className="absolute top-0 h-full w-0.5 bg-white/40" style={{ left: `${Math.min(99, (b.projected / b.limit) * 100)}%` }} title="projected" />}
                </div>
                <div className="mt-1 text-[11px] text-faint">{b.state === 'over' ? `Over by ${fmtMoney(-b.remaining, true)}` : `${fmtMoney(b.remaining, true)} left`} · projected {fmtMoney(b.projected, true)} by month end</div>
              </div>
            ))}
          </div>
        ) : <Empty title="No budgets yet">Use the suggestions — they're based on your real average spending.</Empty>}
      </Panel>
      <div className="space-y-5">
        <Panel title="Set a budget">
          <div className="space-y-2">
            <select className="input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>{cats?.filter((c) => !['Income', 'Salary', 'Transfers', 'Refunds'].includes(c)).map((c) => <option key={c} className="bg-abyss">{c}</option>)}</select>
            <input className="input" placeholder="Monthly limit $" value={form.monthly_limit} onChange={(e) => setForm({ ...form, monthly_limit: e.target.value })} />
            <label className="flex items-start gap-2 text-xs text-mute"><input type="checkbox" checked={form.hard_limit} onChange={(e) => setForm({ ...form, hard_limit: e.target.checked })} className="mt-0.5" />
              Check in with me when I cross it (ATLAS notifies and speaks up) — useful for gambling or impulse spending.</label>
            <Button variant="primary" disabled={!Number(form.monthly_limit)} busy={put.busy} onClick={async () => { await put.run({ ...form, monthly_limit: Number(form.monthly_limit) }); setForm({ ...form, monthly_limit: '' }); reload() }}>Save budget</Button>
          </div>
        </Panel>
        {s.suggestions.length > 0 && (
          <Panel title="Suggested from your history">
            {s.suggestions.map((g) => (
              <div key={g.category} className="flex items-center justify-between py-1 text-sm">
                <span className="text-ink">{g.category}</span>
                <span className="text-xs text-faint">avg {fmtMoney(g.average, true)}</span>
                <button className="text-xs text-cyan hover:underline" onClick={async () => { await put.run({ category: g.category, monthly_limit: g.suggested, hard_limit: g.category === 'Gambling' }); reload() }}>use {fmtMoney(g.suggested, true)}</button>
              </div>
            ))}
          </Panel>
        )}
      </div>
    </div>
  )
}
