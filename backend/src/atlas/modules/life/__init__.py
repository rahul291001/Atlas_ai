"""Goals & Habits: goals with progress and milestones, habit streaks, weekly review."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.api.deps import SessionDep, Settings, user_audit
from atlas.core.clock import today
from atlas.core.permissions import Level
from atlas.models import Goal, Habit, HabitCheck, Task
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule
from atlas.services.briefing import Section, register_section
from atlas.services.notify import notify
from atlas.services.scheduler import JobOutput, job as scheduled
from atlas.tools.base import Tool, ToolContext, ToolResult, register

AREAS = ("career", "money", "business", "health", "learning", "personal")


# ------------------------------------------------------------------ logic

def streak(checks: set[date], ref: date) -> int:
    """Consecutive days ending today (or yesterday, so an unchecked today doesn't break it)."""
    d = ref if ref in checks else ref - timedelta(days=1)
    n = 0
    while d in checks:
        n += 1
        d -= timedelta(days=1)
    return n


def habit_dict(session: Session, h: Habit) -> dict[str, Any]:
    t = today()
    days = {c.day for c in session.scalars(select(HabitCheck).where(HabitCheck.habit_id == h.id,
                                                                    HabitCheck.day >= t - timedelta(days=120)))}
    week_start = t - timedelta(days=t.weekday())
    this_week = sum(1 for d in days if d >= week_start)
    last14 = [(t - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    return {"id": h.id, "title": h.title, "target_per_week": h.target_per_week, "reminder_time": h.reminder_time,
            "active": h.active, "done_today": t in days, "streak": streak(days, t), "this_week": this_week,
            # expected by now = weekly target pro-rated over the days elapsed this week
            "on_track": this_week >= int(h.target_per_week * (t.weekday() + 1) / 7),
            "last14": {d: d in {x.isoformat() for x in days} for d in last14},
            "best_streak": _best(days)}


def _best(days: set[date]) -> int:
    best = cur = 0
    prev = None
    for d in sorted(days):
        cur = cur + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, cur)
        prev = d
    return best


def check_in(session: Session, h: Habit, day: date | None = None, note: str = "") -> bool:
    day = day or today()
    if session.scalar(select(HabitCheck.id).where(HabitCheck.habit_id == h.id, HabitCheck.day == day)):
        return False
    session.add(HabitCheck(habit_id=h.id, day=day, note=note[:300]))
    session.commit()
    return True


def goal_dict(g: Goal) -> dict[str, Any]:
    progress = None
    if g.target_value:
        progress = max(0.0, min(1.0, g.current_value / g.target_value))
    elif g.milestones:
        progress = sum(1 for m in g.milestones if m.get("done")) / len(g.milestones)
    pace = None
    if g.deadline and g.target_value and g.history:
        start = date.fromisoformat(g.history[0]["date"]) if g.history else g.created_at.date()
        total = max(1, (g.deadline - start).days)
        elapsed = max(0, (today() - start).days)
        expected = g.target_value * elapsed / total
        pace = "ahead" if g.current_value >= expected * 1.05 else "on track" if g.current_value >= expected * 0.9 else "behind"
    return {"id": g.id, "title": g.title, "area": g.area, "why": g.why, "target_value": g.target_value,
            "current_value": g.current_value, "unit": g.unit, "deadline": g.deadline.isoformat() if g.deadline else None,
            "status": g.status, "milestones": g.milestones, "history": g.history[-30:], "link": g.link,
            "progress": progress, "pace": pace,
            "days_left": (g.deadline - today()).days if g.deadline else None}


def weekly_review(session: Session) -> dict[str, Any]:
    t = today()
    start = t - timedelta(days=7)
    done = list(session.scalars(select(Task).where(Task.completed_at.is_not(None), Task.status == "done")))
    done_week = [x for x in done if x.completed_at.date() >= start]
    habits = [habit_dict(session, h) for h in session.scalars(select(Habit).where(Habit.active.is_(True)))]
    goals = [goal_dict(g) for g in session.scalars(select(Goal).where(Goal.status == "active"))]
    open_overdue = list(session.scalars(select(Task).where(Task.status.in_(("open", "in_progress")), Task.due_date < t)))
    wins = [f"Completed {len(done_week)} task(s)"] if done_week else []
    wins += [f"{h['title']}: {h['streak']}-day streak" for h in habits if h["streak"] >= 3]
    focus = [f"Catch up on {len(open_overdue)} overdue task(s)"] if open_overdue else []
    focus += [f"{g['title']} is behind pace" for g in goals if g["pace"] == "behind"]
    focus += [f"{h['title']}: {h['this_week']}/{h['target_per_week']} this week" for h in habits if h["this_week"] < h["target_per_week"]]
    return {"week_ending": t.isoformat(), "tasks_completed": len(done_week), "habits": habits, "goals": goals,
            "wins": wins, "focus": focus[:5]}


# ------------------------------------------------------------------ tools & rules

class CheckArgs(BaseModel):
    habit: str = Field(min_length=2, max_length=160, description="Habit name or part of it")


def _check(ctx: ToolContext, a: CheckArgs) -> ToolResult:
    habits = list(ctx.session.scalars(select(Habit).where(Habit.active.is_(True))))
    match = [h for h in habits if a.habit.lower() in h.title.lower() or h.title.lower() in a.habit.lower()]
    if not match:
        h = Habit(title=a.habit[:1].upper() + a.habit[1:], target_per_week=7)
        ctx.session.add(h)
        ctx.session.commit()
        created = True
    else:
        h, created = match[0], False
    new = check_in(ctx.session, h)
    d = habit_dict(ctx.session, h)
    msg = (f"Started tracking \"{h.title}\" and logged today. " if created else "") + \
          (f"Logged {h.title} - {d['streak']}-day streak, {d['this_week']}/{h.target_per_week} this week." if new
           else f"{h.title} was already logged today ({d['streak']}-day streak).")
    return ToolResult(True, msg, data=d, kind="habit", data_accessed=["habits"])


register(Tool("habit_check_in", "life", "Log a habit as done today (creates the habit if new).", Level.GREEN, CheckArgs, _check))


class GoalArgs(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    area: str = "personal"
    target_value: float | None = None
    unit: str = Field(default="", max_length=20)
    deadline: date | None = None


def _goal(ctx: ToolContext, a: GoalArgs) -> ToolResult:
    g = Goal(title=a.title, area=a.area if a.area in AREAS else "personal", target_value=a.target_value, unit=a.unit,
             deadline=a.deadline, history=[{"date": today().isoformat(), "value": 0, "note": "created"}])
    ctx.session.add(g)
    ctx.session.commit()
    return ToolResult(True, f"New goal: {g.title}" + (f" (target {a.target_value:g} {a.unit})" if a.target_value else "")
                      + (f" by {a.deadline:%d/%m/%Y}" if a.deadline else "") + ".", data=goal_dict(g), kind="goal",
                      data_accessed=["goals"])


register(Tool("create_goal", "life", "Create a goal with an optional numeric target and deadline.", Level.AMBER, GoalArgs, _goal))


class NoArgs(BaseModel):
    pass


def _review(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    r = weekly_review(ctx.session)
    text = (f"This week: {r['tasks_completed']} task(s) completed. " + ("Wins: " + "; ".join(r["wins"]) + ". " if r["wins"] else "")
            + ("Focus next: " + "; ".join(r["focus"]) + "." if r["focus"] else "No loose ends - nicely done."))
    return ToolResult(True, text, data=r, kind="weekly_review", data_accessed=["tasks", "habits", "goals"])


register(Tool("weekly_review", "life", "Weekly review: tasks done, habit streaks, goal pace and focus for next week.",
              Level.GREEN, NoArgs, _review, read_only=True))


@rule(14, "habit_check")
def _r_habit(text: str, env: RuleEnv):
    m = re.match(r"^(?:i\s+(?:just\s+)?(?:did|went to(?: the)?|finished|completed|had)\s+(?:my\s+)?|check(?:ed)? in(?: for)?\s+|log(?:ged)?\s+(?:my\s+)?)(.{2,60}?)(?:\s+today)?$",
                 text, re.I)
    if m and not re.search(r"\b(task|email|job|application)\b", text, re.I):
        return [PlannedCall("habit_check_in", {"habit": m.group(1).strip()}, "habit check-in")]
    return None


@rule(36, "weekly_review")
def _r_review(text: str, env: RuleEnv):
    if re.search(r"\b(weekly review|how did (my|this) week go|review (my|the) week)\b", text, re.I):
        return [PlannedCall("weekly_review", {}, "weekly review")]
    return None


@register_section(60)
def _habit_section(session: Session) -> Section | None:
    habits = [habit_dict(session, h) for h in session.scalars(select(Habit).where(Habit.active.is_(True)))]
    if not habits:
        return None
    left = [h for h in habits if not h["done_today"]]
    return Section("habits", "Habits", habits, headline=f"{len(left)} habit(s) still to do today" if left else "All habits done today")


@register_section(65)
def _goal_section(session: Session) -> Section | None:
    goals = [goal_dict(g) for g in session.scalars(select(Goal).where(Goal.status == "active"))]
    if not goals:
        return None
    behind = [g for g in goals if g["pace"] == "behind"]
    return Section("goals", "Goals", goals, headline=f"{len(behind)} goal(s) behind pace" if behind else f"{len(goals)} active goal(s)")


@scheduled("weekly_review_job", "weekly:6:18:00", "Sunday evening weekly review (tasks, habits, goals).")
def weekly_review_job(session: Session, settings: Settings, params: dict) -> JobOutput:
    from atlas.services.memory import remember

    r = weekly_review(session)
    body = (f"{r['tasks_completed']} task(s) done. " + "; ".join(r["wins"][:2]) + (" | Next: " + "; ".join(r["focus"][:2]) if r["focus"] else ""))
    notify(session, "review", "Your weekly review is ready", body, link="/goals")
    remember(session, kind="event", key=f"weekly_review_{r['week_ending']}", value=f"Week ending {r['week_ending']}: {body}"[:2000], source="atlas")
    return JobOutput(body, r)


# ------------------------------------------------------------------ api

router = APIRouter(prefix="/api/life", tags=["life"])


@router.get("/goals")
def goals(session: Session = SessionDep):
    return [goal_dict(g) for g in session.scalars(select(Goal).order_by(Goal.status, Goal.deadline.is_(None), Goal.deadline))]


class GoalBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    area: str = "personal"
    why: str = Field(default="", max_length=1000)
    target_value: float | None = None
    current_value: float = 0
    unit: str = Field(default="", max_length=20)
    deadline: date | None = None
    milestones: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/goals", status_code=201)
def create_goal(body: GoalBody, session: Session = SessionDep):
    g = Goal(**{**body.model_dump(), "area": body.area if body.area in AREAS else "personal"},
             history=[{"date": today().isoformat(), "value": body.current_value, "note": "created"}])
    session.add(g)
    session.commit()
    user_audit(session, "create_goal", "amber", f"Goal: {g.title}")
    return goal_dict(g)


class GoalPatch(BaseModel):
    current_value: float | None = None
    note: str = Field(default="", max_length=300)
    status: str | None = None
    milestones: list[dict[str, Any]] | None = None
    title: str | None = None
    target_value: float | None = None
    deadline: date | None = None


@router.patch("/goals/{gid}")
def patch_goal(gid: int, body: GoalPatch, session: Session = SessionDep):
    g = session.get(Goal, gid)
    if not g:
        raise HTTPException(404, "goal not found")
    if body.current_value is not None:
        g.current_value = body.current_value
        g.history = [*g.history, {"date": today().isoformat(), "value": body.current_value, "note": body.note}]
    for k in ("status", "milestones", "title", "target_value", "deadline"):
        v = getattr(body, k)
        if v is not None:
            setattr(g, k, v)
    if g.target_value and g.current_value >= g.target_value and g.status == "active":
        g.status = "done"
        notify(session, "goal", f"Goal reached: {g.title}", "Nice work.", link="/goals", commit=False)
    session.commit()
    return goal_dict(g)


@router.delete("/goals/{gid}", status_code=204)
def delete_goal(gid: int, session: Session = SessionDep):
    g = session.get(Goal, gid)
    if not g:
        raise HTTPException(404, "goal not found")
    session.delete(g)
    session.commit()


@router.get("/habits")
def habits(session: Session = SessionDep):
    return [habit_dict(session, h) for h in session.scalars(select(Habit).where(Habit.active.is_(True)).order_by(Habit.id))]


class HabitBody(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    target_per_week: int = Field(default=7, ge=1, le=7)
    reminder_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


@router.post("/habits", status_code=201)
def add_habit(body: HabitBody, session: Session = SessionDep):
    h = Habit(**body.model_dump())
    session.add(h)
    session.commit()
    return habit_dict(session, h)


@router.post("/habits/{hid}/check")
def check(hid: int, day: date | None = None, session: Session = SessionDep):
    h = session.get(Habit, hid)
    if not h:
        raise HTTPException(404, "habit not found")
    d = day or today()
    existing = session.scalar(select(HabitCheck).where(HabitCheck.habit_id == h.id, HabitCheck.day == d))
    if existing:  # toggle off
        session.delete(existing)
        session.commit()
    else:
        check_in(session, h, d)
    return habit_dict(session, h)


@router.delete("/habits/{hid}", status_code=204)
def archive_habit(hid: int, session: Session = SessionDep):
    h = session.get(Habit, hid)
    if not h:
        raise HTTPException(404, "habit not found")
    h.active = False
    session.commit()


@router.get("/review")
def review(session: Session = SessionDep):
    return weekly_review(session)
