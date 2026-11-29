"""Email endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from atlas import llm
from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.models import EmailDraft, EmailMessage
from atlas.modules.google import oauth
from atlas.modules.google.client import GoogleApiError
from atlas.modules.mail import analyse, service as svc
from atlas.tools.base import ToolContext, execute

router = APIRouter(prefix="/api/email", tags=["email"])
ERRORS = (svc.MailError, oauth.GoogleAuthError, GoogleApiError)


def _err(exc: Exception) -> HTTPException:
    return HTTPException(503 if isinstance(exc, llm.LLMError) else 400, str(exc))


@router.post("/sync")
def sync(days: int = 14, refresh: bool = False, session: Session = SessionDep, settings: Settings = SettingsDep):
    try:
        r = svc.sync(session, settings, days=max(1, min(days, 60)), refresh_existing=refresh)
    except ERRORS as exc:
        raise _err(exc)
    user_audit(session, "gmail_sync", "green", f"Synced Gmail: {r['new']} new of {r['checked']}", data_accessed=["gmail"])
    return r


@router.get("/messages")
def messages(category: str | None = None, view: str = "inbox", q: str | None = None, limit: int = 100,
             session: Session = SessionDep):
    stmt = select(EmailMessage).where(EmailMessage.from_me.is_(False))
    if category:
        stmt = stmt.where(EmailMessage.category == category)
    if view == "important":
        stmt = stmt.where(EmailMessage.is_important.is_(True), EmailMessage.status == "open")
    elif view == "needs_reply":
        stmt = stmt.where(EmailMessage.needs_reply.is_(True), EmailMessage.status == "open")
    elif view == "done":
        stmt = stmt.where(EmailMessage.status == "done")
    elif view == "inbox":
        stmt = stmt.where(EmailMessage.status == "open")
    if q:
        like = f"%{q}%"
        stmt = stmt.where(EmailMessage.subject.ilike(like) | EmailMessage.from_name.ilike(like) | EmailMessage.from_addr.ilike(like))
    rows = session.scalars(stmt.order_by(EmailMessage.date.desc()).limit(min(limit, 500)))
    counts = dict(session.execute(select(EmailMessage.category, func.count()).where(EmailMessage.from_me.is_(False),
                                                                                     EmailMessage.status == "open")
                                  .group_by(EmailMessage.category)).all())
    return {"items": [svc.email_dict(r) for r in rows], "counts": counts, "labels": analyse.CATEGORY_LABELS}


@router.get("/briefing")
def briefing(session: Session = SessionDep):
    return svc.briefing(session)


@router.get("/messages/{eid}")
def message(eid: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    r = session.get(EmailMessage, eid)
    if not r:
        raise HTTPException(404, "email not found")
    drafts = session.scalars(select(EmailDraft).where(EmailDraft.email_id == eid).order_by(EmailDraft.id.desc()))
    connected = oauth.status(settings).get("connected")
    return {**svc.email_dict(r, full=True), "thread": svc.thread_messages(session, settings, r, fetch=bool(connected)),
            "drafts": [svc.draft_dict(d) for d in drafts]}


@router.post("/messages/{eid}/summarise")
def summarise(eid: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    r = session.get(EmailMessage, eid)
    if not r:
        raise HTTPException(404, "email not found")
    try:
        s = svc.summarise(session, settings, r)
    except (*ERRORS, llm.LLMError) as exc:
        raise _err(exc)
    user_audit(session, "summarise_email", "green", f"Summarised \"{r.subject[:60]}\"", data_accessed=["gmail thread"])
    return {"summary": s}


class DraftBody(BaseModel):
    instructions: str = Field(default="", max_length=1000)


@router.post("/messages/{eid}/draft", status_code=201)
def draft(eid: int, body: DraftBody, session: Session = SessionDep, settings: Settings = SettingsDep):
    r = session.get(EmailMessage, eid)
    if not r:
        raise HTTPException(404, "email not found")
    try:
        d = svc.draft_reply(session, settings, r, body.instructions)
    except (*ERRORS, llm.LLMError) as exc:
        raise _err(exc)
    user_audit(session, "draft_reply", "amber", f"Drafted reply #{d.id} to \"{r.subject[:60]}\"", data_accessed=["gmail thread"])
    return svc.draft_dict(d)


class MsgPatch(BaseModel):
    status: str | None = None
    category: str | None = None
    important: bool | None = None


@router.patch("/messages/{eid}")
def patch(eid: int, body: MsgPatch, session: Session = SessionDep):
    r = session.get(EmailMessage, eid)
    if not r:
        raise HTTPException(404, "email not found")
    if body.status:
        if body.status not in ("open", "done"):
            raise HTTPException(400, "invalid status")
        r.status = body.status
        session.commit()
    if body.important is not None:
        svc.set_importance(session, r, body.important)
        user_audit(session, "email_importance", "amber",
                   f"{r.from_addr} marked {'important' if body.important else 'not important'} (learned)")
    if body.category:
        try:
            svc.recategorise(session, r, body.category)
        except svc.MailError as exc:
            raise HTTPException(400, str(exc))
        user_audit(session, "recategorise_email", "amber", f"{r.from_addr} → {body.category} (learned)")
    return svc.email_dict(r)


class DraftEdit(BaseModel):
    to: str | None = Field(default=None, max_length=500)
    cc: str | None = Field(default=None, max_length=500)
    subject: str | None = Field(default=None, max_length=500)
    body: str | None = Field(default=None, max_length=20000)


@router.get("/drafts")
def drafts(status: str | None = None, session: Session = SessionDep):
    stmt = select(EmailDraft).order_by(EmailDraft.id.desc()).limit(200)
    if status:
        stmt = stmt.where(EmailDraft.status == status)
    return [svc.draft_dict(d) for d in session.scalars(stmt)]


@router.put("/drafts/{did}")
def edit_draft(did: int, body: DraftEdit, session: Session = SessionDep, settings: Settings = SettingsDep):
    d = session.get(EmailDraft, did)
    if not d:
        raise HTTPException(404, "draft not found")
    if d.status == "sent":
        raise HTTPException(400, "already sent")
    if body.to is not None:
        d.to_addr = body.to
    if body.cc is not None:
        d.cc_addr = body.cc
    if body.subject is not None:
        d.subject = body.subject
    if body.body is not None:
        d.body = body.body
        orig = session.get(EmailMessage, d.email_id) if d.email_id else None
        from atlas.core.clock import today

        d.checks = analyse.check_reply(d.body, (orig.body_text if orig else "") + " " + (orig.subject if orig else ""),
                                       today(), settings.date_order)
    session.commit()
    user_audit(session, "edit_draft", "amber", f"Edited draft #{did}")
    return svc.draft_dict(d)


@router.delete("/drafts/{did}", status_code=204)
def discard(did: int, session: Session = SessionDep):
    d = session.get(EmailDraft, did)
    if not d:
        raise HTTPException(404, "draft not found")
    d.status = "discarded"
    session.commit()


@router.post("/drafts/{did}/save-to-gmail")
def save_gmail(did: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    ctx = ToolContext(session=session, settings=settings, actor="user")
    o = execute(ctx, "save_draft_to_gmail", {"draft_id": did})
    if o.status != "executed":
        raise HTTPException(400, o.summary)
    return o.to_dict()


@router.post("/drafts/{did}/request-send")
def request_send(did: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    """Create the RED approval for sending. Sending happens only when that approval is approved."""
    d = session.get(EmailDraft, did)
    if not d or d.status in ("sent", "discarded"):
        raise HTTPException(400, "draft is not sendable")
    ctx = ToolContext(session=session, settings=settings, actor="user", request=f"Send draft #{did}")
    o = execute(ctx, "send_email", {"draft_id": did})
    return o.to_dict()


@router.post("/messages/{eid}/task", status_code=201)
def to_task(eid: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    o = execute(ToolContext(session=session, settings=settings, actor="user"), "email_to_task", {"email_id": eid})
    if o.status != "executed":
        raise HTTPException(400, o.summary)
    return o.to_dict()


@router.post("/messages/{eid}/calendar")
def to_calendar(eid: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    o = execute(ToolContext(session=session, settings=settings, actor="user"), "email_invite_to_calendar", {"email_id": eid})
    if o.status != "executed":
        raise HTTPException(400, o.summary)
    return o.to_dict()


@router.post("/messages/{eid}/job")
def to_job(eid: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    o = execute(ToolContext(session=session, settings=settings, actor="user"), "email_job_to_career", {"email_id": eid})
    if o.status != "executed":
        raise HTTPException(400, o.summary)
    return o.to_dict()


@router.post("/messages/{eid}/attachments/{index}/import-statement")
def import_statement(eid: int, index: int, session: Session = SessionDep, settings: Settings = SettingsDep):
    from atlas.modules.mail.actions import import_statement as run

    r = session.get(EmailMessage, eid)
    if not r:
        raise HTTPException(404, "email not found")
    try:
        out = run(session, settings, r, index)
    except (ValueError, *ERRORS) as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "import_statement", "green", f"Imported statement from email: {out['account']}", data_accessed=["gmail", "statements"])
    return out
