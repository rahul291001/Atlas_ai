"""Income tools, rules, briefing and weekly scan. ATLAS never bids or contacts clients."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.config import Settings
from atlas.core.permissions import Level
from atlas.models import Opportunity
from atlas.modules.income import service as svc
from atlas.modules.income.sources import SourceError
from atlas.orchestrator.rules import PlannedCall, RuleEnv, extract_count, rule
from atlas.services.briefing import Section, register_section
from atlas.services.scheduler import JobOutput, job as scheduled
from atlas.tools.base import Tool, ToolContext, ToolResult, register


class FindArgs(BaseModel):
    query: str | None = Field(default=None, max_length=100)
    count: int = Field(default=5, ge=1, le=20)


def _find(ctx: ToolContext, a: FindArgs) -> ToolResult:
    try:
        r = svc.find_freelance(ctx.session, a.query, a.count)
    except (svc.IncomeError, SourceError) as exc:
        return ToolResult.fail(str(exc))
    res = r["results"]
    if not res:
        return ToolResult(True, "No suitable freelance projects found right now.", data=r, kind="opportunities", external=True)
    top = "; ".join(f"{o['title'][:60]} ({o['score']:.0f}, ~${(o['evaluation'].get('effective_hourly_aud') or 0):,.0f}/h)" for o in res[:a.count])
    text = (f"Checked {r['searched']} live projects on {', '.join(r['sources'])}; {r['realistic']} look realistic for you. "
            f"Best: {top}. Nothing has been bid on or sent.")
    return ToolResult(True, text, data=r, kind="opportunities", external=True, data_accessed=["freelancer.com", "hacker news", "resume"])


register(Tool("find_freelance_projects", "income", "Find live freelance projects (Freelancer.com, HN) and evaluate fit, effort, rate, competition and risk. Never bids.",
              Level.GREEN, FindArgs, _find))


class NoArgs(BaseModel):
    pass


def _ideas(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    try:
        r = svc.research_ideas(ctx.session)
    except svc.IncomeError as exc:
        return ToolResult.fail(str(exc))
    ideas = r["ideas"]
    text = f"{len(ideas)} income idea(s) that fit your skills. " + "; ".join(
        f"{i['title']} (~${i['evaluation']['monthly_revenue_estimate_aud']['conservative']:,}-"
        f"{i['evaluation']['monthly_revenue_estimate_aud']['optimistic']:,}/month est.)" for i in ideas[:3])
    if r["narrative"]:
        text += "\n\n" + r["narrative"]
    return ToolResult(True, text, data=r, kind="ideas", data_accessed=["resume", "freelancer.com demand"])


register(Tool("research_income_ideas", "income", "Research realistic additional-income ideas that fit the user's skills, with demand, revenue, cost and risk estimates.",
              Level.GREEN, NoArgs, _ideas))


class OppRef(BaseModel):
    opportunity_id: int = Field(ge=1)


def _evaluate(ctx: ToolContext, a: OppRef) -> ToolResult:
    o = ctx.session.get(Opportunity, a.opportunity_id)
    if o is None:
        return ToolResult.fail("Opportunity not found.")
    try:
        svc.evaluate(ctx.session, o)
        ctx.session.commit()
    except svc.IncomeError as exc:
        return ToolResult.fail(str(exc))
    e = o.evaluation
    return ToolResult(True, f"{o.title}: {o.score:.0f}/100 - {e.get('next_action', '')}", data=[svc.opp_dict(o)],
                      kind="opportunities_detail", external=True, data_accessed=["opportunity"])


register(Tool("evaluate_opportunity", "income", "Re-evaluate a stored opportunity.", Level.GREEN, OppRef, _evaluate))


class CompareArgs(BaseModel):
    opportunity_ids: list[int] = Field(min_length=2, max_length=6)


def _compare(ctx: ToolContext, a: CompareArgs) -> ToolResult:
    rows = [ctx.session.get(Opportunity, i) for i in a.opportunity_ids]
    rows = [r for r in rows if r]
    if len(rows) < 2:
        return ToolResult.fail("Need at least two existing opportunities to compare.")
    rows.sort(key=lambda r: -(r.score or 0))
    return ToolResult(True, f"Best of {len(rows)}: {rows[0].title} ({rows[0].score:.0f}).",
                      data=[svc.opp_dict(r) for r in rows], kind="opportunities_compare", data_accessed=["opportunities"])


register(Tool("compare_opportunities", "income", "Compare stored opportunities side by side.", Level.GREEN, CompareArgs,
              _compare, read_only=True))


def _plan(ctx: ToolContext, a: OppRef) -> ToolResult:
    o = ctx.session.get(Opportunity, a.opportunity_id)
    if o is None:
        return ToolResult.fail("Opportunity not found.")
    plan = svc.make_plan(ctx.session, o)
    n = svc.plan_to_tasks(ctx.session, o)
    return ToolResult(True, f"Created an execution plan for \"{o.title}\" and added {n} task(s) to your list.",
                      data=plan, data_accessed=["opportunity", "tasks"])


register(Tool("plan_opportunity", "income", "Build an execution plan for an opportunity and add its steps as tasks.",
              Level.AMBER, OppRef, _plan))


def _proposal(ctx: ToolContext, a: OppRef) -> ToolResult:
    o = ctx.session.get(Opportunity, a.opportunity_id)
    if o is None:
        return ToolResult.fail("Opportunity not found.")
    try:
        p = svc.draft_proposal(ctx.session, o)
    except svc.IncomeError as exc:
        return ToolResult.fail(str(exc))
    warn = (" ⚠ Fact check: " + "; ".join(p["issues"])) if p["issues"] else ""
    return ToolResult(True, f"Drafted a proposal for \"{o.title}\". {p['note']}{warn}\n\n{p['text']}", data=p,
                      data_accessed=["resume", "opportunity"])


register(Tool("draft_proposal", "income", "Draft a freelance proposal for review (never submitted or sent).",
              Level.AMBER, OppRef, _proposal))


@rule(32, "freelance")
def _r_find(text: str, env: RuleEnv):
    if re.search(r"\b(freelance|freelancing|gig|contract work|side projects?|client projects?)\b", text, re.I) and \
            re.search(r"\b(find|search|look|show|any|get|realistic)\b", text, re.I):
        q = None
        m = re.search(r"\b(?:for|in|using|with)\s+([a-z0-9 +#./-]{3,40})$", text, re.I)
        if m and not re.search(r"\b(me|i could|complete)\b", m.group(1), re.I):
            q = m.group(1).strip()
        args: dict = {"count": extract_count(text, 5)}
        if q:
            args["query"] = q
        return [PlannedCall("find_freelance_projects", args, "find freelance projects")]
    return None


@rule(33, "income_ideas")
def _r_ideas(text: str, env: RuleEnv):
    if re.search(r"\b(income ideas?|side hustles?|extra (money|income)|additional income|make (more )?money|earn more|"
                 r"business ideas?|ways to (earn|make))\b", text, re.I):
        return [PlannedCall("research_income_ideas", {}, "research income ideas")]
    return None


@register_section(50)
def _income_section(session: Session) -> Section:
    rows = list(session.scalars(select(Opportunity).where(Opportunity.kind != "idea", Opportunity.status.in_(("new", "shortlisted")),
                                                          Opportunity.score >= 60).order_by(Opportunity.score.desc()).limit(4)))
    items = [{"id": o.id, "title": o.title, "score": o.score,
              "rate": (o.evaluation or {}).get("effective_hourly_aud")} for o in rows]
    return Section("income", "Income opportunities", items,
                   headline=f"{len(items)} promising freelance project(s)" if items else None)


@scheduled("freelance_scan", "weekly:0:08:00", "Weekly scan of freelance projects that fit your skills (no bidding).")
def freelance_scan(session: Session, settings: Settings, params: dict) -> JobOutput:
    try:
        r = svc.find_freelance(session, None, 10)
    except svc.IncomeError as exc:
        return JobOutput(str(exc), skipped=True)
    if r["errors"] and not r["searched"]:
        raise RuntimeError("; ".join(r["errors"]))
    return JobOutput(f"Evaluated {r['searched']} projects; {r['realistic']} realistic.", {"realistic": r["realistic"]})
