"""Finance endpoints."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select

from atlas import llm
from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.models import Account, CategoryRule, StatementImport, Transaction
from atlas.modules.finance import analytics
from atlas.modules.finance.categorise import CATEGORIES
from atlas.modules.finance.service import (
    MAX_UPLOAD_BYTES, FinanceError, delete_import, import_file, import_to_dict, recategorise, txn_to_dict,
)

router = APIRouter(prefix="/api/finance", tags=["finance"])


@router.post("/import", status_code=201)
async def upload(file: UploadFile = File(...), session: Session = SessionDep, settings: Settings = SettingsDep):
    name = file.filename or "statement"
    if not name.lower().endswith((".pdf", ".csv")):
        raise HTTPException(400, "Upload a .pdf or .csv statement.")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        r = import_file(session, name, data, settings.date_order)
    except FinanceError as exc:
        user_audit(session, "import_statement", "green", f"Import failed: {name}", result="error")
        raise HTTPException(400, str(exc))
    user_audit(session, "import_statement", "green",
               f"Imported {r.added} transactions from {name} ({r.account}); {'reconciled' if r.reconciled else 'NOT reconciled'}",
               {"filename": name}, data_accessed=["statements"])
    from atlas.modules.finance.budgets import check_alerts

    check_alerts(session)
    return r.__dict__


@router.get("/imports")
def imports(session: Session = SessionDep):
    accounts = {a.id: a for a in session.scalars(select(Account))}
    return [import_to_dict(i, accounts.get(i.account_id))
            for i in session.scalars(select(StatementImport).order_by(StatementImport.period_end.desc()))]


@router.delete("/imports/{import_id}", status_code=204)
def remove_import(import_id: int, session: Session = SessionDep):
    imp = session.get(StatementImport, import_id)
    if not imp:
        raise HTTPException(404, "import not found")
    n = delete_import(session, imp)
    user_audit(session, "delete_import", "red", f"User removed import #{import_id} and its {n} transactions",
               data_accessed=["statements"])


@router.get("/summary")
def summary(months: int = 12, session: Session = SessionDep):
    return analytics.summary(session, months_back=max(1, min(months, 36)))


@router.get("/report/{month}")
def report(month: str, session: Session = SessionDep):
    try:
        date.fromisoformat(month + "-01")
    except ValueError:
        raise HTTPException(400, "month must be YYYY-MM")
    return analytics.month_report(session, month)


@router.get("/transactions")
def transactions(q: str | None = None, category: str | None = None, month: str | None = None,
                 include_transfers: bool = True, limit: int = 100, offset: int = 0, session: Session = SessionDep):
    stmt = select(Transaction)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Transaction.description.ilike(like) | Transaction.merchant_display.ilike(like))
    if category:
        stmt = stmt.where(Transaction.category == category)
    if month:
        y, m = map(int, month.split("-"))
        stmt = stmt.where(Transaction.date >= date(y, m, 1), Transaction.date < date(y + (m == 12), m % 12 + 1, 1))
    if not include_transfers:
        stmt = stmt.where(Transaction.is_transfer.is_(False))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(min(limit, 500)))
    return {"total": total, "items": [txn_to_dict(t) for t in rows]}


class Recat(BaseModel):
    category: str
    apply_to_merchant: bool = True


@router.patch("/transactions/{txn_id}")
def set_category(txn_id: int, body: Recat, session: Session = SessionDep):
    t = session.get(Transaction, txn_id)
    if not t:
        raise HTTPException(404, "transaction not found")
    try:
        n = recategorise(session, t, body.category, body.apply_to_merchant)
    except FinanceError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "recategorise_transaction", "amber", f"{t.merchant_display} → {body.category} ({n} transaction(s))",
               data_accessed=["transactions"])
    return {"updated": n, "transaction": txn_to_dict(t)}


@router.get("/categories")
def categories():
    return CATEGORIES


@router.get("/rules")
def rules(session: Session = SessionDep):
    return [{"id": r.id, "merchant": r.merchant, "category": r.category, "created_at": r.created_at.isoformat() + "Z"}
            for r in session.scalars(select(CategoryRule).order_by(CategoryRule.merchant))]


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, session: Session = SessionDep):
    r = session.get(CategoryRule, rule_id)
    if not r:
        raise HTTPException(404, "rule not found")
    session.delete(r)
    session.commit()
    user_audit(session, "delete_category_rule", "amber", f"Removed learned rule {r.merchant} → {r.category}")


@router.post("/ai-categorise")
def ai_categorise(session: Session = SessionDep):
    from atlas.modules.finance.tools import ai_categorise as run

    try:
        r = run(session)
    except llm.LLMError as exc:
        raise HTTPException(503, f"Local AI unavailable: {exc}")
    user_audit(session, "ai_categorise_transactions", "amber", f"AI categorised {r['updated']} transaction(s)",
               data_accessed=["transactions"])
    return r
