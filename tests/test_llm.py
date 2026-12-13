from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from shortloop.llm.anthropic import FALLBACK_BETA, AnthropicClient
from shortloop.llm.base import LLMError, LLMRefusalError, LLMResponseError, Usage
from shortloop.llm.fake import DemoLLM, ScriptedLLM
from shortloop.llm.openai_compat import OpenAICompatibleClient
from shortloop.llm.structured import StructuredOutputError, extract_json, generate
from shortloop.models import IdeaBatch, Script

USER = [{"role": "user", "content": "hi"}]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('Sure!\n```json\n{"a": 2}\n```\nDone.', {"a": 2}),
        ('Here: {"a": 3} and more text', {"a": 3}),
        ('{"a": 4,}', {"a": 4}),
        ("[1, 2]", [1, 2]),
    ],
)
def test_extract_json(text: str, expected: Any) -> None:
    assert extract_json(text) == expected


def test_extract_json_without_json() -> None:
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_generate_retries_with_the_validation_error() -> None:
    llm = ScriptedLLM(['{"ideas": []}', '{"ideas": [{"title": "Salt melts ice"}]}'])
    usage = Usage()
    batch = generate(llm, IdeaBatch, "ideas please", usage=usage, step="ideas")
    assert batch.ideas[0].title == "Salt melts ice"
    assert usage.calls == 2
    feedback = llm.calls[1][0][-1]["content"]
    assert "ideas" in feedback and "could not be used" in feedback


def test_generate_gives_up() -> None:
    llm = ScriptedLLM(["nope"] * 3)
    with pytest.raises(StructuredOutputError):
        generate(llm, IdeaBatch, "x", max_attempts=3)


def _chat(content: str | None, finish: str = "stop", **message: Any) -> dict[str, Any]:
    return {
        "model": "m",
        "choices": [{"message": {"content": content, **message}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 7},
    }


def _client(handler: Any, **kwargs: Any) -> OpenAICompatibleClient:
    return OpenAICompatibleClient(
        "m",
        base_url="https://llm.test/v1",
        api_key="k",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
        **kwargs,
    )


def test_openai_compatible_request_and_usage() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_chat("hello"))

    completion = _client(handler, temperature=0.3).complete(USER, system="be brief")
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer k"
    assert body["messages"][0] == {"role": "system", "content": "be brief"}
    assert body["temperature"] == 0.3
    assert (completion.text, completion.input_tokens, completion.output_tokens) == ("hello", 5, 7)


def test_openai_compatible_retries_rate_limits() -> None:
    answers = [httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200, json=_chat("ok"))]
    assert _client(lambda r: answers.pop(0)).complete(USER).text == "ok"


def test_openai_compatible_errors() -> None:
    with pytest.raises(LLMError):
        _client(lambda r: httpx.Response(401, text="bad key")).complete(USER)
    with pytest.raises(LLMResponseError):
        _client(lambda r: httpx.Response(200, json=_chat("half", finish="length"))).complete(USER)
    with pytest.raises(LLMRefusalError):
        _client(lambda r: httpx.Response(200, json=_chat(None, refusal="no"))).complete(USER)


class FakeMessages:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.response


def _anthropic_response(stop: str = "end_turn", text: str = "hi", **extra: Any) -> Any:
    return SimpleNamespace(
        stop_reason=stop,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=3, output_tokens=4),
        **extra,
    )


def _fake_sdk(response: Any) -> tuple[Any, FakeMessages, FakeMessages]:
    plain, beta = FakeMessages(response), FakeMessages(response)
    return SimpleNamespace(messages=plain, beta=SimpleNamespace(messages=beta)), plain, beta


def test_anthropic_uses_server_side_fallbacks_and_effort() -> None:
    sdk, plain, beta = _fake_sdk(_anthropic_response())
    completion = AnthropicClient(client=sdk).complete(USER, system="s")
    call = beta.calls[0]
    assert not plain.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["betas"] == [FALLBACK_BETA] and call["fallbacks"] == "default"
    assert call["output_config"] == {"effort": "medium"}
    assert call["system"] == "s"
    assert "thinking" not in call and "temperature" not in call
    assert (completion.text, completion.input_tokens) == ("hi", 3)


def test_anthropic_without_fallbacks() -> None:
    sdk, plain, beta = _fake_sdk(_anthropic_response())
    AnthropicClient(client=sdk, fallbacks=False, effort=None).complete(USER)
    assert plain.calls and not beta.calls
    assert "output_config" not in plain.calls[0]


def test_anthropic_refusal_and_truncation() -> None:
    refusal = _anthropic_response("refusal", stop_details=SimpleNamespace(category="cyber"))
    with pytest.raises(LLMRefusalError, match="cyber"):
        AnthropicClient(client=_fake_sdk(refusal)[0]).complete(USER)
    with pytest.raises(LLMResponseError):
        AnthropicClient(client=_fake_sdk(_anthropic_response("max_tokens"))[0]).complete(USER)


def test_demo_llm_writes_a_valid_script_for_any_length() -> None:
    for words, ending in ((57, "closed"), (86, "loop. End mid-sentence")):
        prompt = (
            '<task name="script">\n- idea: X\n'
            f"- length: 30 seconds, about {words} spoken words\n- ending: {ending}\n"
        )
        script = generate(DemoLLM(), Script, prompt)
        assert 0.75 * words <= script.word_count <= 1.15 * words
        assert script.scenes[-1].narration.endswith(".") is (ending == "closed")
