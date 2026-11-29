"""Opportunity sources - official public APIs only, low volume, cached.

* Freelancer.com public projects API (read-only listing of active projects).
* Hacker News "Freelancer? Seeking freelancer?" monthly thread via the Algolia HN API.
* Remotive contract/freelance roles (public API).
* Frankfurter (ECB reference rates) for currency conversion to AUD.
ATLAS never bids, messages clients or logs in to these platforms.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from atlas.modules.career.sources import USER_AGENT, strip_html

_cache: dict[str, tuple[float, object]] = {}


class SourceError(RuntimeError):
    pass


@dataclass
class OppData:
    kind: str
    source: str
    external_id: str
    title: str
    description: str = ""
    url: str = ""
    budget_min: float | None = None
    budget_max: float | None = None
    currency: str = "AUD"
    budget_type: str = "unknown"
    skills: list[str] = field(default_factory=list)
    bids: int | None = None
    avg_bid: float | None = None
    posted_at: datetime | None = None


def _get(url: str, params: dict, ttl: int, timeout: float = 25) -> dict:
    key = url + repr(sorted(params.items()))
    if key in _cache and time.time() - _cache[key][0] < ttl:
        return _cache[key][1]  # type: ignore[return-value]
    try:
        r = httpx.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise SourceError(f"{url.split('/')[2]} request failed ({type(exc).__name__})") from exc
    if r.status_code >= 400:
        raise SourceError(f"{url.split('/')[2]} returned {r.status_code}")
    data = r.json()
    _cache[key] = (time.time(), data)
    return data


# ------------------------------------------------------------------ FX

_FALLBACK_PER_AUD = {"AUD": 1.0}


def aud_rates() -> dict[str, float]:
    """Units of each currency per 1 AUD (daily ECB rates)."""
    try:
        d = _get("https://api.frankfurter.dev/v1/latest", {"base": "AUD"}, ttl=12 * 3600)
        rates = {k.upper(): float(v) for k, v in d.get("rates", {}).items()}
        rates["AUD"] = 1.0
        return rates
    except (SourceError, ValueError):
        return dict(_FALLBACK_PER_AUD)


def midpoint(lo: float | None, hi: float | None) -> float | None:
    if lo is None and hi is None:
        return None
    lo = lo if lo is not None else hi
    hi = hi if hi is not None else lo
    return (lo + hi) / 2


def to_aud(amount: float | None, currency: str, rates: dict[str, float]) -> float | None:
    if amount is None:
        return None
    r = rates.get(currency.upper())
    return round(amount / r, 2) if r else None


# ------------------------------------------------------------------ Freelancer

def freelancer_projects(query: str, limit: int = 30) -> list[OppData]:
    d = _get("https://www.freelancer.com/api/projects/0.1/projects/active/",
             {"query": query, "limit": min(limit, 50), "job_details": "true", "full_description": "true",
              "sort_field": "time_updated"}, ttl=1800)
    out = []
    for p in d.get("result", {}).get("projects", []):
        b = p.get("budget") or {}
        stats = p.get("bid_stats") or {}
        seo = p.get("seo_url") or ""
        out.append(OppData(
            kind="freelance", source="freelancer", external_id=str(p.get("id")), title=p.get("title", "")[:300],
            description=strip_html(p.get("description") or p.get("preview_description") or "")[:20000],
            url=f"https://www.freelancer.com/projects/{seo}" if seo else "",
            budget_min=b.get("minimum"), budget_max=b.get("maximum"),
            currency=(p.get("currency") or {}).get("code", "USD"), budget_type=p.get("type") or "fixed",
            skills=[j.get("name", "") for j in p.get("jobs") or []][:15], bids=stats.get("bid_count"),
            avg_bid=stats.get("bid_avg"),
            posted_at=datetime.fromtimestamp(p["time_submitted"], UTC).replace(tzinfo=None) if p.get("time_submitted") else None,
        ))
    return out


# ------------------------------------------------------------------ Hacker News

def hn_seeking_freelancer(query: str, limit: int = 20, max_age_days: int = 60) -> list[OppData]:
    """Comments in the latest monthly 'Freelancer? Seeking freelancer?' thread that are SEEKING FREELANCER posts."""
    s = _get("https://hn.algolia.com/api/v1/search_by_date",
             {"query": "Freelancer Seeking freelancer", "tags": "story,author_whoishiring", "hitsPerPage": 10}, ttl=6 * 3600)
    story = next((h for h in s.get("hits", []) if h.get("title", "").startswith("Ask HN: Freelancer?")), None)
    if not story:
        return []
    created = datetime.fromisoformat(story["created_at"].replace("Z", "+00:00"))
    if (datetime.now(UTC) - created).days > max_age_days:
        return []  # thread too old to be useful
    c = _get("https://hn.algolia.com/api/v1/search", {"tags": f"comment,story_{story['objectID']}", "query": query,
                                                       "hitsPerPage": 100}, ttl=6 * 3600)
    out = []
    for h in c.get("hits", []):
        text = strip_html(h.get("comment_text") or "")
        if not re.match(r"\s*SEEKING FREELANCER", text, re.I):
            continue
        first = text.splitlines()[0][:200]
        out.append(OppData(kind="freelance", source="hn", external_id=str(h.get("objectID")),
                           title=re.sub(r"^\s*SEEKING FREELANCER\s*[|:-]?\s*", "", first, flags=re.I)[:300] or "HN freelance request",
                           description=text[:8000], url=f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                           posted_at=datetime.fromisoformat(h["created_at"].replace("Z", "+00:00")).replace(tzinfo=None)))
        if len(out) >= limit:
            break
    return out


# ------------------------------------------------------------------ demand signals

def freelancer_demand(query: str) -> dict:
    """How many active projects match a query, and their typical competition/budget."""
    try:
        projects = freelancer_projects(query, 50)
        total = _get("https://www.freelancer.com/api/projects/0.1/projects/active/",
                     {"query": query, "limit": 1}, ttl=3600).get("result", {}).get("total_count")
    except SourceError as exc:
        return {"query": query, "error": str(exc)}
    rates = aud_rates()
    budgets = sorted(b for b in (to_aud(midpoint(p.budget_min, p.budget_max), p.currency, rates)
                                 for p in projects if p.budget_type == "fixed") if b)
    bids = sorted(p.bids for p in projects if p.bids is not None)
    return {
        "query": query, "active_projects": total if isinstance(total, int) else len(projects),
        "sampled": len(projects),
        "median_budget_aud": budgets[len(budgets) // 2] if budgets else None,
        "median_bids": bids[len(bids) // 2] if bids else None,
    }
