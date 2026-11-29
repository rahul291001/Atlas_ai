"""Conversational assistant endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from atlas.api.deps import Session, SessionDep, Settings, SettingsDep
from atlas.models import Conversation, Message
from atlas.orchestrator import engine

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    conversation_id: int | None = None


def message_to_dict(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "steps": m.steps or [], "planner": m.planner,
            "created_at": m.created_at.isoformat() + "Z"}


@router.post("/message")
def send_message(body: MessageIn, session: Session = SessionDep, settings: Settings = SettingsDep):
    turn = engine.handle(session, settings, body.text, body.conversation_id)
    msg = session.get(Message, turn.message_id)
    return {"conversation_id": turn.conversation_id, "planner": turn.planner, "duration_ms": turn.duration_ms,
            "message": message_to_dict(msg)}


@router.get("/conversations")
def conversations(session: Session = SessionDep):
    rows = session.scalars(select(Conversation).order_by(Conversation.updated_at.desc()).limit(100))
    return [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat() + "Z"} for c in rows]


@router.get("/conversations/{cid}")
def conversation(cid: int, session: Session = SessionDep):
    c = session.get(Conversation, cid)
    if not c:
        raise HTTPException(404, "conversation not found")
    return {"id": c.id, "title": c.title, "messages": [message_to_dict(m) for m in c.messages]}


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: int, session: Session = SessionDep):
    c = session.get(Conversation, cid)
    if not c:
        raise HTTPException(404, "conversation not found")
    session.delete(c)
    session.commit()
