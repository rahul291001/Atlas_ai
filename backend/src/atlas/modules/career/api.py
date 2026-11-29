"""Career endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from atlas import llm
from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.api.system import register_integration
from atlas.models import Application, GeneratedDoc, Job, JobAnalysis
from atlas.modules.career import resume as resume_mod, service as svc, sources
from atlas.services import memory as mem

router = APIRouter(prefix="/api/career", tags=["career"])


@register_integration("adzuna")
def _adzuna_status(session, settings):
    ok = sources.adzuna_configured(settings)
    return {"connected": ok, "detail": "API key configured" if ok else "Add ATLAS_ADZUNA_APP_ID and ATLAS_ADZUNA_APP_KEY"}


# ------------------------------------------------------------------ resume & profile

@router.get("/resume")
def get_resume(session: Session = SessionDep):
    r = svc.get_master(session)
    if r is None:
        return None
    return {"id": r.id, "name": r.name, "structured": r.structured, "skills": r.skills, "source_file": r.source_file,
            "markdown": resume_mod.render_markdown(r.structured), "updated_at": r.updated_at.isoformat() + "Z",
            "years_experience": svc.profile(session).years_experience}


@router.post("/resume", status_code=201)
async def upload_resume(file: UploadFile = File(...), session: Session = SessionDep, settings: Settings = SettingsDep):
    data = await file.read(10 * 1024 * 1024 + 1)
    try:
        r = svc.set_master(session, file.filename or "resume.pdf", data, settings)
    except svc.CareerError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "set_master_resume", "amber", f"Master resume updated from {file.filename}", data_accessed=["resume"])
    return {"id": r.id, "skills": r.skills, "experience": len(r.structured.get("experience", []))}


class ResumeEdit(BaseModel):
    structured: dict[str, Any]


@router.put("/resume")
def edit_resume(body: ResumeEdit, session: Session = SessionDep):
    r = svc.get_master(session)
    if r is None:
        raise HTTPException(404, "no master resume")
    svc.update_master_structured(session, r, body.structured)
    user_audit(session, "edit_master_resume", "amber", "Edited master resume", data_accessed=["resume"])
    return {"ok": True, "skills": r.skills}


class Prefs(BaseModel):
    target_roles: str = Field(max_length=500)
    location: str = Field(max_length=120)
    work_arrangement: str = Field(max_length=120)
    min_salary: str = Field(default="", max_length=40)
    work_rights: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=1000)


@router.get("/preferences")
def get_prefs(session: Session = SessionDep):
    p = svc.profile(session)
    return {
        "target_roles": mem.get_value(session, "profile", "target_roles"),
        "location": mem.get_value(session, "profile", "location"),
        "work_arrangement": mem.get_value(session, "preference", "work_arrangement"),
        "min_salary": mem.get_value(session, "preference", "min_salary"),
        "work_rights": mem.get_value(session, "profile", "work_rights"),
        "notes": mem.get_value(session, "preference", "career_notes"),
        "derived": {"on_visa": p.on_visa, "years_experience": p.years_experience, "queries": svc.search_queries(p)},
    }


@router.put("/preferences")
def set_prefs(body: Prefs, session: Session = SessionDep):
    pairs = [("profile", "target_roles", body.target_roles), ("profile", "location", body.location),
             ("preference", "work_arrangement", body.work_arrangement), ("preference", "min_salary", body.min_salary),
             ("profile", "work_rights", body.work_rights), ("preference", "career_notes", body.notes)]
    for kind, key, value in pairs:
        if value.strip():
            mem.remember(session, kind=kind, key=key, value=value, source="user")
    user_audit(session, "set_career_preferences", "amber", "Updated career preferences", data_accessed=["memory"])
    return get_prefs(session)


# ------------------------------------------------------------------ jobs

class SearchBody(BaseModel):
    query: str | None = Field(default=None, max_length=120)
    location: str = Field(default="Melbourne", max_length=80)
    count: int = Field(default=20, ge=1, le=50)


@router.post("/search")
def search(body: SearchBody, session: Session = SessionDep, settings: Settings = SettingsDep):
    try:
        r = svc.search(session, settings, body.query, body.count, body.location)
    except svc.CareerError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "search_jobs", "green", f"Searched {r['searched']} jobs ({', '.join(r['sources'])})",
               {"query": body.query or "target roles"}, data_accessed=["job boards", "resume"])
    return r


@router.get("/jobs")
def jobs(status: str | None = None, min_score: float = 0, limit: int = 100, session: Session = SessionDep):
    stmt = select(Job, JobAnalysis).outerjoin(JobAnalysis, JobAnalysis.job_id == Job.id)
    if status:
        stmt = stmt.where(Job.status == status)
    else:
        stmt = stmt.where(Job.status != "dismissed")
    if min_score:
        stmt = stmt.where(JobAnalysis.score >= min_score)
    rows = session.execute(stmt.order_by(JobAnalysis.score.desc().nullslast(), Job.fetched_at.desc()).limit(min(limit, 300) * 2)).all()
    return [{**svc.job_dict(j), "analysis": svc.analysis_dict(a)} for j, a in svc.dedupe(rows)][:limit]


@router.get("/jobs/{job_id}")
def job(job_id: int, session: Session = SessionDep):
    j = session.get(Job, job_id)
    if not j:
        raise HTTPException(404, "job not found")
    a = session.scalar(select(JobAnalysis).where(JobAnalysis.job_id == j.id))
    app = session.scalar(select(Application).where(Application.job_id == j.id))
    docs = session.scalars(select(GeneratedDoc).where(GeneratedDoc.job_id == j.id).order_by(GeneratedDoc.id.desc()))
    return {**svc.job_dict(j), "analysis": svc.analysis_dict(a),
            "application": svc.application_dict(app, None) if app else None,
            "documents": [svc.doc_dict(d) for d in docs]}


class ImportBody(BaseModel):
    url: str | None = Field(default=None, max_length=1000)
    text: str | None = Field(default=None, max_length=40000)


@router.post("/jobs/import", status_code=201)
def import_job(body: ImportBody, session: Session = SessionDep):
    try:
        j, a = svc.import_job(session, url=body.url, text=body.text)
    except svc.CareerError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "import_job", "green", f"Imported job: {j.title}", data_accessed=["job ad"])
    return {**svc.job_dict(j), "analysis": svc.analysis_dict(a)}


class JobPatch(BaseModel):
    status: str | None = None
    title: str | None = Field(default=None, max_length=300)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    salary_min: float | None = None
    salary_max: float | None = None
    work_arrangement: str | None = None


@router.patch("/jobs/{job_id}")
def patch_job(job_id: int, body: JobPatch, session: Session = SessionDep):
    j = session.get(Job, job_id)
    if not j:
        raise HTTPException(404, "job not found")
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] not in ("new", "saved", "dismissed", "applied"):
        raise HTTPException(400, "invalid status")
    for k, v in changes.items():
        setattr(j, k, v)
    if changes.get("status") == "dismissed":
        from atlas.modules.career.growth import record_dismissal

        record_dismissal(session, j)
    if any(k != "status" for k in changes):
        try:
            svc.analyse(session, j)
        except svc.CareerError:
            pass
    session.commit()
    user_audit(session, "update_job", "amber", f"Updated job #{job_id}: {', '.join(changes)}", data_accessed=["jobs"])
    return {**svc.job_dict(j), "analysis": svc.analysis_dict(session.scalar(select(JobAnalysis).where(JobAnalysis.job_id == j.id)))}


@router.post("/jobs/{job_id}/reanalyse")
def reanalyse(job_id: int, session: Session = SessionDep):
    j = session.get(Job, job_id)
    if not j:
        raise HTTPException(404, "job not found")
    try:
        a = svc.analyse(session, j)
    except svc.CareerError as exc:
        raise HTTPException(400, str(exc))
    session.commit()
    return svc.analysis_dict(a)


# ------------------------------------------------------------------ documents

@router.post("/jobs/{job_id}/documents/{kind}", status_code=201)
def generate_doc(job_id: int, kind: str, session: Session = SessionDep):
    makers = {"resume": svc.make_resume, "cover_letter": svc.make_cover_letter,
              "recruiter_message": svc.make_recruiter_message, "interview_prep": svc.make_interview_prep}
    if kind not in makers:
        raise HTTPException(400, "unknown document kind")
    try:
        doc = makers[kind](session, job_id)
    except svc.CareerError as exc:
        raise HTTPException(400, str(exc))
    except llm.LLMError as exc:
        raise HTTPException(503, f"This needs the local AI model, which isn't available: {exc}")
    user_audit(session, f"generate_{kind}", "amber" if kind != "interview_prep" else "green",
               f"Generated {doc.title}", data_accessed=["resume", "job ad"])
    return svc.doc_dict(doc)


@router.get("/documents")
def documents(session: Session = SessionDep):
    return [svc.doc_dict(d) for d in session.scalars(select(GeneratedDoc).order_by(GeneratedDoc.id.desc()).limit(200))]


class DocEdit(BaseModel):
    content: str = Field(min_length=1, max_length=60000)


@router.put("/documents/{doc_id}")
def edit_doc(doc_id: int, body: DocEdit, session: Session = SessionDep):
    d = session.get(GeneratedDoc, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    d.content = body.content
    session.commit()
    user_audit(session, "edit_document", "amber", f"Edited {d.title}")
    return svc.doc_dict(d)


@router.delete("/documents/{doc_id}", status_code=204)
def delete_doc(doc_id: int, session: Session = SessionDep):
    d = session.get(GeneratedDoc, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    session.delete(d)
    session.commit()


@router.get("/documents/{doc_id}/download")
def download_doc(doc_id: int, format: str = "docx", session: Session = SessionDep):
    d = session.get(GeneratedDoc, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in d.title)[:80].strip() or "document"
    if format == "md":
        return Response(d.content, media_type="text/markdown",
                        headers={"Content-Disposition": f'attachment; filename="{safe}.md"'})
    content = d.content if d.kind in ("resume", "interview_prep") else "\n\n".join(d.content.split("\n\n"))
    data = resume_mod.render_docx(content)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.docx"'})


# ------------------------------------------------------------------ applications

@router.get("/applications")
def applications(session: Session = SessionDep):
    rows = session.execute(select(Application, Job).join(Job, Job.id == Application.job_id)
                           .order_by(Application.updated_at.desc())).all()
    return [svc.application_dict(a, j) for a, j in rows]


class AppStatus(BaseModel):
    status: str
    notes: str | None = Field(default=None, max_length=2000)
    contact: str | None = Field(default=None, max_length=200)


@router.post("/jobs/{job_id}/application")
def set_status(job_id: int, body: AppStatus, session: Session = SessionDep):
    """Direct user action from the UI. 'submitted' here is the user's own declaration that they applied."""
    try:
        app = svc.set_application_status(session, job_id, body.status, body.notes)
    except svc.CareerError as exc:
        raise HTTPException(400, str(exc))
    if body.contact is not None:
        app.contact = body.contact
        session.commit()
    user_audit(session, "update_application", "amber", f"Job #{job_id} application → {body.status}",
               data_accessed=["applications"])
    return svc.application_dict(app, session.get(Job, job_id))
