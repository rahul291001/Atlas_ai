"""Cross-module email actions: invite -> calendar, recruiter email -> career, statement PDF -> finance."""

from __future__ import annotations

import base64
import re
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from atlas.config import Settings
from atlas.core.clock import tz
from atlas.core.dates import parse_date, parse_time
from atlas.core.permissions import Level
from atlas.models import EmailMessage
from atlas.modules.google import client
from atlas.modules.google.client import GMAIL
from atlas.tools.base import Tool, ToolContext, ToolResult, execute, register

BANK_SENDERS = re.compile(r"(commbank\.com\.au|cba\.com\.au|anz\.com|westpac\.com\.au|nab\.com\.au|ing\.com\.au|"
                          r"macquarie\.com|ubank\.com\.au|bendigobank\.com\.au)$", re.I)
JOB_URL = re.compile(r"https?://[^\s<>\"')]+(?:seek\.com\.au/job|linkedin\.com/jobs|greenhouse\.io|lever\.co|"
                     r"myworkdayjobs\.com|smartrecruiters\.com|ashbyhq\.com|jobadder|pageuppeople|workable\.com|"
                     r"careers?[./][^\s<>\"')]*|/jobs?/)[^\s<>\"')]*", re.I)


# ------------------------------------------------------------------ calendar invites

def _ics_dt(value: str) -> tuple[date | None, str | None]:
    v = value.strip()
    m = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?", v)
    if not m:
        return None, None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not m.group(4):
        return date(y, mo, d), None
    dt = datetime(y, mo, d, int(m.group(4)), int(m.group(5)))
    if m.group(7):  # UTC -> local
        from datetime import UTC

        dt = dt.replace(tzinfo=UTC).astimezone(tz()).replace(tzinfo=None)
    return dt.date(), dt.strftime("%H:%M")


def parse_ics(ics: str) -> dict[str, Any] | None:
    text = re.sub(r"\r?\n[ \t]", "", ics)  # unfold lines
    ev = text.split("BEGIN:VEVENT", 1)[-1]

    def field(name: str) -> str:
        m = re.search(rf"^{name}(?:;[^:\n]*)?:(.*)$", ev, re.M)
        return m.group(1).strip() if m else ""

    start_d, start_t = _ics_dt(field("DTSTART"))
    if not start_d:
        return None
    end_d, end_t = _ics_dt(field("DTEND"))
    duration = 60
    if start_t and end_t and end_d:
        s = datetime.combine(start_d, datetime.strptime(start_t, "%H:%M").time())
        e = datetime.combine(end_d, datetime.strptime(end_t, "%H:%M").time())
        duration = max(5, min(int((e - s).total_seconds() // 60), 1440))
    title = field("SUMMARY").replace("\\,", ",").replace("\\;", ";") or "Event"
    return {"title": title[:200], "date": start_d.isoformat(), "start_time": start_t, "duration_minutes": duration,
            "location": field("LOCATION").replace("\\,", ",")[:300]}


def invite_from_subject(subject: str, today: date) -> dict[str, Any] | None:
    """Google Calendar invite subjects: 'Invitation: Title @ Thu Dec 3, 2026 6pm - 9pm (AEDT) (me@x)'."""
    m = re.match(r"^(?:Updated )?Invitation:\s*(.+?)\s+@\s+(.+)$", subject, re.I)
    if not m:
        return None
    title, when = m.group(1), m.group(2)
    d, _ = parse_date(when, today)
    if not d:
        return None
    t, _ = parse_time(when)
    times = re.findall(r"\b(\d{1,2}(?::\d{2})?\s?[ap]m)\b", when, re.I)
    duration = 60
    if len(times) >= 2:
        t1, _ = parse_time(times[0])
        t2, _ = parse_time(times[1])
        if t1 and t2:
            h1, m1 = map(int, t1.split(":"))
            h2, m2 = map(int, t2.split(":"))
            duration = max(15, (h2 * 60 + m2) - (h1 * 60 + m1))
    return {"title": title[:200], "date": d.isoformat(), "start_time": t, "duration_minutes": duration, "location": ""}


def invite_details(row: EmailMessage, today: date) -> dict[str, Any] | None:
    for a in row.attachments or []:
        if a.get("ics"):
            ev = parse_ics(a["ics"])
            if ev:
                return ev
    return invite_from_subject(row.subject, today)


class EmailRef(BaseModel):
    email_id: int = Field(ge=1)


def _invite(ctx: ToolContext, a: EmailRef) -> ToolResult:
    from atlas.core.clock import today

    row = ctx.session.get(EmailMessage, a.email_id)
    if row is None:
        return ToolResult.fail("Email not found.")
    ev = invite_details(row, today())
    if not ev:
        return ToolResult.fail("I couldn't find event details (date and time) in this email.")
    ev["description"] = f"From email: {row.subject} ({row.from_name})"
    o = execute(ToolContext(session=ctx.session, settings=ctx.settings, actor=ctx.actor, request=ctx.request,
                            conversation_id=ctx.conversation_id), "create_calendar_event", ev)
    if o.status == "pending_approval":
        return ToolResult(True, f"Proposed \"{ev['title']}\" on {ev['date']}" + (f" at {ev['start_time']}" if ev["start_time"] else "")
                          + f" - waiting for your approval (#{o.approval_id}).", data={"approval_id": o.approval_id, "event": ev},
                          data_accessed=["gmail cache"])
    return ToolResult.fail(o.summary)


register(Tool("email_invite_to_calendar", "email", "Propose a calendar event from an invitation email (needs approval to add).",
              Level.GREEN, EmailRef, _invite))


# ------------------------------------------------------------------ recruiter email -> job

def _job(ctx: ToolContext, a: EmailRef) -> ToolResult:
    from atlas.modules.career import service as career

    row = ctx.session.get(EmailMessage, a.email_id)
    if row is None:
        return ToolResult.fail("Email not found.")
    urls = list(dict.fromkeys(m.group(0).rstrip(".,;") for m in JOB_URL.finditer(row.body_text or "")))
    errors = []
    for url in urls[:3]:
        try:
            job, an = career.import_job(ctx.session, url=url)
            return ToolResult(True, f"Imported \"{job.title}\" from the email and scored it {an.score:.0f}/100. {an.next_action}",
                              data=[{**career.job_dict(job), "analysis": career.analysis_dict(an)}], kind="jobs_detail",
                              external=True, data_accessed=["gmail cache", "job ad", "resume"])
        except career.CareerError as exc:
            errors.append(str(exc))
    if len(row.body_text or "") >= 300:
        try:
            job, an = career.import_job(ctx.session, text=f"{row.subject}\n{row.from_name}\n\n{row.body_text}")
            return ToolResult(True, f"Imported the role described in the email and scored it {an.score:.0f}/100. {an.next_action}",
                              data=[{**career.job_dict(job), "analysis": career.analysis_dict(an)}], kind="jobs_detail",
                              external=True, data_accessed=["gmail cache", "resume"])
        except career.CareerError as exc:
            errors.append(str(exc))
    return ToolResult.fail("Couldn't find a job description in this email." + (f" ({errors[0]})" if errors else ""))


register(Tool("email_job_to_career", "email", "Import and score the job described or linked in a recruiter email.",
              Level.GREEN, EmailRef, _job))


# ------------------------------------------------------------------ statement attachments -> finance

def download_attachment(settings: Settings, row: EmailMessage, index: int) -> tuple[str, bytes]:
    atts = row.attachments or []
    if not (0 <= index < len(atts)) or not atts[index].get("attachment_id"):
        raise ValueError("Attachment not found.")
    a = atts[index]
    r = client.request(settings, "GET", f"{GMAIL}/messages/{row.gmail_id}/attachments/{a['attachment_id']}")
    data = base64.urlsafe_b64decode(r.get("data", "") + "=" * (-len(r.get("data", "")) % 4))
    return a.get("filename") or "attachment", data


def import_statement(session: Session, settings: Settings, row: EmailMessage, index: int) -> dict[str, Any]:
    from atlas.modules.finance.service import FinanceError, import_file

    name, data = download_attachment(settings, row, index)
    if not name.lower().endswith((".pdf", ".csv")):
        raise ValueError("Only PDF or CSV statements can be imported.")
    try:
        r = import_file(session, name, data, settings.date_order)
    except FinanceError as exc:
        raise ValueError(str(exc)) from exc
    return r.__dict__


def auto_import_statements(session: Session, settings: Settings, since_days: int = 3) -> list[dict]:
    """Bank emails with a PDF/CSV statement attached are imported automatically (duplicates are skipped)."""
    from sqlalchemy import select

    from atlas.db import utcnow

    done = []
    rows = session.scalars(select(EmailMessage).where(EmailMessage.date >= utcnow() - timedelta(days=since_days)))
    for row in rows:
        if not BANK_SENDERS.search(row.from_addr.rsplit("@", 1)[-1]):
            continue
        for i, a in enumerate(row.attachments or []):
            if re.search(r"statement|estatement", a.get("filename", ""), re.I) and a.get("filename", "").lower().endswith((".pdf", ".csv")):
                try:
                    done.append(import_statement(session, settings, row, i))
                except Exception:  # already imported / unreadable: skip quietly
                    continue
    return done
