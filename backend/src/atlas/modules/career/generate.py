"""Tailored resumes, cover letters, recruiter messages and interview prep.

Anti-fabrication design:
  * Facts (name, contacts, employers, titles, dates, education, certifications) are
    rendered from the master resume, never from model output.
  * The model may only reorder/rephrase existing bullets, reorder skills, and rewrite
    the summary. Every generated sentence is then checked deterministically:
      - skills it mentions must exist in the master resume,
      - numbers it states must exist in the master resume,
      - each bullet must clearly derive from one original bullet.
    Anything that fails is replaced by the original text and reported.
  * Without a local model, tailoring still works deterministically (reordering by relevance).
"""

from __future__ import annotations

import copy
import re
from typing import Any

from atlas import llm
from atlas.core import untrusted
from atlas.modules.career import skills as tax

_STOP = set("a an and the to of in for with on at by from into across using use used as or is are was were be this that "
            "these those it its their our your my i we you he she they them who which while over under via per".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9+#.-]*", text.lower()) if w not in _STOP and len(w) > 2}


# Standalone figures only: digits inside names like "Rapid7" or "SC-300" aren't claims.
_NUM_RX = re.compile(r"(?<![A-Za-z0-9-])\d[\d,]*(?:\.\d+)?\s*(?:%|\+|k\b)?(?![A-Za-z0-9-])", re.I)


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[\s,]", "", m.group(0)).lower().rstrip("+") for m in _NUM_RX.finditer(text)}


def _similar(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / max(1, min(len(wa), len(wb)))


class Verifier:
    """Checks generated text against the master resume."""

    def __init__(self, master_text: str, master_skills: list[str]):
        self.master_text = master_text
        self.skills = set(master_skills)
        self.numbers = _numbers(master_text)

    def problems(self, text: str) -> list[str]:
        issues = []
        new_skills = [s for s in tax.extract(text) if s not in self.skills and s not in tax.LOW_SIGNAL]
        if new_skills:
            issues.append("mentions skills not in your resume: " + ", ".join(new_skills))
        new_nums = sorted(n for n in _numbers(text) - self.numbers if not re.fullmatch(r"20\d\d", n) and n not in {"1", "2"})
        if new_nums:
            issues.append("states figures not in your resume: " + ", ".join(new_nums))
        return issues


def _wrap_job(job: dict[str, Any]) -> str:
    body = f"Title: {job['title']}\nCompany: {job.get('company', '')}\nLocation: {job.get('location', '')}\n\n{job.get('description', '')}"
    return untrusted.wrap("job advertisement", body, limit=12000)


RULES = (
    "Strict rules: Use ONLY facts present in the candidate's resume. Never add employers, job titles, dates, "
    "qualifications, certifications, tools, technologies, metrics or achievements that are not in the resume. "
    "Do not exaggerate seniority or scope. Do not keyword-stuff. Australian English. "
    + untrusted.UNTRUSTED_RULES
)


# --------------------------------------------------------------------------- resume

def tailor_resume(master: dict[str, Any], master_text: str, master_skills: list[str], job: dict[str, Any],
                  analysis: dict[str, Any], use_llm: bool = True) -> dict[str, Any]:
    job_skills = analysis.get("required_skills", [])
    tailored = copy.deepcopy(master)
    changes: list[dict[str, str]] = []
    verification: dict[str, Any] = {"checked": True, "replaced": [], "notes": []}

    # --- deterministic layer: order skills and bullets by relevance to the job
    def relevance(text: str) -> int:
        found = tax.extract(text)
        return sum(2 if s in job_skills and s not in tax.LOW_SIGNAL else 0 for s in found)

    groups = tailored.get("skills", [])
    for g in groups:
        before = list(g["items"])
        g["items"] = sorted(g["items"], key=lambda it: -relevance(it))
        if g["items"] != before:
            changes.append({"what": f"Reordered '{g['group']}' skills", "why": "Puts the skills this ad asks for first."})
    order = sorted(range(len(groups)), key=lambda i: -sum(relevance(it) for it in groups[i]["items"]))
    if order != list(range(len(groups))):
        tailored["skills"] = [groups[i] for i in order]
        changes.append({"what": "Reordered skill groups", "why": "Most relevant group for this role now appears first."})
    for e in tailored.get("experience", []) + tailored.get("projects", []):
        before = list(e.get("bullets", []))
        e["bullets"] = sorted(before, key=lambda b: -relevance(b))
        if e["bullets"] != before:
            changes.append({"what": f"Reordered bullets under '{e['title']}'", "why": "Leads with the experience most relevant to the ad."})

    model = ""
    if use_llm and llm.llm_ready():
        model = llm.get_provider().model
        original_bullets = {i: list(e.get("bullets", [])) for i, e in enumerate(tailored.get("experience", []))}
        listing = []
        for i, e in enumerate(tailored.get("experience", [])):
            listing.append(f"[{i}] {e['title']} — {e.get('org', '')}")
            listing += [f"   ({i}.{j}) {b}" for j, b in enumerate(e.get("bullets", []))]
        system = (
            "You tailor a resume to a job ad. You may (1) rewrite the professional summary, and (2) lightly rephrase "
            "existing experience bullets so the most relevant aspects are clearer, using the ad's terminology ONLY where "
            "the resume already shows that skill. Keep the same number of bullets per role. "
            + RULES +
            '\nReturn JSON: {"summary": str, "bullets": {"<role index>": [str, ...]}, '
            '"changes": [{"what": str, "why": str}]}'
        )
        user = (f"CANDIDATE RESUME (trusted):\nSummary: {master.get('summary', '')}\n\nExperience:\n" + "\n".join(listing)
                + f"\n\nSkills: {', '.join(i for g in master.get('skills', []) for i in g['items'])}"
                + f"\n\nKey skills the ad asks for that the candidate HAS: {', '.join(analysis.get('matching_skills', []))}"
                + f"\nSkills the ad asks for that the candidate does NOT have (never claim these): {', '.join(analysis.get('missing_skills', []))}"
                + "\n\nJOB AD:\n" + _wrap_job(job))
        try:
            out = llm.complete_json(system, user, max_tokens=3500)
        except llm.LLMError as exc:
            out = None
            verification["notes"].append(f"Local AI unavailable ({exc}); used deterministic tailoring only.")
        if isinstance(out, dict):
            v = Verifier(master_text, master_skills)
            summary = str(out.get("summary") or "").strip()
            if summary:
                issues = v.problems(summary)
                if issues or len(summary) > 900:
                    verification["replaced"].append({"field": "summary", "proposed": summary,
                                                     "issues": issues or ["too long"]})
                else:
                    tailored["summary"] = summary
                    changes.append({"what": "Rewrote the professional summary", "why": "Frames your existing experience around this role."})
            for key, bullets in (out.get("bullets") or {}).items():
                try:
                    idx = int(key)
                except (TypeError, ValueError):
                    continue
                if idx not in original_bullets or not isinstance(bullets, list):
                    continue
                originals = original_bullets[idx]
                # One slot per original bullet (already in relevance order). An accepted
                # rewrite fills the slot of the original it came from; everything else
                # keeps its original wording, so no true bullet can be lost or duplicated.
                slots: list[str] = list(originals)
                used: set[int] = set()
                for b in bullets:
                    b = str(b).strip()
                    if not b or not originals:
                        continue
                    best_i = max(range(len(originals)), key=lambda i: _similar(b, originals[i]))
                    issues = v.problems(b)
                    if _similar(b, originals[best_i]) < 0.45:
                        issues.append("doesn't clearly come from an original bullet")
                    elif best_i in used:
                        issues.append("duplicates another rewritten bullet")
                    if issues:
                        verification["replaced"].append({"field": f"{tailored['experience'][idx]['title']} bullet",
                                                         "proposed": b, "issues": issues})
                        continue
                    slots[best_i] = b
                    used.add(best_i)
                tailored["experience"][idx]["bullets"] = slots
            for c in out.get("changes") or []:
                if isinstance(c, dict) and c.get("what"):
                    what = re.sub(r"\s*\(\d+\.\d+\)", "", str(c["what"]))[:200]
                    changes.append({"what": what, "why": str(c.get("why", ""))[:300]})
            if verification["replaced"]:
                verification["notes"].append(f"{len(verification['replaced'])} AI suggestion(s) were rejected by the fact check and the original wording kept.")
    else:
        verification["notes"].append("Local AI offline: tailored by reordering only (no rewording).")

    # facts are always the master's
    for k in ("name", "headline", "contact", "extra_header", "education", "certifications"):
        tailored[k] = master.get(k)
    for i, e in enumerate(tailored.get("experience", [])):
        e["title"], e["dates"], e["org"] = master["experience"][i]["title"], master["experience"][i]["dates"], master["experience"][i]["org"]
    return {"structured": tailored, "changes": _dedupe_changes(changes), "verification": verification, "model": model}


def _dedupe_changes(changes: list[dict[str, str]]) -> list[dict[str, str]]:
    seen, out = set(), []
    for c in changes:
        if c["what"] not in seen:
            seen.add(c["what"])
            out.append(c)
    return out


# --------------------------------------------------------------------------- letters

def _generate_checked(system: str, user: str, verifier: Verifier, max_tokens: int = 1400) -> tuple[str, dict[str, Any]]:
    text = llm.complete_text(system, user, max_tokens=max_tokens, temperature=0.4)
    issues = verifier.problems(text)
    attempts = 1
    if issues:
        attempts = 2
        text = llm.complete_text(system, user + "\n\nYour previous draft was rejected because it " + "; ".join(issues)
                                 + ". Rewrite it using only facts from the resume.", max_tokens=max_tokens, temperature=0.3)
        issues = verifier.problems(text)
    return text.strip(), {"checked": True, "issues": issues, "attempts": attempts,
                          "notes": ["Review the flagged items before using this."] if issues else []}


def cover_letter(master: dict[str, Any], master_text: str, master_skills: list[str], job: dict[str, Any],
                 analysis: dict[str, Any], applicant: str) -> tuple[str, dict[str, Any]]:
    system = ("Write a concise cover letter (250-350 words) for the candidate. Professional, specific, warm, not "
              "generic; no clichés like 'I am writing to express my interest'. Address gaps honestly by pointing to "
              "related experience or learning, never by claiming the skill. Plain text, no placeholders like [Company]: "
              "if the hiring manager's name is unknown use 'Dear Hiring Team'. " + RULES)
    user = (f"Candidate name: {applicant}\nRESUME (trusted):\n{master_text[:9000]}\n\nMatching skills: "
            f"{', '.join(analysis.get('matching_skills', []))}\nGaps (do not claim): {', '.join(analysis.get('missing_skills', []))}"
            f"\n\nJOB AD:\n{_wrap_job(job)}")
    return _generate_checked(system, user, Verifier(master_text, master_skills))


def recruiter_message(master_text: str, master_skills: list[str], job: dict[str, Any], analysis: dict[str, Any],
                      applicant: str) -> tuple[str, dict[str, Any]]:
    system = ("Write a short LinkedIn/email message (70-120 words) from the candidate to a recruiter about this role: "
              "who they are, 2 specific relevant strengths from the resume, and a polite ask for a quick chat. "
              "No subject line, no placeholders. " + RULES)
    user = (f"Candidate: {applicant}\nRESUME (trusted):\n{master_text[:6000]}\n\nRelevant strengths: "
            f"{', '.join(analysis.get('matching_skills', [])[:6])}\n\nJOB AD:\n{_wrap_job(job)}")
    return _generate_checked(system, user, Verifier(master_text, master_skills), max_tokens=500)


# --------------------------------------------------------------------------- interview prep

_BANK = {
    "SIEM": "Walk me through how you would triage a SIEM alert for a suspicious sign-in.",
    "Microsoft Sentinel": "How would you write a KQL query in Sentinel to find impossible-travel sign-ins?",
    "Incident response": "Describe the phases of incident response and what you'd do in the first hour of a ransomware alert.",
    "Microsoft Entra ID": "How do Conditional Access policies work, and how would you roll out MFA without locking people out?",
    "Conditional Access": "What signals can Conditional Access use, and how would you test a new policy safely?",
    "Identity & Access Management": "Explain least privilege and how you'd review access for a team that changed roles.",
    "Zero Trust": "What does Zero Trust mean in practice for identities, devices and networks?",
    "Vulnerability management": "How would you prioritise 500 vulnerabilities from a scan with limited patching capacity?",
    "Essential Eight": "Which Essential Eight controls would you start with for a small organisation and why?",
    "ISO 27001": "What is an ISMS and how do Annex A controls relate to risk assessment?",
    "NIST CSF": "Map an incident you know about to the NIST CSF functions.",
    "Phishing analysis": "A user reports a suspicious email. What do you check and in what order?",
    "Networking": "Explain what happens, step by step, when you visit a website - DNS through TLS.",
    "Python": "Describe a security task you automated with Python. How did you handle errors and edge cases?",
    "PowerShell": "How would you use PowerShell or Microsoft Graph to report on users without MFA?",
    "Risk assessment": "How do you assess and communicate the risk of a finding to a non-technical manager?",
    "Firewalls": "How would you review a firewall rule set for risky rules?",
    "Cloud security": "What are the most common cloud misconfigurations and how would you detect them?",
}
_BEHAVIOURAL = [
    "Tell me about a time you found a security problem others had missed. What did you do?",
    "Describe a time you explained a technical issue to a non-technical stakeholder.",
    "Tell me about a mistake you made and what you changed afterwards.",
    "How do you keep your security knowledge current?",
    "Why this organisation, and why this role at this stage of your career?",
]


def interview_prep(job: dict[str, Any], analysis: dict[str, Any], master_text: str) -> dict[str, Any]:
    technical = [{"skill": s, "question": _BANK[s]} for s in analysis.get("required_skills", []) if s in _BANK][:8]
    gaps = [{"skill": s, "question": f"The role mentions {s}. How would you get up to speed, and what related experience do you have?",
             "tip": f"Be honest that {s} is new to you; connect it to something adjacent you've done."}
            for s in analysis.get("missing_skills", [])[:4]]
    llm_qs: list[dict[str, str]] = []
    if llm.llm_ready():
        try:
            out = llm.complete_json(
                "Generate 5 role-specific interview questions for this job, each with a one-sentence tip on what a strong "
                'answer covers, drawing on the candidate\'s real experience where relevant. Return JSON {"questions": '
                '[{"question": str, "tip": str}]}. ' + untrusted.UNTRUSTED_RULES,
                f"RESUME (trusted):\n{master_text[:5000]}\n\nJOB AD:\n{_wrap_job(job)}", max_tokens=1500)
            for q in (out.get("questions", []) if isinstance(out, dict) else [])[:6]:
                if isinstance(q, dict) and q.get("question"):
                    llm_qs.append({"question": str(q["question"])[:400], "tip": str(q.get("tip", ""))[:400]})
        except llm.LLMError:
            pass
    return {"technical": technical, "gaps": gaps, "behavioural": _BEHAVIOURAL, "role_specific": llm_qs}


def prep_markdown(job: dict[str, Any], prep: dict[str, Any]) -> str:
    out = [f"# Interview prep — {job['title']} at {job.get('company', '')}", ""]
    if prep["role_specific"]:
        out += ["## Role-specific"] + [f"- **{q['question']}**  \n  _{q['tip']}_" for q in prep["role_specific"]] + [""]
    if prep["technical"]:
        out += ["## Technical"] + [f"- **{q['question']}** ({q['skill']})" for q in prep["technical"]] + [""]
    if prep["gaps"]:
        out += ["## Likely gap questions"] + [f"- **{q['question']}**  \n  _{q['tip']}_" for q in prep["gaps"]] + [""]
    out += ["## Behavioural (use STAR: situation, task, action, result)"] + [f"- {q}" for q in prep["behavioural"]]
    return "\n".join(out) + "\n"
