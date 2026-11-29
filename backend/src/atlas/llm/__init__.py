"""LLM provider selection.

The active provider/model can be changed at runtime from Settings; the choice
is persisted in the memory table (kind=preference) so it survives restarts.
"""

from __future__ import annotations

import json
import re
from typing import Any

from atlas.config import get_settings
from atlas.llm.base import ChatMessage, ChatResponse, LLMError, LLMProvider, ProviderStatus, ToolCall, ToolSpec
from atlas.llm.ollama import OllamaProvider
from atlas.llm.openai_compat import OpenAICompatibleProvider

__all__ = [
    "ChatMessage", "ChatResponse", "LLMError", "LLMProvider", "ProviderStatus", "ToolCall", "ToolSpec",
    "get_provider", "set_model", "llm_ready", "complete_json", "complete_text",
]

_provider: LLMProvider | None = None
_override_model: str | None = None


def get_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        s = get_settings()
        if s.llm_provider == "openai_compatible":
            _provider = OpenAICompatibleProvider(s.openai_compatible_url, s.openai_compatible_key,
                                                 s.openai_compatible_model, s.llm_timeout_seconds)
        else:
            _provider = OllamaProvider(s.ollama_url, _override_model or s.ollama_model, s.llm_timeout_seconds)
    return _provider


def set_provider(provider: LLMProvider | None) -> None:
    """Swap the provider (tests, settings changes)."""
    global _provider
    _provider = provider


def set_model(model: str) -> None:
    global _override_model
    _override_model = model
    p = get_provider()
    p.model = model
    if hasattr(p, "_status_cache"):
        p._status_cache = None  # type: ignore[attr-defined]


def llm_ready() -> bool:
    st = get_provider().status()
    return st.available and st.model_available


def _extract_json(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start > 0:
        text = text[start:]
    return json.loads(text)


def complete_json(system: str, user: str, *, temperature: float = 0.1, max_tokens: int | None = 2048) -> Any:
    """One-shot structured generation. Raises LLMError if the model is unavailable or output is not JSON."""
    if not llm_ready():
        raise LLMError(get_provider().status().detail or "LLM not available")
    resp = get_provider().chat([ChatMessage("system", system), ChatMessage("user", user)],
                               json_mode=True, temperature=temperature, max_tokens=max_tokens)
    try:
        return _extract_json(resp.content)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LLMError(f"model returned invalid JSON: {resp.content[:200]}") from exc


def complete_text(system: str, user: str, *, temperature: float = 0.3, max_tokens: int | None = 2048) -> str:
    if not llm_ready():
        raise LLMError(get_provider().status().detail or "LLM not available")
    resp = get_provider().chat([ChatMessage("system", system), ChatMessage("user", user)],
                               temperature=temperature, max_tokens=max_tokens)
    return resp.content.strip()
