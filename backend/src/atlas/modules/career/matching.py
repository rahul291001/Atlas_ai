"""Deterministic job suitability scoring.

Score (0-100) = skills 45 + role fit 20 + experience 15 + location/arrangement 10 + salary 10,
then capped by hard blockers (e.g. citizenship/clearance when the user is on a visa).
Every point is explained. The LLM never sets the score.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from atlas.modules.career import skills as tax

_MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

SECURITY_TITLE = re.compile(r"secur|cyber|\bsoc\b|\bgrc\b|\biam\b|identity|threat|incident|vulnerab|risk|compliance|"
                            r"penetration|pen ?test|forensic|defen[cs]e|detection|blue team|red team|appsec|devsecops", re.I)
ENTRY_TITLE = re.compile(r"graduate|\bgrad\b|junior|\bjnr\b|entry|associate|trainee|\bintern|apprentice|cadet|"
                         r"level ?1|\bl1\b|tier ?1|early career", re.I)
SENIOR_TITLE = re.compile(r"senior|\bsr\.?\b|\blead\b|principal|manager|head of|director|architect|\bstaff\b|chief|"
                          r"level ?3|\bl3\b|tier ?3|specialist lead", re.I)
# "Associate" means junior in "Associate Analyst" but not in these:
ACADEMIC_OR_EXEC = re.compile(r"professor|lecturer|research fellow|postdoc|associate (director|partner|principal|vice)|"
                              r"\bvp\b|vice president|\bcis?o\b", re.I)
OFF_TRACK_TITLE = re.compile(r"business analyst|project manager|program(me)? manager|sales|account (manager|executive)|"
                             r"recruit|marketing|customer success|bid manager|administrative|receptionist", re.I)
TECH_TITLE = re.compile(r"analyst|engineer|developer|consultant|administrator|specialist|officer|technician|support", re.I)

BLOCKERS = [
    (re.compile(r"\b(baseline|nv1|nv2|negative vetting|pv)\b(?:[\w\s-]{0,30})?(clearance|vetting|security)|"
                r"(security|agsva) clearance|clearance (is )?(required|essential)|hold (an? )?(current )?(australian )?"
                r"(government )?security clearance|ability to (obtain|gain) (and maintain )?(an? )?(australian )?(government )?"
                r"(security )?clearance|eligible (to|for) (obtain|hold) (an? )?(security )?clearance", re.I),
     "Requires an Australian government security clearance (normally citizens only)."),
    (re.compile(r"australian citizen(ship)?(?! or)|must be an? (australian )?citizen|citizenship (is )?required|"
                r"citizens? only", re.I),
     "Requires Australian citizenship."),
    (re.compile(r"permanent resident|\bpr\b (?:is )?required|citizen or permanent|\bpr holders?\b", re.I),
     "Requires citizenship or permanent residency."),
]
GROWTH = re.compile(r"graduate program|training|mentor(ing|ship)?|career (growth|development|progression)|"
                    r"certification (support|sponsorship)|study support|learning (and|&) development|rotation", re.I)
YEARS_REQ = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|to|–)?\s*(?:\d{1,2}\s*)?(?:\+\s*)?(?:years?|yrs?)(?:'|’)?\s+"
                       r"(?:of\s+)?(?:\w+\s+){0,4}?(?:experience|exp\b|in )", re.I)


@dataclass
class Profile:
    target_roles: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=lambda: ["melbourne", "victoria", "vic"])
    preferred_arrangement: str = "hybrid"
    accepted_arrangements: tuple[str, ...] = ("hybrid", "onsite", "remote")
    min_salary: float | None = None
    growth_exception: bool = True
    on_visa: bool = False
    years_experience: float = 0.0
    skills: list[str] = field(default_factory=list)


def years_from_experience(entries: list[dict[str, Any]], today: date) -> float:
    """Total months across roles (overlaps merged) -> years."""
    spans: list[tuple[date, date]] = []
    for e in entries:
        m = re.match(r"(?:(\w{3})\w*\.?\s+)?(\d{4})\s*[–—-]\s*(?:(\w{3})\w*\.?\s+)?(\d{4}|present|current|now)",
                     e.get("dates", ""), re.I)
        if not m:
            continue
        s = date(int(m.group(2)), _MON.get((m.group(1) or "jan").lower(), 1), 1)
        if m.group(4).lower() in ("present", "current", "now"):
            end = today
        else:
            end = date(int(m.group(4)), _MON.get((m.group(3) or "dec").lower(), 12), 28)
        if end > s:
            spans.append((s, end))
    spans.sort()
    merged: list[list[date]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    months = sum((e.year - s.year) * 12 + e.month - s.month for s, e in merged)
    return round(months / 12, 1)


def detect_arrangement(text: str, location: str = "") -> str:
    t = f"{text} {location}".lower()
    if re.search(r"\bhybrid\b|(\d|two|three) days? (in|from) (the )?office|flexible work(ing)? arrangements?", t):
        return "hybrid"
    if re.search(r"\bfully remote\b|\b100% remote\b|\bremote[- ]first\b|work from home|\bwfh\b|\bremote\b", t):
        return "remote"
    if re.search(r"\bon[- ]?site\b|\bin[- ]office\b|office[- ]based", t):
        return "onsite"
    return "unknown"


def required_years(text: str) -> int | None:
    vals = [int(m.group(1)) for m in YEARS_REQ.finditer(text or "") if 0 < int(m.group(1)) <= 20]
    return min(vals) if vals else None


def score(job: dict[str, Any], profile: Profile) -> dict[str, Any]:
    text = f"{job.get('title', '')}\n{job.get('description', '')}"
    title = job.get("title", "")
    job_skills = tax.extract(text)
    strong = [s for s in job_skills if s not in tax.LOW_SIGNAL]
    mine = set(profile.skills)
    matching = [s for s in job_skills if s in mine]
    missing = [s for s in strong if s not in mine]
    breakdown: dict[str, dict[str, Any]] = {}
    concerns: list[str] = []
    positives: list[str] = []

    # 1. Skills (45)
    if strong:
        hits = len([s for s in strong if s in mine])
        ratio = hits / len(strong)
        # Few named skills = weak evidence: blend toward neutral until the ad names ~5 skills.
        confidence = min(1.0, len(strong) / 5)
        pts = round(45 * (min(1.0, ratio * 1.15) * confidence + 0.5 * (1 - confidence)), 1)
        breakdown["skills"] = {"points": pts, "max": 45, "detail": f"You match {hits} of {len(strong)} key skills in the ad"
                               + ("." if confidence == 1 else " (few skills listed, so this is weighted toward neutral).")}
    else:
        pts = 22.5
        breakdown["skills"] = {"points": pts, "max": 45, "detail": "The ad names few specific skills; scored neutrally."}

    # 2. Role fit (20)
    role_pts = 0.0
    is_security = bool(SECURITY_TITLE.search(title))
    academic_or_exec = bool(ACADEMIC_OR_EXEC.search(title))
    is_entry = bool(ENTRY_TITLE.search(title)) and not academic_or_exec
    is_senior = academic_or_exec or (bool(SENIOR_TITLE.search(title)) and not is_entry)
    target_hit = any(_overlap(title, r) for r in profile.target_roles)
    off_track = bool(OFF_TRACK_TITLE.search(title))
    if is_security and not off_track:
        role_pts += 10
    elif is_security:
        role_pts += 4
        concerns.append("Security-adjacent but not a technical security role.")
    elif TECH_TITLE.search(title) and SECURITY_TITLE.search(job.get("description", "")[:1500]):
        role_pts += 3
    else:
        concerns.append("Not a security role.")
    if target_hit and not off_track:
        role_pts += 4
    if is_entry:
        role_pts += 6
        positives.append("Entry-level / graduate role")
    elif not is_senior and (is_security or target_hit):
        role_pts += 3
    if is_senior:
        role_pts = max(0.0, role_pts - 8)
        concerns.append("Senior-level title; likely expects more experience than you have.")
    role_pts = min(20.0, role_pts)
    breakdown["role"] = {"points": role_pts, "max": 20, "detail": ("Security role" if is_security else "Not a security-titled role")
                         + (", entry level" if is_entry else ", senior level" if is_senior else "")}

    # 3. Experience (15)
    req = required_years(job.get("description", ""))
    have = profile.years_experience
    if req is None:
        exp_pts = 11.0 if not is_senior else 5.0
        exp_detail = "No explicit years of experience stated."
    elif req <= have + 0.5:
        exp_pts, exp_detail = 15.0, f"Asks for {req}+ years; you have about {have:g}."
    elif req <= have + 1.5:
        exp_pts, exp_detail = 9.0, f"Asks for {req}+ years; you have about {have:g} (slightly under)."
    elif req <= have + 3:
        exp_pts, exp_detail = 4.0, f"Asks for {req}+ years; you have about {have:g}."
        concerns.append(f"Asks for {req}+ years of experience (you have ~{have:g}).")
    else:
        exp_pts, exp_detail = 0.0, f"Asks for {req}+ years; well above your ~{have:g}."
        concerns.append(f"Asks for {req}+ years of experience (you have ~{have:g}).")
    breakdown["experience"] = {"points": exp_pts, "max": 15, "detail": exp_detail}

    # 4. Location & arrangement (10)
    arrangement = job.get("work_arrangement") or detect_arrangement(job.get("description", ""), job.get("location", ""))
    loc = (job.get("location") or "").lower()
    local = any(l in loc for l in profile.locations) or any(l in job.get("description", "").lower()[:600] for l in profile.locations[:1])
    if arrangement == "remote":
        loc_pts = 9.0 if ("australia" in loc or local or not loc or "anywhere" in loc or "apac" in loc) else 4.0
    elif local:
        loc_pts = 10.0 if arrangement == profile.preferred_arrangement else 8.0
    elif loc:
        loc_pts = 2.0
        concerns.append(f"Located in {job.get('location')} - not Melbourne.")
    else:
        loc_pts = 5.0
    if arrangement not in profile.accepted_arrangements and arrangement != "unknown":
        loc_pts = min(loc_pts, 3.0)
    breakdown["location"] = {"points": loc_pts, "max": 10, "detail": f"{job.get('location') or 'Location not stated'} · {arrangement}"}

    # 5. Salary (10)
    smin, smax = job.get("salary_min"), job.get("salary_max")
    top = smax or smin
    growth = bool(GROWTH.search(job.get("description", ""))) or is_entry
    if top is None:
        sal_pts, sal_detail = 6.0, "Salary not stated."
    elif profile.min_salary is None or top >= profile.min_salary:
        sal_pts, sal_detail = 10.0, f"Pays up to ${top:,.0f}" + (f" (meets your ${profile.min_salary:,.0f} minimum)" if profile.min_salary else "")
    else:
        gap = profile.min_salary - top
        sal_pts = 5.0 if (growth and profile.growth_exception and gap <= 20000) else 2.0
        sal_detail = f"Up to ${top:,.0f}, below your ${profile.min_salary:,.0f} minimum"
        if growth and profile.growth_exception:
            sal_detail += " - but offers career growth"
            positives.append("Below your salary minimum but offers growth (training/graduate pathway)")
        else:
            concerns.append(f"Salary (up to ${top:,.0f}) is below your ${profile.min_salary:,.0f} minimum.")
    breakdown["salary"] = {"points": sal_pts, "max": 10, "detail": sal_detail}

    total = sum(b["points"] for b in breakdown.values())

    # Hard blockers
    blocked = False
    for rx, msg in BLOCKERS:
        if rx.search(job.get("description", "")) or rx.search(title):
            if profile.on_visa:
                concerns.insert(0, msg + " Your current visa likely makes you ineligible.")
                blocked = True
            else:
                concerns.insert(0, msg)
            break
    if blocked:
        total = min(total, 30.0)
    if not is_security and not target_hit:
        total = min(total, 55.0)
    if is_senior and profile.years_experience < 5:
        total = min(total, 45.0)  # seniority gap outweighs skill overlap
    if job.get("description_is_snippet"):
        total = min(total, 85.0)  # never call a summary-only ad a near-perfect match
        concerns.append("Scored from a short summary - import the full ad for a more accurate match.")
    missing_core = missing[:6]
    if missing_core:
        concerns.append("Missing: " + ", ".join(missing_core) + ".")
    total = round(max(0.0, min(100.0, total)), 1)

    if blocked:
        action = "Skip - eligibility requirement you don't currently meet."
    elif total >= 75:
        action = "Strong match - tailor your resume and apply."
    elif total >= 60:
        action = "Good match - tailor your resume, address " + (", ".join(missing_core[:2]) if missing_core else "the gaps") + " in the cover letter, and apply."
    elif total >= 45:
        action = "Possible stretch - apply if the role interests you; emphasise transferable skills."
    else:
        action = "Low match - save for reference or skip."

    explanation = (f"Scored {total:.0f}/100. " + " ".join(f"{k.title()}: {v['detail']}" for k, v in breakdown.items())
                   + (" Strengths: " + "; ".join(positives) + "." if positives else ""))
    return {
        "score": total, "breakdown": breakdown, "required_skills": job_skills, "matching_skills": matching,
        "missing_skills": missing, "concerns": concerns, "explanation": explanation, "next_action": action,
        "work_arrangement": arrangement, "blocked": blocked,
    }


def _overlap(title: str, role: str) -> bool:
    tw = set(re.findall(r"[a-z]+", title.lower()))
    rw = {w for w in re.findall(r"[a-z]+", role.lower()) if w not in {"junior", "graduate", "entry", "level", "the", "and"}}
    return bool(rw) and len(tw & rw) / len(rw) >= 0.5
