"""System-level tools: daily briefing and capability listing."""

from __future__ import annotations

from pydantic import BaseModel

from atlas.core.permissions import Level
from atlas.tools.base import Tool, ToolContext, ToolResult, all_tools, register


class NoArgs(BaseModel):
    pass


def _briefing(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    from atlas.services.briefing import build_briefing

    b = build_briefing(ctx.session)
    return ToolResult(True, b["headline"], data=b, kind="briefing", data_accessed=b["sources"])


register(Tool("daily_briefing", "system", "Produce the daily briefing across tasks, email, career, finance and calendar.",
              Level.GREEN, NoArgs, _briefing, read_only=True))


def _capabilities(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    tools = [{"name": t.name, "module": t.module, "level": t.level, "description": t.description}
             for t in all_tools()]
    return ToolResult(True, f"I can currently use {len(tools)} tools.", data=tools, kind="capabilities")


register(Tool("list_capabilities", "system", "List every action ATLAS can take and its permission level.",
              Level.GREEN, NoArgs, _capabilities, read_only=True))
