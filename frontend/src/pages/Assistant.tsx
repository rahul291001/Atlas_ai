import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import {
  ArrowUp, Bot, Brain, CheckCircle2, ChevronDown, CircleDashed, Cpu, ListChecks, MessageSquarePlus, Mic,
  PauseCircle, Trash2, User, XCircle, Zap,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { CoreOrb } from '../components/fx/CoreOrb'
import { Page } from '../components/fx/Motion'
import { resultRenderers } from '../components/results'
import '../components/results'
import { Badge, LevelBadge } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { invalidate, useApi } from '../lib/hooks'
import { timeAgo, titleCase } from '../lib/format'
import type { ChatMessage, Status, Step } from '../lib/types'
import { openVoice } from '../lib/voice'

interface Conv { id: number; title: string; updated_at: string }

const EXAMPLES = [
  'Find five suitable cybersecurity jobs',
  'Analyse my latest bank statement',
  'Summarise important emails',
  'Prepare my priorities for tomorrow',
  'Find realistic freelance projects I could complete',
  'Remind me to follow up with the recruiter Friday 10am',
]

export function AssistantPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const [convId, setConvId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [text, setText] = useState('')
  const [thinking, setThinking] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const { data: convs } = useApi<Conv[]>('/api/assistant/conversations')
  const { data: status } = useApi<Status>('/api/status', { poll: 15000 })
  const llmOk = !!status?.llm.available && !!status?.llm.model_available
  const sentInitial = useRef(false)

  const scrollDown = () => setTimeout(() => scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' }), 60)

  const open = async (id: number) => {
    const c = await api.get<{ messages: ChatMessage[] }>(`/api/assistant/conversations/${id}`)
    setConvId(id)
    setMessages(c.messages)
    scrollDown()
  }

  const send = async (raw?: string) => {
    const body = (raw ?? text).trim()
    if (!body || thinking) return
    setText('')
    const optimistic: ChatMessage = { id: -Date.now(), role: 'user', content: body, steps: [], planner: null, created_at: new Date().toISOString() }
    setMessages((m) => [...m, optimistic])
    setThinking(true)
    scrollDown()
    try {
      const r = await api.post<{ conversation_id: number; message: ChatMessage }>('/api/assistant/message', { text: body, conversation_id: convId })
      setConvId(r.conversation_id)
      setMessages((m) => [...m, r.message])
      invalidate()
    } catch (e) {
      toast((e as Error).message, 'error')
      setMessages((m) => m.filter((x) => x.id !== optimistic.id))
      setText(body)
    } finally {
      setThinking(false)
      scrollDown()
    }
  }

  // Prompt handed over from the command palette / other pages
  useEffect(() => {
    const prompt = (location.state as { prompt?: string } | null)?.prompt
    if (prompt && !sentInitial.current) {
      sentInitial.current = true
      navigate('.', { replace: true, state: null })
      send(prompt)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.state])

  const newChat = () => { setConvId(null); setMessages([]) }

  return (
    <Page>
      <div className="grid h-[calc(100vh-7.5rem)] grid-cols-1 gap-5 xl:grid-cols-[260px_1fr]">
        {/* conversations */}
        <div className="glass hidden flex-col overflow-hidden rounded-2xl xl:flex">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <span className="label">Conversations</span>
            <button onClick={newChat} className="rounded-lg p-1.5 text-mute hover:bg-white/5 hover:text-cyan" title="New conversation">
              <MessageSquarePlus className="h-4 w-4" />
            </button>
          </div>
          <div className="flex-1 space-y-1 overflow-y-auto p-2">
            {!convs?.length && <div className="p-3 text-xs text-faint">No conversations yet.</div>}
            {convs?.map((c) => (
              <div key={c.id} className={clsx('group flex items-center gap-2 rounded-xl px-3 py-2 text-sm transition-colors',
                c.id === convId ? 'bg-gradient-to-r from-cyan/15 to-transparent text-white' : 'text-mute hover:bg-white/[0.03] hover:text-ink')}>
                <button className="min-w-0 flex-1 text-left" onClick={() => open(c.id)}>
                  <div className="truncate">{c.title}</div>
                  <div className="text-[10px] text-faint">{timeAgo(c.updated_at)}</div>
                </button>
                <button className="opacity-0 transition-opacity group-hover:opacity-100 hover:text-stop" title="Delete conversation"
                  onClick={async () => { await api.del(`/api/assistant/conversations/${c.id}`); if (c.id === convId) newChat(); invalidate() }}>
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* chat */}
        <div className="glass relative flex flex-col overflow-hidden rounded-2xl">
          <div ref={scroller} className="flex-1 overflow-y-auto px-4 py-6 md:px-8">
            {!messages.length ? (
              <div className="flex h-full flex-col items-center justify-center text-center">
                <CoreOrb size={190} state={thinking ? 'thinking' : llmOk ? 'idle' : 'offline'} />
                <motion.h2 initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}
                  className="mt-6 font-display text-3xl font-semibold"><span className="text-gradient">What should I work on?</span></motion.h2>
                <p className="mt-2 max-w-lg text-sm text-mute">
                  I run real tools on your data. Anything external, irreversible or financial waits for your approval.
                  {!llmOk && <span className="mt-1 block text-warn">Local AI is offline — built-in commands still work.</span>}
                </p>
                <div className="mt-8 grid w-full max-w-3xl grid-cols-1 gap-2 md:grid-cols-2">
                  {EXAMPLES.map((ex, i) => (
                    <motion.button key={ex} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 + i * 0.05 }}
                      onClick={() => send(ex)}
                      className="glow-border rounded-xl border border-line bg-white/[0.02] px-4 py-3 text-left text-sm text-mute transition-colors hover:text-ink">
                      <Zap className="mb-1 h-3.5 w-3.5 text-cyan" />{ex}
                    </motion.button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="mx-auto max-w-4xl space-y-6">
                <AnimatePresence initial={false}>
                  {messages.map((m) => <Bubble key={m.id} m={m} />)}
                </AnimatePresence>
                {thinking && <ThinkingBubble />}
              </div>
            )}
          </div>

          <div className="border-t border-line bg-abyss/40 p-4">
            <div className="mx-auto flex max-w-4xl items-end gap-3">
              <div className="glow-border is-active relative flex-1 rounded-2xl">
                <textarea value={text} onChange={(e) => setText(e.target.value)} rows={1}
                  onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
                  placeholder="Give ATLAS an instruction…  (Enter to send, Shift+Enter for a new line)"
                  className="max-h-48 min-h-[52px] w-full resize-none rounded-2xl border border-line-strong bg-black/40 px-4 py-3.5 text-sm text-ink outline-none placeholder:text-faint" />
              </div>
              <motion.button whileTap={{ scale: 0.9 }} whileHover={{ scale: 1.05 }} onClick={() => openVoice()} title="Talk (Ctrl+Shift+Space)"
                className="grid h-[52px] w-[52px] shrink-0 place-items-center rounded-2xl border border-cyan/30 bg-cyan/10 text-cyan hover:shadow-[0_0_24px_-6px_rgb(34_211_238)]">
                <Mic className="h-5 w-5" />
              </motion.button>
              <motion.button whileTap={{ scale: 0.9 }} whileHover={{ scale: 1.05 }} onClick={() => send()} disabled={!text.trim() || thinking}
                className="grid h-[52px] w-[52px] shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-cyan to-violet text-void shadow-[0_0_30px_-6px_rgb(34_211_238/0.8)] disabled:opacity-40">
                <ArrowUp className="h-5 w-5" />
              </motion.button>
            </div>
          </div>
        </div>
      </div>
    </Page>
  )
}

function Bubble({ m }: { m: ChatMessage }) {
  const isUser = m.role === 'user'
  const results = m.steps.filter((s) => s.phase === 'execute' && s.status === 'executed' && s.kind && s.kind !== 'text' && resultRenderers[s.kind])
  return (
    <motion.div initial={{ opacity: 0, y: 16, filter: 'blur(6px)' }} animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
      transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
      className={clsx('flex gap-3', isUser && 'flex-row-reverse')}>
      <div className={clsx('grid h-9 w-9 shrink-0 place-items-center rounded-xl border',
        isUser ? 'border-line-strong bg-white/5 text-mute' : 'border-cyan/30 bg-gradient-to-br from-cyan/20 to-violet/20 text-cyan shadow-[0_0_18px_-6px_rgb(34_211_238)]')}>
        {isUser ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
      </div>
      <div className={clsx('min-w-0 max-w-[85%] space-y-3', isUser && 'text-right')}>
        <div className={clsx('inline-block whitespace-pre-wrap rounded-2xl px-4 py-3 text-left text-sm leading-relaxed',
          isUser ? 'rounded-tr-sm border border-violet/25 bg-violet/10 text-ink' : 'rounded-tl-sm border border-line bg-white/[0.03] text-ink')}>
          {m.content}
        </div>
        {!isUser && results.map((s, i) => {
          const R = resultRenderers[s.kind!]
          return (
            <motion.div key={i} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 + i * 0.08 }}
              className="rounded-2xl border border-cyan/15 bg-black/25 p-3">
              <div className="mb-2 flex items-center gap-2 text-[10px] font-medium uppercase tracking-widest text-go">
                <CheckCircle2 className="h-3 w-3" />Verified result · {titleCase(s.tool ?? '')}
              </div>
              <R data={s.data} />
            </motion.div>
          )
        })}
        {!isUser && m.steps.length > 0 && <Trace steps={m.steps} planner={m.planner} />}
      </div>
    </motion.div>
  )
}

function Trace({ steps, planner }: { steps: Step[]; planner: string | null }) {
  const [open, setOpen] = useState(false)
  const execs = steps.filter((s) => s.phase === 'execute')
  return (
    <div className="text-left">
      <button onClick={() => setOpen((o) => !o)} className="flex items-center gap-2 text-xs text-faint hover:text-cyan">
        <Cpu className="h-3.5 w-3.5" />
        Execution trace · {planner === 'llm' ? 'planned by local AI' : planner === 'rules' ? 'deterministic command' : 'no plan'} · {execs.length} action(s)
        <ChevronDown className={clsx('h-3.5 w-3.5 transition-transform', open && 'rotate-180')} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="relative mt-3 space-y-2 border-l border-line-strong pl-5">
              {steps.map((s, i) => (
                <motion.div key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.06 }} className="relative">
                  <span className="absolute -left-[27px] top-0.5 grid h-3.5 w-3.5 place-items-center rounded-full bg-void">{stepIcon(s)}</span>
                  <div className="text-xs">
                    <span className="font-mono uppercase tracking-wider text-cyan/80">{s.phase}</span>
                    {s.phase === 'execute' ? (
                      <span className="ml-2 inline-flex flex-wrap items-center gap-2 text-mute">
                        <span className="font-mono text-ink">{s.tool}</span>
                        {s.level && <LevelBadge level={s.level} />}
                        <Badge tone={s.status === 'executed' ? 'go' : s.status === 'pending_approval' ? 'warn' : 'stop'}>{s.status}</Badge>
                        <span>{s.summary}</span>
                      </span>
                    ) : s.calls ? (
                      <span className="ml-2 text-mute">{s.calls.map((c) => `${c.tool}(${JSON.stringify(c.args)})`).join(', ')}</span>
                    ) : (
                      <span className="ml-2 text-mute">{s.detail}</span>
                    )}
                  </div>
                </motion.div>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function stepIcon(s: Step) {
  if (s.phase === 'understand') return <Brain className="h-3.5 w-3.5 text-violet" />
  if (s.phase === 'plan') return <ListChecks className="h-3.5 w-3.5 text-ice" />
  if (s.phase === 'report') return <CircleDashed className="h-3.5 w-3.5 text-mute" />
  if (s.phase === 'error') return <XCircle className="h-3.5 w-3.5 text-stop" />
  if (s.status === 'executed') return <CheckCircle2 className="h-3.5 w-3.5 text-go" />
  if (s.status === 'pending_approval') return <PauseCircle className="h-3.5 w-3.5 text-warn" />
  return <XCircle className="h-3.5 w-3.5 text-stop" />
}

function ThinkingBubble() {
  const phases = ['Understanding request', 'Planning tool calls', 'Executing', 'Verifying results']
  const [i, setI] = useState(0)
  useEffect(() => { const id = setInterval(() => setI((x) => (x + 1) % phases.length), 1400); return () => clearInterval(id) }, [phases.length])
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="flex items-center gap-4">
      <CoreOrb size={56} state="thinking" />
      <div>
        <AnimatePresence mode="wait">
          <motion.div key={i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
            className="font-mono text-xs uppercase tracking-[0.2em] text-cyan">{phases[i]}…</motion.div>
        </AnimatePresence>
        <div className="shimmer mt-2 h-2 w-56 rounded-full" />
      </div>
    </motion.div>
  )
}
