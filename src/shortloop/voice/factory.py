"""Builds the configured voice."""

from __future__ import annotations

from shortloop.config import VoiceConfig
from shortloop.voice.base import Voice


def build_voice(config: VoiceConfig) -> Voice:
    if config.provider == "openai":
        from shortloop.voice.openai_tts import OpenAICompatibleVoice

        return OpenAICompatibleVoice(
            model=config.model, voice=config.voice, base_url=config.base_url, api_key=config.api_key()
        )
    from shortloop.voice.silent import SilentVoice

    return SilentVoice(config.words_per_second)
