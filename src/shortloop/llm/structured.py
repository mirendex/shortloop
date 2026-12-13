"""Typed JSON answers from any LLMClient.

Models occasionally wrap JSON in prose or code fences, or leave one comma out of a long answer.
`generate` extracts the JSON, repairs small syntax slips, validates it against a pydantic schema and,
when validation still fails, sends the error back to the model and asks once more.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, TypeVar

import json_repair
from pydantic import BaseModel, ValidationError

from shortloop.llm.base import ChatMessage, LLMClient, LLMError, Usage

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


class StructuredOutputError(LLMError):
    def __init__(self, message: str, raw: str = "") -> None:
        super().__init__(message)
        self.raw = raw


def extract_json(text: str) -> Any:
    """The first JSON object or array in `text`, repaired if needed. Raises ValueError when none."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)] or [text]
    for chunk in candidates:
        start = min((i for i in (chunk.find("{"), chunk.find("[")) if i >= 0), default=-1)
        if start < 0:
            continue
        body = chunk[start:]
        try:
            value, _ = json.JSONDecoder().raw_decode(body)
            return value
        except json.JSONDecodeError:
            repaired = json_repair.loads(body)
            if isinstance(repaired, dict | list) and repaired:
                return repaired
    raise ValueError("no JSON object found in the answer")


def generate(
    client: LLMClient,
    schema: type[T],
    prompt: str,
    *,
    system: str | None = None,
    max_attempts: int = 3,
    usage: Usage | None = None,
    step: str = "",
) -> T:
    """Ask `client` for JSON matching `schema`, retrying with the validation error as feedback."""
    messages: list[ChatMessage] = [{"role": "user", "content": prompt}]
    last_error = ""
    raw = ""
    for attempt in range(1, max_attempts + 1):
        completion = client.complete(messages, system=system)
        if usage is not None:
            usage.add(completion, step)
        raw = completion.text
        try:
            data = extract_json(raw)
            return schema.model_validate(data)
        except (ValueError, ValidationError) as exc:
            last_error = _short_error(exc)
            logger.info(
                "%s: attempt %d/%d rejected: %s", step or schema.__name__, attempt, max_attempts, last_error
            )
            messages = [
                *messages,
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": (
                        "Your answer could not be used: "
                        f"{last_error}\nReply with the corrected JSON only, no commentary."
                    ),
                },
            ]
    raise StructuredOutputError(
        f"{schema.__name__}: no valid answer after {max_attempts} attempts: {last_error}", raw
    )


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc']) or 'root'}: {e['msg']}" for e in exc.errors()[:5]]
        return "; ".join(parts)
    return str(exc)
