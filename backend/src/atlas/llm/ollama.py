"""Ollama provider (local, free)."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from atlas.llm.base import ChatMessage, ChatResponse, LLMError, ProviderStatus, ToolCall, ToolSpec

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


class OllamaProvider:
    name = "ollama"

    def __init__(self, url: str, model: str, timeout: float = 180.0) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._status_cache: tuple[float, ProviderStatus] | None = None

    def status(self, *, fresh: bool = False) -> ProviderStatus:
        if not fresh and self._status_cache and time.monotonic() - self._status_cache[0] < 10:
            return self._status_cache[1]
        try:
            r = httpx.get(f"{self.url}/api/tags", timeout=3)
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
            have = self.model in models or f"{self.model}:latest" in models
            st = ProviderStatus(self.name, True, self.model, have, models,
                                "" if have else f"Model {self.model} is not pulled. Run: ollama pull {self.model}")
        except Exception as exc:
            st = ProviderStatus(self.name, False, self.model, False, [],
                                f"Ollama is not reachable at {self.url} ({type(exc).__name__}).")
        self._status_cache = (time.monotonic(), st)
        return st

    @staticmethod
    def _to_wire(m: ChatMessage) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": m.role, "content": m.content}
        if m.tool_calls:
            msg["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}} for c in m.tool_calls]
        if m.role == "tool" and m.name:
            msg["tool_name"] = m.name
        return msg

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec] | None = None,
        *,
        json_mode: bool = False,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> ChatResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [self._to_wire(m) for m in messages],
            "stream": False,
            "think": False,
            "options": {"temperature": temperature, "num_ctx": 16384},
        }
        if max_tokens:
            body["options"]["num_predict"] = max_tokens
        if tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                for t in tools
            ]
        if json_mode:
            body["format"] = "json"
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        if r.status_code == 400 and "think" in r.text:
            # Model does not support the think flag; retry without it.
            body.pop("think", None)
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
        if r.status_code >= 400:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()
        msg = data.get("message", {})
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append(ToolCall(fn.get("name", ""), args))
        content = _THINK_RE.sub("", msg.get("content") or "").strip()
        return ChatResponse(content, calls, data.get("model", self.model), data)
