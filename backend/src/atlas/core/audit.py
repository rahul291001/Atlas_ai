"""Append-only audit log."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from atlas.models import AuditEvent


def _clip(value: str | None, limit: int = 4000) -> str | None:
    if value is None:
        return None
    return value if len(value) <= limit else value[:limit] + "…"


def record(
    session: Session,
    *,
    actor: str,
    action: str,
    level: str,
    result: str,
    request: str = "",
    args: dict[str, Any] | None = None,
    data_accessed: list[str] | None = None,
    approval_status: str = "not_required",
    approval_id: int | None = None,
    detail: str = "",
    error: str | None = None,
    conversation_id: int | None = None,
    duration_ms: int | None = None,
    commit: bool = True,
) -> AuditEvent:
    event = AuditEvent(
        actor=actor,
        action=action,
        level=str(level),
        result=result,
        request=_clip(request, 2000) or "",
        args=_redact(args or {}),
        data_accessed=data_accessed or [],
        approval_status=approval_status,
        approval_id=approval_id,
        detail=_clip(detail) or "",
        error=_clip(error),
        conversation_id=conversation_id,
        duration_ms=duration_ms,
    )
    session.add(event)
    if commit:
        session.commit()
    return event


_SECRET_KEYS = ("password", "token", "secret", "key", "authorization")
_LONG_TEXT = 1500


def _redact(args: dict[str, Any]) -> dict[str, Any]:
    """Keep the audit log useful without copying secrets or whole documents into it."""
    out: dict[str, Any] = {}
    for k, v in args.items():
        if any(s in k.lower() for s in _SECRET_KEYS):
            out[k] = "[redacted]"
        elif isinstance(v, str) and len(v) > _LONG_TEXT:
            out[k] = v[:_LONG_TEXT] + f"… [{len(v)} chars]"
        else:
            out[k] = v
    return out
