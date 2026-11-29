"""Task endpoints (direct user actions from the UI)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from atlas.api.deps import Session, SessionDep, not_found, user_audit
from atlas.core.clock import today
from atlas.core.dates import parse_when
from atlas.services import tasks as svc
from atlas.services.briefing import build_plan

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

Priority = Literal["low", "medium", "high", "urgent"]
TimeStr = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    notes: str = Field(default="", max_length=5000)
    priority: Priority = "medium"
    due_date: date | None = None
    due_time: str | None = TimeStr
    tags: list[str] = Field(default_factory=list, max_length=20)


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    priority: Priority | None = None
    status: Literal["open", "in_progress", "done", "cancelled"] | None = None
    due_date: date | None = None
    due_time: str | None = TimeStr
    clear_due: bool = False


class QuickAdd(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.get("")
def list_tasks(scope: str = "active", session: Session = SessionDep):
    if scope == "overdue":
        items = svc.list_tasks(session, overdue=True)
    elif scope in ("active", "done", "cancelled", "all", "open", "in_progress"):
        items = svc.list_tasks(session, status=scope)
    else:
        raise HTTPException(400, "invalid scope")
    return [svc.task_to_dict(t) for t in items]


@router.post("", status_code=201)
def create_task(body: TaskIn, session: Session = SessionDep):
    t = svc.create_task(session, title=body.title, notes=body.notes, priority=body.priority,
                        due_date=body.due_date, due_time=body.due_time, tags=body.tags)
    user_audit(session, "create_task", "green", f"Created task #{t.id}", {"title": t.title}, data_accessed=["tasks"])
    return svc.task_to_dict(t)


@router.post("/quick", status_code=201)
def quick_add(body: QuickAdd, session: Session = SessionDep):
    """Natural-language quick add: 'Call the bank tomorrow 3pm urgent'."""
    from atlas.config import get_settings
    from atlas.orchestrator.core_rules import build_task_args
    from atlas.orchestrator.rules import RuleEnv

    args = build_task_args(body.text, RuleEnv(today(), get_settings().date_order))
    t = svc.create_task(session, title=args["title"], priority=args["priority"],
                        due_date=date.fromisoformat(args["due_date"]) if "due_date" in args else None,
                        due_time=args.get("due_time"))
    user_audit(session, "create_task", "green", f"Quick-added task #{t.id}", {"text": body.text}, data_accessed=["tasks"])
    return svc.task_to_dict(t)


@router.get("/parse")
def parse(text: str):
    """Preview how a date phrase is understood."""
    from atlas.config import get_settings

    w = parse_when(text, today(), get_settings().date_order)
    return {"date": w.date.isoformat() if w.date else None, "time": w.time, "matched": w.matched}


@router.get("/plan")
def plan(day: date | None = None, session: Session = SessionDep):
    return build_plan(session, day or today())


@router.patch("/{task_id}")
def update_task(task_id: int, body: TaskPatch, session: Session = SessionDep):
    try:
        t = svc.get_task(session, task_id)
    except svc.TaskError:
        raise not_found("task")
    changes = body.model_dump(exclude_unset=True, exclude={"clear_due"})
    if body.clear_due:
        changes["due_date"] = None
        changes["due_time"] = None
        changes["remind_at"] = None
    try:
        svc.update_task(session, t, **changes)
    except svc.TaskError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "update_task", "amber", f"Updated task #{t.id}: {', '.join(changes)}",
               {k: str(v) for k, v in changes.items()}, data_accessed=["tasks"])
    return svc.task_to_dict(t)


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, session: Session = SessionDep):
    try:
        t = svc.get_task(session, task_id)
    except svc.TaskError:
        raise not_found("task")
    title = t.title
    svc.delete_task(session, t)
    user_audit(session, "delete_task", "red", f"User deleted task #{task_id} \"{title}\"", data_accessed=["tasks"])
