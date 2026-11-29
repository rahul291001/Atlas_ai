import { motion } from 'motion/react'
import { Check, Pencil, ShieldAlert, X } from 'lucide-react'
import { useState } from 'react'
import { api } from '../lib/api'
import { useAction } from '../lib/hooks'
import { fmtDateTime, titleCase } from '../lib/format'
import type { Approval } from '../lib/types'
import { previewRenderers } from './previews'
import { Badge, Button, ErrorBox, LevelBadge } from './ui'
import { toast } from './Toaster'

/**
 * A pending RED action. Shows exactly what will happen (tool, arguments and a
 * module-specific preview such as the email that will be sent). Approve runs
 * it on the backend; nothing runs from the browser.
 */
export function ApprovalCard({ a, compact }: { a: Approval; compact?: boolean }) {
  const [editing, setEditing] = useState(false)
  const [args, setArgs] = useState<Record<string, unknown>>(a.args)
  const decide = useAction((approve: boolean, edited?: Record<string, unknown>) =>
    api.post<{ outcome: { status: string; summary: string } }>(`/api/approvals/${a.id}/decision`, { approve, edited_args: edited }))

  const Preview = previewRenderers[a.tool]
  const pending = a.status === 'pending'

  const act = async (approve: boolean) => {
    const r = await decide.run(approve, editing ? args : undefined)
    if (r) toast(r.outcome.summary, r.outcome.status === 'executed' || r.outcome.status === 'rejected' ? 'ok' : 'error')
  }

  return (
    <motion.div layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
      className="relative overflow-hidden rounded-2xl border border-stop/25 bg-gradient-to-br from-stop/[0.07] via-transparent to-violet/[0.05] p-4">
      {pending && <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-stop to-transparent animate-pulse" />}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-stop/30 bg-stop/10 text-stop">
            <ShieldAlert className="h-[18px] w-[18px]" />
          </div>
          <div>
            <div className="text-sm font-medium text-ink">{a.summary}</div>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-faint">
              <span className="font-mono">#{a.id} · {titleCase(a.tool)}</span>
              <span>· requested by {a.requested_by}</span>
              <span>· {fmtDateTime(a.created_at)}</span>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <LevelBadge level={a.level} />
          {!pending && <Badge tone={a.status === 'executed' ? 'go' : a.status === 'rejected' ? 'mute' : 'stop'}>{a.status}</Badge>}
        </div>
      </div>

      {!compact && (
        <div className="mt-4">
          {Preview ? <Preview approval={a} args={args} editing={editing} onChange={setArgs} />
            : editing ? (
              <textarea className="input h-40 font-mono text-xs" value={JSON.stringify(args, null, 2)}
                onChange={(e) => { try { setArgs(JSON.parse(e.target.value)) } catch { /* keep typing */ } }} />
            ) : (
              <pre className="overflow-x-auto rounded-xl border border-line bg-black/30 p-3 font-mono text-xs text-mute">{JSON.stringify(a.preview && Object.keys(a.preview).length ? a.preview : a.args, null, 2)}</pre>
            )}
          {a.request && <div className="mt-2 text-xs text-faint">Original request: “{a.request}”</div>}
          {a.error && !pending && <ErrorBox error={a.error} className="mt-3" />}
        </div>
      )}

      {pending && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button variant="success" icon={<Check className="h-4 w-4" />} busy={decide.busy} onClick={() => act(true)}>
            {editing ? 'Approve edited version' : 'Approve & run'}
          </Button>
          <Button variant="danger" icon={<X className="h-4 w-4" />} disabled={decide.busy} onClick={() => act(false)}>Reject</Button>
          {!compact && (
            <Button variant="ghost" icon={<Pencil className="h-4 w-4" />} onClick={() => { setEditing((e) => !e); setArgs(a.args) }}>
              {editing ? 'Cancel edit' : 'Edit first'}
            </Button>
          )}
        </div>
      )}
      <ErrorBox error={decide.error} className="mt-3" />
    </motion.div>
  )
}
