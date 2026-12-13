"""A voice that speaks no words: silent audio at a natural pace, for offline runs and tests."""

from __future__ import annotations

from pathlib import Path

from shortloop.models import Speech
from shortloop.voice.base import estimate_word_timings, natural_duration, write_silence


class SilentVoice:
    def __init__(self, words_per_second: float = 2.6) -> None:
        self.words_per_second = words_per_second

    def synthesize(self, text: str, output: Path) -> Speech:
        duration = round(natural_duration(text, self.words_per_second), 3)
        write_silence(output, duration)
        return Speech(audio_path=str(output), duration=duration, words=estimate_word_timings(text, duration))
