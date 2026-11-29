import type { ComponentType } from 'react'
import type { Approval, Task } from '../lib/types'
import { TaskRow } from './TaskList'

export interface PreviewProps {
  approval: Approval
  args: Record<string, unknown>
  editing: boolean
  onChange: (args: Record<string, unknown>) => void
}

/** Module-specific previews for approval requests, keyed by tool name. */
export const previewRenderers: Record<string, ComponentType<PreviewProps>> = {}

export function registerPreview(tool: string, c: ComponentType<PreviewProps>) {
  previewRenderers[tool] = c
}

registerPreview('delete_task', ({ approval }) => {
  const t = approval.preview.task as Task | undefined
  if (!t) return <div className="text-sm text-stop">{String(approval.preview.error ?? 'Task not found')}</div>
  return (
    <div className="rounded-xl border border-line bg-black/20 p-2">
      <div className="px-3 pb-1 text-xs text-faint">This task will be permanently deleted:</div>
      <TaskRow t={t} compact />
    </div>
  )
})
