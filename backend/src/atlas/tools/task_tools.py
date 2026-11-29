"""Task tools exposed to the orchestrator."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from atlas.core.clock import today
from atlas.core.permissions import Level
from atlas.services import tasks as svc
from atlas.tools.base import Tool, ToolContext, ToolResult, register

_TIME_FMT = r"^([01]\d|2[0-3]):[0-5]\d$"


class CreateTaskArgs(BaseModel):
    title: str = Field(min_length=1, max_length=300, description="Short imperative task title")
    notes: str = Field(default="", max_length=5000)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    due_date: date | None = Field(default=None, description="ISO date YYYY-MM-DD")
    due_time: str | None = Field(default=None, pattern=_TIME_FMT, description="24h HH:MM")


def _create(ctx: ToolContext, a: CreateTaskArgs) -> ToolResult:
    task = svc.create_task(ctx.session, title=a.title, notes=a.notes, priority=a.priority,
                           due_date=a.due_date, due_time=a.due_time, source=ctx.actor)
    when = ""
    if task.due_date:
        when = f" due {task.due_date.strftime('%a %d %b')}" + (f" {task.due_time}" if task.due_time else "")
    return ToolResult(True, f"Created task #{task.id} \"{task.title}\"{when} ({task.priority}).",
                      data=[svc.task_to_dict(task)], kind="tasks", data_accessed=["tasks"])


register(Tool("create_task", "tasks", "Create a task or reminder in ATLAS's internal task list.",
              Level.GREEN, CreateTaskArgs, _create))


class ListTasksArgs(BaseModel):
    scope: Literal["active", "overdue", "today", "tomorrow", "week", "done", "all"] = "active"
    priority: Literal["low", "medium", "high", "urgent"] | None = None


def _list(ctx: ToolContext, a: ListTasksArgs) -> ToolResult:
    t = today()
    kw: dict = {"priority": a.priority}
    label = {"active": "open", "overdue": "overdue", "today": "due today", "tomorrow": "due tomorrow",
             "week": "due in the next 7 days", "done": "completed", "all": "total"}[a.scope]
    if a.scope == "overdue":
        kw["overdue"] = True
    elif a.scope == "today":
        kw["due_on"] = t
    elif a.scope == "tomorrow":
        kw["due_on"] = t + timedelta(days=1)
    elif a.scope == "week":
        kw["due_before"] = t + timedelta(days=7)
    status = {"done": "done", "all": "all"}.get(a.scope, "active")
    items = svc.list_tasks(ctx.session, status=status, **kw)
    n = len(items)
    summary = f"You have {n} {label} task{'s' if n != 1 else ''}." if n else f"No {label} tasks."
    return ToolResult(True, summary, data=[svc.task_to_dict(x) for x in items], kind="tasks",
                      data_accessed=["tasks"])


register(Tool("list_tasks", "tasks", "List tasks by scope: active, overdue, today, tomorrow, week, done or all.",
              Level.GREEN, ListTasksArgs, _list, read_only=True))


class TaskRefArgs(BaseModel):
    task_id: int | None = Field(default=None, ge=1)
    title_contains: str | None = Field(default=None, min_length=2, max_length=200)

    @field_validator("title_contains")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() if v else v


def _resolve(ctx: ToolContext, a: TaskRefArgs):
    if a.task_id:
        return svc.get_task(ctx.session, a.task_id), None
    if a.title_contains:
        matches = svc.find_tasks(ctx.session, a.title_contains)
        if len(matches) == 1:
            return matches[0], None
        if not matches:
            return None, f"No open task matches \"{a.title_contains}\"."
        names = ", ".join(f"#{m.id} {m.title}" for m in matches[:5])
        return None, f"Several tasks match \"{a.title_contains}\": {names}. Which one?"
    return None, "Tell me which task (its number or part of its title)."


def _complete(ctx: ToolContext, a: TaskRefArgs) -> ToolResult:
    task, problem = _resolve(ctx, a)
    if problem:
        return ToolResult.fail(problem)
    svc.update_task(ctx.session, task, status="done")
    return ToolResult(True, f"Marked #{task.id} \"{task.title}\" as done.", data=[svc.task_to_dict(task)],
                      kind="tasks", data_accessed=["tasks"])


register(Tool("complete_task", "tasks", "Mark a task as done.", Level.AMBER, TaskRefArgs, _complete))


class UpdateTaskArgs(TaskRefArgs):
    new_title: str | None = Field(default=None, max_length=300)
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    due_date: date | None = None
    due_time: str | None = Field(default=None, pattern=_TIME_FMT)
    status: Literal["open", "in_progress", "done", "cancelled"] | None = None


def _update(ctx: ToolContext, a: UpdateTaskArgs) -> ToolResult:
    task, problem = _resolve(ctx, a)
    if problem:
        return ToolResult.fail(problem)
    changes = {k: v for k, v in {"title": a.new_title, "priority": a.priority, "due_date": a.due_date,
                                 "due_time": a.due_time, "status": a.status}.items() if v is not None}
    if not changes:
        return ToolResult.fail("Nothing to change.")
    svc.update_task(ctx.session, task, **changes)
    return ToolResult(True, f"Updated #{task.id} \"{task.title}\": {', '.join(changes)}.",
                      data=[svc.task_to_dict(task)], kind="tasks", data_accessed=["tasks"])


register(Tool("update_task", "tasks", "Change a task's title, priority, due date/time or status.",
              Level.AMBER, UpdateTaskArgs, _update))


def _delete(ctx: ToolContext, a: TaskRefArgs) -> ToolResult:
    task, problem = _resolve(ctx, a)
    if problem:
        return ToolResult.fail(problem)
    title, tid = task.title, task.id
    svc.delete_task(ctx.session, task)
    return ToolResult(True, f"Deleted task #{tid} \"{title}\".", kind="text", data_accessed=["tasks"])


def _describe_delete(a: TaskRefArgs) -> str:
    return f"Permanently delete task #{a.task_id}" if a.task_id else f"Permanently delete the task matching \"{a.title_contains}\""


def _preview_delete(ctx: ToolContext, a: TaskRefArgs) -> dict:
    task, problem = _resolve(ctx, a)
    return {"task": svc.task_to_dict(task)} if task else {"error": problem}


register(Tool("delete_task", "tasks", "Permanently delete a task (irreversible, needs approval).",
              Level.RED, TaskRefArgs, _delete, describe=_describe_delete, preview=_preview_delete))


class PlanDayArgs(BaseModel):
    day: date | None = Field(default=None, description="ISO date; defaults to today")


def _plan(ctx: ToolContext, a: PlanDayArgs) -> ToolResult:
    from atlas.services.briefing import build_plan

    plan = build_plan(ctx.session, a.day or today())
    return ToolResult(True, plan["summary"], data=plan, kind="plan",
                      data_accessed=plan.get("sources", ["tasks"]))


register(Tool("plan_day", "tasks", "Prepare a practical prioritised plan for a given day from tasks and calendar.",
              Level.GREEN, PlanDayArgs, _plan, read_only=True))
