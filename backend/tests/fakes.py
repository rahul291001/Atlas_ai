"""Test doubles. Used only by tests - never by the application."""

from __future__ import annotations

from collections.abc import Callable

from atlas.llm.base import ChatMessage, ChatResponse, ProviderStatus, ToolCall, ToolSpec


class FakeProvider:
    """Returns scripted responses in order. Records every call."""

    name = "fake"

    def __init__(self) -> None:
        self.model = "fake-model"
        self.script: list[ChatResponse | Callable[[list[ChatMessage], list[ToolSpec] | None], ChatResponse]] = []
        self.calls: list[tuple[list[ChatMessage], list[ToolSpec] | None]] = []

    def status(self, *, fresh: bool = False) -> ProviderStatus:
        return ProviderStatus("fake", True, self.model, True, [self.model])

    def reply(self, content: str = "", tool_calls: list[tuple[str, dict]] | None = None) -> FakeProvider:
        self.script.append(ChatResponse(content, [ToolCall(n, a) for n, a in (tool_calls or [])], self.model))
        return self

    def chat(self, messages, tools=None, *, json_mode=False, temperature=0.2, max_tokens=None) -> ChatResponse:
        self.calls.append((list(messages), tools))
        if not self.script:
            return ChatResponse("(no scripted reply)", [], self.model)
        item = self.script.pop(0)
        return item(messages, tools) if callable(item) else item
