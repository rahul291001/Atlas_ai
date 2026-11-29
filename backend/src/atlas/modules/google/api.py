"""Google connection endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.api.system import register_integration
from atlas.modules.google import oauth

router = APIRouter(prefix="/api/google", tags=["google"])


@register_integration("google")
def _status(session, settings):
    return oauth.status(settings)


@router.get("/status")
def status(settings: Settings = SettingsDep):
    return {**oauth.status(settings), "login": oauth.login_status()}


@router.post("/connect")
def connect(session: Session = SessionDep, settings: Settings = SettingsDep):
    try:
        url = oauth.start_login(settings)
    except oauth.GoogleAuthError as exc:
        raise HTTPException(400, str(exc))
    except OSError as exc:
        raise HTTPException(409, f"Couldn't open the sign-in listener on port {settings.google_redirect_port}: {exc}")
    user_audit(session, "google_connect_started", "amber", "Started Google sign-in")
    return {"auth_url": url}


@router.post("/disconnect")
def disconnect(session: Session = SessionDep, settings: Settings = SettingsDep):
    oauth.disconnect(settings)
    user_audit(session, "google_disconnect", "red", "Disconnected Google and revoked the token")
    return oauth.status(settings)
