import clsx from 'clsx'
import { motion } from 'motion/react'
import {
  BookOpen, Bot, Briefcase, CalendarCheck2, History, LayoutDashboard, Lightbulb, Mail, Radar, Rocket, Settings, Target, Wallet,
} from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'
import { LogoMark } from '../fx/CoreOrb'
import { useApi } from '../../lib/hooks'
import type { Status } from '../../lib/types'

export const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/mission', label: 'Mission Briefing', icon: Radar },
  { to: '/assistant', label: 'AI Assistant', icon: Bot },
  { to: '/email', label: 'Email Manager', icon: Mail },
  { to: '/career', label: 'Career', icon: Briefcase },
  { to: '/finance', label: 'Finance', icon: Wallet },
  { to: '/income', label: 'Income Opportunities', icon: Lightbulb },
  { to: '/ventures', label: 'Venture Studio', icon: Rocket },
  { to: '/tasks', label: 'Tasks & Calendar', icon: CalendarCheck2 },
  { to: '/goals', label: 'Goals & Habits', icon: Target },
  { to: '/vault', label: 'Knowledge Vault', icon: BookOpen },
  { to: '/automation', label: 'Automation History', icon: History },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export function Sidebar() {
  const { pathname } = useLocation()
  const { data: status } = useApi<Status>('/api/status', { poll: 15000 })
  const llmOk = !!status?.llm.available && !!status?.llm.model_available

  return (
    <aside className="relative z-20 flex h-full w-[248px] shrink-0 flex-col border-r border-line bg-abyss/60 backdrop-blur-xl">
      <div className="app-drag flex items-center gap-3 px-5 pb-6 pt-6">
        <LogoMark size={38} />
        <div>
          <div className="font-display text-xl font-bold tracking-[0.28em] text-gradient">ATLAS</div>
          <div className="font-mono text-[9px] uppercase tracking-[0.3em] text-faint">Personal AI Employee</div>
        </div>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3">
        {NAV.map((item, i) => {
          const active = item.to === '/' ? pathname === '/' : pathname.startsWith(item.to)
          const Icon = item.icon
          return (
            <motion.div key={item.to} initial={{ opacity: 0, x: -16 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.04 * i }}>
              <NavLink to={item.to}
                className={clsx('group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-colors',
                  active ? 'text-white' : 'text-mute hover:text-ink')}>
                {active && (
                  <motion.span layoutId="nav-active" transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                    className="absolute inset-0 rounded-xl border border-cyan/25 bg-gradient-to-r from-cyan/[0.14] via-violet/[0.08] to-transparent shadow-[0_0_30px_-10px_rgb(34_211_238/0.6)]">
                    <span className="absolute left-0 top-1/2 h-6 w-[3px] -translate-y-1/2 rounded-r-full bg-gradient-to-b from-cyan to-violet shadow-[0_0_12px_rgb(34_211_238)]" />
                  </motion.span>
                )}
                <Icon className={clsx('relative h-[18px] w-[18px] transition-all duration-300', active ? 'text-cyan drop-shadow-[0_0_6px_rgb(34_211_238)]' : 'group-hover:scale-110 group-hover:text-ice')} />
                <span className="relative">{item.label}</span>
                {item.to === '/automation' && !!status?.pending_approvals && (
                  <span className="relative ml-auto rounded-full bg-stop/20 px-1.5 text-[10px] font-semibold text-stop">{status.pending_approvals}</span>
                )}
              </NavLink>
            </motion.div>
          )
        })}
      </nav>

      <div className="m-3 rounded-xl border border-line bg-black/20 p-3">
        <div className="mb-2 font-mono text-[9px] uppercase tracking-[0.25em] text-faint">System</div>
        <div className="space-y-1.5 text-xs">
          <Row ok={llmOk} warn={!!status?.llm.available} label={llmOk ? `AI · ${status?.llm.model}` : status?.llm.available ? 'AI · model missing' : 'AI · offline'} />
          <Row ok={!!status?.worker.running} label={status?.worker.running ? 'Automation · running' : 'Automation · stopped'} />
          <Row ok={!!status} label={status ? `Local · v${status.version}` : 'Backend · unreachable'} />
        </div>
      </div>
    </aside>
  )
}

function Row({ ok, label, warn }: { ok: boolean; label: string; warn?: boolean }) {
  const c = ok ? 'bg-go' : warn ? 'bg-warn' : 'bg-stop'
  return (
    <div className="flex items-center gap-2 text-mute">
      <span className="relative flex h-1.5 w-1.5">
        {ok && <span className={clsx('absolute inline-flex h-full w-full animate-ping rounded-full opacity-70', c)} />}
        <span className={clsx('relative inline-flex h-1.5 w-1.5 rounded-full', c)} />
      </span>
      <span className="truncate">{label}</span>
    </div>
  )
}
