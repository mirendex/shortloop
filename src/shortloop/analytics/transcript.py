"""What was being said when viewers left.

The pipeline keeps the word timings of every video it renders, so a drop at 4.2 s resolves to the
sentence on screen at 4.2 s, not to a vague region of the video. That sentence is what a writer edits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from shortloop.analytics.retention import RetentionCurve
from shortloop.models import WordTiming

_SENTENCE_END = (".", "!", "?", "…")


@dataclass(frozen=True)
class Line:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class DropLine:
    at_sec: float
    lost: float
    text: str

    def __str__(self) -> str:
        return f'{self.at_sec:.1f}s, -{self.lost:.0%}: "{self.text}"'


def sentences(words: list[WordTiming]) -> list[Line]:
    lines: list[Line] = []
    current: list[WordTiming] = []
    for word in words:
        current.append(word)
        if word.word.endswith(_SENTENCE_END):
            lines.append(Line(current[0].start, current[-1].end, " ".join(w.word for w in current)))
            current = []
    if current:
        lines.append(Line(current[0].start, current[-1].end, " ".join(w.word for w in current)))
    return lines


def line_at(words: list[WordTiming], sec: float) -> Line | None:
    lines = sentences(words)
    for line in lines:
        if line.start <= sec < line.end:
            return line
    # Between sentences, the one just said is what the viewer reacted to.
    before = [line for line in lines if line.end <= sec]
    return before[-1] if before else (lines[0] if lines else None)


def explain_drop(curve: RetentionCurve, words: list[WordTiming], window_sec: float = 1.0) -> DropLine | None:
    drop = curve.steepest_drop(window_sec=window_sec)
    if drop is None or drop.lost <= 0:
        return None
    line = line_at(words, drop.at_sec + window_sec / 2)
    if line is None:
        return None
    return DropLine(at_sec=drop.at_sec, lost=drop.lost, text=re.sub(r"\s+", " ", line.text))
