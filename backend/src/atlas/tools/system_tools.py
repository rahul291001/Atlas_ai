"""System-level tools: daily briefing and capability listing."""

from __future__ import annotations

import ast
import operator

from pydantic import BaseModel, Field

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


class CalcArgs(BaseModel):
    expression: str = Field(min_length=1, max_length=300, description="Arithmetic only, e.g. (740.52 + 593.54) / 15830.45 * 100")


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Mod: operator.mod}


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        if isinstance(node.op, ast.Pow) and abs(_eval(node.right)) > 10:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("only numbers and + - * / % ** ( ) are allowed")


def _calculate(ctx: ToolContext, a: CalcArgs) -> ToolResult:
    """Exact arithmetic so the model never does sums in its head."""
    try:
        value = _eval(ast.parse(a.expression.replace(",", "").replace("$", ""), mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError) as exc:
        return ToolResult.fail(f"Can't calculate that: {exc}")
    return ToolResult(True, f"{a.expression} = {round(value, 4):,}", data={"value": value}, kind="text")


register(Tool("calculate", "system", "Exact arithmetic on numbers from tool results. Always use this instead of mental maths.",
              Level.GREEN, CalcArgs, _calculate, read_only=True))


def _capabilities(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    tools = [{"name": t.name, "module": t.module, "level": t.level, "description": t.description}
             for t in all_tools()]
    return ToolResult(True, f"I can currently use {len(tools)} tools.", data=tools, kind="capabilities")


register(Tool("list_capabilities", "system", "List every action ATLAS can take and its permission level.",
              Level.GREEN, NoArgs, _capabilities, read_only=True))
