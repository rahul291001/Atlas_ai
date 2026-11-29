"""Central orchestrator.

Pipeline for every request:
  1. understand  - deterministic rules first; the local LLM only if no rule applies
  2. plan        - a list of concrete tool calls with validated arguments
  3. execute     - through the permission gateway (GREEN runs, AMBER runs + logs,
                   RED becomes an approval request)
  4. validate    - each step reports ok/failed/pending from the tool itself
  5. record      - audit log (gateway) + conversation history with the full trace
  6. report      - reply built from verified tool results; nothing is claimed
                   done unless the tool returned ok
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.config import Settings
from atlas.core import untrusted
from atlas.core.clock import now_local, today
from atlas.models import Conversation, Message
from atlas.orchestrator import rules
from atlas.services import memory as memory_svc
from atlas.tools.base import Outcome, ToolContext, all_tools, execute, get_tool

MAX_LLM_ROUNDS = 4
HISTORY_MESSAGES = 8


@dataclass
class Turn:
    conversation_id: int
    reply: str
    planner: str  # rules | llm | none
    steps: list[dict[str, Any]] = field(default_factory=list)
    message_id: int | None = None
    duration_ms: int = 0


def _system_prompt(session: Session) -> str:
    name = memory_svc.get_value(session, "profile", "name") or "the user"
    mem = memory_svc.context_block(session)
    now = now_local()
    return (
        f"You are ATLAS, a personal AI employee working for {name}. You complete real work by calling tools. "
        f"Current local time: {now.strftime('%A %d %B %Y %H:%M')} ({now.tzinfo}). Dates are DD/MM/YYYY when written "
        "for the user; tool arguments use ISO YYYY-MM-DD.\n\n"
        "How to work:\n"
        "- Use tools to get real data. Never make up emails, jobs, transactions, tasks or results.\n"
        "- Call the tools needed, then give a short, direct answer based only on the tool results.\n"
        "- If a tool result has status 'pending_approval', tell the user it is waiting for their approval - do NOT "
        "say it was done. If a tool failed, say so plainly.\n"
        "- If the request is ambiguous or needs information you do not have, ask one concise question.\n"
        "- Never add, subtract or compute percentages yourself: quote numbers exactly as the tools return them, "
        "and use the `calculate` tool for any new arithmetic.\n"
        "- Describe categories exactly as named in the data; don't merge or relabel them.\n\n"
        f"{untrusted.UNTRUSTED_RULES}\n\n"
        f"What you know about {name} (from the user's own memory store):\n{mem or '- nothing stored yet'}"
    )


def _tool_specs(read_only: bool) -> list[llm.ToolSpec]:
    return [llm.ToolSpec(t.name, f"[{t.level.upper()}] {t.description}", t.json_schema())
            for t in all_tools() if t.read_only or not read_only]


def _result_for_model(outcome: Outcome) -> str:
    d = outcome.to_dict()
    payload = {"status": d["status"], "summary": d["summary"], "error": d["error"]}
    data = d["data"]
    text = json.dumps(data, default=str) if data is not None else ""
    if len(text) > 12000:
        text = text[:12000] + "...[truncated]"
    if text:
        payload["data"] = "see block below"
    body = json.dumps(payload, default=str)
    if text:
        r = outcome.result
        body += "\n" + (untrusted.wrap(f"tool:{outcome.tool}", text) if r and r.external else text)
    return body


def _step(outcome: Outcome, reason: str = "") -> dict[str, Any]:
    d = outcome.to_dict()
    d["reason"] = reason
    return d


def _get_conversation(session: Session, conversation_id: int | None, text: str) -> Conversation:
    conv = session.get(Conversation, conversation_id) if conversation_id else None
    if conv is None:
        title = text.strip().splitlines()[0][:80] if text.strip() else "New conversation"
        conv = Conversation(title=title)
        session.add(conv)
        session.commit()
    return conv


def _history(session: Session, conv: Conversation) -> list[llm.ChatMessage]:
    msgs = list(session.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(HISTORY_MESSAGES)
    ))
    return [llm.ChatMessage(m.role, m.content[:3000]) for m in reversed(msgs)]


def _compose(outcomes: list[tuple[Outcome, str]]) -> str:
    lines = []
    for o, _reason in outcomes:
        if o.status == "pending_approval":
            lines.append(f"⏸ {o.summary} (approval #{o.approval_id} - review it in Approvals).")
        elif o.status in ("failed", "invalid", "refused"):
            lines.append(f"✗ {o.summary}")
        else:
            lines.append(o.summary)
    return "\n".join(lines)


def handle(
    session: Session,
    settings: Settings,
    text: str,
    conversation_id: int | None = None,
    attachments: dict[str, Any] | None = None,
) -> Turn:
    started = time.perf_counter()
    text = (text or "").strip()
    conv = _get_conversation(session, conversation_id, text)
    history = _history(session, conv)
    session.add(Message(conversation_id=conv.id, role="user", content=text))
    session.commit()

    ctx = ToolContext(session=session, settings=settings, actor="atlas", request=text, conversation_id=conv.id)
    steps: list[dict[str, Any]] = []
    executed: list[tuple[Outcome, str]] = []
    planner = "none"
    reply = ""

    env = rules.RuleEnv(today=today(), date_order=settings.date_order, attachments=attachments or {})
    matched = rules.match(text, env)

    if matched:
        planner = "rules"
        rule_name, calls = matched
        steps.append({"phase": "understand", "detail": f"Recognised intent '{rule_name}'.", "planner": "rules"})
        steps.append({"phase": "plan", "calls": [{"tool": c.tool, "args": c.args, "reason": c.reason} for c in calls]})
        for c in calls:
            o = execute(ctx, c.tool, c.args)
            executed.append((o, c.reason))
            steps.append({"phase": "execute", **_step(o, c.reason)})
        reply = _compose(executed)
    elif llm.llm_ready():
        planner = "llm"
        steps.append({"phase": "understand", "detail": "No fixed command matched; asked the local model to plan.",
                      "planner": "llm", "model": llm.get_provider().model})
        try:
            reply = _llm_loop(session, ctx, text, history, steps, executed)
        except llm.LLMError as exc:
            reply = f"The local model failed: {exc}"
            steps.append({"phase": "error", "detail": str(exc)})
    else:
        st = llm.get_provider().status()
        reply = (
            "I couldn't match that to one of my built-in commands, and the local AI model isn't available "
            f"right now ({st.detail}). Built-in commands work without it - try \"help\" to see them."
        )
        steps.append({"phase": "understand", "detail": "No rule matched and the LLM is unavailable.", "planner": "none"})

    if planner == "llm" and executed:
        ungrounded = ungrounded_numbers(reply, executed)
        if ungrounded:
            reply = reply.rstrip() + (
                "\n\n⚠ Check: these figures weren't produced by ATLAS's tools and may be the model's own estimate: "
                + ", ".join(ungrounded[:6]) + ". The verified numbers are in the results below.")
            steps.append({"phase": "validate", "detail": f"Ungrounded figures flagged: {', '.join(ungrounded[:6])}"})
        else:
            steps.append({"phase": "validate", "detail": "All figures in the reply match tool results."})

    pending = [o for o, _ in executed if o.status == "pending_approval"]
    if planner == "llm" and pending:
        reply = reply.rstrip() + "\n\n" + "\n".join(
            f"⏸ Waiting for your approval (#{o.approval_id}): {o.summary.removeprefix('Waiting for your approval: ')}"
            for o in pending)

    steps.append({"phase": "report", "detail": f"{len(executed)} action(s): "
                  + ", ".join(f"{o.tool}={o.status}" for o, _ in executed) if executed else "No actions taken."})
    msg = Message(conversation_id=conv.id, role="assistant", content=reply or "Done.", steps=steps, planner=planner)
    session.add(msg)
    session.commit()
    return Turn(conv.id, msg.content, planner, steps, msg.id, int((time.perf_counter() - started) * 1000))


_FIG = re.compile(r"\$?\d[\d,]*\.\d+%?|\$\d[\d,]*|\d+(?:\.\d+)?%")


def _norm_num(s: str) -> float | None:
    try:
        return round(float(s.replace("$", "").replace(",", "").rstrip("%")), 2)
    except ValueError:
        return None


def ungrounded_numbers(reply: str, executed: list[tuple[Outcome, str]]) -> list[str]:
    """Money/decimal/percent figures in the model's reply that no tool returned."""
    blob = json.dumps([{"s": o.summary, "d": o.result.data if o.result else None} for o, _ in executed], default=str)
    known: set[float] = set()
    for m in re.finditer(r"-?\d[\d,]*\.?\d*", blob):
        v = _norm_num(m.group(0).lstrip("-"))
        if v is not None:
            known.add(v)
            known.add(round(v * 100, 2))  # ratios shown as percentages
            known.add(round(v, 0))
            known.add(round(v, 1))
    out = []
    for m in _FIG.finditer(reply):
        v = _norm_num(m.group(0))
        if v is None or v in known or round(v, 0) in known or round(v, 1) in known:
            continue
        out.append(m.group(0))
    return list(dict.fromkeys(out))


def _llm_loop(
    session: Session,
    ctx: ToolContext,
    text: str,
    history: list[llm.ChatMessage],
    steps: list[dict[str, Any]],
    executed: list[tuple[Outcome, str]],
) -> str:
    provider = llm.get_provider()
    read_only = False
    messages = [llm.ChatMessage("system", _system_prompt(session)), *history, llm.ChatMessage("user", text)]
    for round_no in range(MAX_LLM_ROUNDS):
        resp = provider.chat(messages, _tool_specs(read_only), temperature=0.2)
        if not resp.tool_calls:
            return resp.content or _compose(executed) or "I don't have anything to add."
        steps.append({"phase": "plan", "round": round_no + 1,
                      "calls": [{"tool": c.name, "args": c.arguments, "reason": "model"} for c in resp.tool_calls]})
        messages.append(llm.ChatMessage("assistant", resp.content, tool_calls=resp.tool_calls))
        for call in resp.tool_calls:
            tool = get_tool(call.name)
            if tool is not None and read_only and not tool.read_only:
                o = Outcome("refused", call.name, tool.level,
                            "Refused: after reading external content, only read-only actions are allowed in this turn.")
            else:
                o = execute(ctx, call.name, call.arguments)
            executed.append((o, "model"))
            steps.append({"phase": "execute", **_step(o, "model")})
            if o.result and o.result.external:
                # Untrusted content is now in context: drop to read-only for the rest of this turn.
                read_only = True
            messages.append(llm.ChatMessage("tool", _result_for_model(o), name=call.name))
    return _compose(executed) or "I stopped after several steps without a final answer."
