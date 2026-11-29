"""Deterministic intent rules.

Common, well-defined commands are recognised by code, not by the model: they
are faster, cannot hallucinate and work with no LLM at all. Each module
registers its own rules next to its tools. A rule returns the tool calls to
make, or ``None`` if it does not apply.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PlannedCall:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    reason: str = ""


RuleFn = Callable[[str, "RuleEnv"], list[PlannedCall] | None]


@dataclass
class RuleEnv:
    today: Any  # datetime.date
    date_order: str
    attachments: dict[str, Any] = field(default_factory=dict)


_RULES: list[tuple[int, str, RuleFn]] = []


def rule(priority: int, name: str):
    """Register a rule. Lower priority runs first."""

    def deco(fn: RuleFn) -> RuleFn:
        _RULES.append((priority, name, fn))
        _RULES.sort(key=lambda r: r[0])
        return fn

    return deco


def match(text: str, env: RuleEnv) -> tuple[str, list[PlannedCall]] | None:
    cleaned = normalise(text)
    for _p, name, fn in _RULES:
        calls = fn(cleaned, env)
        if calls:
            return name, calls
    return None


def normalise(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^(?:hey |hi |ok |okay )?(?:atlas[,:]?\s+)", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^(?:please|pls|can you|could you|would you|will you)\s+", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+(?:please|pls|for me|thanks|thank you)[.!?]*$", "", t, flags=re.IGNORECASE)
    return t.strip().rstrip("?.!").strip()


WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "a few": 3, "a couple of": 2, "some": 5}


def extract_count(text: str, default: int) -> int:
    m = re.search(r"\b(\d{1,2})\b", text)
    if m:
        return max(1, min(int(m.group(1)), 50))
    for word, n in WORD_NUMBERS.items():
        if re.search(rf"\b{word}\b", text, re.IGNORECASE):
            return n
    return default
