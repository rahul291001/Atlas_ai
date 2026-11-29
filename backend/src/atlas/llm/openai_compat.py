"""Optional provider for any OpenAI-compatible chat API (hosted or local, e.g. LM Studio).

Unused unless ``ATLAS_LLM_PROVIDER=openai_compatible`` and its URL/model are set.
Hosted endpoints may cost money - ATLAS never enables one by itself.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from atlas.llm.base import ChatMessage, ChatResponse, LLMError, ProviderStatus, ToolCall, ToolSpec


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, url: str, key: str, model: str, timeout: float = 120.0) -> None:
        self.url = url.rstrip("/")
        self.key = key
        self.model = model
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def status(self, *, fresh: bool = False) -> ProviderStatus:
        if not self.url or not self.model:
            return ProviderStatus(self.name, False, self.model, False, [], "Not configured.")
        try:
            r = httpx.get(f"{self.url}/models", headers=self._headers(), timeout=5)
            r.raise_for_status()
            models = [m.get("id", "") for m in r.json().get("data", [])]
            return ProviderStatus(self.name, True, self.model, self.model in models or not models, models)
        except Exception as exc:
            return ProviderStatus(self.name, False, self.model, False, [], f"Unreachable: {type(exc).__name__}")

    def chat(self, messages: list[ChatMessage], tools: list[ToolSpec] | None = None, *,
             json_mode: bool = False, temperature: float = 0.2, max_tokens: int | None = None) -> ChatResponse:
        wire: list[dict[str, Any]] = []
        for m in messages:
            entry: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.tool_calls:
                entry["tool_calls"] = [
                    {"id": f"call_{i}", "type": "function",
                     "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
                    for i, c in enumerate(m.tool_calls)
                ]
            if m.role == "tool":
                entry["tool_call_id"] = "call_0"
            wire.append(entry)
        body: dict[str, Any] = {"model": self.model, "messages": wire, "temperature": temperature}
        if max_tokens:
            body["max_tokens"] = max_tokens
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                               "parameters": t.parameters}} for t in tools]
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            r = httpx.post(f"{self.url}/chat/completions", json=body, headers=self._headers(), timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise LLMError(f"request failed: {exc}") from exc
        if r.status_code >= 400:
            raise LLMError(f"provider error {r.status_code}: {r.text[:300]}")
        data = r.json()
        msg = data["choices"][0]["message"]
        calls = []
        for c in msg.get("tool_calls") or []:
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(c["function"]["name"], args))
        return ChatResponse(msg.get("content") or "", calls, data.get("model", self.model), data)
