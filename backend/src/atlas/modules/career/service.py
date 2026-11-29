"""Career business logic shared by the API, tools and jobs."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.config import Settings
from atlas.core.clock import today
from atlas.db import utcnow
from atlas.models import Application, GeneratedDoc, Job, JobAnalysis, Resume
from atlas.modules.career import generate, matching, resume as resume_mod, sources
from atlas.services import memory as mem
from atlas.services import tasks as task_svc

APP_STATUSES = ("preparing", "ready", "submitted", "interviewing", "offer", "rejected", "withdrawn")


class CareerError(ValueError):
    pass


# ------------------------------------------------------------------ resume

def get_master(session: Session) -> Resume | None:
    return session.scalar(select(Resume).where(Resume.is_master.is_(True)).order_by(Resume.id.desc()))


def set_master(session: Session, filename: str, data: bytes, settings: Settings) -> Resume:
    if len(data) > 10 * 1024 * 1024:
        raise CareerError("Resume file is larger than 10 MB.")
    try:
        text = resume_mod.extract_text(filename, data)
    except resume_mod.ResumeError as exc:
        raise CareerError(str(exc)) from exc
    s = resume_mod.structure(text)
    if not s.get("experience") and not s.get("skills"):
        raise CareerError("Couldn't find experience or skills sections in that resume.")
    for r in session.scalars(select(Resume).where(Resume.is_master.is_(True))):
        r.is_master = False
    safe = re.sub(r"[^\w.-]+", "_", filename)[-120:]
    (settings.data_dir / "documents").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "documents" / f"master_{safe}").write_bytes(data)
    r = Resume(name=s.get("name") or filename, is_master=True, text=text, structured=s,
               skills=resume_mod.resume_skills(text, s), source_file=safe)
    session.add(r)
    session.commit()
    if s.get("name"):
        mem.remember(session, kind="profile", key="full_name", value=s["name"].title(), source="resume")
    return r


def update_master_structured(session: Session, r: Resume, structured: dict[str, Any]) -> Resume:
    r.structured = structured
    r.text = resume_mod.render_markdown(structured)
    r.skills = resume_mod.resume_skills(r.text, structured)
    session.commit()
    return r


def profile(session: Session) -> matching.Profile:
    master = get_master(session)
    roles_raw = mem.get_value(session, "profile", "target_roles")
    roles = [r.strip() for r in re.split(r"[;\n]|,(?![^()]*\))", roles_raw) if r.strip()] if roles_raw else []
    arrangement = (mem.get_value(session, "preference", "work_arrangement") or "hybrid").lower()
    min_sal = mem.get_value(session, "preference", "min_salary")
    rights = mem.get_value(session, "profile", "work_rights").lower()
    if not rights and master:
        m = re.search(r"work rights?:?\s*(.+)", master.text, re.I)
        rights = m.group(1).lower() if m else ""
    on_visa = bool(re.search(r"visa|subclass|temporary|485|482|500", rights)) and "citizen" not in rights and "permanent" not in rights
    loc = mem.get_value(session, "profile", "location").lower()
    locations = [w for w in re.findall(r"[a-z]+", loc) if len(w) > 2] or ["melbourne", "victoria", "vic"]
    return matching.Profile(
        target_roles=roles,
        locations=locations,
        preferred_arrangement="hybrid" if "hybrid" in arrangement else "remote" if "remote" in arrangement else "onsite",
        min_salary=float(re.sub(r"[^\d.]", "", min_sal)) if min_sal and re.search(r"\d", min_sal) else None,
        on_visa=on_visa,
        years_experience=matching.years_from_experience(master.structured.get("experience", []), today()) if master else 0.0,
        skills=list(master.skills) if master else [],
    )


# ------------------------------------------------------------------ jobs

def upsert_job(session: Session, d: sources.JobData, query: str = "") -> Job:
    job = session.scalar(select(Job).where(Job.source == d.source, Job.external_id == d.external_id[:200]))
    arrangement = d.work_arrangement or matching.detect_arrangement(d.description, d.location)
    fields = dict(url=d.url[:1000], title=d.title[:300], company=d.company[:200], location=d.location[:200],
                  work_arrangement=arrangement, employment_type=d.employment_type[:30], salary_min=d.salary_min,
                  salary_max=d.salary_max, salary_text=d.salary_text[:120], description=d.description,
                  description_is_snippet=d.description_is_snippet, posted_at=d.posted_at)
    if job is None:
        job = Job(source=d.source, external_id=d.external_id[:200], search_query=query[:200], **fields)
        session.add(job)
    else:
        # don't overwrite a full description with a snippet
        if job.description and not job.description_is_snippet and d.description_is_snippet:
            fields.pop("description")
            fields.pop("description_is_snippet")
        for k, v in fields.items():
            setattr(job, k, v)
        job.fetched_at = utcnow()
    session.flush()
    return job


def job_dict(job: Job) -> dict[str, Any]:
    return {
        "id": job.id, "source": job.source, "url": job.url, "title": job.title, "company": job.company,
        "location": job.location, "work_arrangement": job.work_arrangement, "employment_type": job.employment_type,
        "salary_min": job.salary_min, "salary_max": job.salary_max, "salary_text": job.salary_text,
        "description": job.description, "description_is_snippet": job.description_is_snippet,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None, "status": job.status,
        "fetched_at": job.fetched_at.isoformat() + "Z",
    }


def analyse(session: Session, job: Job, prof: matching.Profile | None = None) -> JobAnalysis:
    prof = prof or profile(session)
    if not prof.skills:
        raise CareerError("Upload your master resume first so jobs can be matched against it.")
    r = matching.score(job_dict(job), prof)
    from atlas.modules.career.growth import preference_adjustment

    penalty, why = preference_adjustment(session, job)
    if penalty:
        r["score"] = round(max(0.0, r["score"] - penalty), 1)
        r["concerns"] = why + r["concerns"]
        r["breakdown"]["preferences"] = {"points": -penalty, "max": 0, "detail": " ".join(why)}
    a = session.scalar(select(JobAnalysis).where(JobAnalysis.job_id == job.id))
    master = get_master(session)
    values = dict(resume_id=master.id if master else None, score=r["score"], breakdown=r["breakdown"],
                  required_skills=r["required_skills"], matching_skills=r["matching_skills"],
                  missing_skills=r["missing_skills"], concerns=r["concerns"], explanation=r["explanation"],
                  next_action=r["next_action"], method="deterministic", created_at=utcnow())
    if a is None:
        a = JobAnalysis(job_id=job.id, **values)
        session.add(a)
    else:
        for k, v in values.items():
            setattr(a, k, v)
    if job.work_arrangement == "unknown" and r["work_arrangement"] != "unknown":
        job.work_arrangement = r["work_arrangement"]
    session.flush()
    return a


def analysis_dict(a: JobAnalysis | None) -> dict[str, Any] | None:
    if a is None:
        return None
    return {"score": a.score, "breakdown": a.breakdown, "required_skills": a.required_skills,
            "matching_skills": a.matching_skills, "missing_skills": a.missing_skills, "concerns": a.concerns,
            "explanation": a.explanation, "next_action": a.next_action, "method": a.method,
            "created_at": a.created_at.isoformat() + "Z"}


def search_queries(prof: matching.Profile) -> list[str]:
    """Adzuna matches every word, so derive short core phrases from the target roles."""
    out: list[str] = []
    for role in prof.target_roles or ["cyber security analyst"]:
        core = re.sub(r"[/|]", " ", role)
        core = re.sub(r"\b(junior|graduate|entry[- ]level|entry|grad|level)\b", " ", core, flags=re.I)
        core = re.sub(r"cybersecurity", "cyber security", core, flags=re.I)
        core = re.sub(r"\s+", " ", core).strip().lower()
        if core:
            out.append(core)
    out += ["security analyst", "soc analyst"]
    return list(dict.fromkeys(out))[:5]


def search(session: Session, settings: Settings, query: str | None = None, count: int = 10,
           location: str = "Melbourne", include_remote: bool = True) -> dict[str, Any]:
    prof = profile(session)
    if not prof.skills:
        raise CareerError("Upload your master resume first so jobs can be matched against it.")
    queries = [query] if query else search_queries(prof)
    found: list[Job] = []
    errors: list[str] = []
    sources_used: list[str] = []
    for q in queries:
        if sources.adzuna_configured(settings):
            try:
                for d in sources.search_adzuna(settings, q, location, 30):
                    found.append(upsert_job(session, d, q))
                sources_used.append("Adzuna")
            except sources.SourceError as exc:
                errors.append(str(exc))
    if include_remote:
        try:
            for d in sources.search_remotive("security", 40):
                if matching.SECURITY_TITLE.search(d.title):
                    found.append(upsert_job(session, d, "remote security"))
            sources_used.append("Remotive")
        except sources.SourceError as exc:
            errors.append(str(exc))
    unique = {j.id: j for j in found}
    scored = []
    for job in unique.values():
        if job.status == "dismissed":
            continue
        scored.append((job, analyse(session, job, prof)))
    session.commit()
    scored.sort(key=lambda ja: -ja[1].score)
    scored = dedupe(scored)
    return {
        "queries": queries, "sources": sorted(set(sources_used)), "errors": sorted(set(errors)),
        "searched": len(unique),
        "results": [{**job_dict(j), "analysis": analysis_dict(a)} for j, a in scored[:count]],
    }


def dedupe(rows):
    """The same ad is often listed under several locations: keep the first (best-scoring) copy."""
    seen: set[tuple[str, str]] = set()
    out = []
    for j, a in rows:
        k = (re.sub(r"\W+", " ", j.title.lower()).strip(), j.company.lower().strip())
        if k not in seen:
            seen.add(k)
            out.append((j, a))
    return out


def import_job(session: Session, *, url: str | None = None, text: str | None = None) -> tuple[Job, JobAnalysis]:
    if url:
        try:
            d = sources.fetch_url(url)
        except sources.SourceError as exc:
            raise CareerError(str(exc)) from exc
    elif text and len(text.strip()) >= 200:
        d = sources.parse_pasted(text)
    else:
        raise CareerError("Paste the full job description (at least a few paragraphs) or a link.")
    job = upsert_job(session, d)
    job.status = "saved"
    a = analyse(session, job)
    session.commit()
    return job, a


# ------------------------------------------------------------------ documents

def _require(session: Session, job_id: int) -> tuple[Job, JobAnalysis, Resume]:
    job = session.get(Job, job_id)
    if job is None:
        raise CareerError("Job not found.")
    master = get_master(session)
    if master is None:
        raise CareerError("Upload your master resume first.")
    a = session.scalar(select(JobAnalysis).where(JobAnalysis.job_id == job.id)) or analyse(session, job)
    return job, a, master


def make_resume(session: Session, job_id: int, use_llm: bool = True) -> GeneratedDoc:
    job, a, master = _require(session, job_id)
    r = generate.tailor_resume(master.structured, master.text, master.skills, job_dict(job), analysis_dict(a), use_llm)
    doc = GeneratedDoc(job_id=job.id, kind="resume", title=f"Resume — {job.title} at {job.company}".strip(" at"),
                       content=resume_mod.render_markdown(r["structured"]), changes=r["changes"],
                       verification=r["verification"], model=r["model"])
    session.add(doc)
    _ensure_application(session, job)
    session.commit()
    return doc


def _applicant(session: Session, master: Resume) -> str:
    return mem.get_value(session, "profile", "full_name") or (master.structured.get("name") or "").title()


def make_cover_letter(session: Session, job_id: int) -> GeneratedDoc:
    job, a, master = _require(session, job_id)
    text, ver = generate.cover_letter(master.structured, master.text, master.skills, job_dict(job), analysis_dict(a),
                                      _applicant(session, master))
    from atlas import llm

    doc = GeneratedDoc(job_id=job.id, kind="cover_letter", title=f"Cover letter — {job.title}", content=text,
                       verification=ver, model=llm.get_provider().model)
    session.add(doc)
    _ensure_application(session, job)
    session.commit()
    return doc


def make_recruiter_message(session: Session, job_id: int) -> GeneratedDoc:
    job, a, master = _require(session, job_id)
    text, ver = generate.recruiter_message(master.text, master.skills, job_dict(job), analysis_dict(a),
                                           _applicant(session, master))
    from atlas import llm

    doc = GeneratedDoc(job_id=job.id, kind="recruiter_message", title=f"Recruiter message — {job.title}", content=text,
                       verification=ver, model=llm.get_provider().model)
    session.add(doc)
    session.commit()
    return doc


def make_interview_prep(session: Session, job_id: int) -> GeneratedDoc:
    job, a, master = _require(session, job_id)
    prep = generate.interview_prep(job_dict(job), analysis_dict(a), master.text)
    from atlas import llm

    doc = GeneratedDoc(job_id=job.id, kind="interview_prep", title=f"Interview prep — {job.title}",
                       content=generate.prep_markdown(job_dict(job), prep), verification={"checked": False},
                       model=llm.get_provider().model if prep["role_specific"] else "")
    session.add(doc)
    session.commit()
    return doc


def doc_dict(d: GeneratedDoc) -> dict[str, Any]:
    return {"id": d.id, "job_id": d.job_id, "kind": d.kind, "title": d.title, "content": d.content,
            "changes": d.changes, "verification": d.verification, "model": d.model,
            "created_at": d.created_at.isoformat() + "Z"}


# ------------------------------------------------------------------ applications

def _ensure_application(session: Session, job: Job) -> Application:
    app = session.scalar(select(Application).where(Application.job_id == job.id))
    if app is None:
        app = Application(job_id=job.id, status="preparing", history=[{"at": utcnow().isoformat() + "Z", "status": "preparing"}])
        session.add(app)
        session.flush()
    return app


def set_application_status(session: Session, job_id: int, status: str, notes: str | None = None,
                           follow_up_days: int = 7) -> Application:
    if status not in APP_STATUSES:
        raise CareerError(f"Unknown status '{status}'.")
    job = session.get(Job, job_id)
    if job is None:
        raise CareerError("Job not found.")
    app = _ensure_application(session, job)
    app.status = status
    if notes:
        app.notes = (app.notes + "\n" if app.notes else "") + notes
    app.history = [*app.history, {"at": utcnow().isoformat() + "Z", "status": status, "notes": notes or ""}]
    if status == "submitted":
        app.applied_on = app.applied_on or today()
        app.follow_up_on = today() + timedelta(days=follow_up_days)
        job.status = "applied"
        task_svc.create_task(session, title=f"Follow up: {job.title} at {job.company}".strip(), priority="medium",
                             due_date=app.follow_up_on, source="career", source_ref=f"job:{job.id}", commit=False)
    if status == "interviewing":
        task_svc.create_task(session, title=f"Prepare for interview: {job.title} at {job.company}", priority="high",
                             source="career", source_ref=f"job:{job.id}", commit=False)
    session.commit()
    return app


def application_dict(app: Application, job: Job | None) -> dict[str, Any]:
    return {"id": app.id, "job_id": app.job_id, "status": app.status,
            "applied_on": app.applied_on.isoformat() if app.applied_on else None,
            "follow_up_on": app.follow_up_on.isoformat() if app.follow_up_on else None,
            "follow_up_due": bool(app.follow_up_on and app.follow_up_on <= today() and app.status == "submitted"),
            "contact": app.contact, "notes": app.notes, "history": app.history,
            "job": job_dict(job) if job else None, "updated_at": app.updated_at.isoformat() + "Z"}


def follow_ups(session: Session) -> list[Application]:
    return list(session.scalars(select(Application).where(Application.status == "submitted",
                                                          Application.follow_up_on <= today() + timedelta(days=2))))


def as_date(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None
