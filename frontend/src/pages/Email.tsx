import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import {
  AlertTriangle, Briefcase, CalendarPlus, CheckCheck, Clock, FileWarning, Inbox, Link2, ListPlus, Mail, MailCheck, Paperclip, RefreshCw, Reply, Save, Star,
  Send, ShieldAlert, Sparkles,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApprovalCard } from '../components/ApprovalCard'
import { Page } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, PageHeader, Panel, Spinner, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api, qs } from '../lib/api'
import { invalidate, useAction, useApi } from '../lib/hooks'
import { fmtDate, fmtDateTime, timeAgo } from '../lib/format'
import type { Approval, Status } from '../lib/types'

export interface EmailItem {
  id: number; thread_id: string; from_name: string; from_addr: string; to: string; subject: string; date: string; snippet: string
  category: string; category_label: string; importance: number; is_important: boolean; urgent: boolean; needs_reply: boolean
  deadline: string | null; reasons: string[]; attachments: { filename: string; mime: string; size: number; important: boolean }[]
  injection_flags: string[]; summary: string; status: string; body?: string
}
export interface Draft { id: number; email_id: number; to: string; cc: string; subject: string; body: string; status: string; checks: { issues: string[]; ok: boolean }; model: string; created_at: string }

const CATS = ['recruiters', 'work', 'bills', 'appointments', 'personal', 'notifications', 'promotions'] as const

export function EmailPage() {
  const { data: g } = useApi<{ connected: boolean; client_configured: boolean; account?: string; detail: string; login: { status: string; error: string | null } }>('/api/google/status', { poll: 5000 })
  const [category, setCategory] = useState<string>('')
  const [view, setView] = useState('important')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState<number | null>(null)
  const { data } = useApi<{ items: EmailItem[]; counts: Record<string, number>; labels: Record<string, string> }>(
    g?.connected ? `/api/email/messages${qs({ category, view, q })}` : null, { poll: 60000 })
  const sync = useAction(() => api.post<{ new: number; checked: number }>('/api/email/sync?days=14'))

  return (
    <Page>
      <PageHeader eyebrow="Module A · Email" title={<>Inbox <span className="text-gradient">intelligence</span></>}
        subtitle="Read, triage and draft automatically. Nothing is ever sent without your explicit approval."
        actions={g?.connected ? (
          <>
            <Badge tone="go" pulse><MailCheck className="h-3 w-3" />{g.account}</Badge>
            <Button icon={<RefreshCw className={clsx('h-4 w-4', sync.busy && 'animate-spin')} />} busy={sync.busy}
              onClick={async () => { const r = await sync.run(); if (r) toast(`Synced ${r.checked} emails · ${r.new} new`) }}>Sync Gmail</Button>
          </>
        ) : undefined} />
      <ErrorBox error={sync.error} className="mb-4" />
      {!g ? <Spinner /> : !g.connected ? <ConnectGoogle status={g} /> : (
        <div className="grid h-[calc(100vh-15rem)] min-h-[560px] gap-5 xl:grid-cols-[minmax(340px,420px)_1fr]">
          <div className="glass flex min-h-0 flex-col overflow-hidden rounded-2xl">
            <div className="space-y-3 border-b border-line p-3">
              <Tabs id="eview" value={view} onChange={setView} tabs={[{ value: 'important', label: 'Important' }, { value: 'needs_reply', label: 'Needs reply' }, { value: 'inbox', label: 'All' }, { value: 'done', label: 'Done' }]} />
              <div className="flex flex-wrap gap-1.5">
                <Chip active={!category} onClick={() => setCategory('')}>All</Chip>
                {CATS.map((c) => <Chip key={c} active={category === c} onClick={() => setCategory(c)}>{data?.labels[c] ?? c} <span className="text-faint">{data?.counts[c] ?? 0}</span></Chip>)}
              </div>
              <input className="input !py-1.5 text-sm" placeholder="Search sender or subject…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div className="flex-1 overflow-y-auto">
              {!data?.items.length && <Empty icon={<Inbox className="h-5 w-5" />} title="Nothing here">{view === 'important' ? 'No important emails right now.' : 'Try syncing Gmail.'}</Empty>}
              <AnimatePresence initial={false}>
                {data?.items.map((e) => (
                  <motion.button layout key={e.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} onClick={() => setSel(e.id)}
                    className={clsx('relative block w-full border-b border-line/60 px-4 py-3 text-left transition-colors', sel === e.id ? 'bg-gradient-to-r from-cyan/12 to-transparent' : 'hover:bg-white/[0.02]')}>
                    {sel === e.id && <motion.span layoutId="mail-sel" className="absolute inset-y-0 left-0 w-[3px] bg-gradient-to-b from-cyan to-violet" />}
                    <div className="flex items-center gap-2">
                      {e.urgent && <span className="h-2 w-2 shrink-0 rounded-full bg-stop shadow-[0_0_8px_rgb(251_113_133)]" />}
                      <span className={clsx('flex-1 truncate text-sm', e.is_important ? 'font-medium text-white' : 'text-ink')}>{e.from_name || e.from_addr}</span>
                      <span className="shrink-0 text-[10px] text-faint">{timeAgo(e.date)}</span>
                    </div>
                    <div className="truncate text-sm text-ink/90">{e.subject}</div>
                    <div className="truncate text-xs text-faint">{e.snippet}</div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      <Badge tone={catTone(e.category)}>{e.category_label}</Badge>
                      {e.needs_reply && <Badge tone="warn"><Reply className="h-3 w-3" />reply</Badge>}
                      {e.deadline && <Badge tone="stop"><Clock className="h-3 w-3" />{fmtDate(e.deadline, { day: '2-digit', month: 'short' })}</Badge>}
                      {e.attachments.some((a) => a.important) && <Badge tone="violet"><Paperclip className="h-3 w-3" /></Badge>}
                      {e.injection_flags.length > 0 && <Badge tone="stop"><ShieldAlert className="h-3 w-3" />suspicious</Badge>}
                    </div>
                  </motion.button>
                ))}
              </AnimatePresence>
            </div>
          </div>
          <div className="glass min-h-0 overflow-y-auto rounded-2xl">
            {sel ? <Detail id={sel} /> : <div className="grid h-full place-items-center"><Empty icon={<Mail className="h-5 w-5" />} title="Select an email" /></div>}
          </div>
        </div>
      )}
    </Page>
  )
}

function catTone(c: string) {
  return ({ recruiters: 'violet', work: 'cyan', bills: 'warn', appointments: 'go', personal: 'default', notifications: 'mute', promotions: 'mute' } as const)[c as 'work'] ?? 'default'
}

function Chip({ active, children, onClick }: { active: boolean; children: React.ReactNode; onClick: () => void }) {
  return <button onClick={onClick} className={clsx('rounded-full border px-2.5 py-0.5 text-[11px] transition-colors', active ? 'border-cyan/50 bg-cyan/15 text-white' : 'border-line text-mute hover:text-ink')}>{children}</button>
}

export function ConnectGoogle({ status }: { status: { client_configured: boolean; detail: string; login: { status: string; error: string | null } } }) {
  const connect = useAction(() => api.post<{ auth_url: string }>('/api/google/connect'))
  return (
    <Panel>
      <div className="mx-auto flex max-w-xl flex-col items-center py-10 text-center">
        <motion.div animate={{ rotate: [0, 8, -8, 0] }} transition={{ duration: 4, repeat: Infinity }}
          className="mb-5 grid h-16 w-16 place-items-center rounded-2xl border border-cyan/30 bg-gradient-to-br from-cyan/20 to-violet/20 text-cyan shadow-[0_0_40px_-10px_rgb(34_211_238)]">
          <Link2 className="h-7 w-7" />
        </motion.div>
        <h2 className="font-display text-2xl text-white">Connect Gmail & Calendar</h2>
        <p className="mt-2 text-sm text-mute">You'll sign in with Google in your browser. ATLAS stores only an encrypted access token on this computer and can be disconnected at any time. It can read and draft; sending always needs your approval.</p>
        {!status.client_configured ? <div className="mt-4 text-sm text-warn">{status.detail}</div> : (
          <Button className="mt-6" variant="primary" busy={connect.busy}
            onClick={async () => { const r = await connect.run(); if (r) window.open(r.auth_url, '_blank', 'noopener') }}>Connect Google</Button>
        )}
        {status.login.status === 'waiting' && <div className="mt-4 flex items-center gap-2 text-sm text-cyan"><Spinner className="h-4 w-4" />Waiting for you to finish signing in…</div>}
        {status.login.error && <ErrorBox error={status.login.error} className="mt-4 w-full" />}
        <ErrorBox error={connect.error} className="mt-4 w-full" />
        <div className="mt-6 text-xs text-faint">Google will warn that the app is unverified — that's expected for a personal app you created yourself.</div>
      </div>
    </Panel>
  )
}

function Detail({ id }: { id: number }) {
  const { data: e, reload } = useApi<EmailItem & { body: string; thread: { from: string; date: string; subject: string; body: string; from_me: boolean }[]; drafts: Draft[] }>(`/api/email/messages/${id}`)
  const { data: status } = useApi<Status>('/api/status')
  const llmOk = !!status?.llm.available && !!status?.llm.model_available
  const [instructions, setInstructions] = useState('')
  const summarise = useAction(() => api.post<{ summary: string }>(`/api/email/messages/${id}/summarise`))
  const draft = useAction(() => api.post<Draft>(`/api/email/messages/${id}/draft`, { instructions }))
  const patch = useAction((body: Record<string, string>) => api.patch(`/api/email/messages/${id}`, body))
  if (!e) return <div className="p-6"><Spinner /></div>
  const active = e.drafts.find((d) => d.status === 'draft' || d.status === 'in_gmail')
  return (
    <div className="space-y-5 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-display text-xl text-white">{e.subject}</h2>
          <div className="mt-1 text-sm text-mute">{e.from_name} &lt;{e.from_addr}&gt; · {fmtDateTime(e.date)}</div>
        </div>
        <div className="flex flex-wrap gap-2">
          <select className="input !w-auto !py-1.5 text-xs" value={e.category} onChange={async (ev) => { await patch.run({ category: ev.target.value }); toast('Category learned for this sender'); reload() }}>
            {CATS.map((c) => <option key={c} value={c} className="bg-abyss">{c}</option>)}
          </select>
          <Button size="sm" variant="ghost" icon={<Star className={clsx('h-3.5 w-3.5', e.is_important && 'fill-current text-warn')} />}
            onClick={async () => { await patch.run({ important: !e.is_important } as never); toast(e.is_important ? 'Got it — this sender is not important' : 'Marked important — ATLAS will remember this sender'); reload() }}>
            {e.is_important ? 'Not important' : 'Important'}</Button>
          {(e.category === 'appointments' || e.attachments.some((a) => a.mime === 'text/calendar') || /^(updated )?invitation:/i.test(e.subject)) && (
            <Button size="sm" variant="ghost" icon={<CalendarPlus className="h-3.5 w-3.5" />}
              onClick={async () => { try { const o = await api.post<{ summary: string }>(`/api/email/messages/${id}/calendar`); toast(o.summary) } catch (err) { toast((err as Error).message, 'error') } }}>Add to calendar</Button>)}
          {e.category === 'recruiters' && (
            <Button size="sm" variant="ghost" icon={<Briefcase className="h-3.5 w-3.5" />}
              onClick={async () => { try { const o = await api.post<{ summary: string }>(`/api/email/messages/${id}/job`); toast(o.summary) } catch (err) { toast((err as Error).message, 'error') } }}>Score this job</Button>)}
          <Button size="sm" variant="ghost" icon={<ListPlus className="h-3.5 w-3.5" />}
            onClick={async () => { try { const o = await api.post<{ summary: string }>(`/api/email/messages/${id}/task`); toast(o.summary); invalidate() } catch (err) { toast((err as Error).message, 'error') } }}>Create task</Button>
          <Button size="sm" variant="ghost" icon={<CheckCheck className="h-3.5 w-3.5" />} onClick={async () => { await patch.run({ status: e.status === 'done' ? 'open' : 'done' }); invalidate() }}>{e.status === 'done' ? 'Reopen' : 'Done'}</Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {e.reasons.map((r) => <Badge key={r} tone="cyan">{r}</Badge>)}
        {e.deadline && <Badge tone="stop"><Clock className="h-3 w-3" />Deadline {fmtDate(e.deadline)}</Badge>}
      </div>
      {e.injection_flags.length > 0 && (
        <div className="flex gap-3 rounded-xl border border-stop/40 bg-stop/10 p-3 text-sm text-stop">
          <ShieldAlert className="h-5 w-5 shrink-0" />
          <div><div className="font-medium">This email contains text that tries to instruct an AI assistant.</div>
            <div className="text-xs opacity-80">Detected: {e.injection_flags.join(', ')}. ATLAS treats email as data only and ignores such instructions.</div></div>
        </div>
      )}
      {e.attachments.length > 0 && (
        <div className="flex flex-wrap gap-2">{e.attachments.map((a, i) => (
          <span key={i} className={clsx('flex items-center gap-1.5 rounded-lg border px-2 py-1 text-xs', a.important ? 'border-violet/40 bg-violet/10 text-violet' : 'border-line text-mute')}>
            {a.important ? <FileWarning className="h-3.5 w-3.5" /> : <Paperclip className="h-3.5 w-3.5" />}{a.filename}
            {/\.(pdf|csv)$/i.test(a.filename) && /statement/i.test(a.filename) && (
              <button className="ml-1 text-cyan hover:underline" onClick={async () => { try { const r = await api.post<{ account: string; added: number }>(`/api/email/messages/${id}/attachments/${i}/import-statement`); toast(`Imported ${r.added} transactions (${r.account})`) } catch (err) { toast((err as Error).message, 'error') } }}>import to Finance</button>)}
          </span>))}</div>
      )}
      <div className="rounded-2xl border border-cyan/20 bg-cyan/[0.04] p-4">
        <div className="mb-2 flex items-center justify-between"><span className="label flex items-center gap-2"><Sparkles className="h-3.5 w-3.5 text-cyan" />AI summary</span>
          <Button size="sm" variant="ghost" busy={summarise.busy} disabled={!llmOk} onClick={async () => { await summarise.run(); reload() }}>{e.summary ? 'Refresh' : 'Summarise thread'}</Button></div>
        <div className="whitespace-pre-wrap text-sm text-ink">{e.summary || <span className="text-faint">{llmOk ? 'Not summarised yet.' : 'Local AI offline.'}</span>}</div>
        <ErrorBox error={summarise.error} className="mt-2" />
      </div>
      <div className="space-y-3">
        <div className="label">Conversation ({e.thread.length})</div>
        {e.thread.map((m, i) => (
          <div key={i} className={clsx('rounded-xl border p-4', m.from_me ? 'ml-8 border-violet/25 bg-violet/[0.05]' : 'border-line bg-black/20')}>
            <div className="mb-2 flex justify-between text-xs text-faint"><span className="text-mute">{m.from}</span><span>{fmtDateTime(m.date)}</span></div>
            <div className="max-h-72 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-ink/90">{m.body}</div>
          </div>
        ))}
      </div>
      <div className="rounded-2xl border border-line bg-white/[0.02] p-4">
        <div className="label mb-3 flex items-center gap-2"><Reply className="h-3.5 w-3.5" />Reply</div>
        {active ? <DraftEditor d={active} original={e} onChange={reload} /> : (
          <div className="space-y-3">
            <input className="input" placeholder="Optional: what should the reply say? (e.g. 'yes to Thursday, ask about salary range')" value={instructions} onChange={(ev) => setInstructions(ev.target.value)} />
            <Button variant="primary" icon={<Sparkles className="h-4 w-4" />} busy={draft.busy} disabled={!llmOk}
              onClick={async () => { const d = await draft.run(); if (d) { reload(); toast('Draft ready for review — nothing sent') } }}>Draft a reply</Button>
            {!llmOk && <div className="text-xs text-warn">Drafting needs the local AI model.</div>}
            {draft.busy && <div className="text-xs text-cyan">Reading the whole conversation and drafting…</div>}
            <ErrorBox error={draft.error} />
          </div>
        )}
      </div>
    </div>
  )
}

function DraftEditor({ d, original, onChange }: { d: Draft; original: EmailItem & { body: string }; onChange: () => void }) {
  const [to, setTo] = useState(d.to)
  const [subject, setSubject] = useState(d.subject)
  const [body, setBody] = useState(d.body)
  const [approval, setApproval] = useState<Approval | null>(null)
  useEffect(() => { setTo(d.to); setSubject(d.subject); setBody(d.body) }, [d.id, d.to, d.subject, d.body])
  const dirty = to !== d.to || subject !== d.subject || body !== d.body
  const save = useAction(() => api.put<Draft>(`/api/email/drafts/${d.id}`, { to, subject, body }))
  const toGmail = useAction(() => api.post(`/api/email/drafts/${d.id}/save-to-gmail`))
  const reqSend = useAction(() => api.post<{ status: string; approval_id: number }>(`/api/email/drafts/${d.id}/request-send`))
  const discard = useAction(() => api.del(`/api/email/drafts/${d.id}`))
  return (
    <div className="space-y-3">
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="space-y-2">
          <div className="text-xs text-faint">Original</div>
          <div className="max-h-80 overflow-y-auto whitespace-pre-wrap rounded-xl border border-line bg-black/20 p-3 text-xs text-mute">{original.body}</div>
        </div>
        <div className="space-y-2">
          <div className="text-xs text-faint">Your reply (editable) · drafted by {d.model}</div>
          <input className="input !py-1.5 text-sm" value={to} onChange={(e) => setTo(e.target.value)} />
          <input className="input !py-1.5 text-sm" value={subject} onChange={(e) => setSubject(e.target.value)} />
          <textarea className="input h-56 text-sm leading-relaxed" value={body} onChange={(e) => setBody(e.target.value)} />
        </div>
      </div>
      {d.checks.issues?.length > 0 && (
        <div className="rounded-xl border border-warn/30 bg-warn/[0.06] p-3 text-xs text-warn">
          <div className="mb-1 flex items-center gap-1.5 font-medium"><AlertTriangle className="h-3.5 w-3.5" />Check before sending</div>
          {d.checks.issues.map((i, k) => <div key={k}>• {i}</div>)}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" icon={<Save className="h-3.5 w-3.5" />} busy={save.busy} disabled={!dirty} onClick={async () => { await save.run(); onChange(); toast('Draft saved') }}>Save edits</Button>
        <Button size="sm" variant="ghost" busy={toGmail.busy} disabled={dirty || d.status === 'in_gmail'} onClick={async () => { await toGmail.run(); onChange(); toast('Copied to Gmail Drafts (not sent)') }}>
          {d.status === 'in_gmail' ? 'In Gmail Drafts' : 'Save to Gmail Drafts'}</Button>
        <Button size="sm" variant="primary" icon={<Send className="h-3.5 w-3.5" />} busy={reqSend.busy} disabled={dirty}
          title={dirty ? 'Save your edits first' : 'Creates an approval request; nothing is sent until you approve'}
          onClick={async () => { const o = await reqSend.run(); if (o?.approval_id) setApproval(await api.get<Approval>(`/api/approvals/${o.approval_id}`)) }}>Request send</Button>
        <Button size="sm" variant="ghost" onClick={async () => { await discard.run(); onChange() }}>Discard</Button>
      </div>
      <ErrorBox error={save.error || toGmail.error || reqSend.error} />
      {approval && <ApprovalCard a={approval} />}
    </div>
  )
}
