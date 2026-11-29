import clsx from 'clsx'
import { motion } from 'motion/react'
import { CalendarClock, Inbox, Play, Receipt, Rocket, Square, Target, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Empty, Panel } from '../components/ui'
import { HoloOrb } from '../components/VoiceHUD'
import { useApi } from '../lib/hooks'
import { fmtDay, fmtMoney } from '../lib/format'
import { speak, stopSpeaking, useVoice } from '../lib/voice'
import { ScoreRing } from './Overview'

interface MissionData {
  greeting: string; name: string; date: string; part_of_day: string; facts: string[]; headline: string
  events: { title: string; start_time: string | null; end_time: string | null }[]
  emails: { id: number; subject: string; from_name: string; category_label: string }[]
  priorities: string[]
  jobs: { id: number; title: string; company: string; score: number }[]
  bills: { merchant: string; amount: number; date: string }[]
  overdue: { title: string }[]
  script: { text: string; method: string }
}

export function MissionPage() {
  const { data: m } = useApi<MissionData>('/api/voice/mission')
  const v = useVoice()
  const nav = useNavigate()
  const loc = useLocation()
  const [playing, setPlaying] = useState(false)
  const [spoken, setSpoken] = useState(0)
  const autoplayed = useRef(false)

  const play = async () => {
    if (!m) return
    setPlaying(true)
    setSpoken(0)
    const words = m.script.text.split(/\s+/).length
    const started = Date.now()
    const iv = setInterval(() => setSpoken(Math.min(words, Math.floor((Date.now() - started) / 330))), 120)
    await speak(m.script.text)
    clearInterval(iv)
    setSpoken(words)
    setPlaying(false)
  }

  useEffect(() => {
    if (m && !autoplayed.current && new URLSearchParams(loc.search).get('autoplay') === '1') {
      autoplayed.current = true
      play()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [m])
  useEffect(() => () => stopSpeaking(), [])

  const words = m?.script.text.split(/\s+/) ?? []
  return (
    <Page>
      <div className="relative mb-8 overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-deep/90 via-abyss/70 to-void/50 p-8 noise">
        <div className="absolute -right-32 -top-32 h-96 w-96 rounded-full bg-cyan/10 blur-3xl" />
        <div className="absolute -bottom-40 left-1/4 h-96 w-96 rounded-full bg-violet/15 blur-3xl" />
        <div className="relative flex flex-col items-center gap-8 lg:flex-row">
          <HoloOrb mode={playing ? (v.mode === 'speaking' ? 'speaking' : 'thinking') : 'idle'} level={v.level} size={230} />
          <div className="min-w-0 flex-1">
            <div className="mb-2 flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.35em] text-cyan/80">
              <span className="h-px w-8 bg-gradient-to-r from-cyan to-transparent" />Mission briefing · {m ? fmtDay(m.date) : '…'}
            </div>
            <h1 className="font-display text-4xl font-semibold md:text-5xl"><span className="text-gradient">{m?.greeting ?? 'Preparing…'}.</span></h1>
            <p className="mt-4 max-w-3xl text-lg leading-relaxed">
              {words.map((w, i) => (
                <span key={i} className={clsx('transition-colors duration-300', i < spoken ? 'text-white' : playing ? 'text-faint' : 'text-ink/85')}>{w} </span>
              ))}
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              {playing ? (
                <button onClick={() => { stopSpeaking(); setPlaying(false) }} className="flex items-center gap-2 rounded-xl border border-line-strong px-5 py-2.5 text-sm text-ink hover:border-cyan/50">
                  <Square className="h-4 w-4" />Stop
                </button>
              ) : (
                <motion.button whileTap={{ scale: 0.95 }} onClick={play} disabled={!m}
                  className="flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan to-violet px-5 py-2.5 text-sm font-semibold text-void shadow-[0_0_30px_-6px_rgb(34_211_238)]">
                  <Play className="h-4 w-4" />Play briefing
                </motion.button>
              )}
              {m && <Badge tone="mute">{m.script.method === 'llm' ? 'phrased by local AI · figures verified' : 'composed from your data'}</Badge>}
            </div>
          </div>
        </div>
      </div>

      {m && (
        <Stagger className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          <Panel title="Today's schedule" icon={<CalendarClock className="h-4 w-4" />}>
            {m.events.length ? m.events.map((e, i) => (
              <div key={i} className="flex gap-3 py-1 text-sm"><span className="w-24 font-mono text-xs text-violet">{e.start_time ? `${e.start_time}–${e.end_time}` : 'all day'}</span><span className="text-ink">{e.title}</span></div>
            )) : <Empty title="Nothing scheduled" />}
          </Panel>
          <Panel title="Top priorities" icon={<Target className="h-4 w-4" />} action={<button className="text-xs text-faint hover:text-cyan" onClick={() => nav('/tasks')}>Tasks →</button>}>
            {m.priorities.length ? (
              <ol className="space-y-2">{m.priorities.map((p, i) => (
                <li key={i} className="flex items-center gap-3 text-sm"><span className="grid h-6 w-6 place-items-center rounded-full bg-gradient-to-br from-cyan/40 to-violet/40 font-mono text-[11px]">{i + 1}</span><span className="text-ink">{p}</span></li>))}</ol>
            ) : <Empty title="A clear day" />}
            {m.overdue.length > 0 && <div className="mt-3 flex items-center gap-2 text-xs text-stop"><TriangleAlert className="h-3.5 w-3.5" />{m.overdue.length} overdue</div>}
          </Panel>
          <Panel title="Needs your attention" icon={<Inbox className="h-4 w-4" />} action={<button className="text-xs text-faint hover:text-cyan" onClick={() => nav('/email')}>Inbox →</button>}>
            {m.emails.length ? m.emails.map((e) => (
              <div key={e.id} className="py-1.5"><div className="truncate text-sm text-ink">{e.subject}</div><div className="text-xs text-faint">{e.from_name} · {e.category_label}</div></div>
            )) : <Empty title="Inbox is calm" />}
          </Panel>
          <Panel title="Career" icon={<Rocket className="h-4 w-4" />} action={<button className="text-xs text-faint hover:text-cyan" onClick={() => nav('/career')}>Career →</button>}>
            {m.jobs.length ? m.jobs.map((j) => (
              <div key={j.id} className="flex items-center gap-3 py-1.5"><ScoreRing score={j.score} size={34} /><div className="min-w-0"><div className="truncate text-sm text-ink">{j.title}</div><div className="truncate text-xs text-faint">{j.company}</div></div></div>
            )) : <Empty title="No new matches" />}
          </Panel>
          <Panel title="Money" icon={<Receipt className="h-4 w-4" />} action={<button className="text-xs text-faint hover:text-cyan" onClick={() => nav('/finance')}>Finance →</button>}>
            {m.bills.length ? m.bills.map((b, i) => (
              <div key={i} className="flex justify-between py-1 text-sm"><span className="text-ink">{b.merchant}</span><span className="text-mute">{fmtMoney(b.amount)} · {fmtDay(b.date)}</span></div>
            )) : <Empty title="No bills due soon" />}
          </Panel>
          <Panel title="Everything ATLAS checked" icon={<Target className="h-4 w-4" />}>
            <ul className="space-y-1.5 text-xs text-mute">{m.facts.map((f, i) => <li key={i}>• {f}</li>)}</ul>
          </Panel>
        </Stagger>
      )}
    </Page>
  )
}
