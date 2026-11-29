"""Background job scheduler with persistent state, retries and run history.

Jobs are registered in code (:func:`job`). Their schedule, enabled flag,
next/last run and retry counter live in ``scheduled_jobs``; every execution
is a ``job_runs`` row. A single worker thread wakes every few seconds and runs
whatever is due. Failures retry with exponential backoff up to
``max_attempts``, then notify the user and wait for the next normal slot.
"""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.config import Settings
from atlas.core.clock import local_to_utc_naive, utc_naive_to_local
from atlas.db import session_factory, utcnow
from atlas.models import JobRun, ScheduledJob


@dataclass
class JobOutput:
    summary: str
    output: dict[str, Any] = field(default_factory=dict)
    skipped: bool = False


JobFn = Callable[[Session, Settings, dict[str, Any]], JobOutput]


@dataclass
class JobSpec:
    name: str
    fn: JobFn
    schedule: str
    description: str
    enabled: bool = True
    max_attempts: int = 3
    catch_up: bool = False  # run soon after start-up if the last scheduled run was missed (PC off/asleep)


_JOBS: dict[str, JobSpec] = {}


def job(name: str, schedule: str, description: str, enabled: bool = True, max_attempts: int = 3, catch_up: bool = False):
    def deco(fn: JobFn) -> JobFn:
        validate_schedule(schedule)
        _JOBS[name] = JobSpec(name, fn, schedule, description, enabled, max_attempts, catch_up)
        return fn

    return deco


def specs() -> dict[str, JobSpec]:
    return dict(_JOBS)


def validate_schedule(schedule: str) -> None:
    kind, _, rest = schedule.partition(":")
    if kind == "interval" and rest.isdigit() and int(rest) >= 30:
        return
    if kind == "daily" and len(rest) == 5 and rest[2] == ":":
        hh, mm = int(rest[:2]), int(rest[3:])
        if 0 <= hh < 24 and 0 <= mm < 60:
            return
    if kind == "weekly":
        wd, _, hm = rest.partition(":")
        if wd.isdigit() and 0 <= int(wd) <= 6 and len(hm) == 5:
            return
    raise ValueError(f"invalid schedule '{schedule}' (use interval:<secs>=30+, daily:HH:MM or weekly:<0-6>:HH:MM)")


def next_run_after(schedule: str, after_utc: datetime) -> datetime:
    kind, _, rest = schedule.partition(":")
    if kind == "interval":
        return after_utc + timedelta(seconds=int(rest))
    after_local = utc_naive_to_local(after_utc).replace(tzinfo=None)
    if kind == "daily":
        hh, mm = int(rest[:2]), int(rest[3:])
        cand = after_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if cand <= after_local:
            cand += timedelta(days=1)
        return local_to_utc_naive(cand)
    wd_s, _, hm = rest.partition(":")
    wd, hh, mm = int(wd_s), int(hm[:2]), int(hm[3:])
    cand = after_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    cand += timedelta(days=(wd - cand.weekday()) % 7)
    if cand <= after_local:
        cand += timedelta(days=7)
    return local_to_utc_naive(cand)


def ensure_jobs(session: Session) -> None:
    existing = {j.name: j for j in session.scalars(select(ScheduledJob))}
    for spec in _JOBS.values():
        if spec.name not in existing:
            session.add(ScheduledJob(
                name=spec.name, description=spec.description, schedule=spec.schedule,
                enabled=spec.enabled, max_attempts=spec.max_attempts,
                next_run=next_run_after(spec.schedule, utcnow()),
            ))
        else:
            existing[spec.name].description = spec.description
    session.commit()
    schedule_catch_ups(session)


def _period(schedule: str) -> timedelta:
    kind, _, rest = schedule.partition(":")
    if kind == "interval":
        return timedelta(seconds=int(rest))
    return timedelta(days=1) if kind == "daily" else timedelta(days=7)


def schedule_catch_ups(session: Session) -> list[str]:
    """If a catch-up job missed its slot (or never ran), run it a couple of minutes after start-up."""
    now = utcnow()
    due = []
    for i, spec in enumerate(s for s in _JOBS.values() if s.catch_up):
        row = session.scalar(select(ScheduledJob).where(ScheduledJob.name == spec.name))
        if row is None or not row.enabled:
            continue
        last_success = session.scalar(select(JobRun.started_at).where(JobRun.job == spec.name, JobRun.status.in_(("ok", "skipped")))
                                      .order_by(JobRun.started_at.desc()))
        if last_success is None or now - last_success > _period(row.schedule) + timedelta(hours=2):
            soon = now + timedelta(minutes=2 + i)
            if row.next_run is None or row.next_run > soon:
                row.next_run = soon
                due.append(spec.name)
    session.commit()
    return due


def run_job(session: Session, settings: Settings, name: str, trigger: str = "schedule") -> JobRun:
    spec = _JOBS.get(name)
    row = session.scalar(select(ScheduledJob).where(ScheduledJob.name == name))
    if spec is None or row is None:
        raise KeyError(f"unknown job {name}")
    attempt = row.attempt + 1
    run = JobRun(job=name, trigger="retry" if row.attempt and trigger == "schedule" else trigger, attempt=attempt)
    session.add(run)
    session.commit()
    try:
        out = spec.fn(session, settings, row.params or {})
        run.status = "skipped" if out.skipped else "ok"
        run.summary = out.summary
        run.output = out.output
        row.attempt = 0
        row.last_status = run.status
        if trigger != "manual" or row.next_run is None:
            row.next_run = next_run_after(row.schedule, utcnow())
    except Exception as exc:
        session.rollback()
        run.status = "error"
        run.error = f"{type(exc).__name__}: {exc}"
        run.summary = "Failed"
        run.output = {"traceback": traceback.format_exc()[-2000:]}
        row.last_status = "error"
        if attempt < row.max_attempts:
            row.attempt = attempt
            row.next_run = utcnow() + timedelta(seconds=60 * 2 ** (attempt - 1))
        else:
            row.attempt = 0
            row.next_run = next_run_after(row.schedule, utcnow())
            from atlas.services.notify import notify

            notify(session, "automation_error", f"Automation '{name}' failed",
                   f"{attempt} attempt(s): {run.error}", link="/automation", commit=False)
    run.finished_at = utcnow()
    row.last_run = run.started_at
    session.commit()
    return run


def run_due(settings: Settings) -> int:
    session = session_factory()()
    ran = 0
    try:
        due = list(session.scalars(
            select(ScheduledJob).where(ScheduledJob.enabled.is_(True), ScheduledJob.next_run <= utcnow())
            .order_by(ScheduledJob.next_run)
        ))
        for row in due:
            if row.name in _JOBS:
                run_job(session, settings, row.name)
                ran += 1
    finally:
        session.close()
    return ran


class Worker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_tick: datetime | None = None
        self.last_error: str | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="atlas-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _loop(self) -> None:
        # Small initial delay so startup is not slowed by jobs.
        if self._stop.wait(5):
            return
        while not self._stop.is_set():
            try:
                run_due(self.settings)
                self.last_error = None
            except Exception as exc:  # keep the worker alive
                self.last_error = f"{type(exc).__name__}: {exc}"
            self.last_tick = utcnow()
            self._stop.wait(self.settings.worker_interval_seconds)


_worker: Worker | None = None


def get_worker() -> Worker | None:
    return _worker


def set_worker(w: Worker | None) -> None:
    global _worker
    _worker = w
