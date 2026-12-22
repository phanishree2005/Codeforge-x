"""LLM provider abstraction backed by LiteLLM (Groq primary + fallbacks)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

import litellm
from litellm.exceptions import RateLimitError


@dataclass(frozen=True, slots=True)
class LLMResult:
    """Normalized LLM completion result and usage telemetry."""

    content: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class LLMClient(Protocol):
    """Protocol for synchronous LLM completions."""

    def complete(self, *, model: str, system_prompt: str, user_prompt: str) -> LLMResult:
        """Execute a chat completion and return content + usage."""
        ...


class LiteLLMClient:
    """LiteLLM-backed client supporting Groq and configurable providers."""

    def __init__(self, *, groq_api_key: str | None = None) -> None:
        self._groq_api_key = groq_api_key

    def complete(self, *, model: str, system_prompt: str, user_prompt: str) -> LLMResult:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.0,
            "num_retries": 2,
        }
        if model.startswith("groq/") and self._groq_api_key:
            kwargs["api_key"] = self._groq_api_key

        response: Any = None
        for attempt in range(3):
            try:
                response = litellm.completion(**kwargs)
                break
            except RateLimitError:
                if attempt == 2:
                    raise
                time.sleep(8 * (attempt + 1))

        assert response is not None
        content = response.choices[0].message.content or ""
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        try:
            cost_usd = float(litellm.completion_cost(completion_response=response) or 0.0)
        except Exception:
            cost_usd = 0.0

        return LLMResult(
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
        )
