"""Rules for tasks, planning, memory, briefing and help."""

from __future__ import annotations

import re
from datetime import timedelta

from atlas.core.dates import parse_when
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule

_PRIORITY_WORDS = [
    (r"\b(urgent(ly)?|asap|critical)\b|!!+", "urgent"),
    (r"\bhigh[- ]priority\b|\bimportant\b", "high"),
    (r"\blow[- ]priority\b|\bwhenever\b|\bsomeday\b", "low"),
]
_FILLER_TAIL = re.compile(r"\s*\b(by|on|due|before|for|at|this|next|from)\s*$", re.IGNORECASE)


def build_task_args(raw: str, env: RuleEnv) -> dict:
    text = raw.strip()
    priority = "medium"
    for pattern, level in _PRIORITY_WORDS:
        if re.search(pattern, text, re.IGNORECASE):
            priority = level
            text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
            text = re.sub(r"\b(priority)\b", " ", text, flags=re.IGNORECASE)
            break
    when = parse_when(text, env.today, env.date_order)
    for fragment in when.matched:
        text = text.replace(fragment, " ", 1)
    text = re.sub(r"\s+", " ", text).strip(" ,.-:;")
    # strip dangling connective words left after removing the date
    for _ in range(3):
        text = _FILLER_TAIL.sub("", text).strip(" ,.-:;")
    text = re.sub(r"^(to|that i need to|i need to|i have to|i must)\s+", "", text, flags=re.IGNORECASE)
    args: dict = {"title": text[:1].upper() + text[1:] if text else raw.strip(), "priority": priority}
    if when.date:
        args["due_date"] = when.date.isoformat()
    if when.time:
        args["due_time"] = when.time
    return args


@rule(10, "create_task")
def _create(text: str, env: RuleEnv):
    m = re.match(
        r"^(?:add|create|make|new|set)\s+(?:a\s+|an\s+)?(?:new\s+)?(?:task|todo|to-do|reminder)\s*(?:to|for|:|-)?\s+(.+)$"
        r"|^remind me\s+(?:to\s+|about\s+)?(.+)$"
        r"|^(?:todo|task)\s*[:\-]\s*(.+)$",
        text, re.IGNORECASE)
    if not m:
        return None
    raw = next(g for g in m.groups() if g)
    return [PlannedCall("create_task", build_task_args(raw, env), "create a task")]


_SCOPES = [
    (r"\boverdue\b|\blate\b", "overdue"),
    (r"\btoday\b", "today"),
    (r"\btomorrow\b", "tomorrow"),
    (r"\b(this|next 7 days|the) week\b", "week"),
    (r"\b(done|completed|finished)\b", "done"),
    (r"\ball\b", "all"),
]


@rule(20, "list_tasks")
def _list(text: str, env: RuleEnv):
    if not re.search(r"\b(tasks?|todos?|to-dos?|to do list|overdue)\b", text, re.IGNORECASE):
        return None
    if not re.search(r"\b(show|list|what|which|any|my|see|view|get|overdue|how many)\b", text, re.IGNORECASE):
        return None
    scope = "active"
    for pattern, name in _SCOPES:
        if re.search(pattern, text, re.IGNORECASE):
            scope = name
            break
    args: dict = {"scope": scope}
    for p in ("urgent", "high", "low"):
        if re.search(rf"\b{p}\b", text, re.IGNORECASE):
            args["priority"] = p
    return [PlannedCall("list_tasks", args, f"list {scope} tasks")]


@rule(15, "complete_task")
def _complete(text: str, env: RuleEnv):
    m = re.match(r"^(?:complete|finish|finished|done|close|tick off|check off)\s+(?:task\s+)?#?(\d+)$", text, re.IGNORECASE) \
        or re.match(r"^mark\s+(?:task\s+)?#?(\d+)\s+(?:as\s+)?(?:done|complete|completed|finished)$", text, re.IGNORECASE)
    if m:
        return [PlannedCall("complete_task", {"task_id": int(m.group(1))}, "complete task")]
    m = re.match(r"^(?:mark|tick off|check off)\s+(?:the\s+)?(.+?)\s+(?:task\s+)?(?:as\s+)?(?:done|complete|completed|finished)$",
                 text, re.IGNORECASE) or re.match(r"^i(?:'ve| have)?\s+(?:finished|completed|done)\s+(?:the\s+)?(.+?)(?:\s+task)?$",
                                                  text, re.IGNORECASE)
    if m:
        return [PlannedCall("complete_task", {"title_contains": m.group(1)}, "complete task")]
    return None


@rule(16, "delete_task")
def _delete(text: str, env: RuleEnv):
    m = re.match(r"^(?:delete|remove)\s+task\s+#?(\d+)$", text, re.IGNORECASE)
    if m:
        return [PlannedCall("delete_task", {"task_id": int(m.group(1))}, "delete task (needs approval)")]
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+)?(.+?)\s+task$", text, re.IGNORECASE)
    if m:
        return [PlannedCall("delete_task", {"title_contains": m.group(1)}, "delete task (needs approval)")]
    return None


@rule(30, "plan_day")
def _plan(text: str, env: RuleEnv):
    if not re.search(
        r"\b(priorities|plan (my|the|for)|my plan|schedule for|organi[sz]e my (day|tomorrow)|what should i (do|work on|focus on)"
        r"|what'?s on (today|tomorrow)|my day|agenda)\b",
        text, re.IGNORECASE):
        return None
    day = env.today + timedelta(days=1) if re.search(r"\btomorrow\b", text, re.IGNORECASE) else env.today
    when = parse_when(text, env.today, env.date_order)
    if when.date and not re.search(r"\b(today|tomorrow)\b", text, re.IGNORECASE):
        day = when.date
    return [PlannedCall("plan_day", {"day": day.isoformat()}, "build a day plan")]


@rule(35, "briefing")
def _briefing(text: str, env: RuleEnv):
    if re.search(r"\b(daily )?brief(ing)?\b|\bcatch me up\b|\bwhat did i miss\b|\bsummary of (my|today)\b|\bmorning report\b",
                 text, re.IGNORECASE):
        return [PlannedCall("daily_briefing", {}, "daily briefing")]
    return None


@rule(5, "remember")
def _remember(text: str, env: RuleEnv):
    m = re.match(r"^(?:remember|note|keep in mind|don't forget)(?: that)?[:,]?\s+(.+)$", text, re.IGNORECASE)
    if not m:
        return None
    value = m.group(1)
    kind = "preference" if re.search(r"\b(i prefer|i like|i don't like|i hate|always|never|i want)\b", value, re.IGNORECASE) \
        else "project" if re.search(r"\b(project|working on|building)\b", value, re.IGNORECASE) else "profile"
    return [PlannedCall("remember", {"value": value, "kind": kind}, "store memory")]


@rule(40, "recall")
def _recall(text: str, env: RuleEnv):
    if re.search(r"\bwhat do you (know|remember) about me\b|\bwhat do you remember\b|\bshow (my )?memor(y|ies)\b", text, re.IGNORECASE):
        return [PlannedCall("recall", {}, "show memory")]
    return None


@rule(50, "capabilities")
def _help(text: str, env: RuleEnv):
    if re.fullmatch(r"(help|what can you do|what are your (capabilities|skills)|commands|capabilities)", text, re.IGNORECASE):
        return [PlannedCall("list_capabilities", {}, "list capabilities")]
    return None
