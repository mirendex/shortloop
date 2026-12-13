"""Claude through the official Anthropic SDK (`pip install shortloop[anthropic]`)."""

from __future__ import annotations

from typing import Any

from shortloop.llm.base import ChatMessage, Completion, LLMError, LLMRefusalError, LLMResponseError

DEFAULT_MODEL = "claude-opus-5-5"
# Server-side fallback: when the model declines a request, the API re-runs it on a fallback model
# inside the same call instead of returning a refusal.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicClient:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        effort: str | None = "medium",
        fallbacks: bool = True,
        max_tokens: int = 16000,
        timeout: float = 300.0,
        max_retries: int = 3,
        client: Any | None = None,
    ) -> None:
        self._model = model
        self._effort = effort
        self._fallbacks = fallbacks
        self._max_tokens = max_tokens
        if client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - depends on the environment
                raise LLMError("the Anthropic provider needs `pip install shortloop[anthropic]`") from exc
            # With no api_key the SDK resolves credentials itself (ANTHROPIC_API_KEY, a login profile...).
            client = anthropic.Anthropic(
                api_key=api_key, base_url=base_url, timeout=timeout, max_retries=max_retries
            )
        self._client = client

    @property
    def model(self) -> str:
        return self._model

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: str | None = None,
        max_tokens: int | None = None,
    ) -> Completion:
        params: dict[str, Any] = {
            "model": self._model,
            "max_tokens": max_tokens or self._max_tokens,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        }
        if system:
            params["system"] = system
        if self._effort:
            params["output_config"] = {"effort": self._effort}
        try:
            if self._fallbacks:
                response = self._client.beta.messages.create(
                    **params, betas=[FALLBACK_BETA], fallbacks="default"
                )
            else:
                response = self._client.messages.create(**params)
        except _sdk_errors() as exc:
            raise LLMError(f"{self._model}: {exc}") from exc
        return self._parse(response)

    def _parse(self, response: Any) -> Completion:
        stop = getattr(response, "stop_reason", None)
        if stop == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise LLMRefusalError(f"{self._model} declined the request (category: {category})")
        if stop == "max_tokens":
            raise LLMResponseError(f"{self._model}: answer cut off at max_tokens")
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
        if not text.strip():
            raise LLMResponseError(f"{self._model}: empty answer")
        usage = getattr(response, "usage", None)
        return Completion(
            text=text,
            model=getattr(response, "model", self._model),
            stop_reason=stop,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        )


def _sdk_errors() -> tuple[type[BaseException], ...]:
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        return ()
    return (anthropic.APIError,)
