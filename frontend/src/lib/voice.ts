// Global voice engine: records speech (auto-stops on silence), sends it to the
// local backend for transcription + the assistant, and plays ATLAS's spoken
// replies. Exposes live audio levels so the HUD orb can react.
import { useSyncExternalStore } from 'react'
import { api } from './api'
import { invalidate } from './hooks'

export type VoiceMode = 'idle' | 'listening' | 'thinking' | 'speaking'
export interface VoiceState {
  open: boolean
  mode: VoiceMode
  level: number
  heard: string
  reply: string
  error: string | null
  continuous: boolean
  conversationId: number | null
  history: { who: 'you' | 'atlas'; text: string }[]
}

let state: VoiceState = { open: false, mode: 'idle', level: 0, heard: '', reply: '', error: null, continuous: true, conversationId: null, history: [] }
const subs = new Set<() => void>()
const set = (p: Partial<VoiceState>) => { state = { ...state, ...p }; subs.forEach((s) => s()) }
export const useVoice = () => useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb) }, () => state)

let ctx: AudioContext | null = null
const audioCtx = () => (ctx ??= new AudioContext())
let currentAudio: HTMLAudioElement | null = null
let recorder: MediaRecorder | null = null
let stream: MediaStream | null = null
let raf = 0
let voiceName: string | undefined
let rate = 1

export async function loadVoicePrefs() {
  try {
    const s = await api.get<{ prefs: { voice: string; rate: string } }>('/api/voice/status')
    voiceName = s.prefs.voice
    rate = Number(s.prefs.rate) || 1
  } catch { /* backend offline */ }
}

function meter(analyser: AnalyserNode) {
  const buf = new Uint8Array(analyser.fftSize)
  const tick = () => {
    analyser.getByteTimeDomainData(buf)
    let sum = 0
    for (const v of buf) { const x = (v - 128) / 128; sum += x * x }
    set({ level: Math.min(1, Math.sqrt(sum / buf.length) * 4) })
    raf = requestAnimationFrame(tick)
  }
  cancelAnimationFrame(raf)
  tick()
}

/** Speak text with ATLAS's neural voice. Resolves when finished (or stopped). */
export async function speak(text: string): Promise<void> {
  if (!text.trim()) return
  stopSpeaking()
  set({ mode: 'speaking' })
  try {
    const res = await fetch('/api/voice/speak', {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-atlas-client': 'atlas-web' },
      body: JSON.stringify({ text, voice: voiceName }),
    })
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? 'Voice unavailable')
    const url = URL.createObjectURL(await res.blob())
    const audio = new Audio(url)
    audio.playbackRate = rate
    currentAudio = audio
    const ac = audioCtx()
    const src = ac.createMediaElementSource(audio)
    const analyser = ac.createAnalyser()
    analyser.fftSize = 512
    src.connect(analyser)
    analyser.connect(ac.destination)
    meter(analyser)
    await audio.play()
    await new Promise<void>((resolve) => { audio.onended = () => resolve(); audio.onpause = () => resolve() })
    URL.revokeObjectURL(url)
  } catch (e) {
    set({ error: (e as Error).message })
  } finally {
    cancelAnimationFrame(raf)
    if (currentAudio) currentAudio = null
    set({ mode: 'idle', level: 0 })
  }
}

export function stopSpeaking() {
  if (currentAudio) { currentAudio.pause(); currentAudio = null }
}

/** Record until the speaker goes quiet, then run the full conversation turn. */
export async function listen(): Promise<void> {
  stopSpeaking()
  set({ error: null, heard: '', mode: 'listening' })
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
  } catch {
    set({ mode: 'idle', error: 'Microphone access was blocked. Allow it in Windows privacy settings.' })
    return
  }
  const ac = audioCtx()
  const src = ac.createMediaStreamSource(stream)
  const analyser = ac.createAnalyser()
  analyser.fftSize = 1024
  src.connect(analyser)
  meter(analyser)

  const chunks: Blob[] = []
  recorder = new MediaRecorder(stream, { mimeType: 'audio/webm;codecs=opus' })
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data)
  const done = new Promise<void>((r) => { recorder!.onstop = () => r() })
  recorder.start(250)

  // Voice activity: stop 1.3 s after speech ends; give up after 4 s of initial silence; cap at 20 s.
  const started = performance.now()
  let spoke = false
  let quietSince = performance.now()
  await new Promise<void>((resolve) => {
    const iv = setInterval(() => {
      const now = performance.now()
      if (state.level > 0.06) { spoke = true; quietSince = now }
      const silent = now - quietSince
      if ((spoke && silent > 1300) || (!spoke && now - started > 4000) || now - started > 20000 || state.mode !== 'listening') {
        clearInterval(iv)
        resolve()
      }
    }, 80)
  })
  if (recorder.state !== 'inactive') recorder.stop()
  await done
  cancelAnimationFrame(raf)
  stream.getTracks().forEach((t) => t.stop())
  set({ level: 0 })
  if (!spoke) { set({ mode: 'idle' }); return }

  set({ mode: 'thinking' })
  const form = new FormData()
  form.append('file', new Blob(chunks, { type: 'audio/webm' }), 'speech.webm')
  try {
    const qsv = state.conversationId ? `?conversation_id=${state.conversationId}` : ''
    const r = await api.upload<{ heard: string; reply: string; speech: string; conversation_id: number }>(`/api/voice/converse${qsv}`, form)
    const history = [...state.history]
    if (r.heard) history.push({ who: 'you', text: r.heard })
    if (r.reply || r.speech) history.push({ who: 'atlas', text: r.reply || r.speech })
    set({ heard: r.heard, reply: r.reply, conversationId: r.conversation_id ?? state.conversationId, history: history.slice(-12) })
    invalidate()
    await speak(r.speech)
    const stop = /\b(stop|thanks atlas|thank you atlas|that's all|goodbye|bye)\b/i.test(r.heard)
    if (stop) { closeVoice(); return }
    if (state.open && state.continuous && r.heard) await listen()
  } catch (e) {
    set({ mode: 'idle', error: (e as Error).message })
  }
}

export function openVoice(autoListen = true) {
  set({ open: true, error: null })
  loadVoicePrefs()
  if (autoListen && state.mode === 'idle') listen()
}

export function closeVoice() {
  stopSpeaking()
  if (recorder && recorder.state !== 'inactive') recorder.stop()
  stream?.getTracks().forEach((t) => t.stop())
  set({ open: false, mode: 'idle', level: 0 })
}

export function setContinuous(v: boolean) { set({ continuous: v }) }

/** Speak a briefing script while showing it in the HUD (no listening afterwards). */
export async function announce(text: string, showHud = false) {
  if (showHud) set({ open: true, reply: text, heard: '' })
  await speak(text)
}
