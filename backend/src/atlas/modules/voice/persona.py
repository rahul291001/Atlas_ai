"""ATLAS's spoken persona and the mission briefing.

The briefing is assembled from verified data (deterministic). The local model
may rephrase it into a natural spoken script, but the rewrite is rejected if it
introduces any figure that isn't in the facts.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from atlas import llm
from atlas.core.clock import now_local, today
from atlas.services import memory as mem
from atlas.services.briefing import build_briefing, build_plan

PERSONA = (
    "You are ATLAS, a calm, precise, quietly witty British AI chief of staff - think a loyal butler-engineer. "
    "You speak to {name} directly, in short natural sentences meant to be heard, not read: no lists, no markdown, "
    "no emojis, no headings. Lead with what matters most. Never invent facts or numbers: use only those given. "
    "Keep it under {words} words."
)


def user_name(session: Session) -> str:
    return mem.get_value(session, "profile", "name") or "sir"


def mission(session: Session) -> dict[str, Any]:
    """Everything for the morning mission screen, from real data only."""
    b = build_briefing(session)
    sections = {s["key"]: s for s in b["sections"]}
    plan = build_plan(session, today())
    facts: list[str] = []

    cal = sections.get("calendar")
    events = cal["items"] if cal and cal["status"] == "ok" else []
    if events:
        first = events[0]
        facts.append(f"{len(events)} calendar event(s) today; first: {first.get('title')} at {first.get('start_time') or 'all day'}.")
    elif cal and cal["status"] == "ok":
        facts.append("No calendar events today.")

    email = sections.get("email")
    emails = email["items"] if email and email["status"] == "ok" else []
    if emails:
        top = emails[0]
        facts.append(f"{len(emails)} important email(s); most important: '{top.get('subject')}' from {top.get('from_name')}.")

    if plan["overdue"]:
        facts.append(f"{len(plan['overdue'])} overdue task(s), starting with '{plan['overdue'][0]['title']}'.")
    priorities = [f["title"] for f in plan["flexible"][:3]] or [f["title"] for f in plan["fixed"][:3]]
    if priorities:
        facts.append("Top priorities: " + "; ".join(priorities) + ".")

    career = sections.get("career")
    jobs = career["items"] if career and career["status"] == "ok" else []
    if jobs:
        facts.append(f"{len(jobs)} job match(es); best: {jobs[0]['title']} at {jobs[0]['company']} scoring {round(jobs[0]['score'])}.")

    finance = sections.get("finance")
    fin_items = finance["items"] if finance and finance["status"] == "ok" else []
    if fin_items and "spending" in fin_items[0]:
        f = fin_items[0]
        facts.append(f"Spending in {f['month']}: ${f['spending']:,.0f}.")
    bills = [i["bill"] for i in fin_items if "bill" in i]
    if bills:
        b0 = bills[0]
        from datetime import date as _date

        facts.append(f"Next bill: {b0['merchant']} about ${b0['amount']:,.0f} on {_date.fromisoformat(b0['date']):%A %d %B}.")

    for key in ("budgets", "goals", "habits", "venture", "approvals"):
        s = sections.get(key)
        if s and s.get("headline"):
            facts.append(s["headline"] + ".")

    hour = now_local().hour
    part = "morning" if 5 <= hour < 12 else "afternoon" if hour < 17 else "evening"
    return {"greeting": b["greeting"], "part_of_day": part, "date": b["date"], "facts": facts, "events": events,
            "emails": emails[:3], "priorities": priorities, "jobs": jobs[:3], "bills": bills[:3],
            "overdue": plan["overdue"][:3], "sections": b["sections"], "headline": b["headline"]}


def deterministic_script(name: str, m: dict[str, Any]) -> str:
    lines = [f"Good {m['part_of_day']}, {name}."]
    if m["facts"]:
        lines += m["facts"]
    else:
        lines.append("All quiet. Nothing needs your attention right now.")
    lines.append("I'll keep watch and let you know if anything changes.")
    return " ".join(lines)


def spoken_script(session: Session, m: dict[str, Any] | None = None, words: int = 110) -> dict[str, Any]:
    """A natural spoken briefing. Falls back to the deterministic script if the model adds unsupported figures."""
    m = m or mission(session)
    name = user_name(session)
    base = deterministic_script(name, m)
    if not llm.llm_ready():
        return {"text": base, "method": "deterministic"}
    try:
        text = llm.complete_text(
            PERSONA.format(name=name, words=words),
            f"Turn these verified facts into a spoken briefing for this {m['part_of_day']}. Start with a greeting "
            f"using the name {name}. End with one short, useful suggestion.\n\nFACTS:\n" + "\n".join(f"- {f}" for f in m["facts"]),
            max_tokens=400, temperature=0.5)
    except llm.LLMError:
        return {"text": base, "method": "deterministic"}
    from atlas.orchestrator.engine import ungrounded_numbers
    from atlas.tools.base import Outcome, ToolResult

    fake = [(Outcome("executed", "facts", "green", base, ToolResult(True, base, data=m["facts"])), "")]
    if ungrounded_numbers(text, fake) or len(text) < 40:
        return {"text": base, "method": "deterministic"}
    return {"text": text.strip(), "method": "llm"}


def short_reply(session: Session, reply: str) -> str:
    """Spoken version of an assistant reply: the first few sentences, cleanly phrased."""
    from atlas.modules.voice.engine import speakable

    t = speakable(reply, limit=600)
    return t


def evening_window() -> tuple[str, str]:
    t = today()
    return (t - timedelta(days=7)).isoformat(), t.isoformat()
