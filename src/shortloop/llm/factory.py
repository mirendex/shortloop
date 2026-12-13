"""Builds the configured LLM client."""

from __future__ import annotations

from shortloop.config import LLMConfig
from shortloop.llm.base import LLMClient, LLMError


def build_llm(config: LLMConfig) -> LLMClient:
    if config.provider == "demo":
        from shortloop.llm.fake import DemoLLM

        return DemoLLM()
    if config.provider == "anthropic":
        from shortloop.llm.anthropic import AnthropicClient

        return AnthropicClient(
            config.model,
            api_key=config.api_key(),
            base_url=config.base_url,
            effort=config.effort,
            fallbacks=config.fallbacks,
            max_tokens=config.max_tokens,
            timeout=config.timeout,
        )
    if config.provider == "openai":
        from shortloop.llm.openai_compat import OpenAICompatibleClient

        return OpenAICompatibleClient(
            config.model,
            base_url=config.base_url or "https://api.openai.com/v1",
            api_key=config.api_key(),
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            timeout=config.timeout,
        )
    raise LLMError(
        f"unknown LLM provider {config.provider!r}"
    )  # pragma: no cover - guarded by the config type
