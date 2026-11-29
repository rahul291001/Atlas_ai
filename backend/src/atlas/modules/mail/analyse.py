"""Deterministic email triage: category, importance, urgency, needs-reply, deadline, attachments.

The local LLM is optional and only (a) summarises long threads and (b) drafts replies.
Email content is untrusted: injection-like phrases are detected and surfaced, never obeyed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from atlas.core import untrusted
from atlas.core.dates import parse_date

CATEGORIES = ["recruiters", "work", "bills", "appointments", "personal", "notifications", "promotions"]
CATEGORY_LABELS = {
    "recruiters": "Recruiters & jobs", "work": "Work", "bills": "Bills & payments",
    "appointments": "Appointments & deadlines", "personal": "Personal", "notifications": "Notifications", "promotions": "Promotions & noise",
}

RECRUITER_DOMAINS = re.compile(
    r"(seek\.com|linkedin\.com|indeed\.|hays\.|roberthalf|michaelpage|pagepersonnel|randstad|hudson|talent|"
    r"greenhouse\.io|lever\.co|workday|smartrecruiters|ashbyhq|jobadder|pageuppeople|bamboohr|myworkday|"
    r"recruit|careers|hiring|jobs?@|adzuna|glassdoor|gradconnection|prosple)", re.I)
RECRUITER_WORDS = re.compile(
    r"\b(interview|your application|application (for|received|update)|candidate|recruit(er|ing|ment)|"
    r"opportunit(y|ies)|role at|position (of|at)|shortlist(ed)?|job offer|offer of employment|assessment centre|"
    r"talent acquisition|hiring (manager|team)|we('d| would) like to (invite|speak)|resume|cv\b)", re.I)
BILL_WORDS = re.compile(
    r"\b(invoice|bill (is )?(ready|due)|your (bill|statement)|amount due|payment (due|reminder|overdue|failed|received)|"
    r"due date|direct debit|overdue|final notice|account balance|renewal (notice|due)|tax invoice|receipt for your payment|"
    r"rent (is )?due|premium)\b", re.I)
APPOINTMENT_WORDS = re.compile(
    r"\b(appointment|booking (confirmed|confirmation|reference)|reservation|meeting (invite|request|scheduled)|"
    r"calendar invite|invitation:|rsvp|deadline|due by|submit by|please (submit|complete) by|reminder:|"
    r"scheduled for|confirm(ed)? your (booking|appointment)|check[- ]in)\b", re.I)
PROMO_WORDS = re.compile(
    r"\b(sale|% off|discount|deal(s)?|newsletter|unsubscribe|limited time|shop now|exclusive offer|promo(tion)?|"
    r"free shipping|webinar|new arrivals|don't miss|flash sale|vip|rewards points)\b", re.I)
URGENT_WORDS = re.compile(
    r"\b(urgent|asap|as soon as possible|immediately|today|by end of day|eod|final notice|overdue|"
    r"action required|time[- ]sensitive|last chance to respond|expires? (today|tomorrow))\b", re.I)
REPLY_WORDS = re.compile(
    r"(\?\s*$|\?\s*\n|\b(please (reply|respond|confirm|let me know|advise|send)|let me know|can you|could you|"
    r"would you|are you (available|free)|what do you think|your thoughts|get back to me|awaiting your|"
    r"look forward to (hearing|your reply)|kindly (confirm|reply|provide))\b)", re.I | re.M)
MARKETING_SUBDOMAIN = re.compile(r"^(email|e|em|mail|mailer|news|newsletter|marketing|campaigns?|customeremail|promo|"
                                 r"offers?|deals|info|hello|engage|go|s|t|m|reply|comms|updates?)\.", re.I)
SALES_PATTERNS = re.compile(
    r"(\d{1,2}\s?% off|save up to|black friday|cyber monday|flash sale|clearance|offer ends|ends (soon|tonight|today)|"
    r"limited[- ]time|try .{0,40} (for )?free|free trial|chance to win|win (big|a|an|up to)|prizes?|sweepstakes|giveaway|"
    r"deals? (are|is) here|wishlist|don't miss|last chance|exclusive (deal|offer)|% discount|coupon|promo code|"
    r"get career ready|you might be missing|recommended for you|new arrivals|shop now|book now and save)", re.I)
TRANSACTIONAL = re.compile(
    r"\b(receipt|tax invoice|invoice (no|number|#)|order (confirmed|#|number)|payment (received|failed|overdue|due)|"
    r"we have not received payment|statement of accounts?|your statement|amount due|interview|your application|"
    r"offer of employment|booking (confirmed|reference)|reservation confirmed|invitation:|verification code|"
    r"one[- ]time (password|code))\b", re.I)
NOTIFICATION_WORDS = re.compile(
    r"\b(key has been (created|deleted)|activate your|verify your (email|account)|password (reset|changed)|"
    r"sign[- ]?in (alert|attempt)|new (login|sign[- ]?in)|security alert|deposit alert|account update|"
    r"has been (created|updated|deleted)|welcome to|your account|subscription (confirmed|renewed)|"
    r"certificate|thank you for your .{0,20}order|review your experience|rate your)\b", re.I)
AUTOMATED_SENDER = re.compile(r"(no-?reply|do-?not-?reply|notifications?@|mailer-daemon|bounce|newsletter|news@|"
                              r"info@|marketing|updates@|alerts?@|digest)", re.I)
IMPORTANT_ATTACHMENT = re.compile(r"(invoice|statement|contract|agreement|offer|letter|resume|cv|payslip|"
                                  r"tax|policy|certificate|receipt|itinerary|ticket|visa|lease|bond)", re.I)


@dataclass
class Triage:
    category: str
    importance: float
    is_important: bool
    urgent: bool
    needs_reply: bool
    deadline: date | None
    reasons: list[str] = field(default_factory=list)
    attachments: list[dict] = field(default_factory=list)
    injection_flags: list[str] = field(default_factory=list)
    confidence: str = "high"


def triage(*, from_addr: str, from_name: str, to: str, subject: str, body: str, labels: list[str],
           attachments: list[dict], headers: dict[str, str], today: date, my_addresses: list[str],
           work_domains: list[str], date_order: str = "DMY") -> Triage:
    text = f"{subject}\n{body[:6000]}"
    reasons: list[str] = []
    automated = bool(AUTOMATED_SENDER.search(from_addr)) or "list-unsubscribe" in headers or \
        headers.get("precedence", "").lower() in ("bulk", "list") or headers.get("auto-submitted", "no") != "no"
    domain = from_addr.rsplit("@", 1)[-1] if "@" in from_addr else ""
    to_me = any(a and a in to.lower() for a in my_addresses)

    # --- signals
    marketing_domain = bool(MARKETING_SUBDOMAIN.search(domain))
    bulk = "list-unsubscribe" in headers or headers.get("precedence", "").lower() in ("bulk", "list")
    promo_text = bool(PROMO_WORDS.search(subject)) or bool(SALES_PATTERNS.search(text[:2500]))
    transactional = bool(TRANSACTIONAL.search(subject)) or bool(TRANSACTIONAL.search(body[:1500]) and not promo_text)
    marketing = (not transactional) and (
        "CATEGORY_PROMOTIONS" in labels or "CATEGORY_SOCIAL" in labels or SALES_PATTERNS.search(subject) is not None
        or (marketing_domain and (bulk or promo_text)) or (bulk and promo_text) or (automated and promo_text))
    # --- category
    if domain and any(domain.endswith(d) for d in work_domains if d):
        category = "work"
    elif marketing:
        category = "promotions"
    elif NOTIFICATION_WORDS.search(subject) and automated or (NOTIFICATION_WORDS.search(subject) and not REPLY_WORDS.search(body[:1500])):
        category = "notifications"
    elif RECRUITER_DOMAINS.search(from_addr) or (RECRUITER_WORDS.search(text) and not (automated and marketing_domain)):
        category = "recruiters"
    elif BILL_WORDS.search(text):
        category = "bills"
    elif APPOINTMENT_WORDS.search(text) or any(a.get("mime") == "text/calendar" for a in attachments):
        category = "appointments"
    elif automated:
        category = "notifications"
    else:
        category = "personal"
    confidence = "low" if (category == "personal" and automated) or (category == "recruiters" and not RECRUITER_DOMAINS.search(from_addr)
                                                                       and automated) else "high"

    # --- deadline: look near deadline language first, then anywhere in the subject
    deadline = None
    for m in re.finditer(r"(due|by|before|deadline|expires?|until|on)\s+([^.\n]{3,40})", text, re.I):
        d, _ = parse_date(m.group(2), today, date_order)
        if d and today - timedelta(days=1) <= d <= today + timedelta(days=120):
            deadline = d
            break
    if category in ("promotions", "notifications"):
        deadline = None  # "sale ends Friday" is not your deadline
    if deadline is None and category in ("bills", "appointments", "recruiters"):
        d, _ = parse_date(subject, today, date_order)
        if d and today <= d <= today + timedelta(days=120):
            deadline = d

    urgent = bool(URGENT_WORDS.search(text)) and category not in ("promotions", "notifications") and (transactional or not automated)
    if deadline and (deadline - today).days <= 2 and category not in ("promotions", "notifications"):
        urgent = True
        reasons.append(f"Deadline {deadline:%d/%m}")
    needs_reply = (not automated and category != "promotions" and bool(REPLY_WORDS.search(body[:4000]))
                   and (to_me or not my_addresses))

    # --- attachments
    atts = []
    for a in attachments:
        imp = bool(IMPORTANT_ATTACHMENT.search(a.get("filename", ""))) or a.get("mime") in ("text/calendar",)
        atts.append({**a, "important": imp})
        if imp:
            reasons.append(f"Attachment: {a.get('filename')}")

    # --- importance (0-100)
    score = {"recruiters": 55, "work": 50, "bills": 50, "appointments": 45, "personal": 35, "notifications": 15,
             "promotions": 5}[category]
    if needs_reply:
        score += 20
        reasons.append("Asks you something")
    if urgent:
        score += 20
        reasons.append("Urgent wording" if URGENT_WORDS.search(text) else "Due very soon")
    if deadline:
        score += 10
    if to_me and not automated:
        score += 5
    if automated and not (category == "bills" and transactional):
        score -= 15
    if "IMPORTANT" in labels:
        score += 5
    score = max(0.0, min(100.0, float(score)))
    if category == "recruiters":
        reasons.insert(0, "Recruiter / job related")
    flags = untrusted.injection_signals(text)
    return Triage(category, score, score >= 55 and category not in ("promotions", "notifications"), urgent, needs_reply,
                  deadline, list(dict.fromkeys(reasons)), atts, flags, confidence)


# --------------------------------------------------------------------------- reply checks

_COMMIT = re.compile(r"\b(i('ll| will) (be there|attend|send|pay|transfer|deliver|sign|accept)|i (can|could) (attend|make it|start)|"
                     r"i accept|i agree|confirmed?|see you (on|at)|i('m| am) available (on|at))\b", re.I)
_MONEY = re.compile(r"\$\s?\d[\d,]*(\.\d{2})?")
_TIME = re.compile(r"\b\d{1,2}(:\d{2})?\s?(am|pm)\b|\b\d{1,2}:\d{2}\b", re.I)


def check_reply(draft: str, thread_text: str, today: date, date_order: str = "DMY") -> dict:
    """Flag anything in a drafted reply that the conversation doesn't support."""
    issues: list[str] = []
    for m in _MONEY.finditer(draft):
        if m.group(0).replace(" ", "") not in thread_text.replace(" ", ""):
            issues.append(f"Mentions an amount ({m.group(0)}) that isn't in the conversation.")
    for m in _TIME.finditer(draft):
        if m.group(0).lower().replace(" ", "") not in thread_text.lower().replace(" ", ""):
            issues.append(f"Mentions a time ({m.group(0)}) that isn't in the conversation.")
    d, frag = parse_date(draft, today, date_order)
    if d and frag and frag.lower() not in thread_text.lower():
        issues.append(f"Mentions a date ({frag}) that isn't in the conversation.")
    if _COMMIT.search(draft):
        issues.append("Makes a commitment (attending, agreeing, sending or paying) - make sure you intend it.")
    if re.search(r"\[[^\]]{2,40}\]", draft):
        issues.append("Contains a placeholder in [brackets] to fill in.")
    return {"issues": issues, "ok": not issues}
