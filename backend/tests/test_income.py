"""Income research - deterministic evaluation and mocked sources."""

from __future__ import annotations

import pytest

from atlas.modules.income import engine, sources

MY_SKILLS = ["Python", "PowerShell", "Microsoft Entra ID", "Microsoft 365", "Conditional Access", "MFA", "SQL",
             "React", "Node.js", "REST APIs", "LLM / generative AI", "Microsoft Graph"]


def opp(**kw):
    base = dict(kind="freelance", source="freelancer", title="PowerShell script for Entra ID MFA report",
                description="Need a PowerShell + Microsoft Graph script that exports users without MFA and Conditional "
                            "Access coverage from our Microsoft 365 tenant into CSV. Small, well-defined task. " * 3,
                skills=["PowerShell", "Microsoft 365", "Azure"], budget_type="fixed",
                budget_aud_min=600.0, budget_aud_max=900.0, bids=6)
    base.update(kw)
    return base


def test_good_fit_small_project_is_pursue():
    e = engine.evaluate(opp(), MY_SKILLS, 60)
    assert e["recommendation"] == "pursue", e
    assert e["complexity"] == "low" and e["effective_hourly_aud"] > 60
    assert "PowerShell" in e["skills_matched"]


def test_crowded_project_is_held_back():
    e = engine.evaluate(opp(bids=180), MY_SKILLS, 60)
    assert e["recommendation"] != "pursue" and e["competition"] == "high"
    assert any("Held back" in r or "bids already" in r for r in e["risks"])


def test_scam_signals_skip():
    e = engine.evaluate(opp(description=opp()["description"] + " Contact me on Telegram, small upfront deposit required."), MY_SKILLS, 60)
    assert e["recommendation"] == "skip" and e["score"] <= 15
    assert any("Scam" in r for r in e["risks"])


def test_lowball_budget_flagged():
    e = engine.evaluate(opp(budget_aud_min=30.0, budget_aud_max=60.0), MY_SKILLS, 60)
    assert e["effective_hourly_aud"] < 20 and e["score"] <= 35


def test_no_skill_match_is_skipped():
    e = engine.evaluate(opp(title="Proofread a thesis translation", description="Proofread 40 pages of an Indonesian thesis. " * 10,
                            skills=["Proofreading", "Translation"], bids=2), MY_SKILLS, 60)
    assert e["recommendation"] == "skip" and e["score"] <= 40


def test_hourly_budget():
    e = engine.evaluate(opp(budget_type="hourly", budget_aud_min=50.0, budget_aud_max=70.0), MY_SKILLS, 60)
    assert e["effective_hourly_aud"] == pytest.approx(54.0)


def test_ideas_only_where_skills_fit():
    ideas = engine.ideas(MY_SKILLS, {}, 60)
    keys = [i["key"] for i in ideas]
    assert "m365_security_review" in keys and "fullstack_mvp" in keys
    assert "data_dashboards" not in keys  # needs Power BI / Pandas which this profile lacks
    for i in ideas:
        r = i["monthly_revenue_estimate_aud"]
        assert r["conservative"] <= r["optimistic"] and i["assumptions"]


def test_fx_conversion():
    assert sources.to_aud(100, "USD", {"USD": 0.5, "AUD": 1}) == 200
    assert sources.to_aud(100, "XYZ", {"AUD": 1}) is None
    assert sources.midpoint(10, None) == 10 and sources.midpoint(None, None) is None


def test_income_flow(client, session, monkeypatch):
    # needs a master resume - reuse the career test resume
    from tests.test_career import RESUME_TEXT

    client.post("/api/career/resume", files={"file": ("resume.txt", RESUME_TEXT.encode(), "text/plain")})
    monkeypatch.setattr(sources, "aud_rates", lambda: {"AUD": 1.0, "USD": 0.66})
    monkeypatch.setattr(sources, "freelancer_projects", lambda q, limit=30: [
        sources.OppData("freelance", "freelancer", "p1", "PowerShell MFA report script", opp()["description"],
                        "https://www.freelancer.com/projects/x", 400, 600, "USD", "fixed", ["PowerShell", "Microsoft 365"], 5, 450),
        sources.OppData("freelance", "freelancer", "p2", "Crypto trading bot", "Build a bot. Contact on telegram.",
                        "", 50, 100, "USD", "fixed", ["Python"], 90, 80),
    ])
    monkeypatch.setattr(sources, "hn_seeking_freelancer", lambda q, limit=20, max_age_days=60: [])
    monkeypatch.setattr(sources, "freelancer_demand", lambda q: {"query": q, "active_projects": 120, "median_bids": 30})

    r = client.post("/api/assistant/message", json={"text": "Find realistic freelance projects I could complete"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "find_freelance_projects" and step["status"] == "executed"
    res = step["data"]["results"]
    assert res[0]["title"] == "PowerShell MFA report script"
    assert res[0]["budget_aud_min"] == pytest.approx(606.06, abs=0.1)
    assert all(o["title"] != "Crypto trading bot" for o in res)  # scam filtered from realistic list
    assert "Nothing has been bid on or sent" in r["message"]["content"]

    r = client.post("/api/assistant/message", json={"text": "give me some side hustle ideas"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "research_income_ideas" and step["data"]["ideas"]

    oid = res[0]["id"]
    p = client.post(f"/api/income/opportunities/{oid}/plan?create_tasks=true").json()
    assert p["tasks_created"] >= 3 and p["opportunity"]["status"] == "pursuing"
    from sqlalchemy import select

    from atlas.models import Task

    assert session.scalar(select(Task).where(Task.source_ref == f"opp:{oid}")) is not None
    # proposals need the model; and there is no tool that bids or contacts clients
    assert client.post(f"/api/income/opportunities/{oid}/proposal").status_code == 503
    from atlas.tools.base import all_tools

    assert not [t.name for t in all_tools() if t.module == "income" and any(w in t.name for w in ("bid", "send", "contact", "submit"))]


def test_questionable_work_is_skipped():
    e = engine.evaluate(opp(title="Erase AI Watermarks for Publication", description="Remove the watermarks from 200 stock images. " * 10,
                            skills=["Python", "Image Processing"]), MY_SKILLS, 60)
    assert e["recommendation"] == "skip" and e["score"] <= 15 and "unlawful" in e["risks"][0]


def test_big_budget_implies_bigger_scope():
    e = engine.evaluate(opp(title="Simple AI tool", description="Small script, simple tool. " * 5,
                            budget_aud_min=2250.0, budget_aud_max=4500.0), MY_SKILLS, 60)
    assert e["complexity"] == "medium" and e["effective_hourly_aud"] < 150
