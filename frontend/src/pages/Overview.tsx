import clsx from 'clsx'
import { motion } from 'motion/react'
import {
  Activity, ArrowRight, Briefcase, CalendarClock, Inbox, Mail, Mic, Radar, ShieldAlert, Sparkles, Wallet, Workflow,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApprovalCard } from '../components/ApprovalCard'
import { CoreOrb } from '../components/fx/CoreOrb'
import { CountUp, Page, Stagger, Typewriter } from '../components/fx/Motion'
import { Badge, Empty, LevelBadge, Panel, Skeleton } from '../components/ui'
import { useApi } from '../lib/hooks'
import { fmtDay, fmtMoney, timeAgo, timeUntil, titleCase } from '../lib/format'
import type { Approval, BriefingSection, Job, Overview, Status } from '../lib/types'
import { openVoice } from '../lib/voice'

export function OverviewPage() {
  const nav = useNavigate()
  const { data, loading } = useApi<Overview>('/api/overview', { poll: 30000 })
  const { data: status } = useApi<Status>('/api/status', { poll: 15000 })
  const { data: approvals } = useApi<Approval[]>('/api/approvals?status=pending', { poll: 15000 })
  const { data: jobs } = useApi<{ jobs: Job[]; worker: { running: boolean } }>('/api/automation/jobs', { poll: 30000 })

  const b = data?.briefing
  const section = (key: string) => b?.sections.find((s) => s.key === key)
  const llmOk = !!status?.llm.available && !!status?.llm.model_available

  return (
    <Page>
      {/* Hero */}
      <div className="relative mb-8 overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-deep/80 via-abyss/60 to-void/40 p-8 noise">
        <div className="absolute -right-24 -top-24 h-80 w-80 rounded-full bg-violet/20 blur-3xl" />
        <div className="absolute -bottom-32 left-1/3 h-72 w-72 rounded-full bg-cyan/10 blur-3xl" />
        <div className="relative flex flex-col items-start gap-8 lg:flex-row lg:items-center">
          <div className="hidden shrink-0 lg:block"><CoreOrb size={150} state={llmOk ? 'idle' : 'offline'} /></div>
          <div className="min-w-0 flex-1">
            <motion.div initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }}
              className="mb-2 flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.3em] text-cyan/80">
              <span className="h-px w-6 bg-gradient-to-r from-cyan to-transparent" />Daily briefing · {b ? fmtDay(b.date) : '…'}
            </motion.div>
            {b ? (
              <>
                <h1 className="font-display text-4xl font-semibold tracking-tight md:text-5xl">
                  <span className="text-gradient">{b.greeting}.</span>
                </h1>
                <p className="mt-3 max-w-3xl text-lg text-ink/90"><Typewriter text={b.headline} /></p>
              </>
            ) : (
              <div className="space-y-3"><Skeleton className="h-12 w-96" /><Skeleton className="h-6 w-[32rem]" /></div>
            )}
            <div className="mt-5 flex flex-wrap gap-2">
              <button onClick={() => openVoice()} className="flex items-center gap-2 rounded-full bg-gradient-to-r from-cyan to-violet px-4 py-1.5 text-xs font-semibold text-void shadow-[0_0_24px_-6px_rgb(34_211_238)]">
                <Mic className="h-3.5 w-3.5" />Talk to ATLAS
              </button>
              <button onClick={() => nav('/mission?autoplay=1')} className="flex items-center gap-2 rounded-full border border-cyan/40 bg-cyan/10 px-3.5 py-1.5 text-xs text-ink hover:border-cyan">
                <Radar className="h-3.5 w-3.5 text-cyan" />Play mission briefing
              </button>
              {['Prepare my priorities for tomorrow', 'Summarise important emails', 'Find five suitable cybersecurity jobs'].map((p) => (
                <button key={p} onClick={() => nav('/assistant', { state: { prompt: p } })}
                  className="group flex items-center gap-2 rounded-full border border-line bg-white/[0.03] px-3.5 py-1.5 text-xs text-mute transition-all hover:border-cyan/40 hover:text-ink">
                  <Sparkles className="h-3 w-3 text-cyan" />{p}<ArrowRight className="h-3 w-3 -translate-x-1 opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100" />
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {loading && !data ? (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-36" />)}</div>
      ) : (
        <Stagger className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-12">
          {/* Stats row */}
          <MiniStat className="xl:col-span-3" label="Important emails" icon={<Mail className="h-4 w-4" />} section={section('email')}
            value={(section('email')?.items.length ?? 0)} onClick={() => nav('/email')} tone="cyan" />
          <MiniStat className="xl:col-span-3" label="Career matches" icon={<Briefcase className="h-4 w-4" />} section={section('career')}
            value={(section('career')?.items.length ?? 0)} onClick={() => nav('/career')} tone="violet" />
          <FinanceStat className="xl:col-span-3" section={section('finance')} onClick={() => nav('/finance')} />
          <MiniStat className="xl:col-span-3" label="Pending approvals" icon={<ShieldAlert className="h-4 w-4" />}
            value={data?.pending_approvals ?? 0} onClick={() => nav('/automation?tab=approvals')} tone={data?.pending_approvals ? 'stop' : 'go'} />

          {/* Deadlines */}
          <Panel className="xl:col-span-5" title="Upcoming deadlines" icon={<CalendarClock className="h-4 w-4" />}
            action={<LinkBtn onClick={() => nav('/tasks')}>Tasks</LinkBtn>}>
            <SectionList section={section('tasks')} calendar={section('calendar')} />
          </Panel>

          {/* Important emails */}
          <Panel className="xl:col-span-7" title="Important emails" icon={<Inbox className="h-4 w-4" />}
            action={<LinkBtn onClick={() => nav('/email')}>Inbox</LinkBtn>}>
            <GenericItems section={section('email')} empty="No important emails waiting." render={(it) => (
              <div className="flex items-center gap-3">
                <Badge tone={it.urgent ? 'stop' : 'cyan'}>{titleCase(String(it.category ?? 'email'))}</Badge>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm text-ink">{String(it.subject ?? '')}</div>
                  <div className="truncate text-xs text-faint">{String(it.from_name || it.from_addr || '')}</div>
                </div>
                {Boolean(it.needs_reply) && <Badge tone="warn">needs reply</Badge>}
              </div>
            )} />
          </Panel>

          {/* Career */}
          <Panel className="xl:col-span-7" title="Career opportunities" icon={<Briefcase className="h-4 w-4" />}
            action={<LinkBtn onClick={() => nav('/career')}>Career</LinkBtn>}>
            <GenericItems section={section('career')} empty="No scored jobs yet." render={(it) => (
              <div className="flex items-center gap-3">
                <ScoreRing score={Number(it.score ?? 0)} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm text-ink">{String(it.title ?? '')}</div>
                  <div className="truncate text-xs text-faint">{String(it.company ?? '')} · {String(it.location ?? '')}</div>
                </div>
                {it.salary_text ? <span className="text-xs text-mute">{String(it.salary_text)}</span> : null}
              </div>
            )} />
          </Panel>

          {/* Approvals */}
          <Panel className="xl:col-span-5" title="Waiting for you" icon={<ShieldAlert className="h-4 w-4" />}>
            {approvals?.length ? (
              <div className="space-y-3">{approvals.slice(0, 3).map((a) => <ApprovalCard key={a.id} a={a} compact />)}</div>
            ) : <Empty title="Nothing needs approval">Sensitive actions appear here before anything happens.</Empty>}
          </Panel>

          {/* Automations */}
          <Panel className="xl:col-span-5" title="Active automations" icon={<Workflow className="h-4 w-4" />}
            action={<LinkBtn onClick={() => nav('/automation?tab=jobs')}>Manage</LinkBtn>}>
            <div className="space-y-2">
              {jobs?.jobs.filter((j) => j.enabled).map((j) => (
                <div key={j.name} className="flex items-center gap-3 text-sm">
                  <span className={clsx('h-1.5 w-1.5 rounded-full', j.last_status === 'error' ? 'bg-stop' : 'bg-go shadow-[0_0_8px_rgb(52_211_153)]')} />
                  <span className="flex-1 truncate text-ink">{titleCase(j.name)}</span>
                  <span className="text-xs text-faint">{timeUntil(j.next_run)}</span>
                </div>
              ))}
              {!jobs?.worker.running && <div className="text-xs text-warn">Background worker is not running.</div>}
            </div>
          </Panel>

          {/* Recent activity */}
          <Panel className="xl:col-span-7" title="Recent activity" icon={<Activity className="h-4 w-4" />}
            action={<LinkBtn onClick={() => nav('/automation')}>Audit log</LinkBtn>}>
            {data?.recent_activity.length ? (
              <div className="space-y-1">
                {data.recent_activity.slice(0, 8).map((e, i) => (
                  <motion.div key={e.id} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.04 }}
                    className="flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm hover:bg-white/[0.02]">
                    <span className={clsx('h-1.5 w-1.5 shrink-0 rounded-full', e.result === 'ok' ? 'bg-go' : e.result === 'pending' ? 'bg-warn' : 'bg-stop')} />
                    <span className="w-14 shrink-0 font-mono text-[10px] uppercase text-faint">{e.actor}</span>
                    <span className="flex-1 truncate text-mute">{e.detail || titleCase(e.action)}</span>
                    <LevelBadge level={e.level} />
                    <span className="w-16 shrink-0 text-right text-[10px] text-faint">{timeAgo(e.ts)}</span>
                  </motion.div>
                ))}
              </div>
            ) : <Empty title="No activity yet" />}
          </Panel>
        </Stagger>
      )}
    </Page>
  )
}

function LinkBtn({ children, onClick }: { children: ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="group flex items-center gap-1 text-xs text-faint hover:text-cyan">
      {children}<ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
    </button>
  )
}

function MiniStat({ label, value, icon, onClick, tone, className, section }: {
  label: string; value: number; icon: ReactNode; onClick: () => void; tone: 'cyan' | 'violet' | 'go' | 'stop'; className?: string; section?: BriefingSection
}) {
  const colors = { cyan: 'text-cyan from-cyan/25', violet: 'text-violet from-violet/25', go: 'text-go from-go/25', stop: 'text-stop from-stop/25' }[tone]
  const notConnected = section?.status === 'not_connected'
  return (
    <Panel className={className}>
      <button onClick={onClick} className="block w-full text-left">
        <div className={clsx('pointer-events-none absolute -right-8 -top-8 h-28 w-28 rounded-full bg-gradient-to-br to-transparent blur-2xl', colors)} />
        <div className="flex items-center justify-between"><span className="label">{label}</span><span className={colors.split(' ')[0]}>{icon}</span></div>
        <div className="mt-3 font-display text-4xl font-semibold text-white">{notConnected ? '—' : <CountUp value={value} />}</div>
        <div className="mt-1 truncate text-xs text-mute">{notConnected ? section?.note : section?.headline ?? ' '}</div>
      </button>
    </Panel>
  )
}

function FinanceStat({ section, onClick, className }: { section?: BriefingSection; onClick: () => void; className?: string }) {
  const s = section?.items[0] as { net?: number; month?: string; income?: number; expenses?: number; complete?: boolean } | undefined
  return (
    <Panel className={className}>
      <button onClick={onClick} className="block w-full text-left">
        <div className="pointer-events-none absolute -right-8 -top-8 h-28 w-28 rounded-full bg-gradient-to-br from-go/25 to-transparent blur-2xl" />
        <div className="flex items-center justify-between"><span className="label">Cash flow {s?.month ? `· ${s.month}` : ''}{s && s.complete === false ? ' · partial' : ''}</span><Wallet className="h-4 w-4 text-go" /></div>
        <div className={clsx('mt-3 font-display text-4xl font-semibold', (s?.net ?? 0) < 0 ? 'text-stop' : 'text-white')}>
          {s?.net !== undefined ? <CountUp value={s.net} format={(n) => fmtMoney(n, true)} /> : '—'}
        </div>
        <div className="mt-1 truncate text-xs text-mute">{section?.status === 'not_connected' ? section.note : section?.headline ?? 'Import a statement to start.'}</div>
      </button>
    </Panel>
  )
}

function SectionList({ section, calendar }: { section?: BriefingSection; calendar?: BriefingSection }) {
  const items = [
    ...(calendar?.items ?? []).map((e) => ({ title: String(e.title), when: String(e.start_time ?? 'all day'), kind: 'event', overdue: false })),
    ...(section?.items ?? []).map((t) => ({ title: String(t.title), when: t.due_time ? String(t.due_time) : fmtDay(String(t.due_date)), kind: 'task', overdue: Boolean(t.overdue) })),
  ]
  if (!items.length) return <Empty title="All clear">No overdue or due-today items.</Empty>
  return (
    <div className="space-y-1.5">
      {items.slice(0, 8).map((it, i) => (
        <div key={i} className="flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm">
          <span className={clsx('w-20 shrink-0 font-mono text-xs', it.overdue ? 'text-stop' : 'text-cyan')}>{it.overdue ? 'OVERDUE' : it.when}</span>
          <span className="flex-1 truncate text-ink">{it.title}</span>
          <Badge tone={it.kind === 'event' ? 'violet' : 'mute'}>{it.kind}</Badge>
        </div>
      ))}
    </div>
  )
}

function GenericItems({ section, render, empty }: { section?: BriefingSection; render: (it: Record<string, unknown>) => ReactNode; empty: string }) {
  if (!section) return <Empty title="Module loading" />
  if (section.status === 'not_connected') return <Empty title="Not connected yet">{section.note}</Empty>
  if (section.status === 'error') return <Empty title="Couldn't load">{section.note}</Empty>
  if (!section.items.length) return <Empty title={empty} />
  return <div className="space-y-2.5">{section.items.slice(0, 6).map((it, i) => <div key={i}>{render(it)}</div>)}</div>
}

export function ScoreRing({ score, size = 40 }: { score: number; size?: number }) {
  const r = 16, c = 2 * Math.PI * r
  const color = score >= 75 ? '#34d399' : score >= 55 ? '#22d3ee' : score >= 40 ? '#fbbf24' : '#fb7185'
  return (
    <div className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}>
      <svg viewBox="0 0 40 40" className="absolute inset-0 -rotate-90">
        <circle cx="20" cy="20" r={r} fill="none" stroke="rgb(148 163 255 / 0.12)" strokeWidth="3" />
        <motion.circle cx="20" cy="20" r={r} fill="none" stroke={color} strokeWidth="3" strokeLinecap="round"
          strokeDasharray={c} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - score / 100) }}
          transition={{ duration: 1.2, ease: [0.16, 1, 0.3, 1] }} style={{ filter: `drop-shadow(0 0 4px ${color})` }} />
      </svg>
      <span className="font-mono text-[11px] font-semibold" style={{ color }}>{Math.round(score)}</span>
    </div>
  )
}
