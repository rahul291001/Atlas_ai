"""Finance import pipeline and corrections."""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.models import Account, CategoryRule, StatementImport, Transaction
from atlas.modules.finance import categorise as cat
from atlas.modules.finance.parsers import ParsedStatement, ParseError, cents, parse_statement

MAX_UPLOAD_BYTES = 15 * 1024 * 1024


class FinanceError(ValueError):
    pass


@dataclass
class ImportResult:
    import_id: int
    account: str
    added: int
    duplicates: int
    reconciled: bool
    note: str
    period: str


def owner_names(session: Session) -> list[str]:
    from atlas.services.memory import get_value

    names = {a.holder for a in session.scalars(select(Account)) if a.holder}
    for key in ("full_name", "name"):
        v = get_value(session, "profile", key)
        if v:
            names.add(v)
    return sorted(names)


def learned_rules(session: Session) -> dict[str, str]:
    return {r.merchant: r.category for r in session.scalars(select(CategoryRule))}


def import_file(session: Session, filename: str, data: bytes, date_order: str = "DMY") -> ImportResult:
    if not data:
        raise FinanceError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise FinanceError("File is larger than 15 MB.")
    file_hash = hashlib.sha256(data).hexdigest()
    existing = session.scalar(select(StatementImport).where(StatementImport.file_hash == file_hash))
    if existing:
        raise FinanceError(f"This exact file was already imported on {existing.imported_at:%d/%m/%Y} (import #{existing.id}).")
    try:
        st = parse_statement(filename, data, date_order)
    except ParseError as exc:
        raise FinanceError(str(exc)) from exc
    return _store(session, st, filename, file_hash)


def _store(session: Session, st: ParsedStatement, filename: str, file_hash: str) -> ImportResult:
    account = session.scalar(select(Account).where(Account.number_masked == st.account_number_masked))
    if account is None:
        account = Account(name=st.account_name, institution=st.institution, kind=st.account_kind,
                          number_masked=st.account_number_masked, holder=st.holder)
        session.add(account)
        session.flush()
    elif st.holder and not account.holder:
        account.holder = st.holder

    ok, note = st.reconcile()
    if st.warnings:
        note += f" {len(st.warnings)} line(s) could not be read."
    imp = StatementImport(account_id=account.id, filename=filename[:255], file_hash=file_hash,
                          file_type="pdf" if filename.lower().endswith(".pdf") else "csv", parser=st.parser,
                          period_start=st.period_start, period_end=st.period_end, opening_cents=st.opening_cents,
                          closing_cents=st.closing_cents, reconciled=ok, reconcile_note=note.strip())
    session.add(imp)
    session.flush()

    owners = owner_names(session) + ([st.holder] if st.holder else [])
    learned = learned_rules(session)
    existing_keys = set(session.scalars(select(Transaction.dedupe_key).where(Transaction.account_id == account.id)))
    seen: Counter[str] = Counter()
    added = dupes = 0
    for t in st.transactions:
        base = f"{t.date.isoformat()}|{t.amount_cents}|{' '.join(t.description.lower().split())}"
        seen[base] += 1
        key = hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()
        if key in existing_keys:
            dupes += 1
            continue
        existing_keys.add(key)
        norm = cat.normalise(t.description, owners)
        category, source, transfer = cat.categorise(t.description, t.amount_cents, norm, learned)
        session.add(Transaction(
            account_id=account.id, import_id=imp.id, date=t.date, description=t.description[:400],
            merchant=norm.key[:120], merchant_display=norm.display[:120], amount_cents=t.amount_cents,
            balance_cents=t.balance_cents, category=category, category_source=source, is_transfer=transfer,
            dedupe_key=key,
        ))
        added += 1
    imp.txn_count = added
    imp.duplicates_skipped = dupes
    session.commit()
    period = f"{st.period_start:%d/%m/%Y} – {st.period_end:%d/%m/%Y}" if st.period_start and st.period_end else ""
    return ImportResult(imp.id, f"{account.name} ({account.number_masked})", added, dupes, ok, imp.reconcile_note, period)


def recategorise(session: Session, txn: Transaction, category: str, apply_to_merchant: bool = True) -> int:
    """Correct a category. With apply_to_merchant the correction is learned and applied to
    every other transaction from the same merchant that the user hasn't set by hand."""
    if category not in cat.CATEGORIES:
        raise FinanceError(f"Unknown category '{category}'.")
    txn.category = category
    txn.category_source = "user"
    txn.is_transfer = category == "Transfers"
    changed = 1
    if apply_to_merchant and txn.merchant not in ("unknown", ""):
        rule = session.scalar(select(CategoryRule).where(CategoryRule.merchant == txn.merchant))
        if rule:
            rule.category = category
        else:
            session.add(CategoryRule(merchant=txn.merchant, category=category, source="user"))
        for other in session.scalars(select(Transaction).where(Transaction.merchant == txn.merchant,
                                                               Transaction.id != txn.id,
                                                               Transaction.category_source != "user")):
            other.category = category
            other.category_source = "learned"
            other.is_transfer = category == "Transfers"
            changed += 1
    session.commit()
    return changed


def delete_import(session: Session, imp: StatementImport) -> int:
    n = len(list(session.scalars(select(Transaction.id).where(Transaction.import_id == imp.id))))
    session.delete(imp)
    session.commit()
    return n


def txn_to_dict(t: Transaction) -> dict:
    return {
        "id": t.id, "account_id": t.account_id, "date": t.date.isoformat(), "description": t.description,
        "merchant": t.merchant_display, "merchant_key": t.merchant, "amount": t.amount_cents / 100,
        "balance": t.balance_cents / 100 if t.balance_cents is not None else None,
        "category": t.category, "category_source": t.category_source, "is_transfer": t.is_transfer,
    }


def import_to_dict(i: StatementImport, account: Account | None) -> dict:
    return {
        "id": i.id, "filename": i.filename, "account": f"{account.name} ({account.number_masked})" if account else "",
        "parser": i.parser, "period_start": i.period_start.isoformat() if i.period_start else None,
        "period_end": i.period_end.isoformat() if i.period_end else None,
        "opening": i.opening_cents / 100 if i.opening_cents is not None else None,
        "closing": i.closing_cents / 100 if i.closing_cents is not None else None,
        "txn_count": i.txn_count, "duplicates_skipped": i.duplicates_skipped, "reconciled": i.reconciled,
        "reconcile_note": i.reconcile_note, "imported_at": i.imported_at.isoformat() + "Z",
    }


__all__ = ["FinanceError", "import_file", "recategorise", "delete_import", "txn_to_dict", "import_to_dict", "cents"]
