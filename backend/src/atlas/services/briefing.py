"""Daily briefing and day plan.

Each module contributes a section through :func:`register_section`. The
briefing is assembled deterministically from real data; the LLM is only used
(optionally) to phrase the headline, never to invent content.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atlas.core.clock import now_local, today
from atlas.models import Approval
from atlas.services import tasks as task_svc


@dataclass
class Section:
    key: str
    title: str
    items: list[dict[str, Any]]
    headline: str | None = None  # one-line contribution to the overall headline
    status: str = "ok"  # ok | not_connected | error
    note: str = ""


SectionProvider = Callable[[Session], Section | None]
_PROVIDERS: list[tuple[int, SectionProvider]] = []


def register_section(order: int):
    def deco(fn: SectionProvider) -> SectionProvider:
        _PROVIDERS.append((order, fn))
        _PROVIDERS.sort(key=lambda p: p[0])
        return fn

    return deco


def greeting(name: str) -> str:
    h = now_local().hour
    part = "morning" if 5 <= h < 12 else "afternoon" if 12 <= h < 17 else "evening" if 17 <= h < 22 else "night"
    return f"Good {part}, {name}" if name else f"Good {part}"


@register_section(10)
def _tasks_section(session: Session) -> Section:
    plan = task_svc.plan_day(session)
    items = [task_svc.task_to_dict(t) for t in plan.overdue + plan.scheduled + plan.due]
    bits = []
    if plan.overdue:
        bits.append(f"{len(plan.overdue)} overdue")
    if plan.scheduled or plan.due:
        bits.append(f"{len(plan.scheduled) + len(plan.due)} due today")
    return Section("tasks", "Tasks", items, headline=", ".join(bits) + " task(s)" if bits else None)


@register_section(90)
def _approvals_section(session: Session) -> Section:
    pending = list(session.scalars(select(Approval).where(Approval.status == "pending").order_by(Approval.id)))
    items = [{"id": a.id, "tool": a.tool, "summary": a.summary, "created_at": a.created_at.isoformat() + "Z"}
             for a in pending]
    return Section("approvals", "Waiting for your approval", items,
                   headline=f"{len(items)} approval(s) waiting" if items else None)


def build_briefing(session: Session) -> dict[str, Any]:
    from atlas.services.memory import get_value

    name = get_value(session, "profile", "name")
    sections: list[Section] = []
    for _order, provider in _PROVIDERS:
        try:
            s = provider(session)
        except Exception as exc:  # a broken module must not kill the briefing
            s = Section(provider.__name__.strip("_").replace("_section", ""), provider.__name__, [],
                        status="error", note=f"{type(exc).__name__}: {exc}")
        if s is not None:
            sections.append(s)
    headlines = [s.headline for s in sections if s.headline]
    headline = ("Today: " + "; ".join(headlines) + ".") if headlines else "Nothing needs your attention right now."
    return {
        "greeting": greeting(name),
        "date": today().isoformat(),
        "headline": headline,
        "sections": [s.__dict__ for s in sections],
        "sources": [s.key for s in sections if s.status == "ok"],
    }


# --- Day plan -----------------------------------------------------------------

CalendarProvider = Callable[[Session, date], list[dict[str, Any]] | None]
_calendar_provider: CalendarProvider | None = None


def set_calendar_provider(fn: CalendarProvider) -> None:
    global _calendar_provider
    _calendar_provider = fn


def build_plan(session: Session, day: date) -> dict[str, Any]:
    plan = task_svc.plan_day(session, day)
    events: list[dict[str, Any]] | None = None
    calendar_note = "Google Calendar not connected."
    if _calendar_provider is not None:
        try:
            events = _calendar_provider(session, day)
            calendar_note = "" if events is not None else "Google Calendar not connected."
        except Exception as exc:
            calendar_note = f"Calendar unavailable: {exc}"
    events = events or []

    # Build a simple time-blocked schedule: fixed events/timed tasks first,
    # then fill the remaining working day with overdue and due items by priority.
    fixed = [{"time": e.get("start_time"), "end": e.get("end_time"), "title": e["title"], "type": "event"}
             for e in events if e.get("start_time")]
    fixed += [{"time": t.due_time, "end": None, "title": t.title, "type": "task", "task_id": t.id}
              for t in plan.scheduled]
    fixed.sort(key=lambda x: x["time"] or "")
    flexible = [{"title": t.title, "type": "task", "task_id": t.id, "priority": t.priority,
                 "reason": "overdue" if t in plan.overdue else "due today" if t.due_date == day else "high priority"}
                for t in plan.overdue + plan.due + plan.focus]

    label = "today" if day == today() else "tomorrow" if day == today() + timedelta(days=1) else day.strftime("%a %d %b")
    parts = []
    if fixed:
        parts.append(f"{len(fixed)} fixed commitment(s)")
    if plan.overdue:
        parts.append(f"{len(plan.overdue)} overdue item(s) to clear first")
    if plan.due:
        parts.append(f"{len(plan.due)} task(s) due")
    if plan.focus:
        parts.append(f"{len(plan.focus)} high-priority item(s) to progress")
    summary = (f"Plan for {label}: " + ", ".join(parts) + ".") if parts else f"Nothing scheduled for {label}. A clear day."
    if calendar_note:
        summary += f" ({calendar_note})"
    return {
        **task_svc.plan_to_dict(plan),
        "label": label,
        "events": events,
        "fixed": fixed,
        "flexible": flexible,
        "summary": summary,
        "calendar_note": calendar_note,
        "sources": ["tasks"] + (["calendar"] if _calendar_provider and not calendar_note else []),
    }


def counts(session: Session) -> dict[str, int]:
    return {
        "pending_approvals": session.scalar(select(func.count()).select_from(Approval).where(Approval.status == "pending")) or 0,
    }
