"""Memory tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from atlas.core.permissions import Level
from atlas.services import memory as svc
from atlas.tools.base import Tool, ToolContext, ToolResult, register

Kind = Literal["profile", "preference", "project", "event", "context", "correction"]


class RememberArgs(BaseModel):
    value: str = Field(min_length=2, max_length=2000)
    kind: Kind = "preference"
    key: str | None = Field(default=None, max_length=120)


def _remember(ctx: ToolContext, a: RememberArgs) -> ToolResult:
    try:
        item = svc.remember(ctx.session, kind=a.kind, value=a.value, key=a.key, source=ctx.actor)
    except svc.MemoryError_ as exc:
        return ToolResult.fail(str(exc))
    return ToolResult(True, f"Noted as a {item.kind}: {item.value}", data=[svc.memory_to_dict(item)],
                      kind="memory", data_accessed=["memory"])


register(Tool("remember", "memory", "Store a durable fact, preference, project or correction about the user.",
              Level.AMBER, RememberArgs, _remember))


class RecallArgs(BaseModel):
    kind: Kind | None = None
    query: str | None = Field(default=None, max_length=200)


def _recall(ctx: ToolContext, a: RecallArgs) -> ToolResult:
    items = svc.list_memory(ctx.session, kind=a.kind, query=a.query)
    if not items:
        return ToolResult(True, "I don't have anything stored for that.", data=[], kind="memory",
                          data_accessed=["memory"])
    return ToolResult(True, f"I remember {len(items)} thing{'s' if len(items) != 1 else ''}.",
                      data=[svc.memory_to_dict(i) for i in items], kind="memory", data_accessed=["memory"])


register(Tool("recall", "memory", "Look up what ATLAS remembers, optionally filtered by kind or text.",
              Level.GREEN, RecallArgs, _recall, read_only=True))


class ForgetArgs(BaseModel):
    memory_id: int = Field(ge=1)


def _forget(ctx: ToolContext, a: ForgetArgs) -> ToolResult:
    from atlas.models import MemoryItem

    item = ctx.session.get(MemoryItem, a.memory_id)
    if item is None:
        return ToolResult.fail(f"Memory #{a.memory_id} not found.")
    value = item.value
    ctx.session.delete(item)
    ctx.session.commit()
    return ToolResult(True, f"Forgot: {value}", data_accessed=["memory"])


register(Tool("forget", "memory", "Delete a stored memory item (irreversible, needs approval).",
              Level.RED, ForgetArgs, _forget, describe=lambda a: f"Delete memory item #{a.memory_id}"))
