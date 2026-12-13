"""The voice interface, plus word timings estimated from the text when a provider gives none.

Estimated timings are good enough to cut scenes and drive word-by-word captions. A forced aligner
(for example faster-whisper with word timestamps) can replace `estimate_word_timings` without
touching anything downstream: everything reads `Speech.words`.
"""

from __future__ import annotations

import re
import wave
from pathlib import Path
from typing import Protocol

from shortloop.models import Speech, WordTiming

LEAD_IN_SEC = 0.12
PAUSE_COMMA = 0.18
PAUSE_SENTENCE = 0.35
_HAS_WORD = re.compile(r"\w", re.UNICODE)


class Voice(Protocol):
    def synthesize(self, text: str, output: Path) -> Speech: ...


def spoken_tokens(text: str) -> list[str]:
    return [t for t in text.split() if _HAS_WORD.search(t)]


def _pause_after(token: str) -> float:
    if token.endswith((".", "!", "?", "…")):
        return PAUSE_SENTENCE
    if token.endswith((",", ";", ":")):
        return PAUSE_COMMA
    return 0.0


def natural_duration(text: str, words_per_second: float) -> float:
    tokens = spoken_tokens(text)
    return LEAD_IN_SEC + len(tokens) / words_per_second + sum(_pause_after(t) for t in tokens[:-1])


def estimate_word_timings(text: str, duration: float) -> list[WordTiming]:
    """Spread the tokens of `text` over `duration`: longer words take longer, punctuation adds a pause."""
    tokens = spoken_tokens(text)
    if not tokens:
        return []
    pauses = [_pause_after(t) for t in tokens[:-1]] + [0.0]
    speaking = max(0.1, duration - LEAD_IN_SEC - sum(pauses))
    weights = [len(_HAS_WORD.sub("x", t).strip(".,!?;:…\"'")) + 2 for t in tokens]
    scale = speaking / sum(weights)
    timings = []
    clock = LEAD_IN_SEC
    for token, weight, pause in zip(tokens, weights, pauses, strict=True):
        end = clock + weight * scale
        timings.append(WordTiming(word=token, start=round(clock, 3), end=round(end, 3)))
        clock = end + pause
    return timings


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() / float(wav.getframerate())


def write_silence(path: Path, duration: float, sample_rate: int = 24000) -> None:
    frames = int(duration * sample_rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * frames)
