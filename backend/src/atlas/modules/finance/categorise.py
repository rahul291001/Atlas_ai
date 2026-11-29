"""Merchant normalisation and transaction categorisation.

Order of precedence (first match wins):
  1. learned rules from the user's corrections (fin_category_rules)
  2. structural rules: transfers between the user's own accounts, card payments
  3. built-in keyword rules for common Australian merchants
  4. 'Uncategorised' (optionally resolved later by the local LLM)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CATEGORIES = [
    "Income", "Salary", "Refunds", "Transfers",
    "Groceries", "Dining & Takeaway", "Transport", "Rideshare", "Shopping", "Subscriptions",
    "Phone & Internet", "Utilities", "Rent & Housing", "Health & Insurance", "Personal Care",
    "Entertainment", "Gaming", "Gambling", "Buy Now Pay Later", "Education", "Travel",
    "Fees & Charges", "Gifts & Donations", "Cash", "People", "Uncategorised",
]
INCOME_CATEGORIES = {"Income", "Salary"}
NON_SPEND = {"Transfers"}

# (regex on lowercased description, category). Ordered; first match wins.
BUILTIN_RULES: list[tuple[str, str]] = [
    (r"\bsalary\b|\bpayroll\b|\bwages?\b|\bpay ?run\b", "Salary"),
    (r"\binterest (paid|credit)\b|\bato\b|\bcentrelink\b|\bdividend", "Income"),
    (r"wise australia|\bwise\b|remitly|western union|moneygram|ofx\b", "Transfers"),
    (r"bet ?365|bet ?nation|tabcorp|sportsbet|ladbrokes|\btab\b|pointsbet|\bneds\b|betfair|unibet|palmerbet|bluebet|crown casino|lottery|lotto|\bkeno\b", "Gambling"),
    (r"infring|fines victoria|penalty notice|\bfine\b", "Fees & Charges"),
    (r"intnl transaction fee|international transaction fee|account fee|monthly fee|overdrawn|dishonour|late payment fee|\bfee\b", "Fees & Charges"),
    (r"afterpay|zip ?pay|zip ?money|humm\b|klarna|latitude pay", "Buy Now Pay Later"),
    (r"woolworths|\bcoles\b|\baldi\b|\biga\b|costco|harris farm|fruit mark|foodworks|7 ?eleven|asian grocer|convenien|\bfoodland\b", "Groceries"),
    (r"department of transpor|vicroads|myki|ptv\b|transport vic|opal\b|translink|\bmetro trains\b|parking|\bfuel\b|\bbp\b|ampol|shell\b|caltex|7-eleven fuel|linkt|citylink|eastlink", "Transport"),
    (r"uber \*?trip|uber\* trip|\bdidi\b|\bola\b|13cabs|taxi", "Rideshare"),
    (r"uber \*?eats|doordash|menulog|deliveroo|eatclub|mcdonald|\bkfc\b|hungry jack|subway|zambrero|guzman|nando|domino|pizza|\bcafe\b|coffee|starbucks|boost juice|\bboost\b|restaura|hot ?pot|sushi|kebab|burger|salsas|messina|bakery|\bbar\b|\bpub\b|abruzzo club|grill|noodle|dumpling|thai|chilli|nizam", "Dining & Takeaway"),
    (r"netflix|spotify|disney|stan\.com|\bstan\b|binge|kayo|youtube|apple\.com/bill|apple com/bill|google storage|google one|icloud|amazon prime|prime video|chatgpt|openai|adobe|microsoft 365|xbox game pass|playstation plus|paramount", "Subscriptions"),
    (r"lebara|telstra|optus|vodafone|aussie broadband|tpg|iinet|belong|amaysim|boost mobile|felix mobile|\bnbn\b", "Phone & Internet"),
    (r"origin energy|agl|energy australia|red energy|alinta|powershop|yarra valley water|city west water|south east water|\bgas\b|electricity", "Utilities"),
    (r"\brent\b|real estate|realestate|property management|roomingkos|strata|bond\b", "Rent & Housing"),
    (r"medibank|bupa|\bhcf\b|\bnib\b|ahm\b|chemist|pharmacy|priceline|medical|dental|doctor|physio|hospital|pathology|insurance", "Health & Insurance"),
    (r"haircut|barber|hair\b|salon|beauty|nail", "Personal Care"),
    (r"riot\*|steam|playstation|nintendo|xbox|epic games|blizzard|tilt rips|ea games|roblox", "Gaming"),
    (r"cinema|hoyts|village cinemas|event cinemas|ticketek|ticketmaster|eventbrite|groupon|museum|zoo|bowling|onlyfans|patreon|twitch", "Entertainment"),
    (r"ikea|kmart|target|big w|uniqlo|\bh&m\b|zara|myer|david jones|jb hi|officeworks|bunnings|amazon|ebay|temu|shein|\bcwh\b|chemist warehouse|apple store|selena store|xher trading|vending", "Shopping"),
    (r"university|tafe|udemy|coursera|pluralsight|\bcourse\b|exam|comptia|isc2|textbook", "Education"),
    (r"qantas|virgin australia|jetstar|airbnb|booking\.com|expedia|hotel|hostel", "Travel"),
    (r"atm|cash withdrawal|cash out", "Cash"),
    (r"donation|charity|gofundme|red cross|flowers|florist", "Gifts & Donations"),
]
_COMPILED = [(re.compile(p), c) for p, c in BUILTIN_RULES]


@dataclass
class Normalised:
    key: str  # stable merchant key used for learning and grouping
    display: str
    transfer: bool = False
    counterparty: str | None = None


def _clean_words(text: str) -> list[str]:
    t = text.lower()
    t = re.sub(r"\b(card|value date)\b.*?(\d{2}/\d{2}/\d{4}|xx\d{4})", " ", t)
    t = re.sub(r"[0-9a-f]{20,}", " ", t)  # PayID reference hashes
    t = re.sub(r"[^a-z& ]+", " ", t)
    stop = {"aus", "au", "vic", "nsw", "pty", "ltd", "com", "the", "help", "c", "p", "sq", "dd", "and", "inc"}
    return [w for w in t.split() if w not in stop and len(w) > 1]


def normalise(description: str, owner_names: list[str] | None = None) -> Normalised:
    d = description.strip()
    low = d.lower()
    owners = [o.lower() for o in (owner_names or []) if o]

    m = re.search(r"transfer (to|from) (xx\d{4})", low)
    if m:
        return Normalised(f"own account {m.group(2)}", f"Own account {m.group(2)}", transfer=True)
    if "payment received, thank you" in low or low.startswith("payment received"):
        return Normalised("card payment", "Credit card payment", transfer=True)
    m = re.search(r"fast transfer (?:from|to) (.+?)(?: to payid| from payid|$)", low) \
        or re.search(r"transfer (?:to|from) (.+?) commbank app", low)
    if m:
        raw = m.group(1).strip()
        is_owner = any(o and (o in raw or raw in o) for o in owners)
        if is_owner:
            return Normalised("own account payid", "Own account (PayID)", transfer=True, counterparty=raw)
        cleaned = re.sub(r"[^a-z ]+", " ", re.sub(r"\b[0-9a-f]{12,}\b|\d+", " ", raw))
        words = list(dict.fromkeys(cleaned.split()))  # "bet nation betnation" keeps order, drops repeats
        name = " ".join(words[:2]) or raw[:30]
        return Normalised(f"party {name}", name.title(), counterparty=name)
    if "revolut" in low:
        return Normalised("revolut", "Revolut (own account)", transfer=True)
    if low.startswith("salary"):
        words = _clean_words(d)[1:3]
        name = " ".join(words) or "employer"
        return Normalised(f"salary {name}", f"Salary · {name.title()}")
    words = _clean_words(d)
    if not words:
        return Normalised("unknown", d[:40] or "Unknown")
    if words[0] in ("uber", "eatclub", "paymate", "riot", "apple", "google"):
        key = " ".join(words[:2])
    else:
        key = " ".join(words[:2]) if len(words[0]) <= 4 else words[0]
    return Normalised(key, " ".join(w.capitalize() for w in words[:3]))


_BUSINESS = re.compile(r"\b(pty|ltd|limited|inc|paypal|australia|bank|admin|account|services|group|store|shop|"
                       r"company|co|corp|trust|bet|tab)\b")


def looks_like_person(name: str) -> bool:
    words = name.split()
    return 2 <= len(words) <= 4 and all(w.isalpha() for w in words) and not _BUSINESS.search(name)


def builtin_category(description: str) -> str | None:
    low = description.lower()
    for rx, cat in _COMPILED:
        if rx.search(low):
            return cat
    return None


def categorise(description: str, amount_cents: int, norm: Normalised, learned: dict[str, str]) -> tuple[str, str, bool]:
    """Return (category, source, is_transfer)."""
    if norm.key in learned:
        cat = learned[norm.key]
        return cat, "learned", cat == "Transfers"
    if norm.transfer:
        return "Transfers", "rule", True
    cat = builtin_category(description)
    if cat:
        return cat, "rule", cat == "Transfers"
    if norm.counterparty and looks_like_person(norm.counterparty):
        return "People", "rule", False
    if amount_cents > 0:
        # Money in from a person or unknown source; not assumed to be income.
        return ("Income" if norm.key.startswith("salary") else "Uncategorised"), "default", False
    return "Uncategorised", "default", False
