"""Venture tools, rules and briefing section."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.core.permissions import Level
from atlas.models import Lead, Opportunity, Venture
from atlas.modules.venture import service as svc
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule
from atlas.services.briefing import Section, register_section
from atlas.tools.base import Tool, ToolContext, ToolResult, register


class CreateArgs(BaseModel):
    opportunity_id: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, max_length=160)
    description: str = Field(default="", max_length=3000)


def _create(ctx: ToolContext, a: CreateArgs) -> ToolResult:
    opp_id = a.opportunity_id
    if not opp_id and not a.name:
        best = ctx.session.scalar(select(Opportunity).where(Opportunity.kind == "idea").order_by(Opportunity.score.desc()))
        if best is None:
            return ToolResult.fail("Tell me what the business is, or research income ideas first.")
        opp_id = best.id
    try:
        v = svc.create(ctx.session, name=a.name, opportunity_id=opp_id, description=a.description)
    except svc.VentureError as exc:
        return ToolResult.fail(str(exc))
    return ToolResult(True, f"Started venture \"{v.name}\" with a lean canvas, {len(v.offer)} packages and a "
                      f"{len(v.checklist)}-step Australian launch checklist. First step: {v.checklist[0]['title']}.",
                      data=svc.venture_dict(ctx.session, v, full=False), kind="venture", data_accessed=["opportunities"])


register(Tool("start_venture", "venture", "Turn an income idea into a venture: plan, packages, pricing and launch checklist.",
              Level.AMBER, CreateArgs, _create))


class NoArgs(BaseModel):
    pass


def _status(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    vs = list(ctx.session.scalars(select(Venture).where(Venture.stage != "paused").order_by(Venture.updated_at.desc())))
    if not vs:
        return ToolResult(True, "No ventures yet. Say \"start a business from my best idea\" to begin.", data=[], kind="ventures")
    parts = []
    for v in vs:
        d = svc.venture_dict(ctx.session, v, full=False)
        parts.append(f"{v.name} ({v.stage}, {d['progress']:.0%} of launch checklist done, "
                     f"${d['revenue']['paid_this_month']:,.0f} paid this month); next: {'; '.join(d['next_steps'][:2])}")
    return ToolResult(True, "Ventures: " + " | ".join(parts), data=[svc.venture_dict(ctx.session, v, full=False) for v in vs],
                      kind="ventures", data_accessed=["ventures"])


register(Tool("venture_status", "venture", "Progress, revenue, pipeline and next steps for your ventures.",
              Level.GREEN, NoArgs, _status, read_only=True))


class LeadArgs(BaseModel):
    venture_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=160)
    company: str = Field(default="", max_length=160)
    email: str = Field(default="", max_length=320)
    notes: str = Field(default="", max_length=2000)


def _lead(ctx: ToolContext, a: LeadArgs) -> ToolResult:
    v = ctx.session.get(Venture, a.venture_id)
    if v is None:
        return ToolResult.fail("Venture not found.")
    lead = svc.add_lead(ctx.session, v, name=a.name, company=a.company, email=a.email, notes=a.notes)
    return ToolResult(True, f"Added lead {lead.name} to {v.name}.", data=svc.lead_dict(lead), data_accessed=["ventures"])


register(Tool("add_lead", "venture", "Add a potential client to a venture's pipeline.", Level.AMBER, LeadArgs, _lead))


class OutreachArgs(BaseModel):
    lead_id: int = Field(ge=1)
    angle: str = Field(default="", max_length=500)


def _outreach(ctx: ToolContext, a: OutreachArgs) -> ToolResult:
    lead = ctx.session.get(Lead, a.lead_id)
    if lead is None:
        return ToolResult.fail("Lead not found.")
    try:
        d = svc.draft_outreach(ctx.session, ctx.session.get(Venture, lead.venture_id), lead, a.angle)
    except svc.VentureError as exc:
        return ToolResult.fail(str(exc))
    warn = (" ⚠ " + "; ".join(d.checks["issues"])) if d.checks.get("issues") else ""
    return ToolResult(True, f"Drafted outreach to {lead.name} (email draft #{d.id}). It's in Email Manager > Drafts; "
                      f"sending needs your approval.{warn}", data={"draft_id": d.id, "body": d.body}, data_accessed=["resume", "ventures"])


register(Tool("draft_outreach", "venture", "Draft a first-contact email to a lead (draft only; sending requires approval).",
              Level.AMBER, OutreachArgs, _outreach))


@rule(34, "venture_start")
def _r_start(text: str, env: RuleEnv):
    if re.search(r"\b(start|launch|build|create|turn)\b.*\b(business|venture|side business|company)\b", text, re.I) and \
            not re.search(r"\b(ideas?|status|progress)\b", text, re.I):
        return [PlannedCall("start_venture", {}, "start a venture from the best idea")]
    return None


@rule(34, "venture_status")
def _r_status(text: str, env: RuleEnv):
    if re.search(r"\b(my )?(business|venture)s?\b.*\b(status|progress|doing|update)\b|\bhow('s| is) (my )?(business|venture)", text, re.I):
        return [PlannedCall("venture_status", {}, "venture status")]
    return None


@register_section(55)
def _venture_section(session: Session) -> Section | None:
    vs = list(session.scalars(select(Venture).where(Venture.stage.not_in(("paused",)))))
    if not vs:
        return None
    items = []
    for v in vs:
        d = svc.venture_dict(session, v, full=False)
        items.append({"id": v.id, "name": v.name, "stage": v.stage, "progress": d["progress"], "next": d["next_steps"][:1],
                      "paid_this_month": d["revenue"]["paid_this_month"]})
    first = items[0]
    return Section("venture", "Ventures", items,
                   headline=f"{first['name']}: next step - {first['next'][0]}" if first["next"] else None)
