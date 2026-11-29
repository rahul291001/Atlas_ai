"""Minimal authenticated Google REST client (Gmail + Calendar) over httpx."""

from __future__ import annotations

import time
from typing import Any

import httpx

from atlas.config import Settings
from atlas.modules.google import oauth

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3"

# Tests replace this with an httpx.MockTransport.
transport: httpx.BaseTransport | None = None


RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED", "quotaExceeded"}


def _reason(r: httpx.Response) -> str:
    try:
        err = r.json().get("error", {})
    except ValueError:
        return ""
    for e in err.get("errors", []) or []:
        if e.get("reason"):
            return e["reason"]
    for d in err.get("details", []) or []:
        if d.get("reason"):
            return d["reason"]
    return err.get("status", "")


class GoogleApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def request(settings: Settings, method: str, url: str, *, params: dict | None = None,
            json: Any = None, retries: int = 3) -> Any:
    token = oauth.access_token(settings)
    with httpx.Client(transport=transport, timeout=30) as c:
        for attempt in range(retries + 2):
            r = c.request(method, url, params=params, json=json, headers={"Authorization": f"Bearer {token}"})
            # Gmail signals per-user rate limits as 403 (not 429): back off and retry those too.
            limited = r.status_code == 403 and _reason(r) in RATE_LIMIT_REASONS
            if (r.status_code in (429, 500, 502, 503, 504) or limited) and attempt < retries + 1:
                time.sleep(min(30.0, 1.5 * 2 ** attempt))
                continue
            break
    if r.status_code == 401:
        raise GoogleApiError(401, "Google rejected the access token. Reconnect Google in Settings.")
    if r.status_code == 403:
        reason = _reason(r)
        if reason in RATE_LIMIT_REASONS:
            raise GoogleApiError(403, "Google is rate-limiting requests right now; ATLAS will try again on the next sync.")
        if reason in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"):
            raise GoogleApiError(403, "Google denied access - a required permission wasn't granted. Reconnect Google and tick every box.")
        raise GoogleApiError(403, f"Google refused the request ({reason or 'forbidden'}).")
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text[:200])
        except ValueError:
            msg = r.text[:200]
        raise GoogleApiError(r.status_code, f"Google API error {r.status_code}: {msg}")
    return r.json() if r.content else {}
