import { AnimatePresence, MotionConfig } from 'motion/react'
import { useEffect, useState } from 'react'
import { Route, Routes, useLocation } from 'react-router-dom'
import { Background } from './components/fx/Background'
import { CommandPalette } from './components/layout/CommandPalette'
import { Sidebar } from './components/layout/Sidebar'
import { Topbar } from './components/layout/Topbar'
import { Toaster } from './components/Toaster'
import { AssistantPage } from './pages/Assistant'
import { AutomationPage } from './pages/Automation'
import { CareerPage } from './pages/Career'
import { EmailPage } from './pages/Email'
import { FinancePage } from './pages/Finance'
import { IncomePage } from './pages/Income'
import { OverviewPage } from './pages/Overview'
import { SettingsPage } from './pages/Settings'
import { TasksPage } from './pages/Tasks'

export default function App() {
  const location = useLocation()
  const [palette, setPalette] = useState(false)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette((p) => !p) }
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
    </div>
    </MotionConfig>
  )
}
