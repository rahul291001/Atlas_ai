"""Core background jobs: reminders, backups, memory housekeeping."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.config import Settings
from atlas.db import utcnow
from atlas.models import Task
from atlas.services.backup import backup_database
from atlas.services.memory import purge_expired
from atlas.services.notify import notify
from atlas.services.scheduler import JobOutput, job


@job("task_reminders", "interval:60", "Send reminders for tasks whose reminder time has arrived.")
def task_reminders(session: Session, settings: Settings, params: dict) -> JobOutput:
    due = list(session.scalars(
        select(Task).where(Task.remind_at.is_not(None), Task.remind_at <= utcnow(), Task.reminded.is_(False),
                           Task.status.in_(("open", "in_progress")))
    ))
    for t in due:
        when = f" at {t.due_time}" if t.due_time else ""
        notify(session, "reminder", f"Reminder: {t.title}", f"Due {t.due_date or 'soon'}{when}.", link="/tasks",
               commit=False)
        t.reminded = True
    session.commit()
    return JobOutput(f"Sent {len(due)} reminder(s).", {"task_ids": [t.id for t in due]}, skipped=not due)


@job("database_backup", "daily:03:00", "Snapshot the ATLAS database (keeps the last 14).")
def database_backup(session: Session, settings: Settings, params: dict) -> JobOutput:
    path = backup_database(settings)
    if path is None:
        return JobOutput("No file database to back up.", skipped=True)
    return JobOutput(f"Backed up to {path.name}.", {"file": path.name})


@job("memory_housekeeping", "daily:04:00", "Remove expired temporary task context from memory.")
def memory_housekeeping(session: Session, settings: Settings, params: dict) -> JobOutput:
    n = purge_expired(session)
    return JobOutput(f"Removed {n} expired memory item(s).", {"removed": n}, skipped=n == 0)
