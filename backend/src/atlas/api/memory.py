"""Memory inspection and editing."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from atlas.api.deps import Session, SessionDep, user_audit
from atlas.models import MemoryItem
from atlas.services import memory as svc

router = APIRouter(prefix="/api/memory", tags=["memory"])
Kind = Literal["profile", "preference", "project", "event", "context", "correction"]


class MemoryIn(BaseModel):
    kind: Kind
    value: str = Field(min_length=1, max_length=4000)
    key: str | None = Field(default=None, max_length=120)


class MemoryPatch(BaseModel):
    value: str = Field(min_length=1, max_length=4000)


@router.get("")
def list_memory(kind: Kind | None = None, q: str | None = None, session: Session = SessionDep):
    return [svc.memory_to_dict(m) for m in svc.list_memory(session, kind=kind, query=q)]


@router.post("", status_code=201)
def add_memory(body: MemoryIn, session: Session = SessionDep):
    try:
        m = svc.remember(session, kind=body.kind, value=body.value, key=body.key, source="user")
    except svc.MemoryError_ as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "remember", "amber", f"Stored {m.kind}/{m.key}", data_accessed=["memory"])
    return svc.memory_to_dict(m)


@router.patch("/{mid}")
def edit_memory(mid: int, body: MemoryPatch, session: Session = SessionDep):
    m = session.get(MemoryItem, mid)
    if not m:
        raise HTTPException(404, "memory not found")
    if svc.looks_sensitive(body.value):
        raise HTTPException(400, "refusing to store what looks like a password, PIN or card number")
    m.value = body.value.strip()
    m.source = "user"
    session.commit()
    user_audit(session, "edit_memory", "amber", f"Edited {m.kind}/{m.key}", data_accessed=["memory"])
    return svc.memory_to_dict(m)


@router.delete("/{mid}", status_code=204)
def delete_memory(mid: int, session: Session = SessionDep):
    m = session.get(MemoryItem, mid)
    if not m:
        raise HTTPException(404, "memory not found")
    label = f"{m.kind}/{m.key}"
    session.delete(m)
    session.commit()
    user_audit(session, "forget", "red", f"User deleted memory {label}", data_accessed=["memory"])
