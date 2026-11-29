"""Statement parsers: CommBank transaction-account PDF, CommBank credit-card PDF, and CSV.

Every parser returns a :class:`ParsedStatement`. PDF parsers also extract the
statement's own totals so the import can be reconciled to the cent - if the
numbers don't add up, the import is flagged rather than silently trusted.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime

MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}
_MON = "(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"


class ParseError(ValueError):
    pass


@dataclass
class ParsedTxn:
    date: date
    description: str
    amount_cents: int  # + in, - out
    balance_cents: int | None = None


@dataclass
class ParsedStatement:
    parser: str
    institution: str
    account_kind: str  # transaction | credit_card | other
    account_name: str
    account_number_masked: str
    holder: str = ""
    period_start: date | None = None
    period_end: date | None = None
    opening_cents: int | None = None
    closing_cents: int | None = None
    total_debits_cents: int | None = None
    total_credits_cents: int | None = None
    transactions: list[ParsedTxn] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def reconcile(self) -> tuple[bool, str]:
        """Check the parsed transactions against the statement's own totals."""
        if self.opening_cents is None or self.closing_cents is None:
            return False, "Statement totals not available; could not reconcile."
        net = sum(t.amount_cents for t in self.transactions)
        notes = []
        ok = True
        expected = self.closing_cents - self.opening_cents
        if net != expected:
            ok = False
            notes.append(f"Transactions net {cents(net)} but statement moved {cents(expected)} "
                         f"(difference {cents(expected - net)}).")
        out = -sum(t.amount_cents for t in self.transactions if t.amount_cents < 0)
        inn = sum(t.amount_cents for t in self.transactions if t.amount_cents > 0)
        if self.total_debits_cents is not None and out != self.total_debits_cents:
            ok = False
            notes.append(f"Debits {cents(out)} vs statement {cents(self.total_debits_cents)}.")
        if self.total_credits_cents is not None and inn != self.total_credits_cents:
            ok = False
            notes.append(f"Credits {cents(inn)} vs statement {cents(self.total_credits_cents)}.")
        if ok:
            notes.append(f"Reconciled: {len(self.transactions)} transactions match the statement totals exactly.")
        return ok, " ".join(notes)


def cents(v: int) -> str:
    sign = "-" if v < 0 else ""
    v = abs(v)
    return f"{sign}${v // 100:,}.{v % 100:02d}"


def _to_cents(text: str) -> int:
    """'1,291.53' -> 129153"""
    t = text.replace(",", "").replace("$", "").strip()
    neg = t.startswith("-")
    t = t.lstrip("-")
    if "." in t:
        whole, frac = t.split(".")
        frac = (frac + "00")[:2]
    else:
        whole, frac = t, "00"
    v = int(whole or 0) * 100 + int(frac)
    return -v if neg else v


def _pdf_text(data: bytes) -> list[str]:
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Banks often set an owner (permissions) password with an empty user password;
            # such files open without a key. A real user password still fails here.
            try:
                if not reader.decrypt(""):
                    raise ParseError("PDF is password-protected; export an unprotected copy from your bank.")
            except ParseError:
                raise
            except Exception as exc:
                raise ParseError(f"PDF is encrypted and could not be opened ({exc}).") from exc
        return [(p.extract_text() or "") for p in reader.pages]
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"Could not read PDF: {exc}") from exc


def _year_for(month: int, start: date) -> int:
    return start.year if month >= start.month else start.year + 1


# --------------------------------------------------------------------- CommBank transaction account

_ACC_PERIOD = re.compile(rf"Period\s+(\d{{1,2}}) ({_MON}) (\d{{4}})\s*-\s*(\d{{1,2}}) ({_MON}) (\d{{4}})")
_ACC_NUMBER = re.compile(r"Account Number\s+([\d ]{8,})")
_ACC_ENTRY = re.compile(rf"^(\d{{2}}) ({_MON})(?: (\d{{4}}))? (.*)$")
_BAL = r"(?:[\d,]+\.\d{2}(?: CR| DR)?|Nil)"
_ACC_AMOUNTS = re.compile(rf"([\d,]+\.\d{{2}}) ({_BAL})\s*$")
_ACC_SUMMARY = re.compile(rf"^({_BAL})\s+([\d,]+\.\d{{2}})\s+([\d,]+\.\d{{2}})\s+({_BAL})\s*$", re.M)
_ACC_NOISE = re.compile(
    r"^(Statement \d+ Page \d+ of \d+\)?|Account Number .*|Date Transaction Debit Credit Balance|"
    r"[\d.]+ [A-Z0-9]+ \d+ [A-Z0-9.]+ V[\d.]+|\d{20,}|[A-Z]|\(.*\))$"
)


def _balance(text: str) -> int:
    text = text.strip()
    if text == "Nil":
        return 0
    v = _to_cents(text.replace(" CR", "").replace(" DR", ""))
    return -v if text.endswith("DR") else v


def parse_commbank_account(pages: list[str]) -> ParsedStatement:
    full = "\n".join(pages)
    m = _ACC_PERIOD.search(full)
    if not m:
        raise ParseError("Could not find the statement period.")
    start = date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
    end = date(int(m.group(6)), MONTHS[m.group(5)], int(m.group(4)))
    num = _ACC_NUMBER.search(full)
    digits = re.sub(r"\D", "", num.group(1)) if num else ""
    holder = (re.search(r"^Name\s+(.+)$", full, re.M) or [None, ""])[1].strip()
    product = "Smart Access" if "Smart Access" in full else "Transaction account"
    st = ParsedStatement("commbank_account_pdf", "CommBank", "transaction", f"CommBank {product}",
                         f"xx{digits[-4:]}" if digits else "xx????", holder.title(), start, end)

    entries: list[list[str]] = []
    finished = False
    for page in pages:
        # Entries never span pages; anything after an entry's amount line that is
        # not a new dated entry is page furniture (barcodes, footers) and is dropped.
        current: list[str] | None = None
        in_table = False
        for ln in (x.strip() for x in page.splitlines()):
            if not ln or finished:
                continue
            if ln.startswith("Date Transaction Debit Credit Balance"):
                in_table = True
                continue
            if ln.startswith("Opening balance - Total debits"):
                finished = True
                continue
            if not in_table or _ACC_NOISE.match(ln):
                continue
            if _ACC_ENTRY.match(ln):
                current = [ln]
            elif current is not None:
                current.append(ln)
            else:
                continue
            if _ACC_AMOUNTS.search(ln) or re.search(r"(OPENING|CLOSING) BALANCE", ln):
                entries.append(current)
                current = None

    summary = _ACC_SUMMARY.search(full[full.find("Opening balance - Total debits"):]) if "Opening balance - Total debits" in full else None
    if summary:
        st.opening_cents = _balance(summary.group(1))
        st.total_debits_cents = _to_cents(summary.group(2))
        st.total_credits_cents = _to_cents(summary.group(3))
        st.closing_cents = _balance(summary.group(4))

    prev_bal: int | None = None
    for e in entries:
        head = _ACC_ENTRY.match(e[0])
        day, mon, year, first = head.group(1), head.group(2), head.group(3), head.group(4)
        text = " ".join([first, *e[1:]])
        if "OPENING BALANCE" in first:
            bal = re.search(rf"({_BAL})\s*$", first)
            prev_bal = _balance(bal.group(1)) if bal else 0
            if st.opening_cents is None:
                st.opening_cents = prev_bal
            continue
        if "CLOSING BALANCE" in first:
            continue
        amt = _ACC_AMOUNTS.search(text)
        if not amt:
            st.warnings.append(f"Skipped unreadable line: {text[:80]}")
            continue
        amount = _to_cents(amt.group(1))
        bal = _balance(amt.group(2))
        if prev_bal is None:
            prev_bal = st.opening_cents or 0
        if prev_bal - amount == bal:
            signed = -amount
        elif prev_bal + amount == bal:
            signed = amount
        else:
            # Balance chain broken (e.g. a line we could not read); fall back on keywords.
            signed = amount if re.search(r"\b(from|salary|credit|refund|interest)\b", text, re.I) else -amount
            st.warnings.append(f"Balance did not chain at {day} {mon}: {text[:60]}")
        prev_bal = bal
        desc = text[:amt.start()].strip()
        desc = re.sub(r"\s*Value Date \d{2}/\d{2}/\d{4}\s*", " ", desc)
        desc = re.sub(r"\s*Card xx\d{4}\s*", " ", desc)
        desc = re.sub(r"\s+", " ", desc).strip()
        month = MONTHS[mon]
        y = int(year) if year else _year_for(month, start)
        st.transactions.append(ParsedTxn(date(y, month, int(day)), desc, signed, bal))
    if not st.transactions:
        raise ParseError("No transactions found in this statement.")
    return st


# --------------------------------------------------------------------- CommBank credit card

_CC_PERIOD = re.compile(rf"Statement Period\s+(\d{{1,2}}) ({_MON}) (\d{{4}})\s*-\s*(\d{{1,2}}) ({_MON}) (\d{{4}})")
_CC_MONEY = r"-?\$[\d,]+ \d{2}"
_CC_OPEN = re.compile(rf"Opening balance at \d{{1,2}} {_MON}\s+({_CC_MONEY})")
_CC_CLOSE = re.compile(rf"Closing balance at \d{{1,2}} {_MON}\s+({_CC_MONEY})")
_CC_NEW = re.compile(rf"New transactions and charges\s+({_CC_MONEY})")
_CC_PAY = re.compile(rf"Payments/refunds\s+({_CC_MONEY})")
_CC_ENTRY = re.compile(rf"^(\d{{2}}) ({_MON}) (.*)$")
_CC_AMOUNT = re.compile(r"(?:^|\s)(\d{1,3}(?:,\d{3})*) (\d{2})(-?)\s*$")


def _cc_money(text: str) -> int:
    t = text.replace("$", "").replace(",", "")
    neg = t.startswith("-")
    whole, frac = t.lstrip("-").split(" ")
    v = int(whole) * 100 + int(frac)
    return -v if neg else v


def parse_commbank_credit_card(pages: list[str]) -> ParsedStatement:
    full = "\n".join(pages)
    m = _CC_PERIOD.search(full)
    if not m:
        raise ParseError("Could not find the statement period.")
    start = date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
    end = date(int(m.group(6)), MONTHS[m.group(5)], int(m.group(4)))
    card = re.search(r"(\d{4}) (\d{4}) (\d{4}) (\d{4})", full)
    product = "Low Fee Mastercard" if "Low Fee Mastercard" in full else "Credit card"
    st = ParsedStatement("commbank_credit_card_pdf", "CommBank", "credit_card", f"CommBank {product}",
                         f"xx{card.group(4)}" if card else "xx????", "", start, end)
    # A credit card balance is money owed. Store it as the account's position from
    # the holder's view: owing $100 is -$100; a credit balance is positive.
    if (o := _CC_OPEN.search(full)) and (c := _CC_CLOSE.search(full)):
        st.opening_cents = -_cc_money(o.group(1))
        st.closing_cents = -_cc_money(c.group(1))
    if (n := _CC_NEW.search(full)):
        st.total_debits_cents = _cc_money(n.group(1))
    if (p := _CC_PAY.search(full)):
        st.total_credits_cents = -_cc_money(p.group(1))

    lines = [ln.strip() for page in pages for ln in page.splitlines()]
    in_table = False
    current: list[str] | None = None
    entries: list[list[str]] = []
    for ln in lines:
        if not ln:
            continue
        if ln.startswith("Date Transaction Details Amount"):
            in_table = True
            continue
        if not in_table:
            continue
        if ln.startswith(("Interest charged", "Please check your transactions", "Mastercard is the registered",
                          "Transactions", "Account ", "Page ")) or re.match(r"^\d{4} \d{5} ", ln) \
                or re.match(rf"^\d{{1,2}} {_MON} \d{{4}}- ", ln) or re.match(r"^\(.*\)$", ln):
            if current:
                entries.append(current)
                current = None
            if ln.startswith(("Interest charged", "Please check")):
                in_table = False
            continue
        if _CC_ENTRY.match(ln):
            if current:
                entries.append(current)
            current = [ln]
        elif current is not None:
            current.append(ln)
        if current and _CC_AMOUNT.search(current[-1]):
            entries.append(current)
            current = None
    if current:
        entries.append(current)

    for e in entries:
        head = _CC_ENTRY.match(e[0])
        if not head:
            continue
        day, mon = head.group(1), head.group(2)
        body = " ".join([head.group(3), *e[1:]])
        amt = _CC_AMOUNT.search(body)
        if not amt:
            st.warnings.append(f"Skipped unreadable line: {body[:80]}")
            continue
        value = int(amt.group(1).replace(",", "")) * 100 + int(amt.group(2))
        if value == 0:
            continue  # e.g. "Monthly Fee Waived ... 0 00"
        is_credit = amt.group(3) == "-"
        desc = body[:amt.start()].strip()
        desc = re.sub(r"\s*##\s*\S*.*$", "", desc).strip() or desc  # drop FX/merchant footnotes
        month = MONTHS[mon]
        st.transactions.append(ParsedTxn(date(_year_for(month, start), month, int(day)), desc,
                                         value if is_credit else -value))
    if not st.transactions:
        raise ParseError("No transactions found in this statement.")
    return st


# --------------------------------------------------------------------- CSV

def _parse_date(text: str, date_order: str = "DMY") -> date:
    text = text.strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d %b %Y", "%d %B %Y") if date_order == "DMY" \
            else ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ParseError(f"Unrecognised date '{text}'")


def parse_csv(text: str, account_name: str = "Imported account", date_order: str = "DMY") -> ParsedStatement:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise ParseError("CSV is empty.")
    if len(rows) > 100_000:
        raise ParseError("CSV has too many rows (limit 100,000).")
    st = ParsedStatement("csv", "", "other", account_name, f"csv:{account_name[:30].lower()}")

    header = [c.strip().lower() for c in rows[0]]
    has_header = any(h in ("date", "description", "amount", "debit", "credit", "narrative", "details") for h in header)
    if not has_header:
        # CommBank NetBank export: date, amount, description, balance (no header)
        st.parser = "commbank_csv"
        st.institution = "CommBank"
        for r in rows:
            if len(r) < 3:
                continue
            bal = _to_cents(r[3]) if len(r) > 3 and r[3].strip() else None
            st.transactions.append(ParsedTxn(_parse_date(r[0], date_order), r[2].strip(), _to_cents(r[1]), bal))
    else:
        def col(*names: str) -> int | None:
            for n in names:
                for i, h in enumerate(header):
                    if h == n or h.startswith(n):
                        return i
            return None

        ci_date = col("date", "transaction date", "posted")
        ci_desc = col("description", "narrative", "details", "transaction details", "merchant", "payee")
        ci_amt = col("amount", "value")
        ci_debit = col("debit", "withdrawal", "money out")
        ci_credit = col("credit", "deposit", "money in")
        ci_bal = col("balance")
        if ci_date is None or ci_desc is None or (ci_amt is None and ci_debit is None and ci_credit is None):
            raise ParseError("CSV needs Date, Description and Amount (or Debit/Credit) columns.")
        for r in rows[1:]:
            if len(r) <= max(i for i in (ci_date, ci_desc) if i is not None):
                continue
            if ci_amt is not None and r[ci_amt].strip():
                amount = _to_cents(r[ci_amt])
            else:
                debit = _to_cents(r[ci_debit]) if ci_debit is not None and r[ci_debit].strip() else 0
                credit = _to_cents(r[ci_credit]) if ci_credit is not None and r[ci_credit].strip() else 0
                amount = credit - abs(debit)
            bal = _to_cents(r[ci_bal]) if ci_bal is not None and len(r) > ci_bal and r[ci_bal].strip() else None
            st.transactions.append(ParsedTxn(_parse_date(r[ci_date], date_order), r[ci_desc].strip(), amount, bal))
    if not st.transactions:
        raise ParseError("No transactions found in CSV.")
    st.transactions.sort(key=lambda t: t.date)
    st.period_start = st.transactions[0].date
    st.period_end = st.transactions[-1].date
    return st


# --------------------------------------------------------------------- dispatch

def parse_statement(filename: str, data: bytes, date_order: str = "DMY") -> ParsedStatement:
    name = filename.lower()
    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise ParseError("File is not a valid PDF.")
        pages = _pdf_text(data)
        full = "\n".join(pages)
        if "Date Transaction Debit Credit Balance" in full and "CommBank" in full:
            return parse_commbank_account(pages)
        if "Date Transaction Details Amount (A$)" in full:
            return parse_commbank_credit_card(pages)
        raise ParseError("This PDF layout isn't supported yet. Supported: CommBank transaction account and "
                         "credit card statements. You can also export a CSV from NetBank.")
    if name.endswith(".csv"):
        for enc in ("utf-8-sig", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        stem = re.sub(r"\.csv$", "", filename, flags=re.I)
        return parse_csv(text, stem, date_order)
    raise ParseError("Upload a .pdf or .csv statement.")
