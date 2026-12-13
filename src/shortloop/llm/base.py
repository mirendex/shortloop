"""The provider-neutral interface every LLM backend implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, TypedDict


class ChatMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    stop_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Usage:
    """Running token totals for one pipeline run, across providers and calls."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    by_step: dict[str, int] = field(default_factory=dict)

    def add(self, completion: Completion, step: str = "") -> None:
        self.calls += 1
        self.input_tokens += completion.input_tokens
        self.output_tokens += completion.output_tokens
        if step:
            self.by_step[step] = (
                self.by_step.get(step, 0) + completion.input_tokens + completion.output_tokens
            )


class LLMError(RuntimeError):
    """Any failure talking to a model."""


class LLMResponseError(LLMError):
    """The model answered, but not with something usable (truncated, empty)."""


class LLMRefusalError(LLMError):
    """The model declined the request."""


class LLMClient(Protocol):
    """One completion from a list of chat messages. Implementations handle their own retries."""

    @property
    def model(self) -> str: ...

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: str | None = None,
        max_tokens: int | None = None,
    ) -> Completion: ...
