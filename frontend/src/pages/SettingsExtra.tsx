import clsx from 'clsx'
import { HeartPulse, Lock, Mic, Play } from 'lucide-react'
import { useState } from 'react'
import { Badge, Button, ErrorBox, Field, Panel, StatusDot } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { fmtDateTime } from '../lib/format'
import { loadVoicePrefs, openVoice, speak } from '../lib/voice'

interface VoiceStatus { voices: { id: string; label: string; installed: boolean }[]; stt_model: string
  prefs: { voice: string; speak_replies: boolean; speak_alerts: boolean; morning_briefing: boolean; rate: string } }

export function VoiceSettings() {
  const { data, reload } = useApi<VoiceStatus>('/api/voice/status')
  const set = useAction((body: object) => api.put('/api/voice/prefs', body))
  if (!data) return null
  const p = data.prefs
  const toggle = async (k: string, v: boolean) => { await set.run({ [k]: v }); reload(); loadVoicePrefs() }
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="ATLAS voice" icon={<Mic className="h-4 w-4" />}>
        <div className="space-y-2">
          {data.voices.map((v) => (
            <div key={v.id} className={clsx('flex items-center gap-3 rounded-xl border p-3 transition-colors', p.voice === v.id ? 'border-cyan/50 bg-cyan/[0.06]' : 'border-line')}>
              <button className="flex-1 text-left" disabled={!v.installed} onClick={async () => { await set.run({ voice: v.id }); reload(); loadVoicePrefs() }}>
                <div className="text-sm text-ink">{v.id[0].toUpperCase() + v.id.slice(1)}</div><div className="text-xs text-faint">{v.label}</div>
              </button>
              {p.voice === v.id && <Badge tone="cyan">active</Badge>}
              <Button size="sm" variant="ghost" icon={<Play className="h-3.5 w-3.5" />} disabled={!v.installed}
                onClick={async () => { await set.run({ voice: v.id }); await loadVoicePrefs(); reload(); speak('Good evening. All systems are online, and I have your briefing ready whenever you are.') }}>Preview</Button>
            </div>
          ))}
        </div>
        <Field label={`Speaking speed: ${Number(p.rate).toFixed(2)}×`}>
          <input type="range" min={0.8} max={1.3} step={0.05} defaultValue={Number(p.rate)} className="w-full accent-cyan"
            onChange={async (e) => { await set.run({ rate: Number(e.target.value) }); loadVoicePrefs() }} />
        </Field>
        <div className="mt-3 text-xs text-faint">Neural voices (Piper) and speech recognition (Whisper {data.stt_model}) run locally — your voice never leaves this computer.</div>
        <Button className="mt-4" variant="primary" icon={<Mic className="h-4 w-4" />} onClick={() => openVoice()}>Talk to ATLAS now</Button>
      </Panel>
      <Panel title="When ATLAS speaks">
        {([
          ['speak_replies', 'Speak replies in voice conversations', p.speak_replies],
          ['speak_alerts', 'Announce urgent alerts out loud (urgent email, budget check-ins, reminders)', p.speak_alerts],
          ['morning_briefing', 'Open with a spoken mission briefing the first time each morning', p.morning_briefing],
        ] as [string, string, boolean][]).map(([k, label, on]) => (
          <label key={k} className="flex cursor-pointer items-center justify-between gap-4 border-b border-line/50 py-3 last:border-0">
            <span className="text-sm text-ink">{label}</span>
            <button onClick={() => toggle(k, !on)} className={clsx('relative h-6 w-11 shrink-0 rounded-full border transition-colors', on ? 'border-cyan/50 bg-cyan/20' : 'border-line bg-white/5')}>
              <span className={clsx('absolute top-0.5 h-4 w-4 rounded-full transition-all', on ? 'right-0.5 bg-cyan shadow-[0_0_10px_rgb(34_211_238)]' : 'left-0.5 bg-faint')} />
            </button>
          </label>
        ))}
        <div className="mt-3 text-xs text-faint">Hotkey: <span className="font-mono text-ink">Ctrl + Shift + Space</span> opens voice mode from anywhere in Windows (desktop app).</div>
      </Panel>
    </div>
  )
}

interface SelfCheck { healthy: boolean; actions_this_week: number; errors_this_week: number; checks: { name: string; ok: boolean; detail: string }[] }

export function HealthAndBackups() {
  const { data: sc, reload } = useApi<SelfCheck>('/api/health/self-check')
  const { data: enc, reload: reloadEnc } = useApi<{ folder: string; items: { name: string; size: number; created: string }[] }>('/api/backups/encrypted')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const make = useAction(() => api.post<{ file: string }>('/api/backups/encrypted', { password: pw }))
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="System health" icon={<HeartPulse className="h-4 w-4" />} action={<Button size="sm" variant="ghost" onClick={reload}>Re-check</Button>}>
        {sc && (
          <div className="space-y-2">
            <div className={clsx('mb-2 text-sm', sc.healthy ? 'text-go' : 'text-warn')}>{sc.healthy ? 'All systems healthy' : 'Some things need attention'}</div>
            {sc.checks.map((c) => <div key={c.name} className="flex items-center justify-between text-sm"><StatusDot ok={c.ok} label={c.name} /><span className="text-xs text-faint">{c.detail}</span></div>)}
            <div className="pt-2 text-xs text-faint">{sc.actions_this_week} actions logged this week · {sc.errors_this_week} errors. A full report arrives every Sunday.</div>
          </div>
        )}
      </Panel>
      <Panel title="Encrypted off-site backup" icon={<Lock className="h-4 w-4" />}>
        <div className="space-y-2">
          <div className="text-xs text-mute">Encrypts your database and documents with AES-256 using a password only you know, and saves it to <span className="text-ink">{enc?.folder}</span>. Without the password the file is useless — store it in your password manager.</div>
          <input type="password" className="input" placeholder="Backup password (10+ characters)" value={pw} onChange={(e) => setPw(e.target.value)} />
          <input type="password" className="input" placeholder="Confirm password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
          <Button variant="primary" busy={make.busy} disabled={pw.length < 10 || pw !== pw2}
            onClick={async () => { const r = await make.run(); if (r) { toast('Encrypted backup saved'); setPw(''); setPw2(''); reloadEnc() } }}>Create encrypted backup</Button>
          <ErrorBox error={make.error} />
          {enc?.items.slice(0, 5).map((b) => <div key={b.name} className="flex justify-between text-xs"><span className="font-mono text-ink">{b.name}</span><span className="text-faint">{(b.size / 1024 / 1024).toFixed(1)} MB · {fmtDateTime(b.created)}</span></div>)}
          <div className="text-[11px] text-faint">Restore: <span className="font-mono">python -m atlas restore &lt;file&gt;</span> (decrypts into data/restore — never overwrites your live data).</div>
        </div>
      </Panel>
    </div>
  )
}
