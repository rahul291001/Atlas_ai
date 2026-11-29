"""Income research business logic."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.core import untrusted
from atlas.core.clock import today
from atlas.models import Opportunity
from atlas.modules.career import generate
from atlas.modules.career import service as career
from atlas.modules.income import engine, sources
from atlas.services import memory as mem
from atlas.services import tasks as task_svc


class IncomeError(ValueError):
    pass


def target_rate(session: Session) -> float:
    v = mem.get_value(session, "preference", "freelance_target_rate")
    try:
        return float(re.sub(r"[^\d.]", "", v)) if v else 60.0
    except ValueError:
        return 60.0


def my_skills(session: Session) -> list[str]:
    master = career.get_master(session)
    if master is None:
        raise IncomeError("Upload your master resume first so opportunities can be matched to your skills.")
    return list(master.skills)


def default_queries(skills: list[str]) -> list[str]:
    q = []
    s = set(skills)
    if s & {"Microsoft Entra ID", "Microsoft 365", "Conditional Access"}:
        q.append("microsoft 365 security")
    if "PowerShell" in s:
        q.append("powershell")
    if "Python" in s:
        q.append("python automation")
    if "LLM / generative AI" in s:
        q.append("ai automation")
    if {"React", "Node.js"} <= s:
        q.append("react node")
    return q[:4] or ["python"]


def upsert(session: Session, d: sources.OppData, rates: dict[str, float]) -> Opportunity:
    o = session.scalar(select(Opportunity).where(Opportunity.source == d.source, Opportunity.external_id == d.external_id))
    fields = dict(kind=d.kind, title=d.title, description=d.description, url=d.url, budget_min=d.budget_min,
                  budget_max=d.budget_max, currency=d.currency, budget_type=d.budget_type, skills=d.skills,
                  bids=d.bids, avg_bid=d.avg_bid, posted_at=d.posted_at,
                  budget_aud_min=sources.to_aud(d.budget_min, d.currency, rates),
                  budget_aud_max=sources.to_aud(d.budget_max, d.currency, rates))
    if o is None:
        o = Opportunity(source=d.source, external_id=d.external_id, **fields)
        session.add(o)
    else:
        for k, v in fields.items():
            setattr(o, k, v)
    session.flush()
    return o


def opp_dict(o: Opportunity) -> dict[str, Any]:
    return {"id": o.id, "kind": o.kind, "source": o.source, "title": o.title, "description": o.description, "url": o.url,
            "budget_min": o.budget_min, "budget_max": o.budget_max, "currency": o.currency,
            "budget_aud_min": o.budget_aud_min, "budget_aud_max": o.budget_aud_max, "budget_type": o.budget_type,
            "skills": o.skills, "bids": o.bids, "avg_bid": o.avg_bid,
            "posted_at": o.posted_at.isoformat() + "Z" if o.posted_at else None, "score": o.score,
            "evaluation": o.evaluation, "plan": o.plan, "status": o.status, "notes": o.notes,
            "created_at": o.created_at.isoformat() + "Z"}


def evaluate(session: Session, o: Opportunity, skills: list[str] | None = None) -> Opportunity:
    skills = skills if skills is not None else my_skills(session)
    note = "" if o.currency == "AUD" else f"Converted from {o.currency} at the latest ECB reference rate."
    if o.kind == "idea":
        return o
    ev = engine.evaluate(opp_dict(o), skills, target_rate(session), note)
    o.evaluation = ev
    o.score = ev["score"]
    session.flush()
    return o


def find_freelance(session: Session, query: str | None = None, count: int = 8) -> dict[str, Any]:
    skills = my_skills(session)
    queries = [query] if query else default_queries(skills)
    rates = sources.aud_rates()
    found: dict[int, Opportunity] = {}
    errors: list[str] = []
    used: set[str] = set()
    for q in queries:
        try:
            for d in sources.freelancer_projects(q, 30):
                o = upsert(session, d, rates)
                found[o.id] = o
            used.add("Freelancer.com")
        except sources.SourceError as exc:
            errors.append(str(exc))
        try:
            for d in sources.hn_seeking_freelancer(q.split()[0], 10):
                o = upsert(session, d, rates)
                found[o.id] = o
            used.add("Hacker News")
        except sources.SourceError as exc:
            errors.append(str(exc))
    for o in found.values():
        evaluate(session, o, skills)
    session.commit()
    ranked = sorted((o for o in found.values() if o.status != "dismissed"), key=lambda o: -(o.score or 0))
    realistic = [o for o in ranked if o.evaluation.get("recommendation") != "skip"]
    return {"queries": queries, "sources": sorted(used), "errors": sorted(set(errors)), "searched": len(found),
            "realistic": len(realistic), "results": [opp_dict(o) for o in (realistic or ranked)[:count]]}


def research_ideas(session: Session) -> dict[str, Any]:
    skills = my_skills(session)
    demand: dict[str, dict] = {}
    for t in engine.IDEA_TEMPLATES:
        if len(t["needs"] & set(skills)) >= (len(t["needs"]) + 1) // 2:
            demand[t["key"]] = sources.freelancer_demand(t["demand_query"])
    items = engine.ideas(skills, demand, target_rate(session))
    stored = []
    for it in items:
        o = session.scalar(select(Opportunity).where(Opportunity.source == "atlas", Opportunity.external_id == it["key"]))
        if o is None:
            o = Opportunity(kind="idea", source="atlas", external_id=it["key"], title=it["title"])
            session.add(o)
        o.description = it["target_customers"]
        o.evaluation = it
        o.score = it["score"]
        o.budget_aud_min, o.budget_aud_max = it["pricing_aud"]["min"], it["pricing_aud"]["max"]
        o.skills = it["skills_used"]
        stored.append(o)
    session.commit()
    narrative = ""
    if llm.llm_ready() and items:
        try:
            narrative = llm.complete_text(
                "You are a pragmatic small-business advisor in Australia. In 4-6 sentences, compare these income "
                "options for the user and say which one to try first and why, using ONLY the figures given. "
                "Mention that figures are estimates. No hype.",
                str([{k: i[k] for k in ("title", "pricing_aud", "monthly_revenue_estimate_aud", "effective_hourly_aud",
                                        "skills_to_add", "demand_signal", "risks")} for i in items]), max_tokens=400)
        except llm.LLMError:
            narrative = ""
    return {"ideas": [{**opp_dict(o)} for o in stored], "narrative": narrative, "target_hourly_aud": target_rate(session)}


def make_plan(session: Session, o: Opportunity) -> dict[str, Any]:
    base = o.evaluation if o.kind == "idea" else (o.evaluation or evaluate(session, o).evaluation)
    steps = engine.plan_for({**opp_dict(o), "first_steps": base.get("first_steps", [])}, base)
    extra: list[str] = []
    if llm.llm_ready():
        try:
            out = llm.complete_json(
                "Suggest up to 4 concrete, specific next steps for this opportunity (each under 15 words). "
                'Return JSON {"steps": [str]}. ' + untrusted.UNTRUSTED_RULES,
                untrusted.wrap("opportunity", f"{o.title}\n\n{o.description[:4000]}"), max_tokens=400)
            extra = [str(s)[:150] for s in (out.get("steps", []) if isinstance(out, dict) else [])][:4]
        except llm.LLMError:
            pass
    o.plan = {"steps": steps, "ai_suggestions": extra}
    session.commit()
    return o.plan


def plan_to_tasks(session: Session, o: Opportunity) -> int:
    plan = o.plan or make_plan(session, o)
    n = 0
    for s in plan["steps"]:
        task_svc.create_task(session, title=s["title"][:300], priority="medium",
                             due_date=today() + timedelta(days=int(s.get("days", 0))), source="income",
                             source_ref=f"opp:{o.id}", commit=False)
        n += 1
    o.status = "pursuing" if o.status in ("new", "shortlisted") else o.status
    session.commit()
    return n


def draft_proposal(session: Session, o: Opportunity) -> dict[str, Any]:
    if not llm.llm_ready():
        raise IncomeError("Drafting a proposal needs the local AI model, which isn't available right now.")
    master = career.get_master(session)
    if master is None:
        raise IncomeError("Upload your master resume first.")
    ev = o.evaluation or evaluate(session, o).evaluation
    text = llm.complete_text(
        "Write a short freelance proposal (120-200 words) for this project: show you understood the requirement, "
        "name 2-3 relevant things the freelancer has actually done (from the resume only), propose a clear first "
        "milestone, and ask one clarifying question. No price unless the user provides one. " + generate.RULES,
        f"RESUME (trusted):\n{master.text[:6000]}\n\nPROJECT:\n" + untrusted.wrap("project brief", f"{o.title}\n\n{o.description}"),
        max_tokens=600, temperature=0.4)
    issues = generate.Verifier(master.text, master.skills).problems(text)
    return {"text": text.strip(), "issues": issues, "note": "Not sent anywhere - copy it into the platform yourself if you decide to bid.",
            "evaluation": ev}
