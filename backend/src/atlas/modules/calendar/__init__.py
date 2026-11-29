"""Module E (calendar half) - Google Calendar: read events for plans/briefings; create events only after approval."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from atlas.api.deps import SessionDep, Settings, SettingsDep
from atlas.config import get_settings
from atlas.core.clock import now_local, today, tz
from atlas.core.dates import parse_when
from atlas.core.permissions import Level
from atlas.modules.google import client, oauth
from atlas.modules.google.client import CALENDAR, GoogleApiError
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule
from atlas.services.briefing import Section, register_section, set_calendar_provider
from atlas.tools.base import Tool, ToolContext, ToolResult, register

ERRORS = (oauth.GoogleAuthError, GoogleApiError)


def connected(settings) -> bool:
    st = oauth.status(settings)
    return bool(st.get("connected") and st.get("calendar"))


def list_events(settings, start: date, end: date) -> list[dict[str, Any]]:
    """Events from the primary calendar between start (inclusive) and end (exclusive), local time."""
    t0 = datetime.combine(start, time.min, tz()).isoformat()
    t1 = datetime.combine(end, time.min, tz()).isoformat()
    r = client.request(settings, "GET", f"{CALENDAR}/calendars/primary/events",
                       params={"timeMin": t0, "timeMax": t1, "singleEvents": "true", "orderBy": "startTime",
                               "maxResults": 250})
    out = []
    for e in r.get("items", []):
        if e.get("status") == "cancelled":
            continue
        s, en = e.get("start", {}), e.get("end", {})
        if "dateTime" in s:
            sd = datetime.fromisoformat(s["dateTime"]).astimezone(tz())
            ed = datetime.fromisoformat(en.get("dateTime", s["dateTime"])).astimezone(tz())
            item = {"date": sd.date().isoformat(), "start_time": sd.strftime("%H:%M"), "end_time": ed.strftime("%H:%M"),
                    "all_day": False}
        else:
            item = {"date": s.get("date"), "start_time": None, "end_time": None, "all_day": True}
        out.append({**item, "id": e.get("id"), "title": e.get("summary", "(no title)"), "location": e.get("location", ""),
                    "link": e.get("htmlLink", ""), "attendees": len(e.get("attendees", []))})
    return out


def _plan_provider(session: Session, day: date):
    settings = get_settings()
    if not connected(settings):
        return None
    return list_events(settings, day, day + timedelta(days=1))


set_calendar_provider(_plan_provider)


# ------------------------------------------------------------------ tools

class RangeArgs(BaseModel):
    scope: str = Field(default="today", pattern=r"^(today|tomorrow|week|\d{4}-\d{2}-\d{2})$")


def _range(scope: str) -> tuple[date, date, str]:
    t = today()
    if scope == "today":
        return t, t + timedelta(days=1), "today"
    if scope == "tomorrow":
        return t + timedelta(days=1), t + timedelta(days=2), "tomorrow"
    if scope == "week":
        return t, t + timedelta(days=7), "the next 7 days"
    d = date.fromisoformat(scope)
    return d, d + timedelta(days=1), d.strftime("%a %d %b")


def _events(ctx: ToolContext, a: RangeArgs) -> ToolResult:
    if not connected(ctx.settings):
        return ToolResult.fail("Google Calendar isn't connected. Connect Google in Settings.")
    start, end, label = _range(a.scope)
    try:
        ev = list_events(ctx.settings, start, end)
    except ERRORS as exc:
        return ToolResult.fail(str(exc))
    text = f"{len(ev)} event(s) {label}" + (": " + "; ".join(f"{e['start_time'] or 'all day'} {e['title']}" for e in ev[:8]) if ev else ".")
    return ToolResult(True, text, data=ev, kind="events", external=True, data_accessed=["google calendar"])


register(Tool("list_calendar_events", "calendar", "List Google Calendar events for today, tomorrow, the week or a date.",
              Level.GREEN, RangeArgs, _events, read_only=True))


class EventArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    date: date
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_minutes: int = Field(default=60, ge=5, le=24 * 60)
    location: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def _future(self):
        if self.date < today() - timedelta(days=1):
            raise ValueError("event date is in the past")
        return self


def _create(ctx: ToolContext, a: EventArgs) -> ToolResult:
    if not connected(ctx.settings):
        return ToolResult.fail("Google Calendar isn't connected.")
    body: dict[str, Any] = {"summary": a.title, "location": a.location,
                            "description": (a.description + "\n\nCreated by ATLAS with your approval.").strip()}
    if a.start_time:
        hh, mm = map(int, a.start_time.split(":"))
        s = datetime.combine(a.date, time(hh, mm), tz())
        body["start"] = {"dateTime": s.isoformat(), "timeZone": str(tz())}
        body["end"] = {"dateTime": (s + timedelta(minutes=a.duration_minutes)).isoformat(), "timeZone": str(tz())}
    else:
        body["start"] = {"date": a.date.isoformat()}
        body["end"] = {"date": (a.date + timedelta(days=1)).isoformat()}
    try:
        r = client.request(ctx.settings, "POST", f"{CALENDAR}/calendars/primary/events", json=body)
    except ERRORS as exc:
        return ToolResult.fail(str(exc))
    if not r.get("id"):
        return ToolResult.fail("Google didn't confirm the event was created.")
    return ToolResult(True, f"Added \"{a.title}\" to Google Calendar on {a.date:%a %d %b}" + (f" at {a.start_time}" if a.start_time else "") + ".",
                      data={"id": r["id"], "link": r.get("htmlLink", "")}, data_accessed=["google calendar"])


def _describe(a: EventArgs) -> str:
    when = a.date.strftime("%a %d %b %Y") + (f" {a.start_time} ({a.duration_minutes} min)" if a.start_time else " (all day)")
    return f"Add \"{a.title}\" to Google Calendar on {when}"


def _preview(ctx: ToolContext, a: EventArgs) -> dict:
    clashes = []
    if connected(ctx.settings):
        try:
            clashes = [e for e in list_events(ctx.settings, a.date, a.date + timedelta(days=1))
                       if a.start_time and e["start_time"] and e["start_time"] <= a.start_time < (e["end_time"] or "24:00")]
        except ERRORS:
            pass
    return {"event": a.model_dump(mode="json"), "clashes": clashes}


register(Tool("create_calendar_event", "calendar", "Propose a Google Calendar event; it is only created after your approval.",
              Level.RED, EventArgs, _create, describe=_describe, preview=_preview))


# ------------------------------------------------------------------ rules

@rule(31, "calendar_list")
def _r_list(text: str, env: RuleEnv):
    if not re.search(r"\b(calendar|events?|meetings?|schedule)\b", text, re.I) or re.search(r"\b(add|create|schedule a|book|put)\b", text, re.I):
        return None
    if not re.search(r"\b(what'?s|show|list|any|my|check)\b", text, re.I):
        return None
    scope = "tomorrow" if re.search(r"tomorrow", text, re.I) else "week" if re.search(r"week", text, re.I) else "today"
    return [PlannedCall("list_calendar_events", {"scope": scope}, "list calendar events")]


@rule(12, "calendar_add")
def _r_add(text: str, env: RuleEnv):
    m = re.match(r"^(?:add|put|create|schedule|book)\s+(?:an?\s+)?(?:event|meeting|appointment)?\s*(.+?)\s+(?:to|in|on)\s+(?:my\s+)?calendar\b(.*)$", text, re.I) \
        or re.match(r"^(?:add|create|schedule|book)\s+(?:an?\s+)?(?:calendar\s+)?(?:event|meeting|appointment)[:\s]+(.+)$", text, re.I)
    if not m:
        return None
    raw = " ".join(g for g in m.groups() if g)
    when = parse_when(raw, env.today, env.date_order)
    title = raw
    for frag in when.matched:
        title = title.replace(frag, " ")
    title = re.sub(r"\s+", " ", re.sub(r"\b(on|at|for|this|next)\s*$", "", title.strip(), flags=re.I)).strip(" ,.-")
    if not when.date or not title:
        return None
    args = {"title": title[:1].upper() + title[1:], "date": when.date.isoformat()}
    if when.time:
        args["start_time"] = when.time
    return [PlannedCall("create_calendar_event", args, "calendar event (needs approval)")]


# ------------------------------------------------------------------ briefing

@register_section(15)
def _calendar_section(session: Session) -> Section:
    settings = get_settings()
    if not connected(settings):
        return Section("calendar", "Calendar", [], status="not_connected", note="Connect Google to include your calendar.")
    now = now_local().strftime("%H:%M")
    ev = [e for e in list_events(settings, today(), today() + timedelta(days=1)) if e["all_day"] or (e["end_time"] or "") >= now]
    return Section("calendar", "Calendar", ev, headline=f"{len(ev)} calendar event(s) today" if ev else None)


# ------------------------------------------------------------------ api

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.get("/events")
def events(start: date | None = None, days: int = 7, settings: Settings = SettingsDep):
    if not connected(settings):
        return {"connected": False, "events": []}
    s = start or today()
    try:
        return {"connected": True, "events": list_events(settings, s, s + timedelta(days=max(1, min(days, 62))))}
    except ERRORS as exc:
        raise HTTPException(400, str(exc))


class Proposal(EventArgs):
    pass


@router.post("/propose")
def propose(body: Proposal, session: Session = SessionDep, settings: Settings = SettingsDep):
    """Create an approval request for a new event (nothing is added until approved)."""
    from atlas.tools.base import execute

    ctx = ToolContext(session=session, settings=settings, actor="user", request=f"Add {body.title} to calendar")
    return execute(ctx, "create_calendar_event", body.model_dump(mode="json")).to_dict()
