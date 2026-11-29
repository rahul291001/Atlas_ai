"""Job sources. Only official APIs and pages the user explicitly asks to import.

* Adzuna  - official REST API (free key). Ads are summaries; links go to the full ad.
* Remotive - official public API for remote jobs. Their terms ask for low request
  volume and a link back, so results are cached for 6 hours and the source URL is kept.
* URL import - fetches one page the user supplies (no crawling), preferring the
  schema.org JobPosting data many job sites embed. Private/internal addresses are refused.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlparse

import httpx

from atlas.config import Settings

USER_AGENT = "ATLAS-personal-job-assistant/0.1 (+local, non-commercial)"
_cache: dict[str, tuple[float, list]] = {}


class SourceError(RuntimeError):
    pass


@dataclass
class JobData:
    source: str
    external_id: str
    title: str
    company: str = ""
    location: str = ""
    url: str = ""
    description: str = ""
    description_is_snippet: bool = False
    salary_min: float | None = None
    salary_max: float | None = None
    salary_text: str = ""
    employment_type: str = ""
    work_arrangement: str = ""
    posted_at: date | None = None
    extra: dict = field(default_factory=dict)


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "\n• ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _salary_text(lo: float | None, hi: float | None, predicted: bool = False) -> str:
    if not lo and not hi:
        return ""
    if lo and hi and abs(hi - lo) > 1:
        s = f"${lo:,.0f}–${hi:,.0f}"
    else:
        s = f"${(hi or lo):,.0f}"
    return s + (" (estimate)" if predicted else "")


# ------------------------------------------------------------------ Adzuna

def adzuna_configured(settings: Settings) -> bool:
    return bool(settings.adzuna_app_id and settings.adzuna_app_key)


def search_adzuna(settings: Settings, what: str, where: str = "Melbourne", count: int = 20,
                  max_days_old: int = 30) -> list[JobData]:
    if not adzuna_configured(settings):
        raise SourceError("Adzuna API keys are not configured (ATLAS_ADZUNA_APP_ID / ATLAS_ADZUNA_APP_KEY).")
    key = f"adzuna|{what}|{where}|{count}"
    if key in _cache and time.time() - _cache[key][0] < 1800:
        return _cache[key][1]
    params = {
        "app_id": settings.adzuna_app_id, "app_key": settings.adzuna_app_key, "what": what, "where": where,
        "results_per_page": min(count, 50), "max_days_old": max_days_old, "sort_by": "relevance",
        "content-type": "application/json",
    }
    r = None
    for attempt in range(3):  # Adzuna occasionally returns a transient 5xx
        try:
            r = httpx.get(f"https://api.adzuna.com/v1/api/jobs/{settings.adzuna_country}/search/1", params=params,
                          headers={"User-Agent": USER_AGENT}, timeout=20)
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise SourceError(f"Adzuna request failed: {type(exc).__name__}") from exc
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code < 500:
            break
        time.sleep(1.5 * (attempt + 1))
    if r.status_code in (401, 403):
        raise SourceError("Adzuna rejected the API key.")
    if r.status_code >= 400:
        raise SourceError(f"Adzuna error {r.status_code}.")
    out = []
    for j in r.json().get("results", []):
        lo, hi = j.get("salary_min"), j.get("salary_max")
        predicted = str(j.get("salary_is_predicted", "0")) == "1"
        created = j.get("created")
        out.append(JobData(
            source="adzuna", external_id=str(j.get("id")), title=strip_html(j.get("title", "")),
            company=(j.get("company") or {}).get("display_name", ""),
            location=(j.get("location") or {}).get("display_name", ""), url=j.get("redirect_url", ""),
            description=strip_html(j.get("description", "")), description_is_snippet=True,
            # Predicted salaries are Adzuna's estimate, not the employer's offer: keep them out of scoring.
            salary_min=None if predicted else lo, salary_max=None if predicted else hi,
            salary_text=_salary_text(lo, hi, predicted),
            employment_type=" ".join(x for x in (j.get("contract_time"), j.get("contract_type")) if x).replace("_", " "),
            posted_at=datetime.fromisoformat(created.replace("Z", "+00:00")).date() if created else None,
            extra={"category": (j.get("category") or {}).get("label", "")},
        ))
    _cache[key] = (time.time(), out)
    return out


# ------------------------------------------------------------------ Remotive

_REMOTE_OK_LOC = re.compile(r"worldwide|anywhere|australia|apac|asia|oceania|new zealand|global", re.I)


def search_remotive(query: str, count: int = 30) -> list[JobData]:
    key = f"remotive|{query}"
    if key in _cache and time.time() - _cache[key][0] < 6 * 3600:
        return _cache[key][1][:count]
    try:
        r = httpx.get("https://remotive.com/api/remote-jobs", params={"search": query, "limit": 100},
                      headers={"User-Agent": USER_AGENT}, timeout=25)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise SourceError(f"Remotive request failed: {type(exc).__name__}") from exc
    out = []
    for j in r.json().get("jobs", []):
        loc = j.get("candidate_required_location", "") or ""
        if loc and not _REMOTE_OK_LOC.search(loc):
            continue  # restricted to other regions
        pub = j.get("publication_date")
        out.append(JobData(
            source="remotive", external_id=str(j.get("id")), title=j.get("title", ""), company=j.get("company_name", ""),
            location=f"Remote ({loc})" if loc else "Remote", url=j.get("url", ""),
            description=strip_html(j.get("description", "")), salary_text=j.get("salary", "") or "",
            employment_type=(j.get("job_type") or "").replace("_", " "), work_arrangement="remote",
            posted_at=datetime.fromisoformat(pub[:19]).date() if pub else None,
            extra={"tags": j.get("tags", []), "credit": "Remotive"},
        ))
    _cache[key] = (time.time(), out)
    return out[:count]


# ------------------------------------------------------------------ URL import

def _assert_public(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise SourceError("Only http(s) links can be imported.")
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except socket.gaierror as exc:
        raise SourceError("That address could not be resolved.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise SourceError("Refusing to fetch an internal or private address.")


def fetch_url(url: str) -> JobData:
    _assert_public(url)
    try:
        with httpx.Client(follow_redirects=False, timeout=20, headers={"User-Agent": USER_AGENT}) as c:
            r = c.get(url)
            hops = 0
            while r.is_redirect and hops < 4:
                nxt = str(r.next_request.url) if r.next_request else ""
                _assert_public(nxt)
                r = c.get(nxt)
                hops += 1
    except httpx.HTTPError as exc:
        raise SourceError(f"Couldn't fetch that page ({type(exc).__name__}).") from exc
    if r.status_code in (401, 403, 429):
        raise SourceError("That site blocks automated access. Copy the job description and paste it instead.")
    if r.status_code >= 400:
        raise SourceError(f"The page returned an error ({r.status_code}).")
    body = r.text[:3_000_000]
    posting = _jsonld_jobposting(body)
    if posting:
        return posting_to_job(posting, url)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", body)
    text = strip_html(re.sub(r"(?is)<(nav|header|footer)[^>]*>.*?</\1>", " ", body))
    if len(text) < 300:
        raise SourceError("Couldn't find the job description on that page. Paste the text instead.")
    return JobData("url", url, html.unescape(title.group(1)).strip()[:300] if title else "Imported job", url=url,
                   description=text[:30000])


def _jsonld_jobposting(body: str) -> dict | None:
    for m in re.finditer(r'(?is)<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', body):
        try:
            data = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                if item.get("@type") in ("JobPosting", ["JobPosting"]):
                    return item
                stack.extend(v for v in item.values() if isinstance(v, (list, dict)))
            elif isinstance(item, list):
                stack.extend(item)
    return None


def posting_to_job(p: dict, url: str) -> JobData:
    org = p.get("hiringOrganization") or {}
    loc = p.get("jobLocation") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    addr = (loc.get("address") or {}) if isinstance(loc, dict) else {}
    location = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry")
                                      if isinstance(addr.get("addressCountry"), str) else None) if x)
    sal = p.get("baseSalary") or {}
    val = sal.get("value") if isinstance(sal, dict) else None
    lo = hi = None
    if isinstance(val, dict):
        lo, hi = val.get("minValue"), val.get("maxValue") or val.get("value")
        unit = (val.get("unitText") or "YEAR").upper()
        mult = {"HOUR": 38 * 52, "DAY": 5 * 52, "WEEK": 52, "MONTH": 12}.get(unit, 1)
        lo = float(lo) * mult if lo else None
        hi = float(hi) * mult if hi else None
    posted = p.get("datePosted")
    arrangement = "remote" if str(p.get("jobLocationType", "")).upper() == "TELECOMMUTE" else ""
    return JobData(
        source="url", external_id=url, title=html.unescape(p.get("title", "Imported job"))[:300],
        company=org.get("name", "") if isinstance(org, dict) else str(org), location=location, url=url,
        description=strip_html(p.get("description", ""))[:30000], salary_min=lo, salary_max=hi,
        salary_text=_salary_text(lo, hi), employment_type=str(p.get("employmentType", "")).replace("_", " ").lower(),
        work_arrangement=arrangement, posted_at=date.fromisoformat(posted[:10]) if isinstance(posted, str) and len(posted) >= 10 else None,
    )


SALARY_RX = re.compile(r"\$\s?(\d{2,3})(?:,?(\d{3})|k)\b(?:\s*(?:-|–|to)\s*\$?\s?(\d{2,3})(?:,?(\d{3})|k)\b)?", re.I)


def parse_pasted(text: str) -> JobData:
    """Best-effort fields from pasted text (the user can edit them afterwards)."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    title = lines[0][:300] if lines else "Pasted job"
    company = ""
    location = ""
    for ln in lines[1:6]:
        if not company and re.search(r"\b(pty|ltd|limited|group|bank|university|council|services|solutions|technologies|consulting)\b", ln, re.I):
            company = ln[:200]
        if not location and re.search(r"\b(melbourne|sydney|brisbane|perth|adelaide|canberra|hobart|darwin|remote|vic|nsw|qld)\b", ln, re.I):
            location = ln[:200]
    lo = hi = None
    m = SALARY_RX.search(text)
    if m:
        def val(a, b):
            return float(a) * 1000 if b is None else float(a + b)
        lo = val(m.group(1), m.group(2))
        hi = val(m.group(3), m.group(4)) if m.group(3) else None
    import hashlib

    return JobData("manual", hashlib.sha1(text.encode()).hexdigest()[:20], title, company, location,
                   description=text[:30000], salary_min=lo, salary_max=hi, salary_text=_salary_text(lo, hi))
