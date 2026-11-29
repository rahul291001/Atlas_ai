"""Venture Studio endpoints."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from atlas.api.deps import Session, SessionDep, user_audit
from atlas.core.clock import today
from atlas.models import Invoice, Lead, Venture
from atlas.modules.venture import service as svc, site
from atlas.services import memory as mem

router = APIRouter(prefix="/api/ventures", tags=["ventures"])


def _get(session: Session, vid: int) -> Venture:
    v = session.get(Venture, vid)
    if not v:
        raise HTTPException(404, "venture not found")
    return v


@router.get("")
def list_ventures(session: Session = SessionDep):
    return [svc.venture_dict(session, v, full=False) for v in session.scalars(select(Venture).order_by(Venture.updated_at.desc()))]


class CreateBody(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    opportunity_id: int | None = None
    description: str = Field(default="", max_length=3000)
    target_customers: str = Field(default="", max_length=1000)


@router.post("", status_code=201)
def create(body: CreateBody, session: Session = SessionDep):
    try:
        v = svc.create(session, name=body.name, opportunity_id=body.opportunity_id, description=body.description,
                       target_customers=body.target_customers)
    except svc.VentureError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "start_venture", "amber", f"Started venture {v.name}")
    return svc.venture_dict(session, v)


@router.get("/{vid}")
def get(vid: int, session: Session = SessionDep):
    return svc.venture_dict(session, _get(session, vid))


class Patch(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    tagline: str | None = Field(default=None, max_length=300)
    stage: str | None = None
    description: str | None = Field(default=None, max_length=5000)
    target_customers: str | None = Field(default=None, max_length=2000)
    offer: list[dict[str, Any]] | None = None
    canvas: dict[str, str] | None = None
    checklist: list[dict[str, Any]] | None = None
    business: dict[str, Any] | None = None
    revenue_goal_monthly: float | None = None


@router.patch("/{vid}")
def patch(vid: int, body: Patch, session: Session = SessionDep):
    v = _get(session, vid)
    changes = body.model_dump(exclude_unset=True)
    if "stage" in changes and changes["stage"] not in svc.STAGES:
        raise HTTPException(400, "invalid stage")
    if "business" in changes:
        changes["business"] = {k: str(val)[:200] if not isinstance(val, bool) else val for k, val in changes["business"].items()}
    for k, val in changes.items():
        setattr(v, k, val)
    session.commit()
    user_audit(session, "update_venture", "amber", f"Updated {v.name}: {', '.join(changes)}")
    return svc.venture_dict(session, v)


@router.delete("/{vid}", status_code=204)
def delete(vid: int, session: Session = SessionDep):
    v = _get(session, vid)
    session.delete(v)
    session.commit()
    user_audit(session, "delete_venture", "red", f"User deleted venture {v.name}")


@router.post("/{vid}/checklist/{item_id}/task")
def checklist_task(vid: int, item_id: int, session: Session = SessionDep):
    from atlas.services import tasks as task_svc

    v = _get(session, vid)
    item = next((c for c in v.checklist if c["id"] == item_id), None)
    if not item:
        raise HTTPException(404, "checklist item not found")
    t = task_svc.create_task(session, title=f"{v.name}: {item['title']}"[:300], notes=item["detail"] + (f"\n{item['link']}" if item["link"] else ""),
                             source="venture", source_ref=f"venture:{v.id}:{item_id}")
    return {"task_id": t.id}


@router.post("/{vid}/canvas/refine")
def refine(vid: int, session: Session = SessionDep):
    v = _get(session, vid)
    try:
        c = svc.refine_canvas(v)
    except svc.VentureError as exc:
        raise HTTPException(503, str(exc))
    session.commit()
    return c


@router.post("/{vid}/names")
def names(vid: int, session: Session = SessionDep):
    v = _get(session, vid)
    v.names = svc.name_ideas(v)
    session.commit()
    user_audit(session, "venture_names", "green", f"Generated {len(v.names)} name ideas with domain checks", data_accessed=["rdap"])
    return v.names


class PricingBody(BaseModel):
    target_monthly: float = Field(gt=0, le=1_000_000)
    hours_per_week: float = Field(gt=0, le=80)
    utilisation: float = Field(default=0.6, gt=0, le=1)
    tax_set_aside: float = Field(default=0.25, ge=0, lt=0.8)
    monthly_costs: float = Field(default=150, ge=0)
    gst_registered: bool = False


@router.post("/{vid}/pricing")
def pricing(vid: int, body: PricingBody, session: Session = SessionDep):
    v = _get(session, vid)
    v.pricing = svc.price_plan(**body.model_dump())
    session.commit()
    return v.pricing


@router.post("/{vid}/site")
def make_site(vid: int, session: Session = SessionDep):
    from atlas.modules.career.service import get_master

    v = _get(session, vid)
    master = get_master(session)
    owner = mem.get_value(session, "profile", "full_name") or (master.structured.get("name", "").title() if master else "")
    about = (master.structured.get("summary") if master else "") or v.description
    email = v.business.get("email") or ""
    v.site_html = site.build(v, owner, about, email)
    session.commit()
    user_audit(session, "generate_site", "amber", f"Generated landing page for {v.name}")
    return {"ok": True, "missing_email": not email}


@router.get("/{vid}/site", response_class=HTMLResponse)
def view_site(vid: int, download: bool = False, session: Session = SessionDep):
    v = _get(session, vid)
    if not v.site_html:
        raise HTTPException(404, "no site generated yet")
    headers = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="index.html"'
    return HTMLResponse(v.site_html, headers=headers)


# ------------------------------------------------------------------ leads

class LeadBody(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    company: str = Field(default="", max_length=160)
    email: str = Field(default="", max_length=320)
    source: str = Field(default="", max_length=80)
    value: float | None = None
    next_action: str = Field(default="", max_length=300)
    next_date: date | None = None
    notes: str = Field(default="", max_length=4000)


@router.post("/{vid}/leads", status_code=201)
def add_lead(vid: int, body: LeadBody, session: Session = SessionDep):
    lead = svc.add_lead(session, _get(session, vid), **body.model_dump())
    user_audit(session, "add_lead", "amber", f"Added lead {lead.name}")
    return svc.lead_dict(lead)


class LeadPatch(BaseModel):
    stage: str | None = None
    note: str = ""
    value: float | None = None
    next_action: str | None = None
    next_date: date | None = None
    email: str | None = None
    notes: str | None = None


@router.patch("/leads/{lid}")
def patch_lead(lid: int, body: LeadPatch, session: Session = SessionDep):
    lead = session.get(Lead, lid)
    if not lead:
        raise HTTPException(404, "lead not found")
    try:
        if body.stage:
            svc.move_lead(session, lead, body.stage, body.note)
    except svc.VentureError as exc:
        raise HTTPException(400, str(exc))
    for k in ("value", "next_action", "next_date", "email", "notes"):
        val = getattr(body, k)
        if val is not None:
            setattr(lead, k, val)
    session.commit()
    return svc.lead_dict(lead)


@router.delete("/leads/{lid}", status_code=204)
def delete_lead(lid: int, session: Session = SessionDep):
    lead = session.get(Lead, lid)
    if not lead:
        raise HTTPException(404, "lead not found")
    session.delete(lead)
    session.commit()


class OutreachBody(BaseModel):
    angle: str = Field(default="", max_length=500)


@router.post("/leads/{lid}/outreach")
def outreach(lid: int, body: OutreachBody, session: Session = SessionDep):
    from atlas.modules.mail.service import draft_dict

    lead = session.get(Lead, lid)
    if not lead:
        raise HTTPException(404, "lead not found")
    try:
        d = svc.draft_outreach(session, session.get(Venture, lead.venture_id), lead, body.angle)
    except svc.VentureError as exc:
        raise HTTPException(503 if "AI" in str(exc) else 400, str(exc))
    user_audit(session, "draft_outreach", "amber", f"Drafted outreach to {lead.name} (not sent)")
    return draft_dict(d)


# ------------------------------------------------------------------ invoices

class InvoiceBody(BaseModel):
    client_name: str = Field(min_length=1, max_length=200)
    client_email: str = Field(default="", max_length=320)
    client_address: str = Field(default="", max_length=500)
    items: list[dict[str, Any]] = Field(min_length=1, max_length=50)
    due_days: int = Field(default=14, ge=0, le=120)
    lead_id: int | None = None
    notes: str = Field(default="", max_length=2000)


@router.post("/{vid}/invoices", status_code=201)
def create_invoice(vid: int, body: InvoiceBody, session: Session = SessionDep):
    try:
        inv = svc.create_invoice(session, _get(session, vid), **body.model_dump())
    except svc.VentureError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "create_invoice", "amber", f"Created {inv.number} for {inv.client_name} (${inv.total_cents / 100:,.2f})")
    return svc.invoice_dict(inv)


class InvoicePatch(BaseModel):
    status: str


@router.patch("/invoices/{iid}")
def patch_invoice(iid: int, body: InvoicePatch, session: Session = SessionDep):
    inv = session.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "invoice not found")
    if body.status not in ("draft", "sent", "paid", "void"):
        raise HTTPException(400, "invalid status")
    inv.status = body.status
    inv.paid_date = today() if body.status == "paid" else None
    session.commit()
    user_audit(session, "update_invoice", "amber", f"{inv.number} -> {body.status}")
    return svc.invoice_dict(inv)


@router.get("/invoices/{iid}/html", response_class=HTMLResponse)
def invoice_html(iid: int, session: Session = SessionDep):
    inv = session.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "invoice not found")
    return HTMLResponse(svc.invoice_html(session.get(Venture, inv.venture_id), inv),
                        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@router.get("/revenue/summary")
def revenue(session: Session = SessionDep):
    return svc.revenue(session)
