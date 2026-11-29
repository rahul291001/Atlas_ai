"""Career tools, rules, briefing section and scheduled job search."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.config import Settings
from atlas.core.permissions import Level
from atlas.models import Application, Job, JobAnalysis
from atlas.modules.career import service as svc
from atlas.orchestrator.rules import PlannedCall, RuleEnv, extract_count, rule
from atlas.services.briefing import Section, register_section
from atlas.services.notify import notify
from atlas.services.scheduler import JobOutput, job as scheduled
from atlas.tools.base import Tool, ToolContext, ToolResult, register


def _fail(exc: Exception) -> ToolResult:
    return ToolResult.fail(str(exc))


class SearchArgs(BaseModel):
    count: int = Field(default=5, ge=1, le=25)
    query: str | None = Field(default=None, max_length=120, description="Leave empty to use the user's target roles")
    location: str = Field(default="Melbourne", max_length=80)


def _search(ctx: ToolContext, a: SearchArgs) -> ToolResult:
    try:
        r = svc.search(ctx.session, ctx.settings, a.query, a.count, a.location)
    except (svc.CareerError, Exception) as exc:
        return _fail(exc)
    res = r["results"]
    if not res:
        return ToolResult(True, "No matching jobs found right now." + (f" ({'; '.join(r['errors'])})" if r["errors"] else ""),
                          data=r, kind="jobs", external=True, data_accessed=["job boards", "resume"])
    top = "; ".join(f"{j['title']} at {j['company'] or 'unknown'} ({j['analysis']['score']:.0f})" for j in res[:a.count])
    text = (f"Searched {r['searched']} jobs from {', '.join(r['sources']) or 'no sources'}. Top {len(res)} matches: {top}.")
    if r["errors"]:
        text += " Note: " + "; ".join(r["errors"])
    return ToolResult(True, text, data=r, kind="jobs", external=True, data_accessed=["job boards", "resume", "preferences"])


register(Tool("search_jobs", "career", "Search permitted job sources (Adzuna, Remotive) and rank results against the master resume and preferences.",
              Level.GREEN, SearchArgs, _search))


class AnalyseArgs(BaseModel):
    job_id: int | None = Field(default=None, ge=1)
    url: str | None = Field(default=None, max_length=1000)
    text: str | None = Field(default=None, max_length=40000)

    @model_validator(mode="after")
    def _one(self):
        if not (self.job_id or self.url or self.text):
            raise ValueError("give job_id, url or text")
        return self


def _analyse(ctx: ToolContext, a: AnalyseArgs) -> ToolResult:
    try:
        if a.job_id:
            job = ctx.session.get(Job, a.job_id)
            if job is None:
                return ToolResult.fail("Job not found.")
            an = svc.analyse(ctx.session, job)
            ctx.session.commit()
        else:
            job, an = svc.import_job(ctx.session, url=a.url, text=a.text)
    except svc.CareerError as exc:
        return _fail(exc)
    d = {**svc.job_dict(job), "analysis": svc.analysis_dict(an)}
    text = (f"{job.title} at {job.company or 'unknown company'}: {an.score:.0f}/100. {an.next_action} "
            + (f"Concerns: {' '.join(an.concerns[:3])}" if an.concerns else ""))
    return ToolResult(True, text, data=[d], kind="jobs_detail", external=True, data_accessed=["job ad", "resume"])


register(Tool("analyse_job", "career", "Analyse one job (by id, URL or pasted description) against the master resume: score, matching/missing skills, concerns, next action.",
              Level.GREEN, AnalyseArgs, _analyse))


class TopArgs(BaseModel):
    count: int = Field(default=10, ge=1, le=50)
    min_score: float = Field(default=0, ge=0, le=100)


def _top(ctx: ToolContext, a: TopArgs) -> ToolResult:
    rows = ctx.session.execute(
        select(Job, JobAnalysis).join(JobAnalysis, JobAnalysis.job_id == Job.id)
        .where(Job.status != "dismissed", JobAnalysis.score >= a.min_score).order_by(JobAnalysis.score.desc()).limit(a.count)
    ).all()
    data = {"results": [{**svc.job_dict(j), "analysis": svc.analysis_dict(an)} for j, an in rows]}
    return ToolResult(True, f"{len(rows)} saved job match(es).", data=data, kind="jobs", external=True,
                      data_accessed=["jobs"])


register(Tool("list_job_matches", "career", "List already-scored jobs, best first.", Level.GREEN, TopArgs, _top,
              read_only=True))


class JobRef(BaseModel):
    job_id: int = Field(ge=1)


def _doc_tool(kind: str):
    def handler(ctx: ToolContext, a: JobRef) -> ToolResult:
        try:
            if kind == "resume":
                doc = svc.make_resume(ctx.session, a.job_id)
            elif kind == "cover_letter":
                doc = svc.make_cover_letter(ctx.session, a.job_id)
            elif kind == "recruiter_message":
                doc = svc.make_recruiter_message(ctx.session, a.job_id)
            else:
                doc = svc.make_interview_prep(ctx.session, a.job_id)
        except (svc.CareerError, llm.LLMError) as exc:
            return _fail(exc)
        v = doc.verification or {}
        note = ""
        if v.get("replaced"):
            note = f" The fact check rejected {len(v['replaced'])} AI suggestion(s) and kept your original wording."
        if v.get("issues"):
            note = " ⚠ The fact check flagged: " + "; ".join(v["issues"]) + " - review before using."
        return ToolResult(True, f"Created {doc.title} (document #{doc.id}).{note}", data=svc.doc_dict(doc), kind="document",
                          data_accessed=["resume", "job ad"])

    return handler


register(Tool("tailor_resume", "career", "Create a tailored resume for a job from the master resume (no fabrication; saved separately; explains changes).",
              Level.AMBER, JobRef, _doc_tool("resume")))
register(Tool("write_cover_letter", "career", "Draft a cover letter for a job using only facts from the resume.",
              Level.AMBER, JobRef, _doc_tool("cover_letter")))
register(Tool("draft_recruiter_message", "career", "Draft a short message to a recruiter about a job.",
              Level.AMBER, JobRef, _doc_tool("recruiter_message")))
register(Tool("interview_prep", "career", "Generate interview preparation questions for a job.",
              Level.GREEN, JobRef, _doc_tool("interview_prep")))


class TrackArgs(BaseModel):
    job_id: int = Field(ge=1)
    status: Literal["preparing", "ready", "interviewing", "offer", "rejected", "withdrawn"]
    notes: str | None = Field(default=None, max_length=2000)


def _track(ctx: ToolContext, a: TrackArgs) -> ToolResult:
    try:
        app = svc.set_application_status(ctx.session, a.job_id, a.status, a.notes)
    except svc.CareerError as exc:
        return _fail(exc)
    return ToolResult(True, f"Application for job #{a.job_id} is now '{app.status}'.", data_accessed=["applications"])


register(Tool("track_application", "career", "Update an application's status (not submission).", Level.AMBER, TrackArgs, _track))


class SubmitArgs(BaseModel):
    job_id: int = Field(ge=1)
    method: Literal["manual"] = Field(default="manual", description="manual = you applied on the employer's site")
    notes: str | None = Field(default=None, max_length=2000)


def _submit(ctx: ToolContext, a: SubmitArgs) -> ToolResult:
    try:
        app = svc.set_application_status(ctx.session, a.job_id, "submitted", a.notes or "Submitted (confirmed by you).")
    except svc.CareerError as exc:
        return _fail(exc)
    return ToolResult(True, f"Recorded the application as submitted; follow-up reminder set for {app.follow_up_on:%d/%m/%Y}.",
                      data_accessed=["applications"])


def _describe_submit(a: SubmitArgs) -> str:
    return f"Record job #{a.job_id} as submitted (you confirm you have applied) and schedule a follow-up"


def _preview_submit(ctx: ToolContext, a: SubmitArgs) -> dict:
    job = ctx.session.get(Job, a.job_id)
    return {"job": svc.job_dict(job) if job else None}


register(Tool("submit_application", "career", "Record an application as submitted. Needs your explicit approval.",
              Level.RED, SubmitArgs, _submit, describe=_describe_submit, preview=_preview_submit))


class NoArgs(BaseModel):
    pass


def _apps(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    rows = ctx.session.execute(select(Application, Job).join(Job, Job.id == Application.job_id)
                               .order_by(Application.updated_at.desc())).all()
    data = [svc.application_dict(a, j) for a, j in rows]
    due = [d for d in data if d["follow_up_due"]]
    text = f"{len(data)} application(s)." + (f" {len(due)} need a follow-up." if due else "")
    return ToolResult(True, text, data=data, kind="applications", data_accessed=["applications"])


register(Tool("list_applications", "career", "List tracked job applications and follow-ups due.", Level.GREEN, NoArgs, _apps,
              read_only=True))


# ------------------------------------------------------------------ rules

@rule(22, "search_jobs")
def _r_search(text: str, env: RuleEnv):
    m = re.search(r"\b(find|search|look for|get|show)\b(?:\s+me)?\s+(.*?)\bjobs?\b|\b(job (search|matches|opportunities))\b", text, re.I)
    if not m or re.search(r"\b(applications?|applied)\b", text, re.I):
        return None
    middle = (m.group(2) or "").lower()
    middle = re.sub(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|a few|some|suitable|relevant|good|new|matching|me|for me|realistic)\b", " ", middle)
    middle = re.sub(r"\s+", " ", middle).strip()
    args: dict = {"count": extract_count(text, 5)}
    loc = re.search(r"\bin (melbourne|sydney|brisbane|perth|adelaide|canberra|hobart|australia)\b", text, re.I)
    if loc:
        args["location"] = loc.group(1).title()
    if middle and middle not in ("", "the", "any"):
        args["query"] = middle
    if args.get("query") in ("cybersecurity", "cyber security", "security", "cyber"):
        args.pop("query")  # use the richer target-role queries
    return [PlannedCall("search_jobs", args, "search and rank jobs")]


@rule(23, "analyse_job")
def _r_analyse(text: str, env: RuleEnv):
    m = re.search(r"(https?://\S+)", text)
    if m and re.search(r"\b(job|role|position|analy[sz]e|score|match|apply)\b", text, re.I):
        return [PlannedCall("analyse_job", {"url": m.group(1).rstrip(").,")}, "analyse a job link")]
    m = re.match(r"^(?:analy[sz]e|score|check)\s+(?:this\s+)?job[:\s]+(.{200,})$", text, re.I | re.S)
    if m:
        return [PlannedCall("analyse_job", {"text": m.group(1)}, "analyse pasted job")]
    m = re.match(r"^(?:analy[sz]e|score|check)\s+job\s+#?(\d+)$", text, re.I)
    if m:
        return [PlannedCall("analyse_job", {"job_id": int(m.group(1))}, "analyse job")]
    return None


@rule(24, "career_docs")
def _r_docs(text: str, env: RuleEnv):
    m = re.search(r"\bjob\s+#?(\d+)\b", text, re.I)
    if not m:
        return None
    jid = int(m.group(1))
    low = text.lower()
    calls = []
    if re.search(r"tailor|resume|cv", low):
        calls.append(PlannedCall("tailor_resume", {"job_id": jid}, "tailored resume"))
    if "cover letter" in low:
        calls.append(PlannedCall("write_cover_letter", {"job_id": jid}, "cover letter"))
    if re.search(r"recruiter|linkedin message|reach out", low):
        calls.append(PlannedCall("draft_recruiter_message", {"job_id": jid}, "recruiter message"))
    if re.search(r"interview", low):
        calls.append(PlannedCall("interview_prep", {"job_id": jid}, "interview prep"))
    if re.search(r"\b(i applied|i've applied|i have applied|mark .*(applied|submitted)|submit)\b", low):
        calls.append(PlannedCall("submit_application", {"job_id": jid}, "record submission (needs approval)"))
    return calls or None


@rule(29, "applications")
def _r_apps(text: str, env: RuleEnv):
    if re.search(r"\b(my )?(job )?applications\b|\bfollow[- ]ups?\b.*\b(jobs?|applications?)\b|\bwhat have i applied", text, re.I):
        return [PlannedCall("list_applications", {}, "list applications")]
    return None


# ------------------------------------------------------------------ briefing & automation

@register_section(30)
def _career_section(session: Session) -> Section:
    if svc.get_master(session) is None:
        return Section("career", "Career", [], status="not_connected", note="Upload your master resume to start matching jobs.")
    rows = session.execute(select(Job, JobAnalysis).join(JobAnalysis, JobAnalysis.job_id == Job.id)
                           .where(Job.status.in_(("new", "saved")), JobAnalysis.score >= 50)
                           .order_by(JobAnalysis.score.desc()).limit(20)).all()
    rows = svc.dedupe(rows)[:6]
    items = [{"id": j.id, "title": j.title, "company": j.company, "location": j.location, "score": a.score,
              "salary_text": j.salary_text} for j, a in rows]
    due = svc.follow_ups(session)
    head = f"{len(items)} job match(es) worth a look" if items else None
    if due:
        head = (head + ", " if head else "") + f"{len(due)} application follow-up(s)"
    return Section("career", "Career", items, headline=head)


@scheduled("daily_job_search", "daily:07:00", "Search job sources each morning and notify about strong new matches.")
def daily_job_search(session: Session, settings: Settings, params: dict) -> JobOutput:
    if svc.get_master(session) is None:
        return JobOutput("No master resume yet.", skipped=True)
    before = {j for (j,) in session.execute(select(Job.id))}
    r = svc.search(session, settings, None, 25)
    new_strong = [j for j in r["results"] if j["id"] not in before and j["analysis"]["score"] >= 65]
    if new_strong:
        notify(session, "jobs", f"{len(new_strong)} new job match(es)",
               "; ".join(f"{j['title']} ({j['analysis']['score']:.0f})" for j in new_strong[:3]), link="/career")
    if r["errors"] and not r["results"]:
        raise RuntimeError("; ".join(r["errors"]))
    return JobOutput(f"Checked {r['searched']} jobs; {len(new_strong)} new strong match(es).",
                     {"new_strong": [j["id"] for j in new_strong]})
