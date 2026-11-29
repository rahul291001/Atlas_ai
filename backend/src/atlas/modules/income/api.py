"""Income research endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from atlas.api.deps import Session, SessionDep, user_audit
from atlas.models import Opportunity
from atlas.modules.income import service as svc
from atlas.modules.income.sources import SourceError

router = APIRouter(prefix="/api/income", tags=["income"])


class FindBody(BaseModel):
    query: str | None = Field(default=None, max_length=100)
    count: int = Field(default=12, ge=1, le=30)


@router.post("/freelance/search")
def search(body: FindBody, session: Session = SessionDep):
    try:
        r = svc.find_freelance(session, body.query, body.count)
    except (svc.IncomeError, SourceError) as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "find_freelance_projects", "green", f"Evaluated {r['searched']} projects",
               {"query": body.query or "auto"}, data_accessed=["freelancer.com", "hacker news"])
    return r


@router.post("/ideas")
def ideas(session: Session = SessionDep):
    try:
        r = svc.research_ideas(session)
    except svc.IncomeError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "research_income_ideas", "green", f"Researched {len(r['ideas'])} ideas")
    return r


@router.get("/opportunities")
def opportunities(kind: str | None = None, status: str | None = None, session: Session = SessionDep):
    stmt = select(Opportunity)
    if kind:
        stmt = stmt.where(Opportunity.kind == kind)
    stmt = stmt.where(Opportunity.status == status) if status else stmt.where(Opportunity.status != "dismissed")
    return [svc.opp_dict(o) for o in session.scalars(stmt.order_by(Opportunity.score.desc().nullslast()).limit(200))]


class OppPatch(BaseModel):
    status: str | None = None
    notes: str | None = Field(default=None, max_length=4000)


@router.patch("/opportunities/{oid}")
def patch(oid: int, body: OppPatch, session: Session = SessionDep):
    o = session.get(Opportunity, oid)
    if not o:
        raise HTTPException(404, "opportunity not found")
    if body.status:
        if body.status not in ("new", "shortlisted", "pursuing", "dismissed", "won", "lost"):
            raise HTTPException(400, "invalid status")
        o.status = body.status
    if body.notes is not None:
        o.notes = body.notes
    session.commit()
    user_audit(session, "update_opportunity", "amber", f"Opportunity #{oid} → {o.status}")
    return svc.opp_dict(o)


@router.post("/opportunities/{oid}/plan")
def plan(oid: int, create_tasks: bool = False, session: Session = SessionDep):
    o = session.get(Opportunity, oid)
    if not o:
        raise HTTPException(404, "opportunity not found")
    p = svc.make_plan(session, o)
    n = svc.plan_to_tasks(session, o) if create_tasks else 0
    user_audit(session, "plan_opportunity", "amber", f"Planned #{oid}" + (f", {n} tasks created" if n else ""))
    return {"plan": p, "tasks_created": n, "opportunity": svc.opp_dict(o)}


@router.post("/opportunities/{oid}/proposal")
def proposal(oid: int, session: Session = SessionDep):
    o = session.get(Opportunity, oid)
    if not o:
        raise HTTPException(404, "opportunity not found")
    try:
        p = svc.draft_proposal(session, o)
    except svc.IncomeError as exc:
        raise HTTPException(503 if "AI" in str(exc) else 400, str(exc))
    user_audit(session, "draft_proposal", "amber", f"Drafted proposal for #{oid} (not sent)")
    return p
