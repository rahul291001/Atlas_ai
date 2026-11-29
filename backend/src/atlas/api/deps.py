"""Shared API dependencies and helpers."""

from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from atlas.config import Settings, get_settings
from atlas.core import audit
from atlas.db import get_session

SessionDep = Depends(get_session)
SettingsDep = Depends(get_settings)


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")


def user_audit(session: Session, action: str, level: str = "amber", detail: str = "", args: dict | None = None,
               result: str = "ok", data_accessed: list[str] | None = None) -> None:
    """Audit an action the user performed directly in the UI."""
    audit.record(session, actor="user", action=action, level=level, result=result, detail=detail,
                 args=args or {}, data_accessed=data_accessed or [])


__all__ = ["SessionDep", "SettingsDep", "Session", "Settings", "not_found", "user_audit"]
