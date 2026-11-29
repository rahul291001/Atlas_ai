"""Tool registry and the permission-enforcing execution gateway.

Every action ATLAS can take - whether the deterministic parser, the LLM or the
background worker asked for it - goes through :func:`execute`. That is the one
place where arguments are validated, permission levels are enforced, approvals
are created/checked and the audit log is written.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from atlas.config import Settings
from atlas.core import audit
from atlas.core.permissions import FORBIDDEN_ACTIONS, Level
from atlas.db import utcnow
from atlas.models import Approval


@dataclass
class ToolContext:
    session: Session
    settings: Settings
    actor: str = "atlas"  # atlas | user | worker
    request: str = ""
    conversation_id: int | None = None
    approval_id: int | None = None


@dataclass
class ToolResult:
    ok: bool
    summary: str
    data: Any = None
    kind: str = "text"  # render hint for the UI
    data_accessed: list[str] = field(default_factory=list)
    error: str | None = None
    external: bool = False  # True when data contains third-party content (emails, web pages, job ads)

    @classmethod
    def fail(cls, message: str) -> ToolResult:
        return cls(ok=False, summary=message, error=message)


Handler = Callable[[ToolContext, Any], ToolResult]


@dataclass
class Tool:
    name: str
    module: str
    description: str
    level: Level
    args_model: type[BaseModel]
    handler: Handler
    describe: Callable[[Any], str] | None = None  # human summary for approvals
    preview: Callable[[ToolContext, Any], dict[str, Any]] | None = None
    read_only: bool = False  # True if the tool never changes state (allowed after reading untrusted content)

    def json_schema(self) -> dict[str, Any]:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        return schema


_REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    if tool.name in FORBIDDEN_ACTIONS:
        raise ValueError(f"{tool.name} is a forbidden action and cannot be registered")
    if tool.name in _REGISTRY:
        raise ValueError(f"duplicate tool {tool.name}")
    _REGISTRY[tool.name] = tool
    return tool


def get_tool(name: str) -> Tool | None:
    return _REGISTRY.get(name)


def all_tools() -> list[Tool]:
    return sorted(_REGISTRY.values(), key=lambda t: (t.module, t.name))


@dataclass
class Outcome:
    status: str  # executed | failed | pending_approval | invalid | refused
    tool: str
    level: str
    summary: str
    result: ToolResult | None = None
    approval_id: int | None = None
    args: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        r = self.result
        return {
            "status": self.status,
            "tool": self.tool,
            "level": self.level,
            "summary": self.summary,
            "approval_id": self.approval_id,
            "args": self.args,
            "ok": bool(r and r.ok),
            "kind": r.kind if r else "text",
            "data": r.data if r else None,
            "error": r.error if r else None,
        }


def execute(ctx: ToolContext, name: str, raw_args: dict[str, Any] | None) -> Outcome:
    raw_args = raw_args or {}
    tool = get_tool(name)
    if tool is None:
        audit.record(ctx.session, actor=ctx.actor, action=name, level="red", result="error",
                     request=ctx.request, args=raw_args, error="unknown tool",
                     conversation_id=ctx.conversation_id)
        return Outcome("refused", name, "red", f"Unknown action '{name}'.")

    try:
        args = tool.args_model.model_validate(raw_args)
    except ValidationError as exc:
        msg = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors())
        audit.record(ctx.session, actor=ctx.actor, action=name, level=tool.level, result="error",
                     request=ctx.request, args=raw_args, error=f"invalid arguments: {msg}",
                     conversation_id=ctx.conversation_id)
        return Outcome("invalid", name, tool.level, f"Invalid arguments for {name}: {msg}", args=raw_args)

    clean_args = args.model_dump(mode="json")

    if tool.level == Level.RED:
        if ctx.approval_id is None:
            return _request_approval(ctx, tool, args, clean_args)
        approval = ctx.session.get(Approval, ctx.approval_id)
        if (
            approval is None
            or approval.status != "approved"
            or approval.tool != tool.name
            or approval.args != clean_args
        ):
            audit.record(ctx.session, actor=ctx.actor, action=name, level=tool.level, result="error",
                         request=ctx.request, args=clean_args, approval_status="invalid",
                         approval_id=ctx.approval_id, error="approval missing, not approved or mismatched",
                         conversation_id=ctx.conversation_id)
            return Outcome("refused", name, tool.level, "Refused: this action needs a matching approval.",
                           args=clean_args)

    started = time.perf_counter()
    try:
        result = tool.handler(ctx, args)
    except Exception as exc:  # handler bugs must not crash the orchestrator
        ctx.session.rollback()
        result = ToolResult.fail(f"{type(exc).__name__}: {exc}")
    duration = int((time.perf_counter() - started) * 1000)

    audit.record(
        ctx.session,
        actor=ctx.actor,
        action=name,
        level=tool.level,
        result="ok" if result.ok else "error",
        request=ctx.request,
        args=clean_args,
        data_accessed=result.data_accessed,
        approval_status="approved" if ctx.approval_id else "not_required",
        approval_id=ctx.approval_id,
        detail=result.summary,
        error=result.error,
        conversation_id=ctx.conversation_id,
        duration_ms=duration,
    )
    return Outcome("executed" if result.ok else "failed", name, tool.level, result.summary, result,
                   args=clean_args)


def _request_approval(ctx: ToolContext, tool: Tool, args: BaseModel, clean_args: dict[str, Any]) -> Outcome:
    summary = tool.describe(args) if tool.describe else f"{tool.name}({clean_args})"
    preview: dict[str, Any] = {}
    if tool.preview:
        try:
            preview = tool.preview(ctx, args)
        except Exception as exc:  # preview is best-effort; approval still created
            preview = {"error": f"preview unavailable: {exc}"}
    approval = Approval(
        tool=tool.name,
        args=clean_args,
        summary=summary,
        preview=preview,
        level=tool.level,
        requested_by=ctx.actor,
        request=ctx.request,
        conversation_id=ctx.conversation_id,
    )
    ctx.session.add(approval)
    ctx.session.flush()
    audit.record(ctx.session, actor=ctx.actor, action=tool.name, level=tool.level, result="pending",
                 request=ctx.request, args=clean_args, approval_status="pending",
                 approval_id=approval.id, detail=summary, conversation_id=ctx.conversation_id)
    return Outcome("pending_approval", tool.name, tool.level,
                   f"Waiting for your approval: {summary}", approval_id=approval.id, args=clean_args)


def decide(ctx: ToolContext, approval_id: int, approve: bool, edited_args: dict[str, Any] | None = None) -> Outcome:
    """Approve (and run) or reject a pending approval. Called only from the user-facing API."""
    approval = ctx.session.get(Approval, approval_id)
    if approval is None:
        return Outcome("refused", "?", "red", "Approval not found.")
    if approval.status != "pending":
        return Outcome("refused", approval.tool, approval.level,
                       f"Approval is already {approval.status}.", approval_id=approval_id)
    approval.decided_at = utcnow()
    if not approve:
        approval.status = "rejected"
        audit.record(ctx.session, actor="user", action=approval.tool, level=approval.level, result="rejected",
                     args=approval.args, approval_status="rejected", approval_id=approval.id,
                     detail=approval.summary)
        return Outcome("rejected", approval.tool, approval.level, "Rejected. Nothing was done.",
                       approval_id=approval_id)

    if edited_args is not None:
        tool = get_tool(approval.tool)
        if tool is None:
            return Outcome("refused", approval.tool, approval.level, "Tool no longer exists.")
        try:
            approval.args = tool.args_model.model_validate(edited_args).model_dump(mode="json")
        except ValidationError as exc:
            return Outcome("invalid", approval.tool, approval.level, f"Edited arguments are invalid: {exc}")

    approval.status = "approved"
    ctx.session.commit()
    run_ctx = ToolContext(session=ctx.session, settings=ctx.settings, actor="user",
                          request=approval.request, conversation_id=approval.conversation_id,
                          approval_id=approval.id)
    outcome = execute(run_ctx, approval.tool, approval.args)
    approval.status = "executed" if outcome.status == "executed" else "failed"
    approval.result = outcome.to_dict()
    approval.error = outcome.result.error if outcome.result else outcome.summary
    ctx.session.commit()
    if outcome.status == "executed":
        # Approved external/irreversible actions become part of ATLAS's event history.
        from atlas.services.memory import MemoryError_, remember

        try:
            remember(ctx.session, kind="event", key=f"{approval.tool}_{approval.id}",
                     value=f"{utcnow():%d/%m/%Y}: {outcome.summary}"[:2000], source="atlas")
        except MemoryError_:
            pass
    outcome.approval_id = approval.id
    return outcome
