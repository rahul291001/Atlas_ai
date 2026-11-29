"""Career module. Synthetic resume and job ads only."""

from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import select

from atlas.modules.career import generate, matching, resume, sources

RESUME_TEXT = """JORDAN SAMPLE
Cybersecurity | Identity | Automation
Melbourne, VIC | jordan@example.com | linkedin.com/in/jordan
Work rights: Temporary Graduate visa (subclass 485) – full work rights in Australia
PROFESSIONAL SUMMARY
Security analyst assessing Microsoft Entra ID configurations and building Python automation.
TECHNICAL SKILLS
Identity: Microsoft Entra ID, Conditional Access, MFA, Identity & Access
Management (IAM), Zero Trust
Automation: Python, PowerShell, SQL, Linux
PROFESSIONAL EXPERIENCE
Security Intern Jan 2025 – Present
Example Security Co · Melbourne, VIC
• Assessed Conditional Access and MFA policies against Microsoft baselines, finding 12 misconfigurations.
• Built Python and PowerShell automation to parse assessment output and reduce manual review.
Data Analyst Jan 2023 – Dec 2023
Numbers Ltd · Sydney, NSW
• Analysed datasets with Python and SQL to produce weekly reports.
EDUCATION
Master of IT 2023 – 2024
Example University · Melbourne, VIC
CERTIFICATIONS
• Google Cybersecurity Certificate
"""


def test_structure_and_skills():
    s = resume.structure(RESUME_TEXT)
    assert s["name"] == "JORDAN SAMPLE"
    assert [e["title"] for e in s["experience"]] == ["Security Intern", "Data Analyst"]
    assert s["experience"][0]["org"].startswith("Example Security Co")
    assert len(s["experience"][0]["bullets"]) == 2
    assert "Identity & Access Management (IAM)" in s["skills"][0]["items"]
    assert s["certifications"] == ["Google Cybersecurity Certificate"]
    sk = resume.resume_skills(RESUME_TEXT, s)
    assert {"Python", "Microsoft Entra ID", "Conditional Access", "MFA"} <= set(sk)
    assert "CISSP" not in sk


def _profile(**kw):
    s = resume.structure(RESUME_TEXT)
    base = dict(target_roles=["Junior Cybersecurity Analyst"], min_salary=85000, on_visa=True,
                years_experience=matching.years_from_experience(s["experience"], date(2026, 1, 1)),
                skills=resume.resume_skills(RESUME_TEXT, s))
    base.update(kw)
    return matching.Profile(**base)


def test_years_merges_overlaps():
    entries = [{"dates": "Jan 2024 – Dec 2024"}, {"dates": "Jun 2024 – Jun 2025"}]
    assert matching.years_from_experience(entries, date(2026, 1, 1)) == pytest.approx(1.4, abs=0.1)


GOOD_JOB = {"title": "Junior Cyber Security Analyst", "company": "Acme", "location": "Melbourne VIC",
            "description": "Hybrid role. You will review Conditional Access, MFA and Microsoft Entra ID settings, "
                           "write Python and PowerShell automation, triage SIEM alerts and support incident response. "
                           "1+ years experience. Training and certification support provided.",
            "salary_min": 85000, "salary_max": 95000}


def test_entry_role_scores_high_with_explanation():
    r = matching.score(GOOD_JOB, _profile())
    assert r["score"] >= 70, r
    assert "Python" in r["matching_skills"] and "Incident response" in r["missing_skills"]
    assert r["breakdown"]["salary"]["points"] == 10
    assert "Strong" in r["next_action"] or "Good" in r["next_action"]


def test_senior_role_penalised():
    job = dict(GOOD_JOB, title="Senior Security Architect", description=GOOD_JOB["description"] + " 8+ years of experience required.")
    r = matching.score(job, _profile())
    assert r["score"] < 50 and any("Senior" in c for c in r["concerns"])


def test_clearance_blocks_visa_holder():
    job = dict(GOOD_JOB, description=GOOD_JOB["description"] + " Must hold a current Baseline security clearance.")
    r = matching.score(job, _profile())
    assert r["blocked"] and r["score"] <= 30 and "Skip" in r["next_action"]
    citizen = matching.score(job, _profile(on_visa=False))
    assert not citizen["blocked"]


def test_low_salary_with_growth_is_flagged_but_kept():
    job = dict(GOOD_JOB, title="Graduate Security Analyst", salary_min=70000, salary_max=75000)
    r = matching.score(job, _profile())
    assert 0 < r["breakdown"]["salary"]["points"] < 10
    assert "growth" in r["breakdown"]["salary"]["detail"]


def test_non_security_role_capped():
    job = {"title": "DevOps Engineer", "description": "CI/CD pipelines with Jenkins.", "location": "Melbourne"}
    assert matching.score(job, _profile())["score"] <= 55


def test_associate_professor_is_not_entry_level():
    job = dict(GOOD_JOB, title="Associate Professor, Cloud Security")
    r = matching.score(job, _profile())
    assert r["breakdown"]["role"]["points"] < 10


def test_verifier_catches_fabrication():
    s = resume.structure(RESUME_TEXT)
    v = generate.Verifier(RESUME_TEXT, resume.resume_skills(RESUME_TEXT, s))
    assert v.problems("Assessed Conditional Access and MFA policies, finding 12 misconfigurations.") == []
    issues = v.problems("CISSP-certified analyst who cut incidents by 40% using Splunk.")
    assert any("CISSP" in i for i in issues) and any("40%" in i for i in issues)


def test_tailoring_rejects_invented_content(fake_llm):
    s = resume.structure(RESUME_TEXT)
    sk = resume.resume_skills(RESUME_TEXT, s)
    analysis = matching.score(GOOD_JOB, _profile())
    fake_llm.reply(json.dumps({
        "summary": "CISSP-certified analyst with 10 years of Splunk experience.",  # fabricated
        "bullets": {"0": ["Reviewed Conditional Access and MFA policies against Microsoft baselines, finding 12 misconfigurations.",
                          "Led a team of 15 engineers to deploy CrowdStrike across 3,000 endpoints."]},  # 2nd fabricated
        "changes": [{"what": "Rewrote summary (0.1)", "why": "match"}],
    }))
    out = generate.tailor_resume(s, RESUME_TEXT, sk, GOOD_JOB, analysis)
    t = out["structured"]
    assert t["summary"] == s["summary"]  # fabricated summary rejected
    bullets = t["experience"][0]["bullets"]
    assert any("Reviewed Conditional Access" in b for b in bullets)  # honest rephrase accepted
    assert not any("CrowdStrike" in b for b in bullets)  # fabricated bullet replaced by original
    assert any("automation" in b.lower() for b in bullets)  # original kept
    assert len(out["verification"]["replaced"]) == 2
    # facts are re-rendered from the master
    assert t["experience"][0]["dates"] == "Jan 2025 – Present" and t["certifications"] == s["certifications"]
    md = resume.render_markdown(t)
    assert "CISSP" not in md and "CrowdStrike" not in md


def test_tailoring_without_llm_reorders_only():
    s = resume.structure(RESUME_TEXT)
    sk = resume.resume_skills(RESUME_TEXT, s)
    out = generate.tailor_resume(s, RESUME_TEXT, sk, GOOD_JOB, matching.score(GOOD_JOB, _profile()), use_llm=False)
    assert sorted(out["structured"]["experience"][0]["bullets"]) == sorted(s["experience"][0]["bullets"])
    assert out["structured"]["summary"] == s["summary"]


def test_docx_render():
    data = resume.render_docx(resume.render_markdown(resume.structure(RESUME_TEXT)))
    assert data[:2] == b"PK"


def test_ssrf_refused():
    with pytest.raises(sources.SourceError):
        sources.fetch_url("http://127.0.0.1:8000/api/health")
    with pytest.raises(sources.SourceError):
        sources.fetch_url("file:///etc/passwd")


def test_jsonld_extraction():
    page = ('<html><script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",'
            '"title":"SOC Analyst","hiringOrganization":{"name":"Blue Co"},"description":"<p>Monitor SIEM alerts</p>",'
            '"jobLocation":{"address":{"addressLocality":"Melbourne","addressRegion":"VIC"}},'
            '"baseSalary":{"value":{"minValue":90000,"maxValue":100000,"unitText":"YEAR"}}}</script></html>')
    p = sources._jsonld_jobposting(page)
    j = sources.posting_to_job(p, "https://example.com/job")
    assert (j.title, j.company, j.location, j.salary_min) == ("SOC Analyst", "Blue Co", "Melbourne, VIC", 90000)
    assert "SIEM" in j.description


# ------------------------------------------------------------------ API flow

def test_career_flow(client, session, monkeypatch):
    up = client.post("/api/career/resume", files={"file": ("resume.txt", RESUME_TEXT.encode(), "text/plain")})
    assert up.status_code == 201, up.text
    client.put("/api/career/preferences", json={"target_roles": "Junior Cybersecurity Analyst", "location": "Melbourne, VIC",
                                                "work_arrangement": "Hybrid", "min_salary": "85000"})

    def fake_adzuna(settings, what, where="Melbourne", count=20, max_days_old=30):
        return [sources.JobData("adzuna", "a1", "Junior Cyber Security Analyst", "Acme", "Melbourne VIC",
                                description=GOOD_JOB["description"], salary_min=85000, salary_max=95000),
                sources.JobData("adzuna", "a2", "Head of Security", "Big Co", "Sydney NSW",
                                description="10+ years leading security teams.")]

    monkeypatch.setattr(sources, "adzuna_configured", lambda s: True)
    monkeypatch.setattr(sources, "search_adzuna", fake_adzuna)
    monkeypatch.setattr(sources, "search_remotive", lambda q, count=30: [])

    r = client.post("/api/assistant/message", json={"text": "Find five suitable cybersecurity jobs"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "search_jobs" and step["status"] == "executed"
    results = step["data"]["results"]
    assert results[0]["title"] == "Junior Cyber Security Analyst"
    assert results[0]["analysis"]["score"] > results[-1]["analysis"]["score"]
    jid = results[0]["id"]

    doc = client.post(f"/api/career/jobs/{jid}/documents/resume").json()
    assert doc["kind"] == "resume" and "JORDAN SAMPLE" in doc["content"]
    dl = client.get(f"/api/career/documents/{doc['id']}/download")
    assert dl.status_code == 200 and dl.content[:2] == b"PK"

    # cover letters need the model; without it the API says so honestly
    cl = client.post(f"/api/career/jobs/{jid}/documents/cover_letter")
    assert cl.status_code == 503

    # submitting is RED: becomes an approval, then a follow-up task once approved
    r = client.post("/api/assistant/message", json={"text": f"I applied for job {jid}, mark it submitted"}).json()
    assert "approval" in r["message"]["content"].lower()
    from atlas.models import Application, Approval, Task

    appr = session.scalar(select(Approval).where(Approval.tool == "submit_application").order_by(Approval.id.desc()))
    assert appr.status == "pending"
    client.post(f"/api/approvals/{appr.id}/decision", json={"approve": True})
    session.expire_all()
    app = session.scalar(select(Application).where(Application.job_id == jid))
    assert app.status == "submitted" and app.follow_up_on is not None
    assert session.scalar(select(Task).where(Task.source_ref == f"job:{jid}")) is not None


def test_verifier_ignores_numbers_inside_names():
    s = resume.structure(RESUME_TEXT)
    v = generate.Verifier(RESUME_TEXT, resume.resume_skills(RESUME_TEXT, s))
    assert v.problems("I'd love to join Rapid7's detection team.") == []
    assert v.problems("I cut alert noise by 7 percent.")  # a standalone figure is still checked
