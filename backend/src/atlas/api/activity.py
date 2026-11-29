"""Audit log, notifications and automation history."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.models import AuditEvent, JobRun, Notification, ScheduledJob
from atlas.services import scheduler

router = APIRouter(prefix="/api", tags=["activity"])


def audit_to_dict(e: AuditEvent) -> dict:
    return {
        "id": e.id, "ts": e.ts.isoformat() + "Z", "actor": e.actor, "action": e.action, "level": e.level,
        "request": e.request, "args": e.args, "data_accessed": e.data_accessed,
        "approval_status": e.approval_status, "approval_id": e.approval_id, "result": e.result,
        "detail": e.detail, "error": e.error, "duration_ms": e.duration_ms,
    }


@router.get("/audit")
def list_audit(limit: int = 100, offset: int = 0, actor: str | None = None, level: str | None = None,
               result: str | None = None, q: str | None = None, session: Session = SessionDep):
    stmt = select(AuditEvent)
    if actor:
        stmt = stmt.where(AuditEvent.actor == actor)
    if level:
        stmt = stmt.where(AuditEvent.level == level)
    if result:
        stmt = stmt.where(AuditEvent.result == result)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(AuditEvent.action.ilike(like) | AuditEvent.detail.ilike(like) | AuditEvent.request.ilike(like))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(AuditEvent.id.desc()).offset(offset).limit(min(limit, 500)))
    return {"total": total, "items": [audit_to_dict(e) for e in rows]}


@router.get("/notifications")
def list_notifications(unread_only: bool = False, session: Session = SessionDep):
    stmt = select(Notification).order_by(Notification.id.desc()).limit(100)
    if unread_only:
        stmt = stmt.where(Notification.read.is_(False))
    unread = session.scalar(select(func.count()).select_from(Notification).where(Notification.read.is_(False))) or 0
    return {"unread": unread, "items": [
        {"id": n.id, "created_at": n.created_at.isoformat() + "Z", "kind": n.kind, "title": n.title,
         "body": n.body, "link": n.link, "read": n.read} for n in session.scalars(stmt)]}


@router.post("/notifications/read-all")
def read_all(session: Session = SessionDep):
    for n in session.scalars(select(Notification).where(Notification.read.is_(False))):
        n.read = True
    session.commit()
    return {"ok": True}


@router.post("/notifications/{nid}/read")
def read_one(nid: int, session: Session = SessionDep):
    n = session.get(Notification, nid)
    if not n:
        raise HTTPException(404, "notification not found")
    n.read = True
    session.commit()
    return {"ok": True}


# --- Automation -----------------------------------------------------------------

def job_to_dict(j: ScheduledJob) -> dict:
    return {
        "name": j.name, "description": j.description, "schedule": j.schedule, "enabled": j.enabled,
        "max_attempts": j.max_attempts, "attempt": j.attempt, "last_status": j.last_status,
        "next_run": j.next_run.isoformat() + "Z" if j.next_run else None,
        "last_run": j.last_run.isoformat() + "Z" if j.last_run else None,
    }


@router.get("/automation/jobs")
def list_jobs(session: Session = SessionDep):
    w = scheduler.get_worker()
    return {
        "worker": {"running": bool(w and w.running),
                   "last_tick": w.last_tick.isoformat() + "Z" if w and w.last_tick else None,
                   "last_error": w.last_error if w else None},
        "jobs": [job_to_dict(j) for j in session.scalars(select(ScheduledJob).order_by(ScheduledJob.name))],
    }


class JobPatch(BaseModel):
    enabled: bool | None = None
    schedule: str | None = Field(default=None, max_length=40)


@router.patch("/automation/jobs/{name}")
def update_job(name: str, body: JobPatch, session: Session = SessionDep):
    j = session.scalar(select(ScheduledJob).where(ScheduledJob.name == name))
    if not j:
        raise HTTPException(404, "job not found")
    if body.schedule is not None:
        try:
            scheduler.validate_schedule(body.schedule)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        j.schedule = body.schedule
        j.next_run = scheduler.next_run_after(body.schedule, scheduler.utcnow())
    if body.enabled is not None:
        j.enabled = body.enabled
    session.commit()
    user_audit(session, "update_automation", "amber", f"Updated job {name}", body.model_dump(exclude_none=True))
    return job_to_dict(j)


@router.post("/automation/jobs/{name}/run")
def run_job_now(name: str, session: Session = SessionDep, settings: Settings = SettingsDep):
    if name not in scheduler.specs():
        raise HTTPException(404, "job not found")
    run = scheduler.run_job(session, settings, name, trigger="manual")
    user_audit(session, "run_automation", "green", f"Ran job {name}: {run.status}", result="ok" if run.status != "error" else "error")
    return run_to_dict(run)


def run_to_dict(r: JobRun) -> dict:
    return {
        "id": r.id, "job": r.job, "trigger": r.trigger, "attempt": r.attempt,
        "started_at": r.started_at.isoformat() + "Z",
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
        "status": r.status, "summary": r.summary, "error": r.error,
        "duration_ms": int((r.finished_at - r.started_at).total_seconds() * 1000) if r.finished_at else None,
    }


@router.get("/automation/runs")
def list_runs(job: str | None = None, limit: int = 100, session: Session = SessionDep):
    stmt = select(JobRun).order_by(JobRun.id.desc()).limit(min(limit, 500))
    if job:
        stmt = stmt.where(JobRun.job == job)
    return [run_to_dict(r) for r in session.scalars(stmt)]
