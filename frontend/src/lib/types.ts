export type Level = 'green' | 'amber' | 'red'
export type Priority = 'low' | 'medium' | 'high' | 'urgent'

export interface Task {
  id: number
  title: string
  notes: string
  priority: Priority
  status: 'open' | 'in_progress' | 'done' | 'cancelled'
  due_date: string | null
  due_time: string | null
  remind_at: string | null
  source: string
  source_ref: string | null
  tags: string[]
  overdue: boolean
  created_at: string
  completed_at: string | null
}

export interface Step {
  phase: 'understand' | 'plan' | 'execute' | 'report' | 'error'
  detail?: string
  planner?: string
  model?: string
  round?: number
  calls?: { tool: string; args: Record<string, unknown>; reason: string }[]
  // execute
  status?: 'executed' | 'failed' | 'pending_approval' | 'invalid' | 'refused' | 'rejected'
  tool?: string
  level?: Level
  summary?: string
  approval_id?: number | null
  args?: Record<string, unknown>
  ok?: boolean
  kind?: string
  data?: unknown
  error?: string | null
  reason?: string
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  steps: Step[]
  planner: string | null
  created_at: string
}

export interface Approval {
  id: number
  created_at: string
  tool: string
  args: Record<string, unknown>
  summary: string
  preview: Record<string, unknown>
  level: Level
  status: 'pending' | 'approved' | 'rejected' | 'executed' | 'failed' | 'expired'
  requested_by: string
  request: string
  decided_at: string | null
  result: Record<string, unknown> | null
  error: string | null
}

export interface AuditEvent {
  id: number
  ts: string
  actor: string
  action: string
  level: Level
  request: string
  args: Record<string, unknown>
  data_accessed: string[]
  approval_status: string
  approval_id: number | null
  result: 'ok' | 'error' | 'pending' | 'rejected'
  detail: string
  error: string | null
  duration_ms: number | null
}

export interface BriefingSection {
  key: string
  title: string
  items: Record<string, unknown>[]
  headline: string | null
  status: 'ok' | 'not_connected' | 'error'
  note: string
}

export interface Briefing {
  greeting: string
  date: string
  headline: string
  sections: BriefingSection[]
  sources: string[]
}

export interface Overview {
  briefing: Briefing
  recent_activity: AuditEvent[]
  pending_approvals: number
}

export interface LlmStatus {
  provider: string
  available: boolean
  model: string
  model_available: boolean
  models: string[]
  detail: string
}

export interface Integration {
  connected: boolean
  detail?: string
  account?: string
  [k: string]: unknown
}

export interface Status {
  version: string
  llm: LlmStatus
  worker: { running: boolean }
  integrations: Record<string, Integration>
  locale: { timezone: string; currency: string; date_order: string }
  pending_approvals: number
}

export interface MemoryItem {
  id: number
  kind: 'profile' | 'preference' | 'project' | 'event' | 'context' | 'correction'
  key: string
  value: string
  source: string
  expires_at: string | null
  created_at: string
  updated_at: string
}

export interface Notification {
  id: number
  created_at: string
  kind: string
  title: string
  body: string
  link: string | null
  read: boolean
}

export interface Job {
  name: string
  description: string
  schedule: string
  enabled: boolean
  max_attempts: number
  attempt: number
  last_status: string | null
  next_run: string | null
  last_run: string | null
}

export interface JobRun {
  id: number
  job: string
  trigger: string
  attempt: number
  started_at: string
  finished_at: string | null
  status: 'running' | 'ok' | 'error' | 'skipped'
  summary: string
  error: string | null
  duration_ms: number | null
}

export interface DayPlan {
  day: string
  label: string
  summary: string
  calendar_note: string
  overdue: Task[]
  scheduled: Task[]
  due: Task[]
  focus: Task[]
  upcoming: Task[]
  events: { title: string; start_time?: string; end_time?: string; location?: string }[]
  fixed: { time: string | null; end: string | null; title: string; type: 'event' | 'task'; task_id?: number }[]
  flexible: { title: string; type: string; task_id: number; priority: Priority; reason: string }[]
}
