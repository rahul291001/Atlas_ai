import clsx from 'clsx'
import { motion } from 'motion/react'
import { ExternalLink, Mic } from 'lucide-react'
import { useRef, useState } from 'react'
import { Stagger } from '../components/fx/Motion'
import { Button, Empty, ErrorBox, Panel, Stat } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { titleCase } from '../lib/format'
import { speak } from '../lib/voice'
import type { JobItem } from './Career'

interface Market {
  jobs: number; days: number; entry_level: number; salary_median: number | null; salary_samples: number; strong_matches: number; average_score: number | null
  arrangement: Record<string, number>; top_skills: { skill: string; share: number; have: boolean }[]
  learning_plan: { skill: string; why: string; resources: { title: string; url: string }[] }[]
}

export function MarketTab() {
  const { data: m } = useApi<Market>('/api/career/market')
  const tasks = useAction(() => api.post<{ tasks_created: number }>('/api/career/learning-plan/tasks'))
  if (!m) return null
  if (!m.jobs) return <Panel><Empty title="No recent jobs yet">Scan the job boards first — the snapshot is built from what ATLAS has seen.</Empty></Panel>
  return (
    <div className="space-y-5">
      <Stagger className="grid gap-5 md:grid-cols-4">
        <Stat label={`Jobs seen · ${m.days} days`} tone="cyan" value={String(m.jobs)} sub={`${m.entry_level} entry-level`} />
        <Stat label="Strong matches" tone="go" value={String(m.strong_matches)} sub={m.average_score ? `average score ${m.average_score}` : undefined} />
        <Stat label="Median salary" tone="violet" value={m.salary_median ? `$${Math.round(m.salary_median / 1000)}k` : '—'} sub={`${m.salary_samples} ads stated one`} />
        <Stat label="Arrangement" tone="warn" value={`${m.arrangement.hybrid ?? 0} hybrid`} sub={`${m.arrangement.remote ?? 0} remote · ${m.arrangement.onsite ?? 0} onsite`} />
      </Stagger>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Most-requested skills">
          <div className="space-y-2">
            {m.top_skills.map((s) => (
              <div key={s.skill}>
                <div className="flex justify-between text-xs"><span className={s.have ? 'text-ink' : 'text-warn'}>{s.skill} {s.have ? '✓' : '— gap'}</span><span className="text-mute">{Math.round(s.share * 100)}%</span></div>
                <div className="mt-0.5 h-1.5 rounded-full bg-white/5">
                  <motion.div className={clsx('h-full rounded-full', s.have ? 'bg-[#0891b2]' : 'bg-[#d97706]')} initial={{ width: 0 }} animate={{ width: `${s.share * 100}%` }} transition={{ duration: 0.8 }} />
                </div>
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="Your learning plan" action={<Button size="sm" variant="primary" busy={tasks.busy}
          onClick={async () => { const r = await tasks.run(); if (r) toast(`${r.tasks_created} study tasks added, one per week`) }}>Add as weekly tasks</Button>}>
          {m.learning_plan.length ? m.learning_plan.map((p) => (
            <div key={p.skill} className="border-b border-line/50 py-2.5 last:border-0">
              <div className="text-sm text-ink">{p.skill}</div><div className="text-xs text-faint">{p.why}</div>
              {p.resources.map((r) => <a key={r.url} href={r.url} target="_blank" rel="noreferrer noopener" className="mt-1 flex items-center gap-1 text-xs text-cyan hover:underline">{r.title} <ExternalLink className="h-3 w-3" /></a>)}
            </div>
          )) : <Empty title="No gaps found">Your skills cover what the market is asking for.</Empty>}
        </Panel>
      </div>
    </div>
  )
}

interface Interview {
  id: number; role: string; status: string; turns: { role: string; text: string; feedback?: string }[]
  feedback: { summary?: string; scores?: Record<string, number>; strengths?: string[]; improve?: string[] }
}

export function InterviewTab() {
  const { data: jobs } = useApi<JobItem[]>('/api/career/jobs?limit=30')
  const [s, setS] = useState<Interview | null>(null)
  const [text, setText] = useState('')
  const [jobId, setJobId] = useState('')
  const [recording, setRecording] = useState(false)
  const stopRef = useRef<(() => void) | null>(null)
  const start = useAction(() => api.post<Interview>('/api/career/interviews', { job_id: jobId ? Number(jobId) : null }))
  const ans = useAction((t: string) => api.post<Interview>(`/api/career/interviews/${s!.id}/answer`, { text: t }))
  const fin = useAction(() => api.post<Interview>(`/api/career/interviews/${s!.id}/finish`))

  const submit = async (t: string) => {
    const r = await ans.run(t)
    if (r) {
      setS(r)
      setText('')
      const q = r.turns.filter((x) => x.role === 'interviewer').slice(-1)[0]
      if (q && r.turns[r.turns.length - 1].role === 'interviewer') speak(q.text)
    }
  }

  const voiceAnswer = async () => {
    setRecording(true)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const rec = new MediaRecorder(stream)
      const chunks: Blob[] = []
      rec.ondataavailable = (e) => chunks.push(e.data)
      const stopped = new Promise((r) => (rec.onstop = r))
      rec.start()
      const timer = setTimeout(() => rec.state !== 'inactive' && rec.stop(), 120000)
      stopRef.current = () => rec.state !== 'inactive' && rec.stop()
      await stopped
      clearTimeout(timer)
      stream.getTracks().forEach((t) => t.stop())
      const fd = new FormData()
      fd.append('file', new Blob(chunks, { type: 'audio/webm' }), 'answer.webm')
      const r = await api.upload<{ text: string }>('/api/voice/transcribe', fd)
      setText((prev) => (prev ? prev + ' ' : '') + r.text)
    } catch (e) {
      toast((e as Error).message, 'error')
    } finally {
      setRecording(false)
      stopRef.current = null
    }
  }

  if (!s) return (
    <Panel title="Mock interview">
      <div className="max-w-xl space-y-3">
        <div className="text-sm text-mute">ATLAS plays the hiring manager, asks realistic questions for the role (out loud), coaches you after each answer and scores the interview at the end. Answer by typing or by voice.</div>
        <select className="input" value={jobId} onChange={(e) => setJobId(e.target.value)}>
          <option value="" className="bg-abyss">General — Junior Cybersecurity Analyst</option>
          {jobs?.map((j) => <option key={j.id} value={j.id} className="bg-abyss">{j.title} · {j.company}</option>)}
        </select>
        <Button variant="primary" busy={start.busy} onClick={async () => { const r = await start.run(); if (r) { setS(r); speak(r.turns[0].text) } }}>Start interview</Button>
        <ErrorBox error={start.error} />
      </div>
    </Panel>
  )

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
      <Panel title={`Interview · ${s.role}`}>
        <div className="max-h-[55vh] space-y-3 overflow-y-auto pr-2">
          {s.turns.map((t, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
              className={clsx('rounded-2xl p-3 text-sm', t.role === 'interviewer' ? 'mr-12 border border-cyan/20 bg-cyan/[0.05]' : 'ml-12 border border-violet/25 bg-violet/10')}>
              <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-faint">{t.role === 'interviewer' ? 'Interviewer' : 'You'}</div>
              <div className="whitespace-pre-wrap text-ink">{t.text}</div>
              {t.feedback && <div className="mt-2 border-t border-line pt-2 text-xs text-go">Coach: {t.feedback}</div>}
            </motion.div>
          ))}
        </div>
        {s.status === 'active' && (
          <div className="mt-4 space-y-2">
            <textarea className="input h-28" placeholder="Your answer… (try STAR: situation, task, action, result)" value={text} onChange={(e) => setText(e.target.value)} />
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" busy={ans.busy} disabled={!text.trim()} onClick={() => submit(text)}>Answer</Button>
              {recording ? <Button variant="danger" onClick={() => stopRef.current?.()}>Stop recording</Button>
                : <Button icon={<Mic className="h-4 w-4" />} onClick={voiceAnswer}>Answer by voice</Button>}
              <Button variant="ghost" busy={fin.busy} onClick={async () => { const r = await fin.run(); if (r) { setS(r); if (r.feedback.summary) speak(r.feedback.summary) } }}>Finish & get feedback</Button>
            </div>
            <ErrorBox error={ans.error || fin.error} />
          </div>
        )}
      </Panel>
      <Panel title="Scorecard">
        {s.status === 'finished' ? (
          <div className="space-y-3 text-sm">
            {s.feedback.scores && Object.entries(s.feedback.scores).map(([k, v]) => (
              <div key={k}>
                <div className="flex justify-between text-xs"><span className="text-ink">{titleCase(k)}</span><span className="text-mute">{v}/5</span></div>
                <div className="mt-0.5 h-1.5 rounded-full bg-white/5"><div className="h-full rounded-full bg-gradient-to-r from-cyan to-violet" style={{ width: `${(Number(v) / 5) * 100}%` }} /></div>
              </div>
            ))}
            {s.feedback.strengths?.map((x, i) => <div key={i} className="text-xs text-go">+ {x}</div>)}
            {s.feedback.improve?.map((x, i) => <div key={i} className="text-xs text-warn">→ {x}</div>)}
            <div className="text-mute">{s.feedback.summary}</div>
            <Button size="sm" onClick={() => setS(null)}>New interview</Button>
          </div>
        ) : <div className="text-sm text-faint">Answer a few questions, then finish to get scored feedback.</div>}
      </Panel>
    </div>
  )
}
