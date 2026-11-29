"""Monthly category budgets with alerts and 'check in with me' limits."""

from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.api.deps import SessionDep, user_audit
from atlas.core.clock import today
from atlas.models import Budget, Transaction
from atlas.modules.finance.api import router
from atlas.modules.finance.categorise import CATEGORIES, INCOME_CATEGORIES, NON_SPEND
from atlas.services.briefing import Section, register_section
from atlas.services.memory import get_value, remember
from atlas.services.notify import notify


def _month_bounds(d: date) -> tuple[date, date]:
    start = d.replace(day=1)
    end = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return start, end


def reference_month(session: Session) -> tuple[date, bool]:
    """The current month if it has data, else the latest month that does (statements lag)."""
    t = today()
    start, end = _month_bounds(t)
    if session.scalar(select(Transaction.id).where(Transaction.date >= start, Transaction.date < end)):
        return t, True
    latest = session.scalar(select(Transaction.date).order_by(Transaction.date.desc()))
    return (latest or t), False


def status(session: Session) -> dict[str, Any]:
    ref, is_current = reference_month(session)
    start, end = _month_bounds(ref)
    spent: dict[str, float] = {}
    for t in session.scalars(select(Transaction).where(Transaction.date >= start, Transaction.date < end,
                                                       Transaction.is_transfer.is_(False))):
        if t.category in INCOME_CATEGORIES or t.category in NON_SPEND:
            continue
        spent[t.category] = spent.get(t.category, 0.0) - t.amount_cents / 100
    days_in = calendar.monthrange(ref.year, ref.month)[1]
    last_data = session.scalar(select(Transaction.date).where(Transaction.date >= start, Transaction.date < end)
                               .order_by(Transaction.date.desc()))
    elapsed = (today().day if is_current else (last_data.day if last_data else days_in))
    items = []
    for b in session.scalars(select(Budget).order_by(Budget.category)):
        s = round(max(0.0, spent.get(b.category, 0.0)), 2)
        projected = round(s / max(1, elapsed) * days_in, 2) if elapsed < days_in else s
        pct = s / b.monthly_limit if b.monthly_limit else 0
        items.append({"id": b.id, "category": b.category, "limit": b.monthly_limit, "spent": s, "remaining": round(b.monthly_limit - s, 2),
                      "pct": round(pct, 3), "projected": projected, "hard_limit": b.hard_limit,
                      "state": "over" if pct >= 1 else "warning" if pct >= 0.8 or projected > b.monthly_limit else "ok"})
    return {"month": ref.strftime("%B %Y"), "is_current_month": is_current, "days_elapsed": elapsed, "days_in_month": days_in,
            "budgets": items, "total_limit": round(sum(i["limit"] for i in items), 2),
            "total_spent": round(sum(i["spent"] for i in items), 2)}


def check_alerts(session: Session) -> list[dict[str, Any]]:
    """Notify once per budget per month per threshold."""
    st = status(session)
    fired = []
    for b in st["budgets"]:
        level = "over" if b["pct"] >= 1 else "warning" if b["pct"] >= 0.8 else None
        if not level:
            continue
        key = re.sub(r"[^a-z0-9]+", "_", f"budget_alert_{b['category']}_{st['month']}_{level}".lower())
        if get_value(session, "context", key):
            continue
        remember(session, kind="context", key=key, value="sent", ttl_hours=24 * 40)
        if b["hard_limit"] and level == "over":
            title = f"Check-in: {b['category']} limit crossed"
            body = (f"You've spent ${b['spent']:,.0f} of your ${b['limit']:,.0f} {b['category'].lower()} limit for {st['month']}. "
                    "You asked me to check in when this happens - want to pause for the rest of the month?")
            kind = "checkin"
        else:
            title = f"{b['category']} budget {'exceeded' if level == 'over' else 'at ' + format(b['pct'], '.0%')}"
            body = f"${b['spent']:,.0f} of ${b['limit']:,.0f} spent in {st['month']}."
            kind = "budget"
        notify(session, kind, title, body, link="/finance")
        fired.append({"category": b["category"], "level": level})
    return fired


def suggestions(session: Session) -> list[dict[str, Any]]:
    """Suggested limits: the average of complete months, rounded up to the nearest $10."""
    from atlas.modules.finance import analytics

    s = analytics.summary(session)
    if s.get("empty"):
        return []
    n = max(1, s["averages"]["months"])
    full = [m for m in s["series"] if m.get("complete")] or s["series"]
    out = []
    for c in s["categories"][:10]:
        avg = sum(m["categories"].get(c["category"], 0) for m in full) / max(1, len(full)) if full else c["amount"] / n
        if avg >= 20:
            out.append({"category": c["category"], "average": round(avg, 2), "suggested": float(int(avg / 10 + 1) * 10)})
    return out


# ------------------------------------------------------------------ api (on the finance router)

class BudgetBody(BaseModel):
    category: str
    monthly_limit: float = Field(gt=0, le=1_000_000)
    hard_limit: bool = False


@router.get("/budgets")
def get_budgets(session: Session = SessionDep):
    return {**status(session), "suggestions": suggestions(session)}


@router.put("/budgets")
def put_budget(body: BudgetBody, session: Session = SessionDep):
    if body.category not in CATEGORIES:
        raise HTTPException(400, "unknown category")
    b = session.scalar(select(Budget).where(Budget.category == body.category))
    if b:
        b.monthly_limit, b.hard_limit = body.monthly_limit, body.hard_limit
    else:
        session.add(Budget(category=body.category, monthly_limit=body.monthly_limit, hard_limit=body.hard_limit))
    session.commit()
    user_audit(session, "set_budget", "amber", f"{body.category}: ${body.monthly_limit:,.0f}/month" + (" (check-in)" if body.hard_limit else ""))
    check_alerts(session)
    return status(session)


@router.delete("/budgets/{bid}", status_code=204)
def delete_budget(bid: int, session: Session = SessionDep):
    b = session.get(Budget, bid)
    if not b:
        raise HTTPException(404, "budget not found")
    session.delete(b)
    session.commit()


@register_section(42)
def _budget_section(session: Session) -> Section | None:
    st = status(session)
    if not st["budgets"]:
        return None
    hot = [b for b in st["budgets"] if b["state"] != "ok"]
    head = (", ".join(f"{b['category']} {b['pct']:.0%} used" for b in hot[:2]) + f" ({st['month']})") if hot else None
    return Section("budgets", "Budgets", st["budgets"], headline=head)
