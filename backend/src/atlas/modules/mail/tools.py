"""Mail tools (read = GREEN, draft = AMBER, send = RED), rules, briefing section and sync job."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.config import Settings
from atlas.core.permissions import Level
from atlas.models import EmailDraft, EmailMessage
from atlas.modules.google import oauth
from atlas.modules.google.client import GoogleApiError
from atlas.modules.mail import service as svc
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule
from atlas.services.briefing import Section, register_section
from atlas.services.notify import notify
from atlas.services.scheduler import JobOutput, job as scheduled
from atlas.tools.base import Tool, ToolContext, ToolResult, register

ERRORS = (svc.MailError, oauth.GoogleAuthError, GoogleApiError, llm.LLMError)


class NoArgs(BaseModel):
    pass


def _brief(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    try:
        sync = svc.sync(ctx.session, ctx.settings, days=7)
    except ERRORS as exc:
        if not ctx.session.scalar(select(EmailMessage.id)):
            return ToolResult.fail(str(exc))
        sync = {"error": str(exc)}
    b = svc.briefing(ctx.session)
    imp, wait, dl = b["important"], b["awaiting_reply"], b["deadlines"]
    text = (f"Last 7 days: {b['total']} emails - {b['counts']['recruiters']} recruiter/job, {b['counts']['work']} work, "
            f"{b['counts']['bills']} bills, {b['counts']['appointments']} appointments. "
            f"{len(imp)} important, {len(wait)} awaiting your reply" + (f", {len(dl)} with deadlines" if dl else "") + ".")
    if imp:
        text += " Most important: " + "; ".join(f"\"{e['subject']}\" from {e['from_name']}" for e in imp[:3]) + "."
    if "error" in sync:
        text += f" (Couldn't refresh from Gmail: {sync['error']} - showing cached emails.)"
    return ToolResult(True, text, data=b, kind="email_briefing", external=True, data_accessed=["gmail"])


register(Tool("email_briefing", "email", "Sync Gmail and summarise important emails, emails awaiting a reply and deadlines.",
              Level.GREEN, NoArgs, _brief))


class ListArgs(BaseModel):
    category: Literal["recruiters", "work", "bills", "appointments", "personal", "promotions"] | None = None
    only: Literal["important", "needs_reply", "urgent", "all"] = "important"
    limit: int = Field(default=15, ge=1, le=100)


def _list(ctx: ToolContext, a: ListArgs) -> ToolResult:
    stmt = select(EmailMessage).where(EmailMessage.from_me.is_(False), EmailMessage.status == "open")
    if a.category:
        stmt = stmt.where(EmailMessage.category == a.category)
    if a.only == "important":
        stmt = stmt.where(EmailMessage.is_important.is_(True))
    elif a.only == "needs_reply":
        stmt = stmt.where(EmailMessage.needs_reply.is_(True))
    elif a.only == "urgent":
        stmt = stmt.where(EmailMessage.urgent.is_(True))
    rows = list(ctx.session.scalars(stmt.order_by(EmailMessage.importance.desc(), EmailMessage.date.desc()).limit(a.limit)))
    return ToolResult(True, f"{len(rows)} email(s).", data=[svc.email_dict(r) for r in rows], kind="emails",
                      external=True, data_accessed=["gmail cache"])


register(Tool("list_emails", "email", "List cached emails filtered by category / important / needs reply / urgent.",
              Level.GREEN, ListArgs, _list, read_only=True))


class EmailRef(BaseModel):
    email_id: int = Field(ge=1)


def _summarise(ctx: ToolContext, a: EmailRef) -> ToolResult:
    row = ctx.session.get(EmailMessage, a.email_id)
    if row is None:
        return ToolResult.fail("Email not found.")
    try:
        s = svc.summarise(ctx.session, ctx.settings, row)
    except ERRORS as exc:
        return ToolResult.fail(str(exc))
    return ToolResult(True, f"Summary of \"{row.subject}\":\n{s}", data=svc.email_dict(row), kind="email",
                      external=True, data_accessed=["gmail thread"])


register(Tool("summarise_email", "email", "Summarise an email conversation.", Level.GREEN, EmailRef, _summarise))


class DraftArgs(BaseModel):
    email_id: int = Field(ge=1)
    instructions: str = Field(default="", max_length=1000, description="What the reply should say, from the user")


def _draft(ctx: ToolContext, a: DraftArgs) -> ToolResult:
    row = ctx.session.get(EmailMessage, a.email_id)
    if row is None:
        return ToolResult.fail("Email not found.")
    try:
        d = svc.draft_reply(ctx.session, ctx.settings, row, a.instructions)
    except ERRORS as exc:
        return ToolResult.fail(str(exc))
    warn = (" ⚠ Check: " + " ".join(d.checks["issues"])) if d.checks.get("issues") else ""
    return ToolResult(True, f"Drafted a reply to \"{row.subject}\" (draft #{d.id}). Review it in the Email Manager - "
                      f"nothing has been sent.{warn}", data={"draft": svc.draft_dict(d), "email": svc.email_dict(row, True)},
                      kind="email_draft", data_accessed=["gmail thread", "memory"])


register(Tool("draft_reply", "email", "Draft a reply to an email (saved inside ATLAS for review; never sent).",
              Level.AMBER, DraftArgs, _draft))


class DraftRef(BaseModel):
    draft_id: int = Field(ge=1)


def _save_gmail(ctx: ToolContext, a: DraftRef) -> ToolResult:
    d = ctx.session.get(EmailDraft, a.draft_id)
    if d is None:
        return ToolResult.fail("Draft not found.")
    try:
        svc.save_to_gmail(ctx.session, ctx.settings, d)
    except ERRORS as exc:
        return ToolResult.fail(str(exc))
    return ToolResult(True, f"Saved draft #{d.id} to your Gmail Drafts folder (not sent).", data_accessed=["gmail"])


register(Tool("save_draft_to_gmail", "email", "Copy an ATLAS draft into Gmail's Drafts folder (not sent).",
              Level.AMBER, DraftRef, _save_gmail))


def _send(ctx: ToolContext, a: DraftRef) -> ToolResult:
    d = ctx.session.get(EmailDraft, a.draft_id)
    if d is None:
        return ToolResult.fail("Draft not found.")
    try:
        svc.send(ctx.session, ctx.settings, d)
    except ERRORS as exc:
        return ToolResult.fail(str(exc))
    return ToolResult(True, f"Sent \"{d.subject}\" to {d.to_addr} (Gmail id {d.gmail_message_id}).", data_accessed=["gmail"])


def _describe_send(a: DraftRef) -> str:
    return f"Send email draft #{a.draft_id}"


def _preview_send(ctx: ToolContext, a: DraftRef) -> dict:
    d = ctx.session.get(EmailDraft, a.draft_id)
    if d is None:
        return {"error": "draft not found"}
    orig = ctx.session.get(EmailMessage, d.email_id) if d.email_id else None
    return {"draft": svc.draft_dict(d), "original": svc.email_dict(orig, True) if orig else None}


register(Tool("send_email", "email", "Send an email draft. Always requires your explicit approval.",
              Level.RED, DraftRef, _send, describe=_describe_send, preview=_preview_send))


def _to_task(ctx: ToolContext, a: EmailRef) -> ToolResult:
    from atlas.services import tasks as task_svc

    row = ctx.session.get(EmailMessage, a.email_id)
    if row is None:
        return ToolResult.fail("Email not found.")
    existing = task_svc.find_tasks(ctx.session, row.subject[:60]) if row.subject else []
    if any(t.source_ref == f"email:{row.id}" for t in existing):
        return ToolResult.fail("A task for this email already exists.")
    verb = "Reply to" if row.needs_reply else "Pay" if row.category == "bills" else "Action"
    amounts = re.findall(r"\$\s?\d[\d,]*(?:\.\d{2})?", row.body_text or "")
    note = f"From {row.from_name} <{row.from_addr}>" + (f" · amount mentioned: {amounts[0]}" if amounts else "")
    t = task_svc.create_task(ctx.session, title=f"{verb}: {row.subject}"[:300], notes=note,
                             priority="urgent" if row.urgent else "high" if row.is_important else "medium",
                             due_date=row.deadline, source="email", source_ref=f"email:{row.id}")
    return ToolResult(True, f"Created task #{t.id} \"{t.title}\"" + (f" due {t.due_date:%d/%m}" if t.due_date else "") + ".",
                      data=[task_svc.task_to_dict(t)], kind="tasks", data_accessed=["gmail cache", "tasks"])


register(Tool("email_to_task", "email", "Turn an email (e.g. a bill or deadline) into a task with its due date.",
              Level.GREEN, EmailRef, _to_task))


# ------------------------------------------------------------------ rules

@rule(21, "email_briefing")
def _r_brief(text: str, env: RuleEnv):
    if re.search(r"\b(summari[sz]e|check|review|go through|any|what'?s in|show)\b.*\b(e-?mails?|inbox|mail)\b|\bemail briefing\b|\bimportant e-?mails?\b",
                 text, re.I) and not re.search(r"\b(draft|reply|send|write)\b", text, re.I):
        return [PlannedCall("email_briefing", {}, "email briefing")]
    return None


@rule(21, "email_replies")
def _r_awaiting(text: str, env: RuleEnv):
    if re.search(r"\b(emails?|messages?) (that )?(need|awaiting|waiting for) (a |my )?(reply|response|answer)\b|\bwho (do i need|should i) (reply|respond)", text, re.I):
        return [PlannedCall("list_emails", {"only": "needs_reply"}, "emails awaiting reply")]
    return None


@rule(21, "draft_reply")
def _r_draft(text: str, env: RuleEnv):
    m = re.search(r"\b(?:draft|prepare|write)\b.*\brepl(?:y|ies)\b.*?\b(?:email|message)\s*#?(\d+)", text, re.I)
    if m:
        extra = re.sub(r".*?\b(?:saying|that says|telling them|to say)\b", "", text, flags=re.I) if re.search(r"\b(saying|that says|telling them|to say)\b", text, re.I) else ""
        return [PlannedCall("draft_reply", {"email_id": int(m.group(1)), "instructions": extra.strip()}, "draft reply")]
    m = re.search(r"\b(?:draft|prepare|write)\b.*\brepl(?:y|ies)\b.*\b(recruiter)\b", text, re.I)
    if m:
        return None  # needs disambiguation - let the model look up the recruiter email
    return None


# ------------------------------------------------------------------ briefing & automation

@register_section(20)
def _email_section(session: Session) -> Section:
    from atlas.config import get_settings

    st = oauth.status(get_settings())
    if not st.get("connected"):
        return Section("email", "Email", [], status="not_connected", note="Connect Google to triage your Gmail.")
    b = svc.briefing(session)
    items = b["important"][:6]
    head = None
    if b["important"] or b["awaiting_reply"]:
        head = f"{len(b['important'])} important email(s), {len(b['awaiting_reply'])} awaiting reply"
    return Section("email", "Email", items, headline=head)


@scheduled("gmail_sync", "interval:900", "Sync and triage new Gmail messages every 15 minutes (when Google is connected).")
def gmail_sync(session: Session, settings: Settings, params: dict) -> JobOutput:
    if not oauth.status(settings).get("connected"):
        return JobOutput("Google not connected.", skipped=True)
    before = set(session.scalars(select(EmailMessage.id)))
    r = svc.sync(session, settings, days=3, max_messages=60)
    from atlas.modules.mail.actions import auto_import_statements

    for imp in auto_import_statements(session, settings):
        notify(session, "finance", "Statement imported from email",
               f"{imp['account']}: {imp['added']} transactions" + (" (reconciled)" if imp["reconciled"] else ""), link="/finance")
    fresh = list(session.scalars(select(EmailMessage).where(EmailMessage.id.not_in(before) if before else EmailMessage.id > 0,
                                                            EmailMessage.urgent.is_(True), EmailMessage.from_me.is_(False))))
    for e in fresh[:3]:
        notify(session, "email", f"Urgent email: {e.subject[:80]}", f"From {e.from_name}", link="/email")
    return JobOutput(f"Checked {r['checked']}, {r['new']} new, {len(fresh)} urgent.", r, skipped=r["new"] == 0)
