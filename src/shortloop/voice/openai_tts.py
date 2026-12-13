"""Speech from any server with an OpenAI-style `/audio/speech` endpoint."""

from __future__ import annotations

from pathlib import Path

import httpx

from shortloop.models import Speech
from shortloop.voice.base import estimate_word_timings, wav_duration


class VoiceError(RuntimeError):
    pass


class OpenAICompatibleVoice:
    def __init__(
        self,
        *,
        model: str,
        voice: str,
        base_url: str = "https://api.openai.com/v1",
        api_key: str | None = None,
        speed: float = 1.0,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )
        self._model = model
        self._voice = voice
        self._speed = speed

    def synthesize(self, text: str, output: Path) -> Speech:
        body = {
            "model": self._model,
            "voice": self._voice,
            "input": text,
            "response_format": "wav",
            "speed": self._speed,
        }
        try:
            response = self._http.post("/audio/speech", json=body)
        except httpx.TransportError as exc:
            raise VoiceError(f"text to speech failed: {exc}") from exc
        if response.status_code >= 400:
            raise VoiceError(f"text to speech failed: HTTP {response.status_code}: {response.text[:300]}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(response.content)
        try:
            duration = round(wav_duration(output), 3)
        except Exception as exc:  # noqa: BLE001 - any parse failure means the server sent no usable WAV
            raise VoiceError("the speech endpoint did not return a WAV file") from exc
        return Speech(audio_path=str(output), duration=duration, words=estimate_word_timings(text, duration))
