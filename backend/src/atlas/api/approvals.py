"""Approval queue: the only path by which RED actions execute."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from atlas.api.deps import Session, SessionDep, Settings, SettingsDep
from atlas.models import Approval
from atlas.tools.base import ToolContext, decide

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


def approval_to_dict(a: Approval) -> dict[str, Any]:
    return {
        "id": a.id,
        "created_at": a.created_at.isoformat() + "Z",
        "tool": a.tool,
        "args": a.args,
        "summary": a.summary,
        "preview": a.preview,
        "level": a.level,
        "status": a.status,
        "requested_by": a.requested_by,
        "request": a.request,
        "decided_at": a.decided_at.isoformat() + "Z" if a.decided_at else None,
        "result": a.result,
        "error": a.error,
    }


class Decision(BaseModel):
    approve: bool
    edited_args: dict[str, Any] | None = None


@router.get("")
def list_approvals(status: str | None = "pending", session: Session = SessionDep):
    stmt = select(Approval).order_by(Approval.id.desc()).limit(200)
    if status and status != "all":
        stmt = stmt.where(Approval.status == status)
    return [approval_to_dict(a) for a in session.scalars(stmt)]


@router.get("/{approval_id}")
def get_approval(approval_id: int, session: Session = SessionDep):
    a = session.get(Approval, approval_id)
    if not a:
        raise HTTPException(404, "approval not found")
    return approval_to_dict(a)


@router.post("/{approval_id}/decision")
def decide_approval(approval_id: int, body: Decision, session: Session = SessionDep,
                    settings: Settings = SettingsDep):
    ctx = ToolContext(session=session, settings=settings, actor="user")
    outcome = decide(ctx, approval_id, body.approve, body.edited_args)
    if outcome.status == "refused" and outcome.summary == "Approval not found.":
        raise HTTPException(404, outcome.summary)
    a = session.get(Approval, approval_id)
    return {"outcome": outcome.to_dict(), "approval": approval_to_dict(a) if a else None}
