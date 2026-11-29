# ATLAS architecture

## Overview

```
Browser (React UI) ──HTTP /api──▶ FastAPI app (127.0.0.1:8000)
                                   │
            ┌──────────────────────┼─────────────────────────────┐
            ▼                      ▼                             ▼
   Orchestrator            Module APIs (UI actions)        Scheduler worker
   rules → LLM plan               │                       (jobs, retries)
            │                      │                             │
            └──────────▶ Tool gateway (validate · permission · approve · audit) ◀┘
                                   │
          ┌──────────┬─────────────┼────────────┬────────────┬───────────┐
          ▼          ▼             ▼            ▼            ▼           ▼
        Tasks     Email/Gmail   Career       Finance      Income      Calendar
                     │             │            │            │           │
                 Google API   Adzuna/Remotive  PDF/CSV   Freelancer/HN  Google API
                                   SQLite (SQLAlchemy + Alembic)
                          Ollama (local LLM) behind a provider interface
```

## Key ideas

**One gateway for every action.** All actions go through `tools/base.execute`: the assistant's rules, the local model's tool calls, background jobs, and UI buttons that perform sensitive actions. The gateway:
- validates arguments (Pydantic),
- enforces the tool's fixed permission level,
- creates or verifies approvals,
- writes the audit log.

A RED tool runs only with an `Approval` row in status `approved` whose tool and arguments match exactly. Executing it marks the approval as used.

**Deterministic first, model second.** The orchestrator (`orchestrator/engine.py`) handles each request in this order:
1. Tries code rules registered by each module (`@rule`). These are instant and can't hallucinate.
2. If nothing matches, asks the local model to plan tool calls (Ollama native tool calling).
3. Executes calls through the gateway.
4. Records a trace: understand → plan → execute → validate → report.

Model replies are checked for figures no tool produced. Scores, totals, forecasts and reconciliation are always computed in code; the model only plans, summarises and writes drafts.

**Untrusted content.** Emails, job ads and web pages reach the model wrapped in `<untrusted id=…>` fences with a per-call random marker, so the content can't forge the closing fence. Tools that return third-party content set `external=True`. From then on, the model is offered read-only tools only for the rest of that turn.

**Modules.** Each package in `modules/` registers its own tools, rules, briefing section, scheduled jobs and API router on import. Adding a capability means adding a module; the core doesn't change.

| Module | Sources | Highlights |
|---|---|---|
| `mail` | Gmail REST | rule-based triage; summaries and replies by the model; reply checks; send = RED |
| `calendar` | Google Calendar REST | events feed day plans; create = RED with clash preview |
| `career` | Adzuna, Remotive, user URLs (JSON-LD), pasted ads | explainable scoring, visa-aware blockers, fact-checked tailoring, DOCX |
| `finance` | CommBank PDF (account and card), CSV | exact reconciliation, learned categories, recurring and subscription detection, insights |
| `income` | Freelancer.com, HN, Frankfurter FX | fit, effort, effective AUD rate, competition, scam detection, ideas, plans |
| `voice` | faster-whisper, Piper (local) | speech in/out, converse endpoint, mission briefing with figure grounding |
| `venture` | RDAP (domain checks) | canvas, AU launch checklist, pricing maths, site generator, leads, invoices (GST) |
| `life` | - | goals with pace, habit streaks, weekly review job |
| `vault` | Ollama `nomic-embed-text` | chunking, cosine search with keyword fallback, cited answers |

**Memory.** `memory_items` holds six kinds: profile, preference, project, event, context (expires after 24 h) and correction. You can view, edit and delete all of them. Secrets are refused. Approved RED actions are recorded as events. Corrections (email sender categories, transaction categories) are applied to future items.

**Background work.** `services/scheduler.py` keeps each job's schedule, next run and retry counter in `scheduled_jobs` and every run in `job_runs`. A single worker thread runs whatever is due. Failures retry with exponential backoff, then send a notification.

## LLM providers

`llm/base.LLMProvider` is the only interface the app uses. Two implementations exist:
- `OllamaProvider` (default, local, free)
- `OpenAICompatibleProvider` (optional; for LM Studio or a hosted API; off unless configured)

## Data

SQLite in `data/atlas.db`, with migrations under `src/atlas/migrations`, applied automatically at startup. Money is stored as integer cents. All times are stored in UTC and shown in Australia/Melbourne time.
