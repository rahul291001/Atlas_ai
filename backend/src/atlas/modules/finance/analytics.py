"""Deterministic financial analytics. No LLM arithmetic anywhere in here.

Definitions (applied consistently everywhere):
  * Transfers between the user's own accounts are excluded from income and spending.
  * Income  = money in categorised Income/Salary.
  * Spending per category = money out minus money back (refunds, winnings) in that category.
  * Net cash flow = income - spending. Savings rate = net / income.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.core.clock import today
from atlas.models import Account, StatementImport, Transaction
from atlas.modules.finance.categorise import INCOME_CATEGORIES, NON_SPEND


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _label(m: str) -> str:
    y, mo = m.split("-")
    return date(int(y), int(mo), 1).strftime("%b %Y")


def load(session: Session, since: date | None = None) -> list[Transaction]:
    stmt = select(Transaction).order_by(Transaction.date, Transaction.id)
    if since:
        stmt = stmt.where(Transaction.date >= since)
    return list(session.scalars(stmt))


def coverage(session: Session) -> dict:
    """Which date ranges each account's statements cover (spending outside these is unknown)."""
    out = []
    for acc in session.scalars(select(Account)):
        imps = list(session.scalars(select(StatementImport).where(StatementImport.account_id == acc.id)
                                    .order_by(StatementImport.period_start)))
        if not imps:
            continue
        out.append({
            "account": f"{acc.name} ({acc.number_masked})", "kind": acc.kind,
            "from": min(i.period_start for i in imps if i.period_start).isoformat() if any(i.period_start for i in imps) else None,
            "to": max(i.period_end for i in imps if i.period_end).isoformat() if any(i.period_end for i in imps) else None,
            "latest_balance": (imps[-1].closing_cents or 0) / 100 if imps[-1].closing_cents is not None else None,
            "balance_as_of": imps[-1].period_end.isoformat() if imps[-1].period_end else None,
            "all_reconciled": all(i.reconciled for i in imps),
        })
    return {"accounts": out}


@dataclass
class MonthTotals:
    month: str
    income: int = 0
    spending: int = 0
    transfers_out: int = 0
    transfers_in: int = 0
    other_in: int = 0  # money in that is not income: refunds/winnings beyond spend, money from people

    @property
    def net(self) -> int:
        """Cash flow: everything in minus everything out, excluding own-account transfers."""
        return self.income + self.other_in - self.spending

    @property
    def earned_net(self) -> int:
        """Income minus spending - the basis for the savings rate."""
        return self.income - self.spending


def monthly(txns: list[Transaction]) -> tuple[list[MonthTotals], dict[str, dict[str, int]]]:
    months: dict[str, MonthTotals] = {}
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for t in txns:
        m = _month(t.date)
        mt = months.setdefault(m, MonthTotals(m))
        if t.is_transfer or t.category in NON_SPEND:
            if t.amount_cents < 0:
                mt.transfers_out += -t.amount_cents
            else:
                mt.transfers_in += t.amount_cents
            continue
        if t.category in INCOME_CATEGORIES:
            mt.income += t.amount_cents
            continue
        by_cat[m][t.category] += -t.amount_cents  # outflow positive, inflow reduces
    for m, cats in by_cat.items():
        spend = 0
        for c, v in cats.items():
            if v >= 0:
                spend += v
            else:
                # a category that brought in more than it cost this month (refunds, winnings,
                # money from people). Real cash in, but not income.
                months[m].other_in += -v
        months[m].spending = spend
    ordered = [months[k] for k in sorted(months)]
    return ordered, {m: dict(v) for m, v in by_cat.items()}


# ------------------------------------------------------------------ recurring

CADENCES = [("weekly", 7, 2), ("fortnightly", 14, 3), ("monthly", 30.4, 5), ("quarterly", 91, 10), ("yearly", 365, 20)]


def recurring(txns: list[Transaction]) -> list[dict]:
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.is_transfer or t.merchant in ("unknown",) or t.merchant.startswith("person "):
            continue
        groups[f"{t.merchant}|{'out' if t.amount_cents < 0 else 'in'}"].append(t)
    out = []
    for key, items in groups.items():
        merchant, direction = key.rsplit("|", 1)
        if len(items) < 2:
            continue
        # collapse same-day multiples (e.g. two tap-ons) into one occurrence per day
        by_day: dict[date, int] = defaultdict(int)
        for t in items:
            by_day[t.date] += abs(t.amount_cents)
        days = sorted(by_day)
        if len(days) < 2:
            continue
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        med_gap = statistics.median(gaps)
        cadence = next((name for name, d, tol in CADENCES if abs(med_gap - d) <= tol), None)
        if cadence is None:
            continue
        amounts = [by_day[d] for d in days]
        mean = statistics.mean(amounts)
        spread = (statistics.pstdev(amounts) / mean) if mean else 1
        regular = sum(1 for g in gaps if abs(g - med_gap) <= max(3, med_gap * 0.2)) / len(gaps)
        min_count = 3 if cadence in ("weekly", "fortnightly") else 2
        if len(days) < min_count or regular < 0.6 or spread > 0.35:
            continue
        sample = items[-1]
        expected = days[-1] + timedelta(days=round(med_gap))
        out.append({
            "merchant": sample.merchant_display, "merchant_key": merchant, "category": sample.category,
            "direction": direction, "cadence": cadence, "occurrences": len(days),
            "average": round(mean / 100, 2), "last_amount": by_day[days[-1]] / 100,
            "last_date": days[-1].isoformat(), "next_expected": expected.isoformat(),
            "subscription": direction == "out" and (sample.category == "Subscriptions" or (cadence in ("monthly", "yearly") and spread < 0.05)),
            "monthly_equivalent": round(mean / 100 * {"weekly": 4.345, "fortnightly": 2.1725, "monthly": 1, "quarterly": 1 / 3, "yearly": 1 / 12}[cadence], 2),
        })
    out.sort(key=lambda r: -r["monthly_equivalent"])
    return out


def subscriptions(txns: list[Transaction], rec: list[dict]) -> list[dict]:
    subs = [dict(r, confirmed=True) for r in rec if r["subscription"]]
    known = {r["merchant_key"] for r in subs}
    cutoff = (max((t.date for t in txns), default=today())) - timedelta(days=45)
    for t in reversed(txns):
        if t.category == "Subscriptions" and t.amount_cents < 0 and t.merchant not in known and t.date >= cutoff:
            known.add(t.merchant)
            subs.append({"merchant": t.merchant_display, "merchant_key": t.merchant, "category": t.category,
                         "cadence": "unconfirmed", "average": -t.amount_cents / 100, "last_amount": -t.amount_cents / 100,
                         "last_date": t.date.isoformat(), "next_expected": None, "confirmed": False,
                         "monthly_equivalent": -t.amount_cents / 100, "occurrences": 1, "direction": "out", "subscription": True})
    return subs


BILL_CATEGORIES = {"Rent & Housing", "Utilities", "Phone & Internet", "Subscriptions", "Health & Insurance", "Education",
                   "Buy Now Pay Later", "Fees & Charges"}


def upcoming_bills(rec: list[dict], days: int = 30, as_of: date | None = None) -> list[dict]:
    """Recurring commitments: bill-type categories, or anything paid monthly or less often."""
    start = as_of or today()
    end = start + timedelta(days=days)
    bills = []
    for r in rec:
        if r["direction"] != "out" or not r["next_expected"]:
            continue
        if r["category"] not in BILL_CATEGORIES and r["cadence"] in ("weekly", "fortnightly"):
            continue
        nxt = date.fromisoformat(r["next_expected"])
        step = {"weekly": 7, "fortnightly": 14, "monthly": 30, "quarterly": 91, "yearly": 365}[r["cadence"]]
        while nxt < start:
            nxt += timedelta(days=step)
        while nxt <= end:
            bills.append({"merchant": r["merchant"], "category": r["category"], "date": nxt.isoformat(),
                          "amount": r["average"], "cadence": r["cadence"]})
            nxt += timedelta(days=step)
    bills.sort(key=lambda b: b["date"])
    return bills


# ------------------------------------------------------------------ anomalies

def unusual(txns: list[Transaction], limit: int = 12) -> list[dict]:
    spend = [t for t in txns if t.amount_cents < 0 and not t.is_transfer]
    by_cat: dict[str, list[int]] = defaultdict(list)
    for t in spend:
        by_cat[t.category].append(-t.amount_cents)
    flagged = []
    for t in spend:
        vals = by_cat[t.category]
        amt = -t.amount_cents
        reason = None
        if len(vals) >= 6:
            med = statistics.median(vals)
            mad = statistics.median([abs(v - med) for v in vals]) or 1
            if amt > med + 6 * mad and amt > med * 3 and amt >= 5000:
                reason = f"{amt / med:.1f}× your typical {t.category.lower()} transaction (${med / 100:,.2f})"
        elif amt >= 50000:
            reason = "large one-off payment"
        if reason:
            flagged.append({**_brief(t), "reason": reason})
    flagged.sort(key=lambda f: f["amount"])
    return flagged[:limit]


def _brief(t: Transaction) -> dict:
    return {"id": t.id, "date": t.date.isoformat(), "merchant": t.merchant_display, "description": t.description,
            "amount": t.amount_cents / 100, "category": t.category}


# ------------------------------------------------------------------ summary / insights

def _full_months(months: list[MonthTotals], txns: list[Transaction]) -> list[MonthTotals]:
    """Exclude partial first/last months so averages aren't skewed."""
    if not txns:
        return []
    first, last = txns[0].date, txns[-1].date
    out = []
    for m in months:
        y, mo = map(int, m.month.split("-"))
        start = date(y, mo, 1)
        end = (date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1))
        if first <= start + timedelta(days=3) and last >= end - timedelta(days=3):
            out.append(m)
    return out


def _all_accounts_cover(session: Session, month: str) -> bool:
    """True if every imported account has statements spanning the whole month."""
    y, mo = map(int, month.split("-"))
    start = date(y, mo, 1)
    end = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
    for acc in session.scalars(select(Account)):
        spans = [(i.period_start, i.period_end) for i in session.scalars(
            select(StatementImport).where(StatementImport.account_id == acc.id)) if i.period_start and i.period_end]
        if spans and not any(s <= start + timedelta(days=3) and e >= end - timedelta(days=3) for s, e in spans):
            return False
    return True


def summary(session: Session, months_back: int = 12) -> dict:
    txns = load(session)
    if not txns:
        return {"empty": True}
    last = txns[-1].date
    months, by_cat = monthly(txns)
    months = months[-months_back:]
    keep = {m.month for m in months}
    rec = recurring(txns)
    subs = subscriptions(txns, rec)
    full = _full_months(months, txns) or months

    totals = {
        "income": sum(m.income for m in months) / 100,
        "spending": sum(m.spending for m in months) / 100,
        "other_in": sum(m.other_in for m in months) / 100,
        "net": sum(m.net for m in months) / 100,
        "transfers_out": sum(m.transfers_out for m in months) / 100,
        "transfers_in": sum(m.transfers_in for m in months) / 100,
    }
    earned = sum(m.earned_net for m in months) / 100
    totals["savings_rate"] = (earned / totals["income"]) if totals["income"] > 0 else None
    avg_income = statistics.mean(m.income for m in full) / 100 if full else 0
    avg_spend = statistics.mean(m.spending for m in full) / 100 if full else 0

    cat_totals: dict[str, int] = defaultdict(int)
    for m in keep:
        for c, v in by_cat.get(m, {}).items():
            cat_totals[c] += v
    categories = sorted(({"category": c, "amount": v / 100} for c, v in cat_totals.items() if v > 0),
                        key=lambda x: -x["amount"])
    spend_total = sum(c["amount"] for c in categories) or 1
    for c in categories:
        c["share"] = c["amount"] / spend_total

    full_keys = {m.month for m in full}
    series = []
    for m in months:
        cats = by_cat.get(m.month, {})
        series.append({"month": m.month, "label": _label(m.month), "income": m.income / 100, "spending": m.spending / 100,
                       "other_in": m.other_in / 100, "net": m.net / 100, "transfers_out": m.transfers_out / 100,
                       "complete": m.month in full_keys and _all_accounts_cover(session, m.month),
                       "categories": {c: v / 100 for c, v in cats.items() if v > 0}})

    # Month-over-month changes by category (latest full month vs previous)
    changes = []
    if len(full) >= 2:
        a, b = full[-2].month, full[-1].month
        for c in set(by_cat.get(a, {})) | set(by_cat.get(b, {})):
            va, vb = by_cat.get(a, {}).get(c, 0), by_cat.get(b, {}).get(c, 0)
            if abs(vb - va) >= 5000:
                changes.append({"category": c, "from": va / 100, "to": vb / 100, "change": (vb - va) / 100,
                                "from_month": _label(a), "to_month": _label(b)})
        changes.sort(key=lambda x: -abs(x["change"]))

    bills = upcoming_bills(rec, 30, as_of=max(today(), last))
    variable = avg_spend - sum(r["monthly_equivalent"] for r in rec if r["direction"] == "out")
    forecast = {
        "next_30_days_bills": round(sum(b["amount"] for b in bills), 2),
        "avg_monthly_spending": round(avg_spend, 2),
        "avg_monthly_income": round(avg_income, 2),
        "estimated_variable_spending": round(max(variable, 0), 2),
        "basis": f"average of {len(full)} complete month(s)",
    }
    return {
        "empty": False,
        "currency": "AUD",
        "range": {"from": txns[0].date.isoformat(), "to": last.isoformat()},
        "totals": totals,
        "averages": {"income": round(avg_income, 2), "spending": round(avg_spend, 2), "months": len(full)},
        "series": series,
        "categories": categories,
        "recurring": rec,
        "subscriptions": subs,
        "upcoming_bills": bills,
        "unusual": unusual([t for t in txns if _month(t.date) in keep]),
        "changes": changes[:8],
        "forecast": forecast,
        "coverage": coverage(session),
        "insights": insights(txns, months, by_cat, rec, subs, full),
        "uncategorised": sum(1 for t in txns if t.category == "Uncategorised"),
    }


def insights(txns, months, by_cat, rec, subs, full) -> list[dict]:
    """Practical, quantified recommendations. Each states the evidence it is based on."""
    out: list[dict] = []
    n = max(len(full), 1)
    full_keys = {m.month for m in full} or {m.month for m in months}

    def avg(cat: str) -> float:
        return sum(by_cat.get(m, {}).get(cat, 0) for m in full_keys) / n / 100

    gamble_out = sum(-t.amount_cents for t in txns if t.category == "Gambling" and t.amount_cents < 0) / 100
    gamble_in = sum(t.amount_cents for t in txns if t.category == "Gambling" and t.amount_cents > 0) / 100
    if gamble_out > 0:
        net = gamble_out - gamble_in
        out.append({
            "kind": "gambling", "severity": "high" if net > 500 else "medium",
            "title": f"Gambling: ${gamble_out:,.0f} deposited, ${gamble_in:,.0f} returned (net {'loss' if net > 0 else 'gain'} ${abs(net):,.0f})",
            "detail": "Across the imported statements. Deposit limits in the betting app, or BetStop (the free national "
                      "self-exclusion register, betstop.gov.au), make the spending easier to control. "
                      "Free confidential support: Gambling Help Online, 1800 858 858.",
            "monthly_saving": round(max(net, 0) / max(len(months), 1), 2),
        })
    dining = avg("Dining & Takeaway")
    if dining > 150:
        out.append({"kind": "dining", "severity": "medium",
                    "title": f"Dining & takeaway averages ${dining:,.0f}/month",
                    "detail": "Cutting this by a quarter (e.g. fewer delivery orders, cooking two more nights a week) "
                              f"would save about ${dining * 0.25:,.0f} a month.",
                    "monthly_saving": round(dining * 0.25, 2)})
    rideshare, transport = avg("Rideshare"), avg("Transport")
    if rideshare > 40:
        out.append({"kind": "rideshare", "severity": "low",
                    "title": f"Rideshare averages ${rideshare:,.0f}/month (public transport ${transport:,.0f})",
                    "detail": "Replacing half of the Uber trips with myki would save roughly "
                              f"${rideshare * 0.5:,.0f} a month.", "monthly_saving": round(rideshare * 0.5, 2)})
    fees = sum(-t.amount_cents for t in txns if t.category == "Fees & Charges" and t.amount_cents < 0) / 100
    fx = sum(-t.amount_cents for t in txns if "intnl transaction fee" in t.description.lower()) / 100
    if fx > 0:
        out.append({"kind": "fees", "severity": "low", "title": f"${fx:,.2f} in international transaction fees",
                    "detail": "Overseas merchants (often games and app stores) add a ~3.5% fee. A card with no "
                              "foreign-transaction fee avoids this.", "monthly_saving": round(fx / n, 2)})
    elif fees > 20:
        out.append({"kind": "fees", "severity": "low", "title": f"${fees:,.2f} in bank fees", "detail":
                    "Check which fees are avoidable (e.g. monthly fee waivers with a minimum deposit).",
                    "monthly_saving": round(fees / n, 2)})
    people_out = sum(-t.amount_cents for t in txns if t.category == "People" and t.amount_cents < 0) / 100
    people_in = sum(t.amount_cents for t in txns if t.category == "People" and t.amount_cents > 0) / 100
    if people_out + people_in > 500:
        out.append({"kind": "people", "severity": "low",
                    "title": f"${people_out:,.0f} paid to and ${people_in:,.0f} received from people",
                    "detail": "Person-to-person payments (shared bills, loans, repayments) are kept out of income. "
                              "Recategorise any that are really rent, bills or income so the numbers stay accurate.",
                    "monthly_saving": 0})
    bnpl = sum(-t.amount_cents for t in txns if t.category == "Buy Now Pay Later" and t.amount_cents < 0) / 100
    if bnpl > 0:
        out.append({"kind": "bnpl", "severity": "low", "title": f"${bnpl:,.0f} in Buy Now Pay Later repayments",
                    "detail": "BNPL repayments hide what the original purchases were. Paying directly makes spending visible "
                              "and avoids late fees.", "monthly_saving": 0})
    sub_total = sum(s["monthly_equivalent"] for s in subs)
    if subs:
        out.append({"kind": "subscriptions", "severity": "low",
                    "title": f"{len(subs)} subscription(s) ≈ ${sub_total:,.2f}/month",
                    "detail": "Review: " + ", ".join(s["merchant"] for s in subs[:6]) + ". Cancel any you haven't used in the last month.",
                    "monthly_saving": 0})
    inc = sum(m.income for m in full) / 100
    net = sum(m.earned_net for m in full) / 100
    if inc > 0:
        rate = net / inc
        if rate < 0.1:
            out.append({"kind": "savings_rate", "severity": "high" if rate < 0 else "medium",
                        "title": f"Savings rate {rate:.0%} over {n} complete month(s)",
                        "detail": "A common target is 20%. Moving a fixed amount to savings on payday, before spending, "
                                  "is the most reliable way to get there.", "monthly_saving": 0})
    else:
        out.append({"kind": "income_visibility", "severity": "low",
                    "title": "Little or no income appears in the imported accounts",
                    "detail": "If your pay goes into another account, import that account's statements so income, "
                              "savings rate and forecasts are accurate.", "monthly_saving": 0})
    order = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda i: (order[i["severity"]], -i["monthly_saving"]))
    return out


def month_report(session: Session, month: str) -> dict:
    """Deterministic monthly report for YYYY-MM."""
    txns = load(session)
    months, by_cat = monthly(txns)
    target = next((m for m in months if m.month == month), None)
    if target is None:
        return {"month": month, "available": False}
    idx = [m.month for m in months].index(month)
    prev = months[idx - 1] if idx > 0 else None
    in_month = [t for t in txns if _month(t.date) == month and not t.is_transfer]
    top = sorted((t for t in in_month if t.amount_cents < 0), key=lambda t: t.amount_cents)[:8]
    merchants: dict[str, int] = defaultdict(int)
    for t in in_month:
        if t.amount_cents < 0:
            merchants[t.merchant_display] += -t.amount_cents
    return {
        "month": month, "label": _label(month), "available": True,
        "income": target.income / 100, "other_in": target.other_in / 100, "spending": target.spending / 100,
        "net": target.net / 100,
        "savings_rate": (target.earned_net / target.income) if target.income > 0 else None,
        "previous": {"label": _label(prev.month), "income": prev.income / 100, "spending": prev.spending / 100,
                     "net": prev.net / 100} if prev else None,
        "categories": sorted(({"category": c, "amount": v / 100} for c, v in by_cat.get(month, {}).items() if v > 0),
                             key=lambda x: -x["amount"]),
        "top_transactions": [_brief(t) for t in top],
        "top_merchants": [{"merchant": k, "amount": v / 100} for k, v in sorted(merchants.items(), key=lambda kv: -kv[1])[:8]],
        "transaction_count": len(in_month),
    }
