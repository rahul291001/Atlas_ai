import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import {
  AlertTriangle, Briefcase, CheckCircle2, Download, ExternalLink, FileText, Link2, MapPin, MessageSquare,
  PenLine, Radar, Search, ShieldCheck, Sparkles, Target, X,
} from 'lucide-react'
import { useState } from 'react'
import { Dropzone } from '../components/Dropzone'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, Field, KeyValue, Modal, PageHeader, Panel, Tabs } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDate, fmtDateTime, timeAgo, titleCase } from '../lib/format'
import type { Status } from '../lib/types'
import { ScoreRing } from './Overview'
import { InterviewTab, MarketTab } from './CareerGrowth'

export interface Analysis {
  score: number
  breakdown: Record<string, { points: number; max: number; detail: string }>
  required_skills: string[]; matching_skills: string[]; missing_skills: string[]; concerns: string[]
  explanation: string; next_action: string; method: string
}
export interface JobItem {
  id: number; source: string; url: string; title: string; company: string; location: string; work_arrangement: string
  employment_type: string; salary_text: string; description: string; description_is_snippet: boolean; posted_at: string | null
  status: string; analysis: Analysis | null
}
interface Doc { id: number; job_id: number; kind: string; title: string; content: string; changes: { what: string; why: string }[]; verification: Record<string, unknown>; model: string; created_at: string }
interface App { id: number; job_id: number; status: string; applied_on: string | null; follow_up_on: string | null; follow_up_due: boolean; notes: string; history: { at: string; status: string }[]; job: JobItem }

type Tab = 'matches' | 'applications' | 'resume' | 'documents' | 'market' | 'interview'

export function CareerPage() {
  const [tab, setTab] = useState<Tab>('matches')
  const [open, setOpen] = useState<number | null>(null)
  const { data: resume } = useApi<{ skills: string[] } | null>('/api/career/resume')
  const { data: apps } = useApi<App[]>('/api/career/applications')
  return (
    <Page>
      <PageHeader eyebrow="Module B · Career" title={<>Career <span className="text-gradient">command</span></>}
        subtitle="Jobs from permitted sources, scored against your real resume. Tailored documents never invent experience."
        actions={<Tabs id="career" value={tab} onChange={setTab} tabs={[
          { value: 'matches', label: 'Matches' }, { value: 'applications', label: 'Applications', count: apps?.length },
          { value: 'market', label: 'Market & skills' }, { value: 'interview', label: 'Mock interview' },
          { value: 'documents', label: 'Documents' }, { value: 'resume', label: 'Resume & preferences' },
        ]} />} />
      {resume === null && tab !== 'resume' ? (
        <Panel><Empty icon={<FileText className="h-5 w-5" />} title="Add your master resume first">
          <Button className="mt-3" variant="primary" onClick={() => setTab('resume')}>Upload resume</Button>
        </Empty></Panel>
      ) : tab === 'matches' ? <Matches onOpen={setOpen} /> : tab === 'applications' ? <Pipeline apps={apps ?? []} onOpen={setOpen} />
        : tab === 'market' ? <MarketTab /> : tab === 'interview' ? <InterviewTab />
        : tab === 'documents' ? <Documents onOpen={setOpen} /> : <ResumeTab />}
      <JobModal id={open} onClose={() => setOpen(null)} />
    </Page>
  )
}

function Matches({ onOpen }: { onOpen: (id: number) => void }) {
  const { data: jobs, reload } = useApi<JobItem[]>('/api/career/jobs?limit=150')
  const [query, setQuery] = useState('')
  const [minScore, setMinScore] = useState(0)
  const [showImport, setShowImport] = useState(false)
  const search = useAction((q: string) => api.post<{ searched: number; sources: string[]; errors: string[] }>('/api/career/search', { query: q || null, count: 30 }))
  const list = (jobs ?? []).filter((j) => (j.analysis?.score ?? 0) >= minScore)
  return (
    <div className="space-y-5">
      <Panel>
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-64 flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
            <input className="input pl-9" placeholder="Search a specific role, or leave blank to use your target roles" value={query} onChange={(e) => setQuery(e.target.value)}
              onKeyDown={async (e) => { if (e.key === 'Enter') { const r = await search.run(query); if (r) toast(`Scored ${r.searched} jobs from ${r.sources.join(', ')}`) } }} />
          </div>
          <Button variant="primary" icon={<Radar className="h-4 w-4" />} busy={search.busy}
            onClick={async () => { const r = await search.run(query); if (r) { toast(`Scored ${r.searched} jobs from ${r.sources.join(', ')}`); reload() } }}>Scan job boards</Button>
          <Button icon={<Link2 className="h-4 w-4" />} onClick={() => setShowImport(true)}>Import a job</Button>
          <label className="flex items-center gap-2 text-xs text-mute">Min score
            <input type="range" min={0} max={90} step={5} value={minScore} onChange={(e) => setMinScore(Number(e.target.value))} className="accent-cyan" />
            <span className="w-6 font-mono text-ink">{minScore}</span></label>
        </div>
        <ErrorBox error={search.error} className="mt-3" />
        {search.busy && <div className="shimmer mt-4 h-1.5 rounded-full" />}
      </Panel>
      {list.length ? (
        <Stagger className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
          {list.map((j) => <JobCard key={j.id} j={j} onOpen={() => onOpen(j.id)} />)}
        </Stagger>
      ) : <Panel><Empty icon={<Briefcase className="h-5 w-5" />} title="No jobs yet">Scan the job boards to find and score roles.</Empty></Panel>}
      <ImportModal open={showImport} onClose={() => setShowImport(false)} onDone={(id) => { setShowImport(false); reload(); onOpen(id) }} />
    </div>
  )
}

function JobCard({ j, onOpen }: { j: JobItem; onOpen: () => void }) {
  const a = j.analysis
  const blocked = a?.concerns.some((c) => c.includes('clearance') || c.includes('citizenship'))
  return (
    <Panel active={(a?.score ?? 0) >= 70}>
      <button onClick={onOpen} className="block w-full text-left">
        <div className="flex items-start gap-4">
          <ScoreRing score={a?.score ?? 0} size={52} />
          <div className="min-w-0 flex-1">
            <div className="line-clamp-2 font-display text-[15px] font-semibold leading-snug text-white">{j.title}</div>
            <div className="mt-1 truncate text-xs text-mute">{j.company || 'Company not listed'}</div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge tone="mute"><MapPin className="h-3 w-3" />{j.location || '—'}</Badge>
              {j.work_arrangement !== 'unknown' && <Badge tone="cyan">{j.work_arrangement}</Badge>}
              {j.salary_text && <Badge tone="go">{j.salary_text}</Badge>}
              {j.status !== 'new' && <Badge tone="violet">{j.status}</Badge>}
            </div>
          </div>
        </div>
        {a && (
          <div className="mt-4 space-y-2">
            <div className="flex flex-wrap gap-1">
              {a.matching_skills.slice(0, 4).map((s) => <span key={s} className="rounded-md bg-go/10 px-1.5 py-0.5 text-[10px] text-go">{s}</span>)}
              {a.missing_skills.slice(0, 3).map((s) => <span key={s} className="rounded-md bg-warn/10 px-1.5 py-0.5 text-[10px] text-warn">{s}</span>)}
            </div>
            <div className={clsx('text-xs', blocked ? 'text-stop' : 'text-mute')}>{blocked ? a.concerns[0] : a.next_action}</div>
          </div>
        )}
        <div className="mt-3 flex items-center justify-between text-[10px] uppercase tracking-widest text-faint">
          <span>{j.source}{j.posted_at ? ` · posted ${fmtDate(j.posted_at)}` : ''}</span>
          {j.description_is_snippet && <span>summary only</span>}
        </div>
      </button>
    </Panel>
  )
}

function ImportModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (id: number) => void }) {
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const imp = useAction(() => api.post<JobItem>('/api/career/jobs/import', url ? { url } : { text }))
  return (
    <Modal open={open} onClose={onClose} title="Import a job">
      <div className="space-y-4">
        <Field label="Job ad link" hint="Many job sites publish structured data ATLAS can read. If a site blocks access, paste the text instead.">
          <input className="input" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <div className="text-center text-xs text-faint">or</div>
        <Field label="Paste the job description">
          <textarea className="input h-48" value={text} onChange={(e) => setText(e.target.value)} placeholder="Title, company, location, full description…" />
        </Field>
        <ErrorBox error={imp.error} />
        <Button variant="primary" busy={imp.busy} disabled={!url && text.length < 200}
          onClick={async () => { const r = await imp.run(); if (r) { setUrl(''); setText(''); onDone(r.id) } }}>Import & analyse</Button>
      </div>
    </Modal>
  )
}

const DOC_LABEL: Record<string, string> = { resume: 'Tailored resume', cover_letter: 'Cover letter', recruiter_message: 'Recruiter message', interview_prep: 'Interview prep' }

function JobModal({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { data: j, reload } = useApi<JobItem & { application: App | null; documents: Doc[] }>(id ? `/api/career/jobs/${id}` : null)
  const { data: status } = useApi<Status>('/api/status')
  const [doc, setDoc] = useState<Doc | null>(null)
  const llmOk = !!status?.llm.available && !!status?.llm.model_available
  const gen = useAction((kind: string) => api.post<Doc>(`/api/career/jobs/${id}/documents/${kind}`))
  const setApp = useAction((s: string) => api.post(`/api/career/jobs/${id}/application`, { status: s }))
  const patch = useAction((s: string) => api.patch(`/api/career/jobs/${id}`, { status: s }))
  const a = j?.analysis
  return (
    <Modal open={id !== null} onClose={() => { setDoc(null); onClose() }} title={j ? j.title : 'Loading…'} wide>
      {j && (
        <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
          <div className="min-w-0 space-y-5">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-ink">{j.company}</span><Badge tone="mute"><MapPin className="h-3 w-3" />{j.location}</Badge>
              {j.work_arrangement !== 'unknown' && <Badge tone="cyan">{j.work_arrangement}</Badge>}
              {j.employment_type && <Badge tone="mute">{j.employment_type}</Badge>}
              {j.salary_text && <Badge tone="go">{j.salary_text}</Badge>}
              {j.url && <a href={j.url} target="_blank" rel="noreferrer noopener" className="flex items-center gap-1 text-xs text-cyan hover:underline">Original ad <ExternalLink className="h-3 w-3" /></a>}
            </div>
            {a && (
              <div className="rounded-2xl border border-line bg-black/20 p-4">
                <div className="flex items-center gap-4">
                  <ScoreRing score={a.score} size={64} />
                  <div><div className="font-display text-lg text-white">{a.next_action}</div><div className="text-xs text-faint">Deterministic score · explained below</div></div>
                </div>
                <div className="mt-4 space-y-2">
                  {Object.entries(a.breakdown).map(([k, b]) => (
                    <div key={k}>
                      <div className="flex justify-between text-xs"><span className="text-ink">{titleCase(k)}</span><span className="font-mono text-mute">{b.points}/{b.max}</span></div>
                      <div className="my-1 h-1.5 overflow-hidden rounded-full bg-white/5">
                        <motion.div className="h-full rounded-full bg-gradient-to-r from-cyan to-violet" initial={{ width: 0 }} animate={{ width: `${(b.points / b.max) * 100}%` }} transition={{ duration: 0.9 }} />
                      </div>
                      <div className="text-[11px] text-faint">{b.detail}</div>
                    </div>
                  ))}
                </div>
                {a.concerns.length > 0 && (
                  <div className="mt-4 space-y-1">{a.concerns.map((c, i) => <div key={i} className="flex gap-2 text-xs text-warn"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{c}</div>)}</div>
                )}
                <div className="mt-4 grid gap-3 md:grid-cols-2">
                  <div><div className="label mb-1.5">You have</div><div className="flex flex-wrap gap-1">{a.matching_skills.map((s) => <Badge key={s} tone="go">{s}</Badge>)}</div></div>
                  <div><div className="label mb-1.5">Gaps</div><div className="flex flex-wrap gap-1">{a.missing_skills.length ? a.missing_skills.map((s) => <Badge key={s} tone="warn">{s}</Badge>) : <span className="text-xs text-faint">none detected</span>}</div></div>
                </div>
              </div>
            )}
            <AnimatePresence mode="wait">
              {doc ? <DocView key={doc.id} doc={doc} onClose={() => setDoc(null)} onSaved={reload} /> : (
                <motion.div key="desc" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                  <div className="label mb-2">Description {j.description_is_snippet && <span className="normal-case tracking-normal text-warn">(summary only — open the original ad or paste the full text for better tailoring)</span>}</div>
                  <div className="max-h-80 overflow-y-auto whitespace-pre-wrap rounded-xl border border-line bg-black/20 p-4 text-sm leading-relaxed text-mute">{j.description}</div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
          <div className="space-y-4">
            <div className="rounded-2xl border border-line bg-white/[0.02] p-4">
              <div className="label mb-3">Prepare</div>
              <div className="grid gap-2">
                {(['resume', 'cover_letter', 'recruiter_message', 'interview_prep'] as const).map((k) => (
                  <Button key={k} size="sm" variant={k === 'resume' ? 'primary' : 'outline'} busy={gen.busy}
                    disabled={k !== 'resume' && k !== 'interview_prep' && !llmOk}
                    title={k !== 'resume' && k !== 'interview_prep' && !llmOk ? 'Needs the local AI model' : undefined}
                    icon={k === 'resume' ? <Sparkles className="h-3.5 w-3.5" /> : k === 'recruiter_message' ? <MessageSquare className="h-3.5 w-3.5" /> : <PenLine className="h-3.5 w-3.5" />}
                    onClick={async () => { const d = await gen.run(k); if (d) { setDoc(d); reload(); toast(`${DOC_LABEL[k]} created`) } }}>{DOC_LABEL[k]}</Button>
                ))}
              </div>
              {gen.busy && <div className="mt-3 text-xs text-cyan">Generating with the local model and fact-checking… this can take up to a minute.</div>}
              <ErrorBox error={gen.error} className="mt-3" />
            </div>
            {j.documents.length > 0 && (
              <div className="rounded-2xl border border-line bg-white/[0.02] p-4">
                <div className="label mb-2">Documents</div>
                <div className="space-y-1">{j.documents.map((d) => (
                  <button key={d.id} onClick={() => setDoc(d)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs hover:bg-white/5">
                    <FileText className="h-3.5 w-3.5 text-cyan" /><span className="flex-1 truncate text-ink">{DOC_LABEL[d.kind]}</span><span className="text-faint">{timeAgo(d.created_at)}</span>
                  </button>))}</div>
              </div>
            )}
            <div className="rounded-2xl border border-line bg-white/[0.02] p-4">
              <div className="label mb-3">Application</div>
              <div className="mb-3 text-sm text-ink">{j.application ? titleCase(j.application.status) : 'Not started'}
                {j.application?.follow_up_on && <span className="ml-2 text-xs text-mute">follow up {fmtDate(j.application.follow_up_on)}</span>}</div>
              <div className="flex flex-wrap gap-1.5">
                {['ready', 'interviewing', 'offer', 'rejected', 'withdrawn'].map((s) => (
                  <Button key={s} size="sm" variant="ghost" onClick={async () => { await setApp.run(s); reload() }}>{titleCase(s)}</Button>
                ))}
              </div>
              <Button size="sm" variant="success" className="mt-3 w-full" icon={<CheckCircle2 className="h-3.5 w-3.5" />}
                onClick={async () => { if (confirm('Confirm you have submitted this application yourself? ATLAS will record it and set a follow-up reminder.')) { await setApp.run('submitted'); reload(); toast('Recorded as submitted; follow-up task created') } }}>
                I've applied
              </Button>
              <div className="mt-3 flex gap-2">
                <Button size="sm" variant="ghost" onClick={async () => { await patch.run('saved'); reload() }}>Save</Button>
                <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} onClick={async () => { await patch.run('dismissed'); onClose() }}>Dismiss</Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </Modal>
  )
}

function DocView({ doc, onClose, onSaved }: { doc: Doc; onClose: () => void; onSaved: () => void }) {
  const [text, setText] = useState(doc.content)
  const save = useAction(() => api.put(`/api/career/documents/${doc.id}`, { content: text }))
  const v = doc.verification as { replaced?: { field: string; proposed: string; issues: string[] }[]; issues?: string[]; notes?: string[] }
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="font-display text-white">{DOC_LABEL[doc.kind]} <span className="text-xs text-faint">#{doc.id} · {fmtDateTime(doc.created_at)}{doc.model ? ` · ${doc.model}` : ''}</span></div>
        <div className="flex gap-2">
          <a href={`/api/career/documents/${doc.id}/download?format=docx`}><Button size="sm" icon={<Download className="h-3.5 w-3.5" />}>DOCX</Button></a>
          <a href={`/api/career/documents/${doc.id}/download?format=md`}><Button size="sm" variant="ghost">MD</Button></a>
          <Button size="sm" variant="ghost" onClick={onClose}>Back</Button>
        </div>
      </div>
      <div className="flex items-start gap-2 rounded-xl border border-go/25 bg-go/[0.05] p-3 text-xs text-mute">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-go" />
        <div>
          <div className="text-ink">Fact check against your master resume</div>
          {v.replaced?.length ? <div>{v.replaced.length} AI suggestion(s) rejected (kept your original wording): {v.replaced.map((r) => r.issues.join('; ')).join(' · ')}</div> : null}
          {v.issues?.length ? <div className="text-warn">Flagged: {v.issues.join('; ')}</div> : null}
          {v.notes?.map((n, i) => <div key={i}>{n}</div>)}
          {!v.replaced?.length && !v.issues?.length && !v.notes?.length && <div>No unsupported skills or figures found.</div>}
        </div>
      </div>
      {doc.changes.length > 0 && (
        <details className="rounded-xl border border-line bg-white/[0.02] p-3 text-xs">
          <summary className="cursor-pointer text-ink">What changed and why ({doc.changes.length})</summary>
          <ul className="mt-2 space-y-1">{doc.changes.map((c, i) => <li key={i} className="text-mute"><span className="text-ink">{c.what}</span> — {c.why}</li>)}</ul>
        </details>
      )}
      <textarea className="input h-96 font-mono text-xs leading-relaxed" value={text} onChange={(e) => setText(e.target.value)} />
      <Button size="sm" variant="primary" busy={save.busy} disabled={text === doc.content} onClick={async () => { await save.run(); onSaved(); toast('Saved') }}>Save edits</Button>
    </motion.div>
  )
}

const COLUMNS = ['preparing', 'ready', 'submitted', 'interviewing', 'offer', 'rejected']

function Pipeline({ apps, onOpen }: { apps: App[]; onOpen: (id: number) => void }) {
  if (!apps.length) return <Panel><Empty icon={<Target className="h-5 w-5" />} title="No applications yet">Generate a tailored resume for a job to start tracking it.</Empty></Panel>
  return (
    <div className="grid gap-4 overflow-x-auto md:grid-cols-3 xl:grid-cols-6">
      {COLUMNS.map((col) => {
        const items = apps.filter((a) => a.status === col || (col === 'rejected' && a.status === 'withdrawn'))
        return (
          <div key={col} className="min-w-52">
            <div className="mb-2 flex items-center justify-between px-1"><span className="label">{titleCase(col)}</span><span className="font-mono text-xs text-faint">{items.length}</span></div>
            <div className="space-y-2">
              {items.map((a) => (
                <motion.button layout key={a.id} onClick={() => onOpen(a.job_id)} className="glass glow-border block w-full rounded-xl p-3 text-left">
                  <div className="line-clamp-2 text-sm text-ink">{a.job.title}</div>
                  <div className="truncate text-xs text-mute">{a.job.company}</div>
                  {a.follow_up_due && <Badge tone="warn" className="mt-2" pulse>follow up now</Badge>}
                  {a.applied_on && <div className="mt-1 text-[10px] text-faint">applied {fmtDate(a.applied_on)}</div>}
                </motion.button>
              ))}
            </div>
          </div>
        )
      })}
    </div>
  )
}

function Documents({ onOpen }: { onOpen: (id: number) => void }) {
  const { data } = useApi<Doc[]>('/api/career/documents')
  if (!data?.length) return <Panel><Empty title="No documents yet" /></Panel>
  return (
    <Stagger className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {data.map((d) => (
        <Panel key={d.id}>
          <button className="block w-full text-left" onClick={() => onOpen(d.job_id)}>
            <div className="flex items-center gap-2"><FileText className="h-4 w-4 text-cyan" /><span className="truncate text-sm text-ink">{d.title}</span></div>
            <div className="mt-1 text-xs text-faint">{DOC_LABEL[d.kind]} · {fmtDateTime(d.created_at)}</div>
            <div className="mt-2 line-clamp-3 text-xs text-mute">{d.content.slice(0, 240)}</div>
          </button>
        </Panel>
      ))}
    </Stagger>
  )
}

interface Prefs { target_roles: string; location: string; work_arrangement: string; min_salary: string; work_rights: string; notes: string; derived: { on_visa: boolean; years_experience: number; queries: string[] } }
interface ResumeData { name: string; skills: string[]; markdown: string; source_file: string; updated_at: string; years_experience: number; structured: { experience: { title: string; org: string; dates: string; bullets: string[] }[] } }

function ResumeTab() {
  const { data: r, reload } = useApi<ResumeData | null>('/api/career/resume')
  const { data: p } = useApi<Prefs>('/api/career/preferences')
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState<Prefs | null>(null)
  const prefs = form ?? p
  const save = useAction(() => api.put<Prefs>('/api/career/preferences', prefs))
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_420px]">
      <Panel title="Master resume" icon={<FileText className="h-4 w-4" />}>
        {r ? (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-4 text-sm">
              <KeyValue k="Source" v={r.source_file} /><KeyValue k="Updated" v={fmtDateTime(r.updated_at)} /><KeyValue k="Experience" v={`~${r.years_experience} years`} />
            </div>
            <div><div className="label mb-2">Skills ATLAS recognises ({r.skills.length})</div>
              <div className="flex flex-wrap gap-1">{r.skills.map((s) => <Badge key={s} tone="cyan">{s}</Badge>)}</div></div>
            <div><div className="label mb-2">Roles</div>
              {r.structured.experience.map((e, i) => <div key={i} className="text-sm"><span className="text-ink">{e.title}</span> <span className="text-mute">· {e.org} · {e.dates}</span></div>)}</div>
            <details className="rounded-xl border border-line p-3"><summary className="cursor-pointer text-sm text-ink">View full parsed resume</summary>
              <pre className="mt-3 max-h-96 overflow-y-auto whitespace-pre-wrap text-xs text-mute">{r.markdown}</pre></details>
          </div>
        ) : null}
        <div className="mt-4">
          <Dropzone accept=".pdf,.docx,.txt,.md" busy={busy} title={r ? 'Replace master resume' : 'Upload your master resume'} hint="PDF, DOCX or TXT · stays on this computer"
            onFile={async (f) => { setBusy(true); try { const fd = new FormData(); fd.append('file', f); const x = await api.upload<{ skills: string[] }>('/api/career/resume', fd); toast(`Resume loaded · ${x.skills.length} skills recognised`); reload() } catch (e) { toast((e as Error).message, 'error') } finally { setBusy(false) } }} />
        </div>
      </Panel>
      <Panel title="Job preferences" icon={<Target className="h-4 w-4" />}>
        {prefs && (
          <div className="space-y-3">
            <Field label="Target roles" hint="Separate with semicolons"><input className="input" value={prefs.target_roles} onChange={(e) => setForm({ ...prefs, target_roles: e.target.value })} /></Field>
            <Field label="Location"><input className="input" value={prefs.location} onChange={(e) => setForm({ ...prefs, location: e.target.value })} /></Field>
            <Field label="Work arrangement"><input className="input" value={prefs.work_arrangement} onChange={(e) => setForm({ ...prefs, work_arrangement: e.target.value })} /></Field>
            <Field label="Minimum salary (AUD)"><input className="input" value={prefs.min_salary} onChange={(e) => setForm({ ...prefs, min_salary: e.target.value })} /></Field>
            <Field label="Work rights" hint="Used to flag jobs that need citizenship or a clearance"><input className="input" value={prefs.work_rights} onChange={(e) => setForm({ ...prefs, work_rights: e.target.value })} /></Field>
            <Field label="Other notes"><textarea className="input h-20" value={prefs.notes} onChange={(e) => setForm({ ...prefs, notes: e.target.value })} /></Field>
            <div className="rounded-xl border border-line bg-black/20 p-3 text-xs text-mute">
              Search queries: {prefs.derived.queries.join(' · ')}<br />Visa-aware screening: {prefs.derived.on_visa ? 'on' : 'off'}
            </div>
            <ErrorBox error={save.error} />
            <Button variant="primary" busy={save.busy} disabled={!form} onClick={async () => { const x = await save.run(); if (x) { setForm(null); toast('Preferences saved') } }}>Save preferences</Button>
          </div>
        )}
      </Panel>
    </div>
  )
}
