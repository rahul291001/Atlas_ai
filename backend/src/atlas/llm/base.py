"""Provider-neutral LLM interface.

Application code depends only on :class:`LLMProvider`. Adding a hosted model
later means writing one new class - nothing else changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ChatMessage:
    role: str  # system | user | assistant | tool
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    name: str | None = None  # tool name for role=tool


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ChatResponse:
    content: str
    tool_calls: list[ToolCall]
    model: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderStatus:
    provider: str
    available: bool
    model: str
    model_available: bool
    models: list[str]
    detail: str = ""


class LLMError(RuntimeError):
    pass


class LLMProvider(Protocol):
    name: str
    model: str

    def status(self) -> ProviderStatus: ...

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec] | None = None,
        *,
        json_mode: bool = False,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> ChatResponse: ...
