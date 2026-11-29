"""Finance module. All fixtures are synthetic (no real statements in the repo)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from atlas.modules.finance import analytics
from atlas.modules.finance.categorise import categorise, normalise
from atlas.modules.finance.parsers import (
    ParseError, parse_commbank_account, parse_commbank_credit_card, parse_csv, parse_statement,
)

ACCOUNT_PAGES = [
    """MR A TEST
Your StatementStatement 3 Page 1 of 2)
Account Number 06 1234 99998888
Statement
Period 31 Mar 2026 - 30 Apr 2026
Smart Access
Name ALEX TEST
Date Transaction Debit Credit Balance
31 Mar 2026 OPENING BALANCE 100.00 CR
01 Apr Salary SALARY ACME CORP
01446104 1,000.00 1,100.00 CR
02 Apr WOOLWORTHS 1234 CARLTON AUS
Card xx9524
Value Date 01/04/2026 50.25 1,049.75 CR
03 Apr Transfer to xx4444 CommBank app 200.00 849.75 CR
CMAMB1)""",
    """Statement 3 Page 2 of 2)
Account Number 06 1234 99998888
2952.14174.1.10 ZZ258R9 0303 S951.2026093002.O V06.00.37
Date Transaction Debit Credit Balance
04 Apr Fast Transfer From Alex Test
to PayID Phone
Sent from Revolut 25.00 874.75 CR
05 Apr BET 365 DARWIN AUS
Card xx9524 10.00 864.75 CR
30 Apr 2026 CLOSING BALANCE 864.75 CR
Opening balance - Total debits Total credits = Closing balance
100.00 CR 260.25 1,025.00 864.75 CR""",
]

CARD_PAGES = [
    """Your StatementLow Fee Mastercard
5353 0000 0000 4444
Statement Period 29 Sep 2026 - 28 Oct 2026
Opening balance at 29 Sep $100 00
New transactions and charges $1,121 49
Payments/refunds -$1,213 95
Closing balance at 28 Oct $7 54""",
    """Transactions
Date Transaction Details Amount (A$)
29 Sep Payment Received, Thank You 1,200 00-
30 Sep Woolworths 3362 Brunswick 28 79
01 Oct Riot* Dublin
## IRL MERCHANT
7 25
01 Oct Intnl Transaction Fee 0 25
08 Oct Woolworths Online AU Bella Vista 13 95-
23 Oct Netflix Com Melbourne 20 99
26 Oct Costco Ardeer Ardeer 1,064 21
28 Oct Monthly Fee Waived
$ 3 00 FEE SAVED
0 00
Interest charged on purchases Purchase Rate 20 990%p a 0 00""",
]


def test_account_parser_reconciles_and_signs_by_balance():
    st = parse_commbank_account(ACCOUNT_PAGES)
    assert st.account_number_masked == "xx8888"
    assert st.holder == "Alex Test"
    amounts = [t.amount_cents for t in st.transactions]
    assert amounts == [100000, -5025, -20000, 2500, -1000]
    assert st.transactions[1].description == "WOOLWORTHS 1234 CARLTON AUS"  # card/value-date noise removed
    ok, note = st.reconcile()
    assert ok, note


def test_credit_card_parser_handles_spaced_cents_multiline_and_credits():
    st = parse_commbank_credit_card(CARD_PAGES)
    by_desc = {t.description: t.amount_cents for t in st.transactions}
    assert by_desc["Payment Received, Thank You"] == 120000
    assert by_desc["Riot* Dublin"] == -725
    assert by_desc["Woolworths Online AU Bella Vista"] == 1395  # refund
    assert by_desc["Costco Ardeer Ardeer"] == -106421
    assert not any("Fee Waived" in d for d in by_desc)  # zero-value lines skipped
    ok, note = st.reconcile()
    assert ok, note


def test_reconcile_flags_mismatch():
    st = parse_commbank_credit_card(CARD_PAGES)
    st.transactions.pop()
    ok, note = st.reconcile()
    assert not ok and "difference" in note


def test_csv_header_and_commbank_formats():
    st = parse_csv("Date,Description,Debit,Credit,Balance\n01/11/2026,Coles 0631,25.00,,975.00\n02/11/2026,Pay,,500.00,1475.00\n")
    assert [t.amount_cents for t in st.transactions] == [-2500, 50000]
    cb = parse_csv("03/11/2026,-12.50,\"NETFLIX COM\",+962.50\n04/11/2026,+100.00,\"Transfer from xx1111\",+1062.50\n")
    assert cb.parser == "commbank_csv" and cb.transactions[0].amount_cents == -1250


def test_rejects_unknown_and_bad_files():
    with pytest.raises(ParseError):
        parse_statement("x.pdf", b"not a pdf")
    with pytest.raises(ParseError):
        parse_statement("x.xlsx", b"...")
    with pytest.raises(ParseError):
        parse_csv("Foo,Bar\n1,2\n")


@pytest.mark.parametrize("desc,amount,expected,transfer", [
    ("Transfer to xx4444 CommBank app", -20000, "Transfers", True),
    ("Fast Transfer From Alex Test to PayID Phone", 2500, "Transfers", True),  # owner name
    ("Fast Transfer From Jamie Smith to PayID Phone", 5000, "People", False),
    ("Payment Received, Thank You", 120000, "Transfers", True),
    ("BET 365 DARWIN AUS", -1000, "Gambling", False),
    ("Myki Tap Transport VIC VIC", -285, "Transport", False),
    ("Uber *Trip Help Uber C Sydney", -1122, "Rideshare", False),
    ("DD *Doordash Chilliind Melbourne", -5898, "Dining & Takeaway", False),
    ("Netflix Com Melbourne", -2099, "Subscriptions", False),
    ("Salary SALARY ACME CORP", 100000, "Salary", False),
    ("Transfer To Wise Australia Pty Ltd PayID Email", -80000, "Transfers", True),
    ("Some Unknown Merchant", -999, "Uncategorised", False),
])
def test_categorise(desc, amount, expected, transfer):
    n = normalise(desc, ["Alex Test"])
    cat, _src, is_transfer = categorise(desc, amount, n, {})
    assert (cat, is_transfer) == (expected, transfer)


def test_learned_rule_wins():
    n = normalise("Some Unknown Merchant", [])
    assert categorise("Some Unknown Merchant", -999, n, {n.key: "Shopping"})[:2] == ("Shopping", "learned")


# ---------------------------------------------------------------- API + analytics

def _csv(rows: list[tuple[date, float, str]]) -> bytes:
    lines = ["Date,Description,Amount"] + [f"{d:%d/%m/%Y},{desc},{amt:.2f}" for d, amt, desc in rows]
    return ("\n".join(lines) + "\n").encode()


def test_import_analyse_and_learn(client, session):
    start = date(2026, 1, 5)
    rows: list[tuple[date, float, str]] = []
    for i in range(4):  # four months
        m = start + timedelta(days=30 * i)
        rows += [(m, 3000.00, "Salary ACME PTY"), (m + timedelta(days=1), -1200.00, "Transfer To Rent Co Realestate CommBank App"),
                 (m + timedelta(days=2), -22.99, "SPOTIFY P1234"), (m + timedelta(days=3), -150.00, "Woolworths 1000 Carlton"),
                 (m + timedelta(days=4), -45.00, "Mystery Shop 42")]
    rows.append((start + timedelta(days=100), -2400.00, "Woolworths 1000 Carlton"))  # unusual
    data = _csv(rows)
    r = client.post("/api/finance/import", files={"file": ("test-account.csv", data, "text/csv")})
    assert r.status_code == 201, r.text
    assert r.json()["added"] == len(rows)
    # same file again is refused
    again = client.post("/api/finance/import", files={"file": ("test-account.csv", data, "text/csv")})
    assert again.status_code == 400 and "already imported" in again.json()["detail"]

    s = client.get("/api/finance/summary").json()
    assert s["totals"]["income"] == pytest.approx(12000.00)
    rent = next(c for c in s["categories"] if c["category"] == "Rent & Housing")
    assert rent["amount"] == pytest.approx(4800.00)
    subs = {x["merchant_key"] for x in s["subscriptions"]}
    assert any("spotify" in k for k in subs)
    assert any(r["cadence"] == "monthly" and "Rent" in r["merchant"] for r in s["recurring"])
    assert any(u["amount"] == -2400.0 for u in s["unusual"])
    assert s["upcoming_bills"]

    # correct a category and check it is learned for the merchant
    txns = client.get("/api/finance/transactions", params={"q": "Mystery"}).json()["items"]
    assert txns and all(t["category"] == "Uncategorised" for t in txns)
    p = client.patch(f"/api/finance/transactions/{txns[0]['id']}", json={"category": "Shopping"}).json()
    assert p["updated"] == len(txns)
    after = client.get("/api/finance/transactions", params={"q": "Mystery"}).json()["items"]
    assert all(t["category"] == "Shopping" for t in after)
    assert any(r["category"] == "Shopping" for r in client.get("/api/finance/rules").json())


def test_finance_via_assistant(client):
    r = client.post("/api/assistant/message", json={"text": "Analyse my latest bank statement"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "analyse_latest_statement" and step["status"] == "executed"
    r = client.post("/api/assistant/message", json={"text": "where does my money go?"}).json()
    assert "income" in r["message"]["content"].lower()
    r = client.post("/api/assistant/message", json={"text": "how much did I spend on groceries"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "spending_on_topic" and step["args"] == {"topic": "groceries"}
    assert step["data"]["categories"] == {"Groceries": pytest.approx(step["data"]["total"])}
    r = client.post("/api/assistant/message", json={"text": "how much did I spend at Woolworths"}).json()
    step = [s for s in r["message"]["steps"] if s["phase"] == "execute"][0]
    assert step["tool"] == "search_transactions" and step["args"]["merchant"] == "woolworths"


def test_never_any_payment_tools():
    from atlas.tools.base import all_tools

    names = {t.name for t in all_tools()}
    assert not any(w in n for n in names for w in ("pay", "transfer_money", "purchase"))


def test_income_excludes_money_from_people(session):
    from atlas.models import Account, StatementImport, Transaction

    acc = Account(name="t", kind="other", number_masked="t-people")
    session.add(acc)
    session.flush()
    imp = StatementImport(account_id=acc.id, filename="t", file_hash="h-people", file_type="csv", parser="csv")
    session.add(imp)
    session.flush()
    d = date(2030, 1, 10)
    for desc, amt, cat in [("Salary", 100000, "Salary"), ("Friend", 50000, "People"), ("Shop", -20000, "Shopping")]:
        session.add(Transaction(account_id=acc.id, import_id=imp.id, date=d, description=desc, merchant=desc.lower(),
                                merchant_display=desc, amount_cents=amt, category=cat, dedupe_key=desc))
    session.commit()
    months, _ = analytics.monthly(list(session.scalars(select(Transaction).where(Transaction.account_id == acc.id))))
    m = months[0]
    assert (m.income, m.other_in, m.spending, m.net, m.earned_net) == (100000, 50000, 20000, 130000, 80000)
