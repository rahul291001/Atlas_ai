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


class GoogleApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def request(settings: Settings, method: str, url: str, *, params: dict | None = None,
            json: Any = None, retries: int = 3) -> Any:
    token = oauth.access_token(settings)
    with httpx.Client(transport=transport, timeout=30) as c:
        for attempt in range(retries):
            r = c.request(method, url, params=params, json=json, headers={"Authorization": f"Bearer {token}"})
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(1.5 * 2 ** attempt)
                continue
            break
    if r.status_code == 401:
        raise GoogleApiError(401, "Google rejected the access token. Reconnect Google in Settings.")
    if r.status_code == 403:
        raise GoogleApiError(403, "Google denied access - the required permission may not have been granted.")
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text[:200])
        except ValueError:
            msg = r.text[:200]
        raise GoogleApiError(r.status_code, f"Google API error {r.status_code}: {msg}")
    return r.json() if r.content else {}
