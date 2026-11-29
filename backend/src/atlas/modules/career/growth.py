"""Career growth: job-market snapshot, skill-gap learning plan, preference learning, mock interviews."""

from __future__ import annotations

import re
import statistics
from collections import Counter
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.api.deps import SessionDep, user_audit
from atlas.core import untrusted
from atlas.core.clock import today
from atlas.core.permissions import Level
from atlas.db import utcnow
from atlas.models import InterviewSession, Job, JobAnalysis
from atlas.modules.career import generate, service as svc, skills as tax
from atlas.modules.career.api import router
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule
from atlas.services import memory as mem
from atlas.services import tasks as task_svc
from atlas.tools.base import Tool, ToolContext, ToolResult, register

RESOURCES: dict[str, list[tuple[str, str]]] = {
    "SOC operations": [("TryHackMe - SOC Level 1 path", "https://tryhackme.com/path/outline/soclevel1"),
                       ("Microsoft SC-200: Security Operations Analyst", "https://learn.microsoft.com/credentials/certifications/security-operations-analyst/")],
    "SIEM": [("Splunk Fundamentals (free)", "https://www.splunk.com/en_us/training/free-courses/overview.html"),
             ("Microsoft Sentinel ninja training", "https://techcommunity.microsoft.com/blog/microsoftsentinelblog/become-a-microsoft-sentinel-ninja-the-complete-level-400-training/1246310")],
    "Microsoft Sentinel": [("Microsoft Learn: Sentinel learning path", "https://learn.microsoft.com/training/paths/sc-200-utilize-kql-for-azure-sentinel/")],
    "KQL": [("Must Learn KQL (free series)", "https://github.com/rod-trent/MustLearnKQL")],
    "Splunk": [("Splunk Fundamentals (free)", "https://www.splunk.com/en_us/training/free-courses/overview.html")],
    "Incident response": [("TryHackMe - Incident Response modules", "https://tryhackme.com/module/incident-response-and-forensics"),
                          ("NIST SP 800-61 (read the summary)", "https://csrc.nist.gov/pubs/sp/800/61/r3/final")],
    "Threat hunting": [("TryHackMe - Threat Hunting", "https://tryhackme.com/room/introductiontothreathunting")],
    "Vulnerability management": [("Tenable Nessus Essentials (free licence)", "https://www.tenable.com/products/nessus/nessus-essentials")],
    "Penetration testing": [("TryHackMe - Jr Penetration Tester path", "https://tryhackme.com/path/outline/jrpenetrationtester")],
    "ISO 27001": [("ISO 27001 overview (ISO)", "https://www.iso.org/standard/27001")],
    "Essential Eight": [("ASD Essential Eight maturity model", "https://www.cyber.gov.au/resources-business-and-government/essential-cyber-security/essential-eight")],
    "NIST CSF": [("NIST Cybersecurity Framework 2.0", "https://www.nist.gov/cyberframework")],
    "Networking": [("Cisco Networking Basics (free)", "https://www.netacad.com/courses/networking-basics")],
    "Firewalls": [("Palo Alto Networks Cybersecurity Foundation (free)", "https://beacon.paloaltonetworks.com/")],
    "AWS": [("AWS Skill Builder - Security Fundamentals", "https://skillbuilder.aws/")],
    "Cloud security": [("Microsoft AZ-500 learning path", "https://learn.microsoft.com/credentials/certifications/azure-security-engineer/")],
    "CompTIA Security+": [("Professor Messer Security+ (free videos)", "https://www.professormesser.com/security-plus/sy0-701/sy0-701-video/sy0-701-comptia-security-plus-course/")],
    "Digital forensics": [("TryHackMe - Digital Forensics", "https://tryhackme.com/module/digital-forensics")],
    "Python": [("Automate the Boring Stuff (free)", "https://automatetheboringstuff.com/")],
}


# ------------------------------------------------------------------ market snapshot

def market(session: Session, days: int = 30) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    rows = session.execute(select(Job, JobAnalysis).outerjoin(JobAnalysis, JobAnalysis.job_id == Job.id)
                           .where(Job.fetched_at >= since)).all()
    rows = svc.dedupe(rows)
    if not rows:
        return {"jobs": 0}
    prof = svc.profile(session)
    mine = set(prof.skills)
    demand: Counter[str] = Counter()
    for j, _a in rows:
        for s in tax.extract(f"{j.title}\n{j.description}"):
            if s not in tax.LOW_SIGNAL:
                demand[s] += 1
    n = len(rows)
    salaries = sorted(v for j, _ in rows for v in ([j.salary_max or j.salary_min] if (j.salary_max or j.salary_min) else []))
    arrangement = Counter(j.work_arrangement for j, _ in rows)
    entry = sum(1 for j, _ in rows if re.search(r"graduate|junior|entry|associate|level 1|\bl1\b", j.title, re.I))
    top = [{"skill": s, "share": round(c / n, 3), "have": s in mine} for s, c in demand.most_common(15)]
    gaps = [t for t in top if not t["have"]][:6]
    scored = [a.score for _j, a in rows if a]
    return {
        "jobs": n, "days": days, "entry_level": entry,
        "salary_median": statistics.median(salaries) if salaries else None, "salary_samples": len(salaries),
        "arrangement": dict(arrangement), "top_skills": top, "gaps": gaps,
        "average_score": round(statistics.mean(scored), 1) if scored else None,
        "strong_matches": sum(1 for s in scored if s >= 65),
    }


def learning_plan(session: Session) -> list[dict[str, Any]]:
    m = market(session)
    plan = []
    for g in m.get("gaps", []):
        plan.append({"skill": g["skill"], "share": g["share"], "why": f"Asked for in {g['share']:.0%} of recent ads you don't yet list.",
                     "resources": [{"title": t, "url": u} for t, u in RESOURCES.get(g["skill"], [])]})
    return plan


# ------------------------------------------------------------------ preference learning

def _tokens(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", title.lower()) if w not in {"analyst", "engineer", "security", "cyber", "junior", "senior"}}


def record_dismissal(session: Session, job: Job) -> None:
    if job.company:
        mem.remember(session, kind="correction", key=f"job_dislike_company_{re.sub(r'[^a-z0-9]+', '_', job.company.lower())[:80]}",
                     value=job.company, source="user")
    for t in _tokens(job.title):
        key = f"job_dislike_word_{t}"
        n = int(mem.get_value(session, "correction", key) or 0)
        mem.remember(session, kind="correction", key=key, value=str(n + 1), source="user")


def preference_adjustment(session: Session, job: Job) -> tuple[float, list[str]]:
    penalty, why = 0.0, []
    if job.company:
        key = f"job_dislike_company_{re.sub(r'[^a-z0-9]+', '_', job.company.lower())[:80]}"
        if mem.get_value(session, "correction", key):
            penalty += 15
            why.append(f"You've dismissed roles at {job.company} before.")
    words = [t for t in _tokens(job.title) if int(mem.get_value(session, "correction", f"job_dislike_word_{t}") or 0) >= 2]
    if words:
        penalty += min(10, 5 * len(words))
        why.append("Similar to roles you've dismissed (" + ", ".join(words[:3]) + ").")
    return penalty, why


# ------------------------------------------------------------------ mock interviews

INTERVIEWER = ("You are an experienced hiring manager interviewing a junior candidate for the role below. Ask ONE question at a "
               "time, mixing behavioural and technical questions relevant to the job. Be realistic but encouraging. "
               + untrusted.UNTRUSTED_RULES)


def _job_block(job: Job | None, role: str) -> str:
    if job is None:
        return f"ROLE: {role}"
    return untrusted.wrap("job ad", f"{job.title} at {job.company}\n\n{job.description[:5000]}")


def start_interview(session: Session, job_id: int | None, role: str = "") -> InterviewSession:
    job = session.get(Job, job_id) if job_id else None
    if job_id and job is None:
        raise HTTPException(404, "job not found")
    role = role or (f"{job.title} at {job.company}" if job else "Junior Cybersecurity Analyst")
    if llm.llm_ready():
        q = llm.complete_text(INTERVIEWER, f"{_job_block(job, role)}\n\nOpen the interview: greet the candidate in one "
                                           "sentence and ask your first question.", max_tokens=200, temperature=0.6)
    else:
        q = "Tell me about yourself and why you're interested in this role."
    s = InterviewSession(job_id=job.id if job else None, role=role, turns=[{"role": "interviewer", "text": q.strip()}])
    session.add(s)
    session.commit()
    return s


def answer(session: Session, s: InterviewSession, text: str) -> InterviewSession:
    if s.status != "active":
        raise HTTPException(400, "This interview has finished.")
    job = session.get(Job, s.job_id) if s.job_id else None
    turns = [*s.turns, {"role": "candidate", "text": text.strip()}]
    asked = sum(1 for t in turns if t["role"] == "interviewer")
    if llm.llm_ready():
        transcript = "\n".join(f"{t['role'].upper()}: {t['text']}" for t in turns[-8:])
        out = llm.complete_json(
            INTERVIEWER + ' Return JSON {"feedback": str (one or two sentences of coaching on the last answer: what was '
            'strong, what to add, e.g. a STAR structure or a concrete example), "next_question": str}.',
            f"{_job_block(job, s.role)}\n\nTRANSCRIPT SO FAR:\n" + untrusted.wrap("transcript", transcript), max_tokens=500)
        feedback = str(out.get("feedback", "")) if isinstance(out, dict) else ""
        nxt = str(out.get("next_question", "")) if isinstance(out, dict) else ""
    else:
        feedback, nxt = "", generate._BEHAVIOURAL[min(asked - 1, len(generate._BEHAVIOURAL) - 1)]
    turns[-1]["feedback"] = feedback
    if nxt and asked < 8:
        turns.append({"role": "interviewer", "text": nxt})
    s.turns = turns
    session.commit()
    return s


def finish(session: Session, s: InterviewSession) -> InterviewSession:
    answers = [t for t in s.turns if t["role"] == "candidate"]
    if not answers:
        raise HTTPException(400, "Answer at least one question first.")
    if llm.llm_ready():
        transcript = "\n".join(f"{t['role'].upper()}: {t['text']}" for t in s.turns)
        out = llm.complete_json(
            "You are an interview coach. Assess this mock interview. Return JSON {\"scores\": {\"communication\": 1-5, "
            "\"technical\": 1-5, \"examples\": 1-5, \"role_fit\": 1-5}, \"strengths\": [str], \"improve\": [str], "
            "\"summary\": str}. Be specific and kind. " + untrusted.UNTRUSTED_RULES,
            untrusted.wrap("transcript", transcript, limit=14000), max_tokens=800)
        s.feedback = out if isinstance(out, dict) else {}
    else:
        s.feedback = {"summary": "Local AI offline - review your answers against the STAR structure (situation, task, action, result)."}
    s.status = "finished"
    session.commit()
    mem.remember(session, kind="event", key=f"mock_interview_{s.id}",
                 value=f"{today():%d/%m/%Y}: mock interview for {s.role} - {s.feedback.get('summary', '')[:300]}", source="atlas")
    return s


def interview_dict(s: InterviewSession) -> dict[str, Any]:
    return {"id": s.id, "job_id": s.job_id, "role": s.role, "turns": s.turns, "status": s.status, "feedback": s.feedback,
            "created_at": s.created_at.isoformat() + "Z"}


# ------------------------------------------------------------------ api (career router)

@router.get("/market")
def market_endpoint(days: int = 30, session: Session = SessionDep):
    return {**market(session, max(7, min(days, 90))), "learning_plan": learning_plan(session)}


@router.post("/learning-plan/tasks")
def plan_tasks(session: Session = SessionDep):
    n = 0
    for i, p in enumerate(learning_plan(session)[:4]):
        res = p["resources"][0] if p["resources"] else None
        task_svc.create_task(session, title=f"Learn {p['skill']}" + (f": {res['title']}" if res else ""),
                             notes=(res["url"] if res else "") + f"\n{p['why']}", priority="medium",
                             due_date=today() + timedelta(days=7 * (i + 1)), source="career", source_ref=f"learn:{p['skill']}",
                             commit=False)
        n += 1
    session.commit()
    user_audit(session, "learning_plan_tasks", "amber", f"Added {n} study tasks")
    return {"tasks_created": n}


class StartBody(BaseModel):
    job_id: int | None = None
    role: str = Field(default="", max_length=300)


@router.post("/interviews", status_code=201)
def start(body: StartBody, session: Session = SessionDep):
    return interview_dict(start_interview(session, body.job_id, body.role))


@router.get("/interviews")
def interviews(session: Session = SessionDep):
    return [interview_dict(s) for s in session.scalars(select(InterviewSession).order_by(InterviewSession.id.desc()).limit(30))]


class AnswerBody(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


@router.post("/interviews/{sid}/answer")
def answer_endpoint(sid: int, body: AnswerBody, session: Session = SessionDep):
    s = session.get(InterviewSession, sid)
    if not s:
        raise HTTPException(404, "interview not found")
    return interview_dict(answer(session, s, body.text))


@router.post("/interviews/{sid}/finish")
def finish_endpoint(sid: int, session: Session = SessionDep):
    s = session.get(InterviewSession, sid)
    if not s:
        raise HTTPException(404, "interview not found")
    return interview_dict(finish(session, s))


# ------------------------------------------------------------------ tools & rules

class NoArgs(BaseModel):
    pass


def _market(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    m = market(ctx.session)
    if not m.get("jobs"):
        return ToolResult.fail("No recent jobs to analyse yet - run a job search first.")
    gaps = ", ".join(f"{g['skill']} ({g['share']:.0%})" for g in m["gaps"][:4])
    sal = f" Median advertised salary ${m['salary_median']:,.0f} ({m['salary_samples']} ads stated one)." if m["salary_median"] else ""
    text = (f"Last {m['days']} days: {m['jobs']} relevant jobs, {m['entry_level']} entry-level, {m['strong_matches']} strong "
            f"matches for you.{sal} Most-requested skills you don't list yet: {gaps or 'none'}.")
    return ToolResult(True, text, data={**m, "learning_plan": learning_plan(ctx.session)}, kind="market", data_accessed=["jobs", "resume"])


register(Tool("career_market_snapshot", "career", "Job-market snapshot: volumes, salaries, demanded skills and your skill gaps with a learning plan.",
              Level.GREEN, NoArgs, _market, read_only=True))


@rule(23, "career_market")
def _r_market(text: str, env: RuleEnv):
    if re.search(r"\b(job market|market snapshot|skills? (gap|gaps)|what (skills|should i learn)|learning plan)\b", text, re.I):
        return [PlannedCall("career_market_snapshot", {}, "job market snapshot")]
    return None
