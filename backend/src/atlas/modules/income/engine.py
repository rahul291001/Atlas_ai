"""Deterministic opportunity evaluation, idea generation and execution plans.

All figures are computed in code from the listing's own data (budget, bids,
skills) plus clearly-stated assumptions. Estimates are labelled as estimates.
The local LLM is optional: it can add a narrative and project-specific steps,
but never changes the numbers.
"""

from __future__ import annotations

import re
from typing import Any

from atlas.modules.career import skills as tax
from atlas.modules.income.sources import midpoint

PLATFORM_FEE = {"freelancer": 0.10, "hn": 0.0, "remotive": 0.0, "manual": 0.0, "atlas": 0.0}
HIGH_COMPLEXITY = re.compile(r"\b(mobile app|ios|android|payment gateway|stripe|e-?commerce|marketplace|machine learning|"
                             r"deep learning|blockchain|smart contract|real[- ]time|multi[- ]tenant|video (processing|streaming)|"
                             r"saas|platform|microservices|kubernetes|3d|game)\b", re.I)
LOW_COMPLEXITY = re.compile(r"\b(fix|bug|small|quick|simple|script|landing page|tweak|update|minor|one[- ]page|"
                            r"data entry|formatting|install|configure|setup)\b", re.I)
SCAM = re.compile(r"\b(telegram|whatsapp|pay (me )?outside|upfront (fee|deposit)|send (me )?money|gift cards?|"
                  r"crypto(currency)? payment|investment opportunity|guaranteed income|easy money|unpaid trial|"
                  r"free sample work|test task (for )?free)\b", re.I)
VAGUE = 250
# Work that is likely unlawful, against a platform's terms, or academic misconduct.
QUESTIONABLE = re.compile(r"\b(remove|erase|strip|bypass)\b.{0,30}\b(watermarks?|drm|copy ?protection|licen[cs]e (check|key))\b|"
                          r"\b(crack|keygen|cheat engine|aimbot)\b|\bfake (reviews?|accounts?|followers|documents?)\b|"
                          r"\b(write|do|complete) my (thesis|assignment|exam|homework|essay)\b|\bbypass\b.{0,20}\b(captcha|verification|kyc)\b|"
                          r"\bspam\b|\bmass (dm|messages?|emails?)\b", re.I)


def evaluate(opp: dict[str, Any], my_skills: list[str], target_rate: float, rates_note: str = "") -> dict[str, Any]:
    text = f"{opp['title']}\n{opp.get('description', '')}"
    listed = tax.extract(" , ".join(opp.get("skills") or []))
    needed = list(dict.fromkeys(listed + tax.extract(text)))
    strong = [s for s in needed if s not in tax.LOW_SIGNAL]
    mine = set(my_skills)
    have = [s for s in strong if s in mine]
    missing = [s for s in strong if s not in mine]
    # Generic matches ("automation", "APIs") prove little: with few specific skills,
    # pull the fit toward a sceptical 0.3 rather than trusting a 1-of-1 match.
    raw_fit = (len(have) / len(strong)) if strong else 0.0
    confidence = min(1.0, len(strong) / 3)
    fit = raw_fit * confidence + 0.3 * (1 - confidence)

    # complexity & effort (hours band)
    desc_len = len(opp.get("description", ""))
    hi_hits = len(HIGH_COMPLEXITY.findall(text))
    lo_hits = len(LOW_COMPLEXITY.findall(text))
    if hi_hits >= 2 or (hi_hits and desc_len > 2500):
        complexity, hours = "high", (80, 200)
    elif lo_hits > hi_hits and desc_len < 1500:
        complexity, hours = "low", (5, 15)
    else:
        complexity, hours = "medium", (20, 60)
    # money
    fee = PLATFORM_FEE.get(opp.get("source", ""), 0.0)
    lo, hi = opp.get("budget_aud_min"), opp.get("budget_aud_max")
    mid = midpoint(lo, hi)
    btype = opp.get("budget_type", "unknown")
    # A large fixed budget is itself evidence of scope: clients rarely post $2k+ for a 10-hour job.
    if btype == "fixed" and mid:
        if mid >= 5000 and complexity != "high":
            complexity, hours = "high", (80, 200)
        elif mid >= 1500 and complexity == "low":
            complexity, hours = "medium", (20, 60)
    est_hours = round((hours[0] + hours[1]) / 2)
    effective_rate = None
    if mid:
        if btype == "hourly":
            effective_rate = round(mid * (1 - fee), 2)
        else:
            effective_rate = round(mid * (1 - fee) / est_hours, 2)

    # competition & win likelihood
    bids = opp.get("bids")
    if bids is None:
        competition = "unknown"
        base = 0.2
    elif bids < 10:
        competition, base = "low", 0.30
    elif bids <= 30:
        competition, base = "medium", 0.14
    else:
        competition, base = "high", 0.05
    new_profile = opp.get("source") == "freelancer"  # no platform reviews yet
    win = base * (0.5 + fit) * (0.6 if new_profile else 1.0)
    win = round(min(0.6, win), 3)

    risks: list[str] = []
    scam = SCAM.findall(text)
    questionable = QUESTIONABLE.search(text)
    if questionable:
        risks.insert(0, f"Likely unlawful or against platform rules (\"{questionable.group(0)}\") - not worth the legal or account risk.")
    if scam:
        risks.append("Scam warning signs: " + ", ".join(sorted({s if isinstance(s, str) else s[0] for s in scam})) + ".")
    if desc_len < VAGUE:
        risks.append("Vague brief - scope creep risk; clarify deliverables before quoting.")
    if effective_rate is not None and effective_rate < 30:
        risks.append(f"Budget implies about ${effective_rate:,.0f}/h after fees for ~{est_hours}h of work.")
    if competition == "high":
        risks.append(f"{bids} bids already - hard to win without reviews.")
    if missing:
        risks.append("Skills you'd need to learn or subcontract: " + ", ".join(missing[:5]) + ".")
    if new_profile:
        risks.append("New Freelancer accounts without reviews win far less often; expect a slow start.")

    # score
    profit_pts = 25 * min(1.0, (effective_rate or target_rate * 0.6) / target_rate) if target_rate else 12
    complexity_pts = {"low": 15, "medium": 11, "high": 5}[complexity]
    score = 40 * fit + profit_pts + 20 * min(1.0, win / 0.3) + complexity_pts
    if scam or questionable:
        score = min(score, 15)
    if not have:
        score = min(score, 40)  # nothing you've actually done matches this work
        risks.append("None of your listed skills match this project.")
    if effective_rate is not None and effective_rate < 20:
        score = min(score, 35)
    score = round(score, 1)
    rate_ok = effective_rate is None or effective_rate >= 0.6 * target_rate
    if scam or questionable or score < 45:
        rec = "skip"
    elif score >= 65 and win >= 0.08 and fit >= 0.5 and rate_ok:
        rec = "pursue"
    else:
        rec = "consider"
    if rec != "pursue" and score >= 65:
        why = [] if win >= 0.08 else ["very competitive"]
        why += [] if fit >= 0.5 else ["partial skill fit"]
        why += [] if rate_ok else ["rate below your target"]
        risks.append("Held back from 'pursue': " + ", ".join(why) + ".")
    action = {
        "pursue": "Worth pursuing: read the full brief, ask one clarifying question, and send a tailored proposal.",
        "consider": "Possible: only bid if you can clarify scope and the rate works for you.",
        "skip": "Skip: " + ("likely unlawful or against platform rules." if questionable else "possible scam." if scam else "poor fit, low rate or too much competition."),
    }[rec]
    return {
        "score": score, "recommendation": rec, "next_action": action,
        "skills_required": strong, "skills_matched": have, "skills_missing": missing, "fit": round(fit, 2),
        "complexity": complexity, "estimated_hours": {"low": hours[0], "high": hours[1], "mid": est_hours},
        "budget_aud": {"min": lo, "max": hi, "type": btype}, "platform_fee": fee,
        "effective_hourly_aud": effective_rate, "target_hourly_aud": target_rate,
        "competition": competition, "bids": bids, "win_likelihood": win, "risks": risks,
        "assumptions": [f"Effort band for {complexity}-complexity work: {hours[0]}-{hours[1]} hours (mid {est_hours}).",
                        f"Platform fee {fee:.0%}." if fee else "No platform fee (direct client).",
                        "Win likelihood is a rough heuristic from bid count, skill fit and account history."] +
                       ([rates_note] if rates_note else []),
        "method": "deterministic",
    }


# ------------------------------------------------------------------ ideas

IDEA_TEMPLATES = [
    {
        "key": "m365_security_review",
        "problem": "Most small businesses run Microsoft 365 with default or half-finished security settings (MFA gaps, no Conditional Access, risky sign-ins unwatched) and have no one who can tell them what is actually wrong.",
        "title": "Microsoft 365 / Entra ID security health checks for small businesses",
        "needs": {"Microsoft Entra ID", "Conditional Access", "MFA", "Microsoft 365"},
        "demand_query": "microsoft 365 security",
        "customers": "Small businesses (5-50 staff) on Microsoft 365 without in-house security staff; local MSPs that need overflow help.",
        "price": (900, 2500), "hours": (8, 16), "clients_per_month": (1, 2), "setup_costs": 900,
        "costs_note": "ABN (free), professional indemnity + cyber liability insurance (~$700-1,500/yr), simple website/domain (~$50/yr).",
        "risks": ["Requires a clear scope and written authorisation from each client before touching their tenant.",
                  "Trust is the barrier: start with referrals, LinkedIn and local business networks.",
                  "Check your visa conditions allow self-employment (485 visas generally do)."],
        "first_steps": ["Turn your Zero Trust assessment parser into a repeatable checklist + report template.",
                        "Run one free/discounted review for a friendly small business in exchange for a testimonial.",
                        "Publish one LinkedIn post a week on a common M365 misconfiguration you've seen.",
                        "Contact 5 local MSPs offering subcontract assessment capacity."],
    },
    {
        "key": "security_automation",
        "problem": "IT teams lose hours every week to manual reports and repetitive admin (user audits, MFA coverage, licence clean-up) that a reliable script could do in minutes.",
        "title": "PowerShell / Python security & admin automation for IT teams",
        "needs": {"PowerShell", "Python", "Microsoft Graph"},
        "demand_query": "powershell automation",
        "customers": "IT managers and MSPs who need reports and bulk changes automated (user audits, MFA reports, licence clean-up).",
        "price": (300, 1200), "hours": (4, 12), "clients_per_month": (1, 3), "setup_costs": 200,
        "costs_note": "Mostly time; optional insurance if touching production systems.",
        "risks": ["Scripts run in client environments - insist on test tenants and code review.", "Many low-budget competitors on platforms."],
        "first_steps": ["Publish 2-3 small, sanitised scripts on GitHub as a portfolio.",
                        "Bid only on projects with clear scope and fair budgets.", "Offer a fixed-price 'MFA & sign-in risk report'."],
    },
    {
        "key": "ai_automation",
        "problem": "Small businesses drown in repetitive reading and typing - emails, invoices, documents - but don't know how to apply AI safely to their own data.",
        "title": "LLM / AI workflow automation for small businesses",
        "needs": {"LLM / generative AI", "Python", "REST APIs"},
        "demand_query": "ai automation",
        "customers": "Small businesses wanting document summarisation, email triage, or chat assistants on their own data.",
        "price": (1500, 5000), "hours": (20, 50), "clients_per_month": (0.5, 1), "setup_costs": 300,
        "costs_note": "API costs are usually passed to the client; keep a small budget for testing.",
        "risks": ["Clients may overestimate what AI can do - set expectations in writing.", "Data privacy obligations when handling client data."],
        "first_steps": ["Package one demo (e.g. invoice/email triage) that runs locally.", "Write a one-page offer with a fixed price.",
                        "Approach businesses you already know before using platforms."],
    },
    {
        "key": "fullstack_mvp",
        "problem": "Founders and small teams need a working prototype or internal tool quickly, without hiring a full development team.",
        "title": "Small web apps and MVPs (React / Node.js)",
        "needs": {"React", "Node.js", "REST APIs"},
        "demand_query": "react node",
        "customers": "Founders and small businesses needing a prototype, internal tool or dashboard.",
        "price": (2000, 8000), "hours": (30, 90), "clients_per_month": (0.3, 0.7), "setup_costs": 100,
        "costs_note": "Hosting is usually the client's; your cost is time.",
        "risks": ["Scope creep is the main risk - fixed scope, milestones and change requests in writing.",
                  "Heavily competitive on global platforms; local/referral clients pay better."],
        "first_steps": ["Pick one niche (e.g. booking tools for local services) and build a demo.", "Use milestone-based pricing."],
    },
    {
        "key": "data_dashboards",
        "problem": "Small businesses have data in spreadsheets they can't make sense of, so decisions are made on gut feel.",
        "title": "Data cleanup and dashboards (Python, SQL, Power BI)",
        "needs": {"Power BI / Tableau", "SQL", "Pandas / data analysis"},
        "demand_query": "power bi dashboard",
        "customers": "Small businesses with spreadsheets they can't make sense of.",
        "price": (500, 2000), "hours": (8, 25), "clients_per_month": (1, 2), "setup_costs": 0,
        "costs_note": "Power BI Desktop is free; clients host on their own tenant.",
        "risks": ["Messy data makes estimates unreliable - quote a discovery step first."],
        "first_steps": ["Build a sample dashboard from public data (e.g. ABS) as a portfolio piece."],
    },
]


def ideas(my_skills: list[str], demand: dict[str, dict], target_rate: float) -> list[dict[str, Any]]:
    mine = set(my_skills)
    out = []
    for t in IDEA_TEMPLATES:
        overlap = t["needs"] & mine
        if len(overlap) < (len(t["needs"]) + 1) // 2:
            continue
        d = demand.get(t["key"], {})
        lo_rev = t["price"][0] * t["clients_per_month"][0]
        hi_rev = t["price"][1] * t["clients_per_month"][1]
        hours = ((t["hours"][0] + t["hours"][1]) / 2) * ((t["clients_per_month"][0] + t["clients_per_month"][1]) / 2)
        eff_rate = ((t["price"][0] + t["price"][1]) / 2) / ((t["hours"][0] + t["hours"][1]) / 2)
        fit = len(overlap) / len(t["needs"])
        if d and not d.get("error"):
            # demand = how many live projects ask for this; competition = typical bid count
            volume = min(1.0, (d.get("active_projects") or 0) / 200)
            crowd = 1 - min(1.0, (d.get("median_bids") or 40) / 80)
            demand_pts = 0.6 * volume + 0.4 * crowd
        else:
            demand_pts = 0.4
        launch = 1 - min(1.0, t["setup_costs"] / 2000) * 0.5 - (0.3 if t["hours"][1] > 40 else 0)
        score = round(40 * fit + 25 * min(1.0, eff_rate / target_rate) + 25 * demand_pts + 10 * launch, 1)
        out.append({
            "key": t["key"], "title": t["title"], "target_customers": t["customers"], "problem": t.get("problem", ""),
            "skills_used": sorted(overlap), "skills_to_add": sorted(t["needs"] - mine),
            "pricing_aud": {"min": t["price"][0], "max": t["price"][1]},
            "hours_per_job": {"min": t["hours"][0], "max": t["hours"][1]},
            "monthly_revenue_estimate_aud": {"conservative": round(lo_rev), "optimistic": round(hi_rev)},
            "monthly_hours_estimate": round(hours),
            "effective_hourly_aud": round(eff_rate),
            "setup_costs_aud": t["setup_costs"], "costs_note": t["costs_note"],
            "demand_signal": d, "risks": t["risks"], "first_steps": t["first_steps"], "score": score,
            "assumptions": [f"{t['clients_per_month'][0]}-{t['clients_per_month'][1]} client(s) per month once established.",
                            "Revenue is before tax and expenses; early months are usually slower."],
        })
    out.sort(key=lambda i: -i["score"])
    return out


def plan_for(opp: dict[str, Any], evaluation: dict[str, Any]) -> list[dict[str, Any]]:
    """Practical execution steps; each can become a task."""
    if opp["kind"] == "idea":
        steps = [{"title": s, "days": 7 * (i + 1)} for i, s in enumerate(opp.get("first_steps", []))]
        return steps or [{"title": "Define the offer and price", "days": 3}]
    steps = [
        {"title": f"Read the full brief for '{opp['title'][:60]}' and list unclear requirements", "days": 0},
        {"title": "Check the client's history/reviews and payment verification", "days": 0},
        {"title": "Write a tailored proposal with a fixed scope and milestones", "days": 1},
    ]
    if evaluation.get("skills_missing"):
        steps.append({"title": "Prototype the unfamiliar part first: " + ", ".join(evaluation["skills_missing"][:2]), "days": 2})
    steps.append({"title": "If hired: confirm scope and milestones in writing before starting", "days": 3})
    return steps
