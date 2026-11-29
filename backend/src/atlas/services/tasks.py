"""Task management business logic. Used by the API, the orchestrator tools and the worker."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from atlas.core.clock import local_to_utc_naive, today as local_today
from atlas.db import utcnow
from atlas.models import Task

Priority = Literal["low", "medium", "high", "urgent"]
Status = Literal["open", "in_progress", "done", "cancelled"]
PRIORITY_RANK = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
ACTIVE = ("open", "in_progress")


class TaskError(ValueError):
    pass


def _priority_order():
    return case(PRIORITY_RANK, value=Task.priority, else_=9)


def create_task(
    session: Session,
    *,
    title: str,
    notes: str = "",
    priority: Priority = "medium",
    due_date: date | None = None,
    due_time: str | None = None,
    remind_at: datetime | None = None,
    source: str = "user",
    source_ref: str | None = None,
    tags: list[str] | None = None,
    commit: bool = True,
) -> Task:
    title = title.strip()
    if not title:
        raise TaskError("task title cannot be empty")
    if priority not in PRIORITY_RANK:
        raise TaskError(f"invalid priority {priority}")
    if remind_at is None and due_date is not None and due_time:
        hh, mm = (int(x) for x in due_time.split(":"))
        # Default reminder: 30 minutes before a timed task.
        remind_at = local_to_utc_naive(datetime.combine(due_date, time(hh, mm)) - timedelta(minutes=30))
    task = Task(
        title=title[:300],
        notes=notes,
        priority=priority,
        due_date=due_date,
        due_time=due_time,
        remind_at=remind_at,
        source=source,
        source_ref=source_ref,
        tags=tags or [],
    )
    session.add(task)
    if commit:
        session.commit()
    else:
        session.flush()
    return task


def get_task(session: Session, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise TaskError(f"task {task_id} not found")
    return task


def find_tasks(session: Session, text: str, include_done: bool = False) -> list[Task]:
    stmt = select(Task).where(Task.title.ilike(f"%{text.strip()}%"))
    if not include_done:
        stmt = stmt.where(Task.status.in_(ACTIVE))
    return list(session.scalars(stmt.order_by(Task.id)))


def list_tasks(
    session: Session,
    *,
    status: str | None = "active",
    due_before: date | None = None,
    due_on: date | None = None,
    overdue: bool = False,
    priority: str | None = None,
    limit: int = 200,
) -> list[Task]:
    stmt = select(Task)
    if status == "active":
        stmt = stmt.where(Task.status.in_(ACTIVE))
    elif status and status != "all":
        stmt = stmt.where(Task.status == status)
    if overdue:
        stmt = stmt.where(Task.due_date < local_today(), Task.status.in_(ACTIVE))
    if due_on:
        stmt = stmt.where(Task.due_date == due_on)
    if due_before:
        stmt = stmt.where(Task.due_date <= due_before)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    stmt = stmt.order_by(
        Task.due_date.is_(None), Task.due_date, _priority_order(), Task.due_time.is_(None), Task.due_time, Task.id
    ).limit(limit)
    return list(session.scalars(stmt))


def update_task(session: Session, task: Task, **changes) -> Task:
    allowed = {"title", "notes", "priority", "status", "due_date", "due_time", "remind_at", "tags"}
    for key, value in changes.items():
        if key not in allowed:
            raise TaskError(f"cannot update field {key}")
        if key == "priority" and value not in PRIORITY_RANK:
            raise TaskError(f"invalid priority {value}")
        if key == "status":
            if value not in ("open", "in_progress", "done", "cancelled"):
                raise TaskError(f"invalid status {value}")
            task.completed_at = utcnow() if value == "done" else None
        if key == "remind_at":
            task.reminded = False
        setattr(task, key, value)
    session.commit()
    return task


def delete_task(session: Session, task: Task) -> None:
    session.delete(task)
    session.commit()


@dataclass
class DayPlan:
    day: date
    overdue: list[Task]
    scheduled: list[Task]  # due that day with a time, ordered by time
    due: list[Task]  # due that day without a time
    focus: list[Task]  # undated high/urgent work worth progressing
    upcoming: list[Task]  # next 7 days, for awareness


def plan_day(session: Session, day: date | None = None) -> DayPlan:
    """Deterministic daily plan: what is late, what is fixed, what is due, what to push forward."""
    day = day or local_today()
    active = list_tasks(session, status="active", limit=1000)
    overdue = [t for t in active if t.due_date and t.due_date < day]
    on_day = [t for t in active if t.due_date == day]
    scheduled = sorted([t for t in on_day if t.due_time], key=lambda t: t.due_time or "")
    due = sorted([t for t in on_day if not t.due_time], key=lambda t: PRIORITY_RANK[t.priority])
    focus = [t for t in active if t.due_date is None and t.priority in ("urgent", "high")][:5]
    upcoming = [t for t in active if t.due_date and day < t.due_date <= day + timedelta(days=7)]
    overdue.sort(key=lambda t: (PRIORITY_RANK[t.priority], t.due_date))
    return DayPlan(day, overdue, scheduled, due, focus, upcoming)


def task_to_dict(t: Task) -> dict:
    today_ = local_today()
    return {
        "id": t.id,
        "title": t.title,
        "notes": t.notes,
        "priority": t.priority,
        "status": t.status,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "due_time": t.due_time,
        "remind_at": t.remind_at.isoformat() + "Z" if t.remind_at else None,
        "source": t.source,
        "source_ref": t.source_ref,
        "tags": t.tags or [],
        "overdue": bool(t.due_date and t.due_date < today_ and t.status in ACTIVE),
        "created_at": t.created_at.isoformat() + "Z",
        "completed_at": t.completed_at.isoformat() + "Z" if t.completed_at else None,
    }


def plan_to_dict(plan: DayPlan) -> dict:
    return {
        "day": plan.day.isoformat(),
        "overdue": [task_to_dict(t) for t in plan.overdue],
        "scheduled": [task_to_dict(t) for t in plan.scheduled],
        "due": [task_to_dict(t) for t in plan.due],
        "focus": [task_to_dict(t) for t in plan.focus],
        "upcoming": [task_to_dict(t) for t in plan.upcoming],
    }
