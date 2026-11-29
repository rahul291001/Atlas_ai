import { AnimatePresence, MotionConfig } from 'motion/react'
import { useEffect, useState } from 'react'
import { Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Background } from './components/fx/Background'
import { CommandPalette } from './components/layout/CommandPalette'
import { Sidebar } from './components/layout/Sidebar'
import { Topbar } from './components/layout/Topbar'
import { Toaster } from './components/Toaster'
import { VoiceHUD } from './components/VoiceHUD'
import { closeVoice, loadVoicePrefs, openVoice, announce, useVoice } from './lib/voice'
import { AssistantPage } from './pages/Assistant'
import { GoalsPage } from './pages/Goals'
import { MissionPage } from './pages/Mission'
import { VaultPage } from './pages/Vault'
import { VenturesPage } from './pages/Ventures'
import { AutomationPage } from './pages/Automation'
import { CareerPage } from './pages/Career'
import { EmailPage } from './pages/Email'
import { FinancePage } from './pages/Finance'
import { IncomePage } from './pages/Income'
import { OverviewPage } from './pages/Overview'
import { SettingsPage } from './pages/Settings'
import { TasksPage } from './pages/Tasks'

interface DesktopBridge { isDesktop: boolean; onCommand?: (cb: (cmd: string, payload?: unknown) => void) => () => void }

export default function App() {
  const location = useLocation()
  const navigate = useNavigate()
  const voice = useVoice()
  const [palette, setPalette] = useState(false)

  // Desktop shell bridge: global hotkey, spoken alerts, morning briefing.
  useEffect(() => {
    loadVoicePrefs()
    const d = (window as unknown as { atlasDesktop?: DesktopBridge }).atlasDesktop
    if (!d?.onCommand) return
    return d.onCommand((cmd, payload) => {
      if (cmd === 'voice') voice.open ? closeVoice() : openVoice()
      if (cmd === 'navigate' && typeof payload === 'string') navigate(payload)
      if (cmd === 'speak' && typeof payload === 'string') announce(payload)
      if (cmd === 'palette') setPalette(true)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voice.open])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette((p) => !p) }
      if (e.ctrlKey && e.shiftKey && e.code === 'Space') { e.preventDefault(); openVoice() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <MotionConfig reducedMotion="user">
    <div className="flex h-full">
      <Background />
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onCommand={() => setPalette(true)} />
        <main className="relative flex-1 overflow-y-auto overflow-x-hidden">
          <AnimatePresence mode="wait">
            <Routes location={location} key={location.pathname}>
              <Route path="/" element={<OverviewPage />} />
              <Route path="/assistant" element={<AssistantPage />} />
              <Route path="/mission" element={<MissionPage />} />
              <Route path="/ventures" element={<VenturesPage />} />
              <Route path="/goals" element={<GoalsPage />} />
              <Route path="/vault" element={<VaultPage />} />
              <Route path="/email" element={<EmailPage />} />
              <Route path="/career" element={<CareerPage />} />
              <Route path="/finance" element={<FinancePage />} />
              <Route path="/income" element={<IncomePage />} />
              <Route path="/tasks" element={<TasksPage />} />
              <Route path="/automation" element={<AutomationPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<OverviewPage />} />
            </Routes>
          </AnimatePresence>
        </main>
      </div>
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
      <Toaster />
      <VoiceHUD />
    </div>
    </MotionConfig>
  )
}
