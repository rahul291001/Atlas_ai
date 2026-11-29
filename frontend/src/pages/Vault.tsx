import { motion } from 'motion/react'
import { BookOpen, FileText, NotebookPen, Search, Sparkles, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Dropzone } from '../components/Dropzone'
import { Page, Stagger } from '../components/fx/Motion'
import { Badge, Button, Empty, ErrorBox, Modal, PageHeader, Panel } from '../components/ui'
import { toast } from '../components/Toaster'
import { api } from '../lib/api'
import { useAction, useApi } from '../lib/hooks'
import { timeAgo } from '../lib/format'

interface Doc { id: number; title: string; kind: string; filename: string; embedded: boolean; chars: number; preview: string; updated_at: string; text?: string }
interface Answer { answer: string; method: string; sources: { doc_id: number; title: string; text: string; score: number }[] }

export function VaultPage() {
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState('')
  const { data: docs, reload } = useApi<Doc[]>(`/api/vault/docs${filter ? `?q=${encodeURIComponent(filter)}` : ''}`)
  const ask = useAction(() => api.post<Answer>('/api/vault/ask', { question: q }))
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [note, setNote] = useState({ title: '', text: '' })
  const save = useAction(() => api.post('/api/vault/notes', note))
  const [uploading, setUploading] = useState(false)
  const [open, setOpen] = useState<Doc | null>(null)
  const del = useAction((id: number) => api.del(`/api/vault/docs/${id}`))
  return (
    <Page>
      <PageHeader eyebrow="Knowledge" title={<>Knowledge <span className="text-gradient">Vault</span></>}
        subtitle="Your notes and documents, searchable by meaning and answerable by the local AI — with sources. Nothing leaves this computer." />
      <Panel glow active>
        <div className="flex gap-3">
          <div className="relative flex-1"><Sparkles className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-cyan" />
            <input className="input pl-9 text-base" placeholder="Ask your vault — e.g. “When does my visa expire?”" value={q} onChange={(e) => setQ(e.target.value)}
              onKeyDown={async (e) => { if (e.key === 'Enter' && q.trim().length > 2) setAnswer((await ask.run()) ?? null) }} /></div>
          <Button variant="primary" busy={ask.busy} disabled={q.trim().length < 3} onClick={async () => setAnswer((await ask.run()) ?? null)}>Ask</Button>
        </div>
        <ErrorBox error={ask.error} className="mt-3" />
        {answer && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-4 space-y-3">
            <div className="whitespace-pre-wrap rounded-xl border border-cyan/20 bg-cyan/[0.05] p-4 text-sm leading-relaxed text-ink">{answer.answer}</div>
            <div className="grid gap-2 md:grid-cols-3">
              {answer.sources.slice(0, 6).map((s, i) => (
                <div key={i} className="rounded-xl border border-line bg-black/20 p-3 text-xs">
                  <div className="mb-1 flex justify-between"><span className="text-cyan">[{i + 1}] {s.title}</span><span className="text-faint">{s.score.toFixed(2)}</span></div>
                  <div className="line-clamp-4 text-mute">{s.text}</div>
                </div>
              ))}
            </div>
          </motion.div>
        )}
      </Panel>
      <div className="mt-5 grid gap-5 xl:grid-cols-[1fr_380px]">
        <Panel title={`Documents & notes (${docs?.length ?? 0})`} icon={<BookOpen className="h-4 w-4" />}
          action={<div className="relative"><Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-faint" /><input className="input !w-52 !py-1 pl-7 text-xs" placeholder="Filter" value={filter} onChange={(e) => setFilter(e.target.value)} /></div>}>
          {docs?.length ? (
            <Stagger className="grid gap-3 md:grid-cols-2">
              {docs.map((d) => (
                <motion.div key={d.id} className="group rounded-xl border border-line bg-white/[0.02] p-3 transition-colors hover:border-cyan/30">
                  <button className="block w-full text-left" onClick={async () => setOpen(await api.get<Doc>(`/api/vault/docs/${d.id}`))}>
                    <div className="flex items-center gap-2">{d.kind === 'file' ? <FileText className="h-4 w-4 text-violet" /> : <NotebookPen className="h-4 w-4 text-cyan" />}
                      <span className="truncate text-sm text-ink">{d.title}</span></div>
                    <div className="mt-1 line-clamp-2 text-xs text-faint">{d.preview}</div>
                  </button>
                  <div className="mt-2 flex items-center gap-2 text-[10px] text-faint">
                    <span>{timeAgo(d.updated_at)}</span><span>· {(d.chars / 1000).toFixed(1)}k chars</span>
                    {!d.embedded && <Badge tone="warn">keyword only</Badge>}
                    <button className="ml-auto opacity-0 transition-opacity group-hover:opacity-100 hover:text-stop" onClick={async () => { if (confirm(`Delete “${d.title}”?`)) { await del.run(d.id); reload() } }}><Trash2 className="h-3.5 w-3.5" /></button>
                  </div>
                </motion.div>
              ))}
            </Stagger>
          ) : <Empty icon={<BookOpen className="h-5 w-5" />} title="Your vault is empty">Add notes, or drop in PDFs — certifications, visa letters, course notes, contracts.</Empty>}
        </Panel>
        <div className="space-y-5">
          <Panel title="Add documents"><Dropzone accept=".pdf,.docx,.txt,.md" multiple busy={uploading} title="Drop files here" hint="PDF, DOCX, TXT, Markdown · up to 20 MB"
            onFile={async (f) => { setUploading(true); try { const fd = new FormData(); fd.append('file', f); await api.upload('/api/vault/upload', fd); toast(`${f.name} added`); reload() } catch (e) { toast((e as Error).message, 'error') } finally { setUploading(false) } }} /></Panel>
          <Panel title="New note" icon={<NotebookPen className="h-4 w-4" />}>
            <input className="input mb-2" placeholder="Title" value={note.title} onChange={(e) => setNote({ ...note, title: e.target.value })} />
            <textarea className="input h-36" placeholder="Write anything you want ATLAS to remember and search…" value={note.text} onChange={(e) => setNote({ ...note, text: e.target.value })} />
            <Button className="mt-2" variant="primary" busy={save.busy} disabled={note.text.trim().length < 3} onClick={async () => { await save.run(); setNote({ title: '', text: '' }); reload(); toast('Saved') }}>Save note</Button>
          </Panel>
        </div>
      </div>
      <Modal open={!!open} onClose={() => setOpen(null)} title={open?.title ?? ''} wide>
        <pre className="max-h-[70vh] overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-ink">{open?.text}</pre>
      </Modal>
    </Page>
  )
}
