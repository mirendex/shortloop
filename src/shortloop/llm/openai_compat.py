"""Any server that speaks the OpenAI chat completions API: OpenAI, OpenRouter, Ollama, vLLM, LM Studio."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from shortloop.llm.base import ChatMessage, Completion, LLMError, LLMRefusalError, LLMResponseError

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class OpenAICompatibleClient:
    def __init__(
        self,
        model: str,
        *,
        base_url: str = "https://api.openai.com/v1",
        api_key: str | None = None,
        max_tokens: int = 8000,
        temperature: float | None = None,
        timeout: float = 120.0,
        max_retries: int = 3,
        extra_headers: dict[str, str] | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._max_retries = max_retries
        self._sleep = sleep
        headers = {"Content-Type": "application/json", **(extra_headers or {})}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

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
        chat: list[dict[str, str]] = []
        if system:
            chat.append({"role": "system", "content": system})
        chat.extend({"role": m["role"], "content": m["content"]} for m in messages)
        body: dict[str, Any] = {
            "model": self._model,
            "messages": chat,
            "max_tokens": max_tokens or self._max_tokens,
        }
        if self._temperature is not None:
            body["temperature"] = self._temperature
        data = self._post("/chat/completions", body)
        return self._parse(data)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(self._max_retries + 1):
            try:
                response = self._http.post(path, json=body)
            except httpx.TransportError as exc:
                if attempt == self._max_retries:
                    raise LLMError(f"{self._model}: connection failed: {exc}") from exc
                self._sleep(_backoff(attempt))
                continue
            if response.status_code in RETRY_STATUS and attempt < self._max_retries:
                self._sleep(_retry_after(response) or _backoff(attempt))
                continue
            if response.status_code >= 400:
                raise LLMError(f"{self._model}: HTTP {response.status_code}: {response.text[:300]}")
            try:
                payload: dict[str, Any] = response.json()
            except ValueError as exc:
                raise LLMResponseError(f"{self._model}: response is not JSON") from exc
            return payload
        raise LLMError(f"{self._model}: gave up after {self._max_retries} retries")  # pragma: no cover

    def _parse(self, data: dict[str, Any]) -> Completion:
        if data.get("error"):
            raise LLMError(f"{self._model}: {data['error']}")
        choices = data.get("choices") or []
        if not choices:
            raise LLMResponseError(f"{self._model}: no choices in the response")
        choice = choices[0]
        message = choice.get("message") or {}
        finish = choice.get("finish_reason")
        if message.get("refusal"):
            raise LLMRefusalError(f"{self._model}: {message['refusal']}")
        text = message.get("content") or ""
        if finish == "length":
            raise LLMResponseError(f"{self._model}: answer cut off at max_tokens")
        if not text.strip():
            raise LLMResponseError(f"{self._model}: empty answer")
        usage = data.get("usage") or {}
        return Completion(
            text=text,
            model=data.get("model") or self._model,
            stop_reason=finish,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


def _backoff(attempt: int) -> float:
    return float(min(30, 2**attempt))


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return min(60.0, float(value)) if value else None
    except ValueError:
        return None
