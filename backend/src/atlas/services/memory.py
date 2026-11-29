"""Structured long-term memory.

Kinds are separate on purpose:
  profile     - stable facts about the user (name, location, target roles)
  preference  - how the user wants things done
  project     - ongoing projects/goals
  event       - notable things that happened (history)
  context     - temporary task context; expires
  correction  - "you got X wrong, it is Y" - fed back into future work
Everything is inspectable, editable and deletable from the UI.
"""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from atlas.db import utcnow
from atlas.models import MemoryItem

KINDS = ("profile", "preference", "project", "event", "context", "correction")

# Never persist these, even when asked: secrets do not belong in memory.
_SENSITIVE_RE = re.compile(
    r"\b(password|passcode|pin|cvv|cvc|security code|tax file number|tfn|card number)\b"
    r"|\b(?:\d[ -]?){13,19}\b",
    re.IGNORECASE,
)


class MemoryError_(ValueError):
    pass


def looks_sensitive(text: str) -> bool:
    return bool(_SENSITIVE_RE.search(text))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:120] or "note"


def remember(
    session: Session,
    *,
    kind: str,
    value: str,
    key: str | None = None,
    source: str = "user",
    ttl_hours: int | None = None,
) -> MemoryItem:
    if kind not in KINDS:
        raise MemoryError_(f"unknown memory kind {kind}")
    value = value.strip()
    if not value:
        raise MemoryError_("memory value cannot be empty")
    if looks_sensitive(value) or (key and looks_sensitive(key)):
        raise MemoryError_("refusing to store what looks like a password, PIN or card number")
    key = _slug(key or value[:60])
    item = session.scalar(select(MemoryItem).where(MemoryItem.kind == kind, MemoryItem.key == key))
    expires = utcnow() + timedelta(hours=ttl_hours) if ttl_hours else (
        utcnow() + timedelta(hours=24) if kind == "context" else None
    )
    if item:
        item.value = value
        item.source = source
        item.expires_at = expires
    else:
        item = MemoryItem(kind=kind, key=key, value=value, source=source, expires_at=expires)
        session.add(item)
    session.commit()
    return item


def list_memory(session: Session, kind: str | None = None, query: str | None = None) -> list[MemoryItem]:
    stmt = select(MemoryItem).where(or_(MemoryItem.expires_at.is_(None), MemoryItem.expires_at > utcnow()))
    if kind:
        stmt = stmt.where(MemoryItem.kind == kind)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(or_(MemoryItem.key.ilike(like), MemoryItem.value.ilike(like)))
    return list(session.scalars(stmt.order_by(MemoryItem.kind, MemoryItem.key)))


def get_value(session: Session, kind: str, key: str, default: str = "") -> str:
    item = session.scalar(select(MemoryItem).where(MemoryItem.kind == kind, MemoryItem.key == key))
    return item.value if item else default


def purge_expired(session: Session) -> int:
    expired = list(session.scalars(select(MemoryItem).where(MemoryItem.expires_at <= utcnow())))
    for item in expired:
        session.delete(item)
    session.commit()
    return len(expired)


def context_block(session: Session, max_chars: int = 2500) -> str:
    """Compact memory summary given to the LLM as trusted user context."""
    lines: list[str] = []
    for item in list_memory(session):
        if item.kind == "event":
            continue
        lines.append(f"- [{item.kind}] {item.key.replace('_', ' ')}: {item.value}")
    text = "\n".join(lines)
    return text[:max_chars]


def memory_to_dict(m: MemoryItem) -> dict:
    return {
        "id": m.id,
        "kind": m.kind,
        "key": m.key,
        "value": m.value,
        "source": m.source,
        "expires_at": m.expires_at.isoformat() + "Z" if m.expires_at else None,
        "created_at": m.created_at.isoformat() + "Z",
        "updated_at": m.updated_at.isoformat() + "Z",
    }
