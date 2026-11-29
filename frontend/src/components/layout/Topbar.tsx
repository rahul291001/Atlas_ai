import clsx from 'clsx'
import { AnimatePresence, motion } from 'motion/react'
import { Bell, CheckCheck, Command, Mic, ShieldAlert } from 'lucide-react'
import { openVoice, useVoice } from '../../lib/voice'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../lib/api'
import { invalidate, useApi } from '../../lib/hooks'
import { timeAgo } from '../../lib/format'
import type { Notification, Status } from '../../lib/types'

const isDesktop = typeof window !== 'undefined' && !!(window as unknown as { atlasDesktop?: { isDesktop: boolean } }).atlasDesktop?.isDesktop

export function Topbar({ onCommand }: { onCommand: () => void }) {
  const [clock, setClock] = useState(new Date())
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const { data: notes } = useApi<{ unread: number; items: Notification[] }>('/api/notifications', { poll: 20000 })
  const { data: status } = useApi<Status>('/api/status', { poll: 15000 })

  useEffect(() => {
    const id = setInterval(() => setClock(new Date()), 1000)
    return () => clearInterval(id)
  }, [])

  return (
    <header className={clsx('relative z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-line bg-abyss/40 px-6 backdrop-blur-xl',
      isDesktop && 'app-drag pr-[150px]')}>
      <button onClick={onCommand}
        className="group flex w-full max-w-xl items-center gap-3 rounded-xl border border-line bg-black/25 px-4 py-2 text-left text-sm text-faint transition-all hover:border-cyan/40 hover:shadow-[0_0_24px_-10px_rgb(34_211_238/0.8)]">
        <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-cyan opacity-60" /><span className="relative h-2 w-2 rounded-full bg-cyan" /></span>
        <span className="flex-1 truncate group-hover:text-mute">Ask ATLAS to do something…</span>
        <kbd className="flex items-center gap-1 rounded-md border border-line px-1.5 py-0.5 font-mono text-[10px] text-mute"><Command className="h-3 w-3" />K</kbd>
      </button>

      <div className="flex items-center gap-3">
        <TalkButton />
        {!!status?.pending_approvals && (
          <motion.button initial={{ scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} onClick={() => nav('/automation?tab=approvals')}
            className="flex items-center gap-2 rounded-xl border border-stop/40 bg-stop/10 px-3 py-1.5 text-xs font-medium text-stop shadow-[0_0_20px_-8px_rgb(251_113_133)] hover:bg-stop/20">
            <ShieldAlert className="h-4 w-4" />{status.pending_approvals} awaiting approval
          </motion.button>
        )}
        <div className="hidden text-right md:block">
          <div className="font-mono text-sm tabular-nums text-ink">{clock.toLocaleTimeString('en-AU', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</div>
          <div className="font-mono text-[10px] uppercase tracking-widest text-faint">{clock.toLocaleDateString('en-AU', { weekday: 'short', day: '2-digit', month: 'short' })} · MEL</div>
        </div>
        <div className="relative">
          <button onClick={() => setOpen((o) => !o)} className="relative rounded-xl border border-line p-2 text-mute transition-colors hover:border-cyan/40 hover:text-ink">
            <Bell className="h-[18px] w-[18px]" />
            {!!notes?.unread && (
              <span className="absolute -right-1 -top-1 grid h-4 min-w-4 place-items-center rounded-full bg-gradient-to-r from-cyan to-violet px-1 text-[9px] font-bold text-void">{notes.unread}</span>
            )}
          </button>
          <AnimatePresence>
            {open && (
              <>
                <div className="fixed inset-0" onClick={() => setOpen(false)} />
                <motion.div initial={{ opacity: 0, y: -8, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -8, scale: 0.97 }}
                  className="glass absolute right-0 top-12 w-96 overflow-hidden rounded-2xl">
                  <div className="flex items-center justify-between border-b border-line px-4 py-3">
                    <span className="font-display text-sm font-semibold">Notifications</span>
                    <button className="flex items-center gap-1 text-xs text-mute hover:text-cyan"
                      onClick={async () => { await api.post('/api/notifications/read-all'); invalidate() }}>
                      <CheckCheck className="h-3.5 w-3.5" />Mark all read
                    </button>
                  </div>
                  <div className="max-h-96 overflow-y-auto">
                    {!notes?.items.length && <div className="px-4 py-8 text-center text-sm text-faint">No notifications yet.</div>}
                    {notes?.items.map((n) => (
                      <button key={n.id}
                        onClick={async () => { await api.post(`/api/notifications/${n.id}/read`); invalidate(); setOpen(false); if (n.link) nav(n.link) }}
                        className={clsx('block w-full border-b border-line/60 px-4 py-3 text-left transition-colors hover:bg-white/[0.03]', !n.read && 'bg-cyan/[0.04]')}>
                        <div className="flex items-center justify-between gap-2">
                          <span className={clsx('text-sm', n.read ? 'text-mute' : 'text-ink')}>{n.title}</span>
                          <span className="shrink-0 text-[10px] text-faint">{timeAgo(n.created_at)}</span>
                        </div>
                        {n.body && <div className="mt-0.5 line-clamp-2 text-xs text-faint">{n.body}</div>}
                      </button>
                    ))}
                  </div>
                </motion.div>
              </>
            )}
          </AnimatePresence>
        </div>
      </div>
    </header>
  )
}

function TalkButton() {
  const v = useVoice()
  const active = v.open && v.mode !== 'idle'
  return (
    <motion.button whileTap={{ scale: 0.92 }} onClick={() => openVoice()} title="Talk to ATLAS (Ctrl+Shift+Space)"
      className={clsx('relative flex items-center gap-2 overflow-hidden rounded-xl border px-3 py-1.5 text-xs font-medium transition-all',
        active ? 'border-magenta/60 bg-magenta/15 text-white' : 'border-cyan/30 bg-gradient-to-r from-cyan/10 to-violet/10 text-ink hover:border-cyan/60 hover:shadow-[0_0_22px_-8px_rgb(34_211_238)]')}>
      <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-cyan opacity-60" /><span className="relative h-2 w-2 rounded-full bg-cyan" /></span>
      <Mic className="h-4 w-4" />Talk
    </motion.button>
  )
}
