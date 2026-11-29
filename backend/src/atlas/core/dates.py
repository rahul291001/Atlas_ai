"""Deterministic natural-language date and time parsing.

Handles the phrases people actually type when creating tasks: "today",
"tomorrow", "friday", "next monday", "in 3 days", "end of month", "5/12",
"5 Dec", "2026-12-05", "at 3pm", "15:30". Ambiguous numeric dates follow the
configured ``date_order`` (DMY for Australia). No LLM is involved.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WD = {d: i for i, d in enumerate(WEEKDAYS)} | {d[:3]: i for i, d in enumerate(WEEKDAYS)} | {
    "tues": 1, "wed": 2, "thur": 3, "thurs": 3}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m} | {
    m.lower(): i for i, m in enumerate(calendar.month_abbr) if m} | {"sept": 9}

_MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
_WD_RE = "|".join(sorted(_WD, key=len, reverse=True))


@dataclass
class ParsedWhen:
    date: date | None
    time: str | None  # "HH:MM"
    matched: list[str]  # text fragments consumed, so callers can strip them from a title


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _future_year(today: date, m: int, d: int) -> date | None:
    """Dates without a year mean the next occurrence (today counts)."""
    cand = _safe_date(today.year, m, d)
    if cand and cand < today:
        cand = _safe_date(today.year + 1, m, d)
    return cand


_PATTERNS: list[tuple[str, str]] = [
    ("iso", r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"),
    ("numeric", r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b"),
    ("day_month", rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_RE})\.?(?:,?\s+(\d{{4}}))?\b"),
    ("month_day", rf"\b({_MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b"),
    ("in_n", r"\bin\s+(\d{1,3}|a|an|one|two|three|four|five|six|seven)\s+(day|days|week|weeks|month|months)\b"),
    ("rel", r"\b(today|tonight|tomorrow|tmrw|tmr|day after tomorrow)\b"),
    ("next_week", r"\b(next week|this weekend|end of (?:the )?week|end of (?:the )?month|next month)\b"),
    ("weekday", rf"\b(?:(this|next|on)\s+)?({_WD_RE})\b"),
]
_WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}

_TIME_RE = re.compile(
    r"\b(?:at\s+)?(?:(\d{1,2})(?::(\d{2}))?\s*(am|pm)|(\d{1,2}):(\d{2})|(noon|midday|midnight))\b",
    re.IGNORECASE,
)


def parse_time(text: str) -> tuple[str | None, str]:
    m = _TIME_RE.search(text)
    if not m:
        return None, ""
    if m.group(6):
        word = m.group(6).lower()
        return ("00:00" if word == "midnight" else "12:00"), m.group(0)
    if m.group(3):
        h = int(m.group(1))
        mi = int(m.group(2) or 0)
        if not 1 <= h <= 12 or mi > 59:
            return None, ""
        ampm = m.group(3).lower()
        h = (h % 12) + (12 if ampm == "pm" else 0)
        return f"{h:02d}:{mi:02d}", m.group(0)
    h, mi = int(m.group(4)), int(m.group(5))
    if h > 23 or mi > 59:
        return None, ""
    return f"{h:02d}:{mi:02d}", m.group(0)


def parse_date(text: str, today: date, date_order: str = "DMY") -> tuple[date | None, str]:
    low = text.lower()
    for kind, pattern in _PATTERNS:
        m = re.search(pattern, low)
        if not m:
            continue
        g = m.groups()
        result: date | None = None
        if kind == "iso":
            result = _safe_date(int(g[0]), int(g[1]), int(g[2]))
        elif kind == "numeric":
            a, b = int(g[0]), int(g[1])
            d, mo = (a, b) if date_order.upper().startswith("D") else (b, a)
            if g[2]:
                y = int(g[2])
                y = y + 2000 if y < 100 else y
                result = _safe_date(y, mo, d)
            else:
                result = _future_year(today, mo, d)
        elif kind == "day_month":
            mo = MONTHS[g[1]]
            result = _safe_date(int(g[2]), mo, int(g[0])) if g[2] else _future_year(today, mo, int(g[0]))
        elif kind == "month_day":
            mo = MONTHS[g[0]]
            result = _safe_date(int(g[2]), mo, int(g[1])) if g[2] else _future_year(today, mo, int(g[1]))
        elif kind == "in_n":
            n = int(g[0]) if g[0].isdigit() else _WORDNUM[g[0]]
            unit = g[1]
            if unit.startswith("day"):
                result = today + timedelta(days=n)
            elif unit.startswith("week"):
                result = today + timedelta(weeks=n)
            else:
                result = _add_months(today, n)
        elif kind == "rel":
            word = g[0]
            offset = {"today": 0, "tonight": 0, "tomorrow": 1, "tmrw": 1, "tmr": 1, "day after tomorrow": 2}[word]
            result = today + timedelta(days=offset)
        elif kind == "next_week":
            phrase = g[0]
            if phrase == "next week":
                result = today + timedelta(days=7 - today.weekday())  # next Monday
            elif phrase == "this weekend":
                result = today + timedelta(days=(5 - today.weekday()) % 7)
            elif phrase.startswith("end of") and "week" in phrase:
                result = today + timedelta(days=(4 - today.weekday()) % 7)  # Friday
            elif phrase.startswith("end of"):
                result = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
            else:
                result = _add_months(today.replace(day=1), 1)
        elif kind == "weekday":
            qualifier, wd = g[0], _WD[g[1]]
            delta = (wd - today.weekday()) % 7
            if qualifier == "next":
                delta = delta + 7 if delta == 0 else delta
                # "next friday" said on a Monday means the Friday of next week
                if delta < 7 and wd > today.weekday():
                    delta += 7
            elif delta == 0:
                delta = 0 if qualifier == "this" else 7
            result = today + timedelta(days=delta)
        if result is not None:
            return result, text[m.start():m.end()]
    return None, ""


def parse_when(text: str, today: date, date_order: str = "DMY") -> ParsedWhen:
    t, t_match = parse_time(text)
    remaining = text.replace(t_match, " ") if t_match else text
    d, d_match = parse_date(remaining, today, date_order)
    if t and d is None and "tonight" not in text.lower():
        d = today
    return ParsedWhen(d, t, [x for x in (d_match, t_match) if x])
