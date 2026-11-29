"""Venture Studio: turn an income idea into a real small business.

Plan (lean canvas) -> name & domain -> Australian launch checklist -> pricing ->
landing page -> leads & outreach -> invoices & revenue. All numbers are computed
in code. Outreach is drafted only; sending goes through the email approval flow.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.core import untrusted
from atlas.core.clock import today
from atlas.db import utcnow
from atlas.models import EmailDraft, Invoice, Lead, Opportunity, Venture
from atlas.services import memory as mem
from atlas.services import tasks as task_svc

STAGES = ("idea", "validating", "launching", "operating", "paused")
LEAD_STAGES = ("new", "contacted", "conversation", "proposal", "won", "lost")
GST_RATE = 0.10
GST_THRESHOLD = 75_000


class VentureError(ValueError):
    pass


# ------------------------------------------------------------------ creation

def launch_checklist() -> list[dict[str, Any]]:
    """Practical steps for a sole-trader service business in Australia (Victoria)."""
    items = [
        ("legal", "Check your visa allows self-employment", "Subclass 485 generally has no work restrictions, but confirm your own conditions on VEVO.", "https://immi.homeaffairs.gov.au/visas/already-have-a-visa/check-visa-details-and-conditions/check-conditions-online"),
        ("legal", "Apply for an ABN (free)", "Sole trader ABN via the Australian Business Register. You'll need your TFN.", "https://www.abr.gov.au/business-super-funds-charities/applying-abn"),
        ("legal", "Register the business name with ASIC", "Required if you trade under a name other than your own (about $45/yr).", "https://asic.gov.au/for-business/registering-a-business-name/"),
        ("legal", "Decide on GST", f"Registration is required once turnover reaches ${GST_THRESHOLD:,}/yr; optional before that.", "https://www.ato.gov.au/businesses-and-organisations/gst-excise-and-indirect-taxes/gst/registering-for-gst"),
        ("risk", "Get professional indemnity + cyber liability insurance", "Essential for security/IT advice; typically $700-1,500/yr for a sole trader.", ""),
        ("risk", "Write a simple services agreement", "Scope, authorisation to test/assess, confidentiality, liability cap, payment terms.", ""),
        ("risk", "Privacy policy", "Needed on your website if you collect any personal information.", "https://www.oaic.gov.au/privacy/privacy-guidance-for-organisations-and-government-agencies"),
        ("finance", "Open a separate bank account", "Keeps business income and expenses clean for tax time.", ""),
        ("finance", "Set aside tax from every payment", "ATLAS's pricing assumes a set-aside; move it to a savings account when paid.", ""),
        ("brand", "Pick a name and secure the domain", "Use the name generator - it checks .com.au and .com availability.", ""),
        ("brand", "Publish a one-page website", "Generate it in Venture Studio, then host free on GitHub Pages, Netlify or Cloudflare Pages.", ""),
        ("brand", "Create a LinkedIn page and update your profile headline", "Most early clients come from people who already know you.", ""),
        ("sales", "Define 2-3 fixed-price packages", "Clear packages sell better than hourly rates for small businesses.", ""),
        ("sales", "Write down 20 people you could tell about it", "Former colleagues, classmates, local businesses, MSPs.", ""),
        ("sales", "Do one discounted pilot for a testimonial", "Ask for written feedback and permission to quote it.", ""),
        ("ops", "Create an invoice template and payment terms", "ATLAS generates numbered invoices with GST handled.", ""),
    ]
    return [{"id": i + 1, "area": a, "title": t, "detail": d, "link": l, "done": False} for i, (a, t, d, l) in enumerate(items)]


def _packages_from(price_min: float, price_max: float, title: str) -> list[dict[str, Any]]:
    mid = round((price_min + price_max) / 2 / 50) * 50
    return [
        {"name": "Starter", "price": round(price_min / 50) * 50, "includes": f"Focused {title.lower()} for one priority area, written summary."},
        {"name": "Standard", "price": mid, "includes": "Full review, prioritised report and a 45-minute walkthrough call."},
        {"name": "Premium", "price": round(price_max / 50) * 50, "includes": "Everything in Standard plus hands-on fixes and a 30-day follow-up check."},
    ]


def create(session: Session, *, name: str | None = None, opportunity_id: int | None = None, description: str = "",
           target_customers: str = "") -> Venture:
    opp = session.get(Opportunity, opportunity_id) if opportunity_id else None
    if opportunity_id and opp is None:
        raise VentureError("Opportunity not found.")
    ev = (opp.evaluation or {}) if opp else {}
    title = name or (opp.title if opp else "") or "New venture"
    v = Venture(name=title[:160], opportunity_id=opp.id if opp else None,
                description=description or (opp.description if opp else ""),
                target_customers=target_customers or ev.get("target_customers", ""), checklist=launch_checklist())
    if ev.get("pricing_aud"):
        v.offer = _packages_from(ev["pricing_aud"]["min"], ev["pricing_aud"]["max"], title)
    v.canvas = canvas_for(v, ev)
    v.pricing = price_plan(target_monthly=4000, hours_per_week=10)
    session.add(v)
    if opp:
        opp.status = "pursuing"
    session.commit()
    return v


def canvas_for(v: Venture, ev: dict[str, Any]) -> dict[str, Any]:
    """A first-draft lean canvas from what ATLAS already knows; editable by the user."""
    skills = ", ".join(ev.get("skills_used", [])) or "your existing skills"
    price = ev.get("pricing_aud")
    return {
        "problem": ev.get("problem") or v.description or "What painful, expensive or risky problem do customers have?",
        "customer_segments": v.target_customers or "Who exactly has this problem and can pay?",
        "unique_value": f"A fixed-price, plain-English service built on {skills}.",
        "solution": "; ".join(p["name"] + f" (${p['price']:,})" for p in v.offer) if v.offer else "Your packaged offer.",
        "channels": "Warm network and referrals, LinkedIn posts, local MSP partnerships, one testimonial-led pilot.",
        "revenue_streams": f"Fixed-price packages ${price['min']:,}-${price['max']:,}" if price else "Fixed-price packages.",
        "cost_structure": ev.get("costs_note", "Insurance, domain, tools; mostly your time."),
        "key_metrics": "Conversations per week, proposals sent, win rate, revenue per month, testimonials.",
        "unfair_advantage": f"Hands-on experience with {skills}.",
    }


# ------------------------------------------------------------------ pricing

def price_plan(*, target_monthly: float, hours_per_week: float, utilisation: float = 0.6, weeks_per_year: int = 46,
               tax_set_aside: float = 0.25, monthly_costs: float = 150.0, gst_registered: bool = False) -> dict[str, Any]:
    """Required rate to take home `target_monthly` after tax set-aside and costs."""
    if hours_per_week <= 0 or not 0 < utilisation <= 1:
        raise VentureError("Hours per week must be positive and utilisation between 0 and 1.")
    billable_month = hours_per_week * utilisation * weeks_per_year / 12
    gross_needed = (target_monthly / (1 - tax_set_aside)) + monthly_costs
    rate = gross_needed / billable_month
    return {
        "inputs": {"target_monthly": target_monthly, "hours_per_week": hours_per_week, "utilisation": utilisation,
                   "weeks_per_year": weeks_per_year, "tax_set_aside": tax_set_aside, "monthly_costs": monthly_costs,
                   "gst_registered": gst_registered},
        "billable_hours_per_month": round(billable_month, 1),
        "gross_revenue_needed_monthly": round(gross_needed, 2),
        "hourly_rate_ex_gst": round(rate, 2),
        "hourly_rate_inc_gst": round(rate * (1 + GST_RATE), 2) if gst_registered else None,
        "day_rate_ex_gst": round(rate * 7.5, 2),
        "annual_revenue": round(gross_needed * 12, 2),
        "gst_required": gross_needed * 12 >= GST_THRESHOLD,
        "notes": ["Utilisation = share of working hours you can actually bill (sales and admin take the rest).",
                  f"GST registration becomes mandatory at ${GST_THRESHOLD:,} turnover a year.",
                  "Tax set-aside is a simple savings rule, not tax advice."],
    }


# ------------------------------------------------------------------ names & domains

def domain_status(domain: str) -> str:
    """RDAP lookup: 200 = registered, 404 = not registered. Paced and retried (public RDAP servers rate-limit)."""
    import time

    for attempt in range(4):
        try:
            r = httpx.get(f"https://rdap.org/domain/{domain}", follow_redirects=True, timeout=10,
                          headers={"User-Agent": "ATLAS-personal-assistant/0.1"})
        except httpx.HTTPError:
            time.sleep(1.0 + attempt)
            continue
        if r.status_code == 200:
            return "taken"
        if r.status_code == 404:
            return "available"
        time.sleep(1.5 * (attempt + 1))  # 429 / 5xx: back off and retry
    return "unknown"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def name_ideas(v: Venture, count: int = 8) -> list[dict[str, Any]]:
    seeds: list[str] = []
    if llm.llm_ready():
        try:
            out = llm.complete_json(
                "Suggest short, memorable, professional business names for this Australian small business. "
                "Avoid trademarks of big companies. Return JSON {\"names\": [str]} with 10 names, 1-2 words each.",
                f"Business: {v.name}\nWhat it does: {v.description[:600]}\nCustomers: {v.target_customers[:300]}", max_tokens=400)
            seeds = [str(n).strip() for n in (out.get("names", []) if isinstance(out, dict) else []) if str(n).strip()]
        except llm.LLMError:
            seeds = []
    if not seeds:
        words = [w for w in re.findall(r"[A-Za-z]{4,}", f"{v.name} {v.description}") if w.lower() not in
                 {"with", "your", "small", "business", "businesses", "that", "from", "into", "their", "this", "health", "checks"}]
        core = (words[0] if words else "Atlas").capitalize()
        seeds = [f"{core} Shield", f"{core} Labs", f"Clear{core}", f"{core}wise", f"Bright {core}", f"{core} Works",
                 f"True{core}", f"{core} Partners"]
    import time

    out = []
    for n in list(dict.fromkeys(seeds))[:count]:
        s = _slug(n)
        if not s:
            continue
        domains = {}
        for d in (f"{s}.com.au", f"{s}.com"):
            domains[d] = domain_status(d)
            time.sleep(0.4)  # be polite to the public registries
        out.append({"name": n, "domains": domains})
    return out


# ------------------------------------------------------------------ leads & outreach

def add_lead(session: Session, venture: Venture, **fields) -> Lead:
    stage = fields.get("stage", "new")
    if stage not in LEAD_STAGES:
        raise VentureError("Unknown stage.")
    lead = Lead(venture_id=venture.id, **{k: v for k, v in fields.items() if v is not None},
                history=[{"at": utcnow().isoformat() + "Z", "stage": stage}])
    session.add(lead)
    session.flush()
    if lead.next_date and lead.next_action:
        task_svc.create_task(session, title=f"{lead.next_action} - {lead.name}"[:300], due_date=lead.next_date,
                             source="venture", source_ref=f"lead:{lead.id}", commit=False)
    session.commit()
    return lead


def move_lead(session: Session, lead: Lead, stage: str, note: str = "") -> Lead:
    if stage not in LEAD_STAGES:
        raise VentureError("Unknown stage.")
    lead.stage = stage
    lead.history = [*lead.history, {"at": utcnow().isoformat() + "Z", "stage": stage, "note": note}]
    session.commit()
    return lead


def draft_outreach(session: Session, venture: Venture, lead: Lead, angle: str = "") -> EmailDraft:
    """Personalised first-contact email, fact-checked against the resume. Saved as a draft; never sent here."""
    from atlas.modules.career import generate
    from atlas.modules.career.service import get_master

    if not lead.email:
        raise VentureError("This lead has no email address.")
    if not llm.llm_ready():
        raise VentureError("Drafting outreach needs the local AI model, which isn't available right now.")
    master = get_master(session)
    resume_text = master.text if master else ""
    name = mem.get_value(session, "profile", "full_name") or mem.get_value(session, "profile", "name")
    offer = "; ".join(f"{p['name']}: ${p['price']:,} - {p['includes']}" for p in venture.offer) or venture.description
    body = llm.complete_text(
        "Write a short, genuine first-contact email (90-140 words) offering a service. Personal, specific, no hype, "
        "no fake urgency, one clear low-pressure ask (a 15-minute call). Mention only experience present in the "
        "resume. No subject line, no placeholders. " + generate.RULES,
        f"From: {name}\nBUSINESS: {venture.name} - {venture.tagline or venture.description[:300]}\nOFFER: {offer}\n"
        f"RESUME (trusted):\n{resume_text[:4000]}\n\nRECIPIENT: {lead.name}, {lead.company}. Notes: {lead.notes[:500]}\n"
        f"Angle from the user: {angle}", max_tokens=500, temperature=0.5)
    issues = generate.Verifier(resume_text, master.skills if master else []).problems(body) if master else []
    d = EmailDraft(to_addr=lead.email, subject=f"{venture.name} - quick idea for {lead.company or lead.name}"[:500],
                   body=body.strip(), checks={"issues": issues, "ok": not issues}, model=llm.get_provider().model)
    session.add(d)
    if lead.stage == "new":
        lead.next_action = "Review and send outreach draft"
    session.commit()
    return d


# ------------------------------------------------------------------ invoices

def _cents(x: float) -> int:
    return int(round(x * 100))


def next_invoice_number(session: Session) -> str:
    n = (session.scalar(select(func.count()).select_from(Invoice)) or 0) + 1
    while session.scalar(select(Invoice.id).where(Invoice.number == f"INV-{n:04d}")):
        n += 1
    return f"INV-{n:04d}"


def create_invoice(session: Session, venture: Venture, *, client_name: str, items: list[dict[str, Any]],
                   client_email: str = "", client_address: str = "", due_days: int = 14, lead_id: int | None = None,
                   notes: str = "") -> Invoice:
    if not items:
        raise VentureError("Add at least one line item.")
    clean = []
    subtotal = 0
    for it in items:
        qty = float(it.get("quantity", 1) or 1)
        unit = float(it.get("unit_price", 0) or 0)
        if qty <= 0 or unit < 0:
            raise VentureError("Quantities must be positive and prices non-negative.")
        line = _cents(qty * unit)
        subtotal += line
        clean.append({"description": str(it.get("description", ""))[:300], "quantity": qty, "unit_price": unit,
                      "amount": line / 100})
    gst = bool(venture.business.get("gst_registered"))
    gst_cents = int(round(subtotal * GST_RATE)) if gst else 0
    inv = Invoice(venture_id=venture.id, lead_id=lead_id, number=next_invoice_number(session), client_name=client_name[:200],
                  client_email=client_email, client_address=client_address, items=clean, gst_registered=gst,
                  subtotal_cents=subtotal, gst_cents=gst_cents, total_cents=subtotal + gst_cents, issue_date=today(),
                  due_date=today() + timedelta(days=due_days), notes=notes)
    session.add(inv)
    session.commit()
    return inv


def invoice_html(v: Venture, inv: Invoice) -> str:
    from html import escape as e

    b = v.business or {}
    rows = "".join(f"<tr><td>{e(i['description'])}</td><td class=r>{i['quantity']:g}</td><td class=r>${i['unit_price']:,.2f}</td>"
                   f"<td class=r>${i['amount']:,.2f}</td></tr>" for i in inv.items)
    title = "Tax Invoice" if inv.gst_registered else "Invoice"
    pay = "<br>".join(e(x) for x in (b.get("payment_name"), f"BSB {b['bsb']}" if b.get("bsb") else "",
                                      f"Account {b['account']}" if b.get("account") else "", b.get("payid", "")) if x)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{e(inv.number)}</title><style>
body{{font-family:Segoe UI,Arial,sans-serif;color:#111;max-width:780px;margin:40px auto;padding:0 24px}}
h1{{font-size:28px;margin:0}}.muted{{color:#666;font-size:13px}}table{{width:100%;border-collapse:collapse;margin-top:24px}}
th,td{{padding:10px 8px;border-bottom:1px solid #e5e5e5;text-align:left;font-size:14px}}.r{{text-align:right}}
.tot td{{border:none;font-weight:600}}.grid{{display:flex;justify-content:space-between;gap:24px;margin-top:24px}}
.bar{{height:6px;background:linear-gradient(90deg,#0891b2,#8b5cf6);border-radius:3px;margin-bottom:24px}}
@media print{{body{{margin:0}}}}</style></head><body><div class=bar></div>
<div class=grid><div><h1>{e(b.get('legal_name') or v.name)}</h1><div class=muted>{e(b.get('address', ''))}</div>
<div class=muted>{('ABN ' + e(b['abn'])) if b.get('abn') else ''}</div><div class=muted>{e(b.get('email', ''))}</div></div>
<div class=r><h1>{title}</h1><div class=muted>{e(inv.number)}</div><div class=muted>Issued {inv.issue_date:%d/%m/%Y}</div>
<div class=muted>Due {inv.due_date:%d/%m/%Y}</div></div></div>
<div style="margin-top:28px"><div class=muted>Bill to</div><strong>{e(inv.client_name)}</strong><div class=muted>{e(inv.client_address)}</div>
<div class=muted>{e(inv.client_email)}</div></div>
<table><tr><th>Description</th><th class=r>Qty</th><th class=r>Unit price</th><th class=r>Amount</th></tr>{rows}
<tr class=tot><td></td><td></td><td class=r>Subtotal</td><td class=r>${inv.subtotal_cents / 100:,.2f}</td></tr>
{f'<tr class=tot><td></td><td></td><td class=r>GST (10%)</td><td class=r>${inv.gst_cents / 100:,.2f}</td></tr>' if inv.gst_registered else ''}
<tr class=tot><td></td><td></td><td class=r>Total{' (inc GST)' if inv.gst_registered else ''}</td><td class=r>${inv.total_cents / 100:,.2f} AUD</td></tr></table>
{'' if inv.gst_registered else '<p class=muted>Not registered for GST - no GST has been charged.</p>'}
<p><strong>Payment</strong><br><span class=muted>{pay or 'Payment details to be provided.'}</span></p>
<p class=muted>{e(inv.notes)}</p></body></html>"""


def revenue(session: Session, venture_id: int | None = None) -> dict[str, Any]:
    stmt = select(Invoice)
    if venture_id:
        stmt = stmt.where(Invoice.venture_id == venture_id)
    invs = list(session.scalars(stmt))
    t = today()
    month_start = t.replace(day=1)
    paid = [i for i in invs if i.status == "paid"]
    outstanding = [i for i in invs if i.status == "sent"]
    return {
        "paid_this_month": sum(i.total_cents for i in paid if i.paid_date and i.paid_date >= month_start) / 100,
        "paid_total": sum(i.total_cents for i in paid) / 100,
        "outstanding": sum(i.total_cents for i in outstanding) / 100,
        "overdue": [invoice_dict(i) for i in outstanding if i.due_date < t],
        "gst_collected": sum(i.gst_cents for i in paid) / 100,
        "turnover_12m": sum(i.subtotal_cents for i in paid if i.paid_date and i.paid_date >= t - timedelta(days=365)) / 100,
    }


# ------------------------------------------------------------------ views & next steps

def next_steps(session: Session, v: Venture) -> list[str]:
    steps = [c["title"] for c in v.checklist if not c.get("done")][:2]
    leads = list(session.scalars(select(Lead).where(Lead.venture_id == v.id, Lead.stage.not_in(("won", "lost")))))
    due = [l for l in leads if l.next_date and l.next_date <= today()]
    if due:
        steps.insert(0, f"Follow up with {due[0].name}" + (f" ({due[0].company})" if due[0].company else ""))
    if not leads:
        steps.append("Add your first 5 leads")
    if not v.site_html:
        steps.append("Generate your landing page")
    return steps[:4]


def venture_dict(session: Session, v: Venture, full: bool = True) -> dict[str, Any]:
    leads = list(session.scalars(select(Lead).where(Lead.venture_id == v.id).order_by(Lead.updated_at.desc())))
    d = {
        "id": v.id, "name": v.name, "tagline": v.tagline, "stage": v.stage, "opportunity_id": v.opportunity_id,
        "description": v.description, "target_customers": v.target_customers, "offer": v.offer, "canvas": v.canvas,
        "checklist": v.checklist, "names": v.names, "pricing": v.pricing, "business": v.business,
        "has_site": bool(v.site_html), "revenue_goal_monthly": v.revenue_goal_monthly,
        "progress": round(sum(1 for c in v.checklist if c.get("done")) / max(1, len(v.checklist)), 3),
        "next_steps": next_steps(session, v), "revenue": revenue(session, v.id),
        "pipeline_value": sum(l.value or 0 for l in leads if l.stage not in ("won", "lost")),
        "created_at": v.created_at.isoformat() + "Z",
    }
    if full:
        d["leads"] = [lead_dict(l) for l in leads]
        d["invoices"] = [invoice_dict(i) for i in session.scalars(select(Invoice).where(Invoice.venture_id == v.id)
                                                                 .order_by(Invoice.id.desc()))]
    return d


def lead_dict(l: Lead) -> dict[str, Any]:
    return {"id": l.id, "venture_id": l.venture_id, "name": l.name, "company": l.company, "email": l.email,
            "source": l.source, "stage": l.stage, "value": l.value, "next_action": l.next_action,
            "next_date": l.next_date.isoformat() if l.next_date else None, "notes": l.notes, "history": l.history,
            "overdue": bool(l.next_date and l.next_date < today() and l.stage not in ("won", "lost"))}


def invoice_dict(i: Invoice) -> dict[str, Any]:
    return {"id": i.id, "venture_id": i.venture_id, "number": i.number, "client_name": i.client_name,
            "client_email": i.client_email, "items": i.items, "gst_registered": i.gst_registered,
            "subtotal": i.subtotal_cents / 100, "gst": i.gst_cents / 100, "total": i.total_cents / 100,
            "issue_date": i.issue_date.isoformat(), "due_date": i.due_date.isoformat(), "status": i.status,
            "paid_date": i.paid_date.isoformat() if i.paid_date else None,
            "overdue": i.status == "sent" and i.due_date < today()}


def refine_canvas(v: Venture) -> dict[str, Any]:
    if not llm.llm_ready():
        raise VentureError("Refining the plan needs the local AI model.")
    out = llm.complete_json(
        "Improve this lean canvas for a solo founder in Australia: be concrete and realistic, keep each block under "
        "40 words, do not invent statistics or prices beyond those given. Return JSON with the same keys. "
        + untrusted.UNTRUSTED_RULES, str(v.canvas), max_tokens=1500)
    if isinstance(out, dict):
        v.canvas = {k: str(out.get(k, v.canvas.get(k, "")))[:600] for k in v.canvas}
    return v.canvas
