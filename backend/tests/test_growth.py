"""Second-wave features: triage fixes, ventures, life, vault, budgets, career growth, voice, backups, email actions."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from atlas.core.clock import today
from atlas.modules.mail import analyse

TODAY = date(2026, 11, 30)


def tri(**kw):
    base = dict(from_addr="person@example.com", from_name="Person", to="me@example.com", subject="Hi", body="",
                labels=["INBOX"], attachments=[], headers={}, today=TODAY, my_addresses=["me@example.com"], work_domains=[])
    base.update(kw)
    return analyse.triage(**base)


# ------------------------------------------------------------------ triage regressions from the real inbox

@pytest.mark.parametrize("sender,subject,body,headers", [
    ("hello@tryhackme.com", "40% off certifications. Also, we extended it.", "Offer ends Dec 1. Unsubscribe", {"list-unsubscribe": "<x>"}),
    ("noreply@email.openai.com", "Try ChatGPT Business for free, now with 2x usage—offer ends soon", "Upgrade today.", {"list-unsubscribe": "<x>"}),
    ("msft@customeremail.microsoft.com", "You have a chance to win big: $2,000,000 USD in prizes", "Enter now", {}),
    ("deals@sg.booking.com", "Make your Black Friday wishlist come true", "Deals end 2 Dec", {"list-unsubscribe": "<x>"}),
])
def test_marketing_is_never_urgent_or_important(sender, subject, body, headers):
    t = tri(from_addr=sender, subject=subject, body=body, headers=headers)
    assert t.category == "promotions" and not t.urgent and not t.is_important and t.deadline is None


def test_service_notifications_are_not_recruiters():
    t = tri(from_addr="no-reply@3scale.redhat.com", subject="Application key has been created", body="Your key for the Adzuna API.")
    assert t.category == "notifications" and not t.is_important


def test_real_bill_still_important():
    t = tri(from_addr="billing@aws.com", subject="We have not received payment for June-2026", body="Amount due $12.40. Please pay by 5 Dec.")
    assert t.category == "bills" and t.is_important


def test_invite_still_appointment():
    t = tri(from_addr="events@roomingkos.com", subject="Invitation: Year End Pizza Party @ Thu Dec 3, 2026 6pm - 9pm",
            attachments=[{"filename": "invite.ics", "mime": "text/calendar", "ics": "BEGIN:VEVENT"}])
    assert t.category == "appointments"


def test_invite_parsing():
    from atlas.modules.mail.actions import invite_from_subject, parse_ics

    ev = invite_from_subject("Invitation: Pizza Party @ Thu Dec 3, 2026 6pm - 9pm (AEDT) (me@x.com)", TODAY)
    assert ev == {"title": "Pizza Party", "date": "2026-12-03", "start_time": "18:00", "duration_minutes": 180, "location": ""}
    ics = "BEGIN:VEVENT\nDTSTART;TZID=Australia/Melbourne:20261203T180000\nDTEND;TZID=Australia/Melbourne:20261203T193000\nSUMMARY:Lunch\\, team\nEND:VEVENT"
    assert parse_ics(ics)["title"] == "Lunch, team" and parse_ics(ics)["duration_minutes"] == 90


# ------------------------------------------------------------------ ventures

def test_pricing_math():
    from atlas.modules.venture.service import price_plan

    p = price_plan(target_monthly=3000, hours_per_week=10, utilisation=0.5, tax_set_aside=0.25, monthly_costs=100)
    # billable/month = 10 * 0.5 * 46 / 12 = 19.17h ; gross = 3000/0.75 + 100 = 4100 ; rate = 213.9
    assert p["billable_hours_per_month"] == pytest.approx(19.2, abs=0.1)
    assert p["gross_revenue_needed_monthly"] == 4100
    assert p["hourly_rate_ex_gst"] == pytest.approx(213.91, abs=0.05)
    assert p["gst_required"] is False


def test_venture_flow(client, session):
    v = client.post("/api/ventures", json={"name": "Shieldwise", "description": "M365 security reviews for small businesses",
                                           "target_customers": "Melbourne small businesses"}).json()
    assert len(v["checklist"]) >= 12 and v["checklist"][0]["title"].lower().startswith("check your visa")
    vid = v["id"]
    client.patch(f"/api/ventures/{vid}", json={"offer": [{"name": "Starter", "price": 900, "includes": "Review"}],
                                                "business": {"legal_name": "Shieldwise", "abn": "12 345 678 901", "email": "hi@shieldwise.example",
                                                             "gst_registered": True}})
    inv = client.post(f"/api/ventures/{vid}/invoices", json={"client_name": "Acme Pty Ltd", "items": [
        {"description": "M365 review", "quantity": 1, "unit_price": 900}, {"description": "Follow-up hour", "quantity": 2, "unit_price": 150}]}).json()
    assert (inv["subtotal"], inv["gst"], inv["total"]) == (1200.0, 120.0, 1320.0) and inv["number"].startswith("INV-")
    html = client.get(f"/api/ventures/invoices/{inv['id']}/html").text
    assert "Tax Invoice" in html and "ABN 12 345 678 901" in html and "$1,320.00" in html
    client.patch(f"/api/ventures/invoices/{inv['id']}", json={"status": "paid"})
    assert client.get(f"/api/ventures/{vid}").json()["revenue"]["paid_this_month"] == 1320.0
    lead = client.post(f"/api/ventures/{vid}/leads", json={"name": "Sam", "company": "Acme", "email": "sam@acme.example",
                                                           "next_action": "Call Sam", "next_date": today().isoformat()}).json()
    assert client.get(f"/api/ventures/{vid}").json()["next_steps"][0].startswith("Follow up with Sam")
    assert client.post(f"/api/ventures/leads/{lead['id']}/outreach", json={}).status_code == 503  # needs the model
    client.post(f"/api/ventures/{vid}/site")
    site = client.get(f"/api/ventures/{vid}/site")
    assert site.status_code == 200 and "Shieldwise".upper() in site.text and "default-src 'none'" in site.headers["content-security-policy"]


def test_outreach_is_draft_only(client, session, fake_llm):
    from atlas.models import EmailDraft, Lead

    v = client.post("/api/ventures", json={"name": "Draftco"}).json()
    lead = client.post(f"/api/ventures/{v['id']}/leads", json={"name": "Kim", "email": "kim@x.example"}).json()
    fake_llm.reply("Hi Kim, I help small teams tighten Microsoft 365 security. Open to a quick call?")
    d = client.post(f"/api/ventures/leads/{lead['id']}/outreach", json={}).json()
    assert d["status"] == "draft" and d["to"] == "kim@x.example"
    assert session.scalar(select(EmailDraft).where(EmailDraft.id == d["id"])).status == "draft"


# ------------------------------------------------------------------ life

def test_streaks_and_checkin_rule(client):
    from atlas.modules.life import streak

    t = date(2026, 11, 30)
    assert streak({t, t - timedelta(days=1), t - timedelta(days=2)}, t) == 3
    assert streak({t - timedelta(days=1), t - timedelta(days=2)}, t) == 2  # today not done yet doesn't break it
    assert streak({t - timedelta(days=2)}, t) == 0
    r = client.post("/api/assistant/message", json={"text": "I went to the gym today"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "habit_check_in" and step["status"] == "executed"
    habits = client.get("/api/life/habits").json()
    assert any(h["title"].lower() == "gym" and h["done_today"] and h["streak"] == 1 for h in habits)


def test_goal_progress(client):
    g = client.post("/api/life/goals", json={"title": "Emergency fund", "area": "money", "target_value": 5000, "unit": "AUD",
                                            "deadline": (today() + timedelta(days=100)).isoformat()}).json()
    g = client.patch(f"/api/life/goals/{g['id']}", json={"current_value": 2500, "note": "deposit"}).json()
    assert g["progress"] == 0.5 and g["status"] == "active"
    g = client.patch(f"/api/life/goals/{g['id']}", json={"current_value": 5000}).json()
    assert g["status"] == "done"


# ------------------------------------------------------------------ vault

def test_vault_chunk_search_ask(client, monkeypatch, fake_llm):
    from atlas.modules import vault

    def fake_embed(texts):
        out = []
        for t in texts:
            t = t.lower()
            out.append([float("visa" in t), float("abn" in t), float("pizza" in t), 0.1])
        return out

    monkeypatch.setattr(vault, "embed", fake_embed)
    assert len(vault.chunks("x" * 2500)) >= 3
    client.post("/api/vault/notes", json={"title": "Visa notes", "text": "My 485 visa expires in March 2028. No work limits."})
    client.post("/api/vault/notes", json={"title": "Business", "text": "Apply for an ABN before invoicing clients."})
    hits = vault.search(__import__("atlas.db", fromlist=["x"]).session_factory()(), "when does my visa expire")
    assert hits and hits[0]["title"] == "Visa notes"
    fake_llm.reply("Your 485 visa expires in March 2028 [1].")
    r = client.post("/api/vault/ask", json={"question": "When does my visa expire?"}).json()
    assert r["method"] == "rag" and "[1]" in r["answer"] and r["sources"][0]["title"] == "Visa notes"


# ------------------------------------------------------------------ budgets

def test_budget_alert_fires_once(client, session):
    from atlas.models import Account, Notification, StatementImport, Transaction

    acc = Account(name="b", kind="other", number_masked="t-budget")
    session.add(acc)
    session.flush()
    imp = StatementImport(account_id=acc.id, filename="b", file_hash="h-budget", file_type="csv", parser="csv")
    session.add(imp)
    session.flush()
    session.add(Transaction(account_id=acc.id, import_id=imp.id, date=today(), description="BET365", merchant="bet365",
                            merchant_display="Bet365", amount_cents=-12000, category="Gambling", dedupe_key="b1"))
    session.commit()
    st = client.put("/api/finance/budgets", json={"category": "Gambling", "monthly_limit": 100, "hard_limit": True}).json()
    g = next(b for b in st["budgets"] if b["category"] == "Gambling")
    assert g["state"] == "over" and g["spent"] >= 120
    n1 = session.scalar(select(Notification).where(Notification.kind == "checkin"))
    assert n1 and "check in" in n1.body
    client.put("/api/finance/budgets", json={"category": "Gambling", "monthly_limit": 100, "hard_limit": True})
    assert len(list(session.scalars(select(Notification).where(Notification.kind == "checkin")))) == 1


# ------------------------------------------------------------------ career growth

def test_dismissal_learning_and_market(client, session):
    from atlas.models import Job
    from tests.test_career import RESUME_TEXT

    client.post("/api/career/resume", files={"file": ("resume.txt", RESUME_TEXT.encode(), "text/plain")})
    jobs = []
    for i, (title, co) in enumerate([("Security Analyst", "Dull Corp"), ("Security Analyst II", "Dull Corp"),
                                     ("SOC Analyst", "Good Co")]):
        j = Job(source="manual", external_id=f"g{i}", title=title, company=co, location="Melbourne VIC",
                description="Monitor SIEM alerts in our SOC, incident response, Splunk and Python. " * 3)
        session.add(j)
        jobs.append(j)
    session.commit()
    before = client.post(f"/api/career/jobs/{jobs[1].id}/reanalyse").json()["score"]
    client.patch(f"/api/career/jobs/{jobs[0].id}", json={"status": "dismissed"})
    after = client.post(f"/api/career/jobs/{jobs[1].id}/reanalyse").json()
    assert after["score"] <= before - 15 and any("dismissed roles at Dull Corp" in c for c in after["concerns"])
    m = client.get("/api/career/market").json()
    assert m["jobs"] >= 2 and any(g["skill"] == "Splunk" for g in m["gaps"])
    assert any(p["skill"] == "Splunk" and p["resources"] for p in m["learning_plan"])


def test_mock_interview(client, fake_llm):
    fake_llm.reply("Welcome! Tell me about a time you investigated an alert.")
    s = client.post("/api/career/interviews", json={"role": "SOC Analyst"}).json()
    assert s["turns"][0]["role"] == "interviewer"
    fake_llm.reply(json.dumps({"feedback": "Good - add the outcome.", "next_question": "How would you triage a phishing report?"}))
    s = client.post(f"/api/career/interviews/{s['id']}/answer", json={"text": "I checked sign-in logs and escalated."}).json()
    assert s["turns"][1]["feedback"] == "Good - add the outcome." and s["turns"][2]["text"].startswith("How would")
    fake_llm.reply(json.dumps({"scores": {"communication": 4}, "strengths": ["clear"], "improve": ["results"], "summary": "Solid start."}))
    s = client.post(f"/api/career/interviews/{s['id']}/finish").json()
    assert s["status"] == "finished" and s["feedback"]["summary"] == "Solid start."


# ------------------------------------------------------------------ voice

def test_speakable_text():
    from atlas.modules.voice.engine import speakable

    t = speakable("**Done.** Spent $1,334.06 (8.4%) on food. ⚠ Check task #12 → tomorrow 🎉")
    assert "*" not in t and "1,334 dollars" in t and "dollars 6" not in t and "8.4 percent" in t and "number 12" in t and "🎉" not in t


def test_voice_roundtrip_with_real_models(client):
    from atlas.modules.voice import engine

    if not (engine.MODELS_DIR / "en_GB-alan-medium.onnx").exists():
        pytest.skip("voice models not installed")
    wav = client.post("/api/voice/speak", json={"text": "Good evening. Six job matches are waiting."})
    assert wav.status_code == 200 and wav.content[:4] == b"RIFF"
    heard = client.post("/api/voice/transcribe", files={"file": ("a.wav", wav.content, "audio/wav")}).json()["text"].lower()
    assert "job matches" in heard


def test_mission_briefing(client):
    m = client.get("/api/voice/mission").json()
    assert m["script"]["text"].startswith("Good ") and m["script"]["method"] == "deterministic"


# ------------------------------------------------------------------ backups

def test_encrypted_backup_roundtrip(settings, tmp_path, client):
    from atlas.services import vault_backup

    path = vault_backup.create(settings, "correct horse battery", str(tmp_path))
    assert path.read_bytes().startswith(b"ATLASBAK1") and b"SQLite format" not in path.read_bytes()
    with pytest.raises(vault_backup.BackupError):
        vault_backup.restore(settings, path, "wrong password!!")
    out = vault_backup.restore(settings, path, "correct horse battery")
    assert (out / "atlas.db").read_bytes()[:15] == b"SQLite format 3"
    sc = client.get("/api/health/self-check").json()
    assert {c["name"] for c in sc["checks"]} >= {"Local AI", "Google", "Automations", "Disk space"}
