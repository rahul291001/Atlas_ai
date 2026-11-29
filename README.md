# ATLAS — Personal AI Employee

ATLAS is a local-first AI assistant that does real work on your own data. It:

- triages Gmail and drafts replies,
- finds and scores jobs and tailors applications,
- analyses bank statements,
- researches realistic income opportunities,
- plans your day around your tasks and calendar.

It runs entirely on your computer with a free local model (Ollama). Anything external, financial or irreversible waits for your explicit approval.

## Quick start

Double-click **`Start ATLAS.bat`**. It sets up on first run, starts the local AI, and opens <http://127.0.0.1:8000>.

Prerequisites (one-time): Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node 20+, and [Ollama](https://ollama.com) with a model:

```powershell
winget install Ollama.Ollama
ollama pull qwen3:8b
```

Developer mode (auto-reload backend on `:8000`, Vite on `:5173`): `.\dev.ps1`

## First-time setup in the app

| Step | Where |
|---|---|
| Upload your master resume and set job preferences | Career → Resume & preferences |
| Import bank statements (CommBank PDF or CSV) | Finance → Statements |
| Connect Gmail & Google Calendar | Settings → Integrations, or Email Manager |
| Tell ATLAS about yourself | Settings → Memory, or say "remember that …" in the assistant |

Optional keys go in `creds/.env` or `.env` (see `.env.example`). Adzuna is used for Australian job search; everything else needs no key.

## What it can do

Open **AI Assistant** (or press **Ctrl + K** anywhere) and ask, for example:

- "Find five suitable cybersecurity jobs" → live Adzuna + Remotive search, scored against your resume
- "Tailor my resume for job #55" / "write a cover letter for job #55" → fact-checked documents, DOCX export
- "Summarise important emails" / "draft a reply to email #12 saying Thursday works"
- "Analyse my latest bank statement" / "am I spending too much on food?" / "show my subscriptions"
- "Find realistic freelance projects I could complete" / "give me side hustle ideas"
- "Prepare my priorities for tomorrow" / "remind me to call the bank Friday 3pm"
- "Add dentist to my calendar on Tuesday at 10am" → becomes an approval request

Common requests are handled by deterministic rules, which are instant and need no AI. Anything else goes to the local model, which can only act through the same permission-checked tools. Every answer shows an execution trace and the verified tool results.

## Permissions

| Level | Behaviour | Examples |
|---|---|---|
| **Green** | Runs automatically | read and analyse email, score jobs, analyse spending, create tasks, research |
| **Amber** | Runs, logged for review | draft replies, tailored resumes, edit records, learn categories |
| **Red** | Waits for your approval | send email, record an application as submitted, create calendar events, delete records |

- Payments, transfers, purchases and signing agreements don't exist as actions at all.
- Approvals bind to the exact arguments and can't be replayed.
- Every action is in **Automation History → Audit log**.

## Security and privacy

- Binds to `127.0.0.1` only. Rejects foreign `Host` headers and cross-site requests (a custom client header plus origin check).
- Your database, statements, resume and tokens stay in `data/` and `creds/`, both git-ignored.
- The Google refresh token is encrypted with Windows DPAPI under your user account.
- Emails, job ads and web pages are untrusted data:
  - They are fenced off from instructions.
  - Prompt-injection phrases are flagged.
  - After reading such content in a turn, the model is limited to read-only tools.
- Generated resumes, cover letters and proposals are fact-checked against your master resume. Unsupported skills or figures are rejected or flagged.
- Model replies are checked for figures that no tool produced.
- Nightly database backups (last 14 kept) go to `data/backups`.

## Testing

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use synthetic data, a scripted fake model and a mocked Google API, so no real accounts are touched.

## Project layout

```
backend/   FastAPI + SQLAlchemy + Alembic (src/atlas), tests/
frontend/  React + TypeScript + Vite + Tailwind + Motion + Recharts
docs/      architecture.md
data/      your local database, backups, tokens  (git-ignored)
creds/     keys and personal files you supplied   (git-ignored)
```

See [docs/architecture.md](docs/architecture.md) for how it fits together.
