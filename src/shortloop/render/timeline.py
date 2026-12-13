"""When each scene starts and ends, from the voice's word timings."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from shortloop.models import Script, Speech, WordTiming, words

# A closed video holds its last frame this long after the voice ends; a loop cuts straight back to the start.
CLOSED_TAIL_SEC = 0.6


class TimedScene(BaseModel):
    index: int
    start: float
    end: float
    headline: str
    narration: str
    graphic: dict[str, Any] | None = None


class Timeline(BaseModel):
    duration: float
    scenes: list[TimedScene]
    words: list[WordTiming]
    palette: str
    loop: bool


def scene_word_ranges(script: Script, word_count: int) -> list[tuple[int, int]]:
    """Which spoken words belong to each scene. Exact when the speech has the script's word count,
    proportional otherwise (an aligner may split or merge a word)."""
    counts = [max(1, len(words(s.narration))) for s in script.scenes]
    total = sum(counts)
    ranges: list[tuple[int, int]] = []
    start = 0
    acc = 0
    for i, count in enumerate(counts):
        acc += count
        end = word_count if i == len(counts) - 1 else round(acc * word_count / total)
        end = max(end, start + 1) if word_count > start else start
        ranges.append((start, min(end, word_count)))
        start = min(end, word_count)
    return ranges


def build_timeline(script: Script, speech: Speech, palette: str) -> Timeline:
    if not speech.words:
        raise ValueError("the speech has no word timings")
    duration = speech.duration + (0.0 if script.loop else CLOSED_TAIL_SEC)
    ranges = scene_word_ranges(script, len(speech.words))
    starts = [0.0]
    for first, _ in ranges[1:]:
        index = min(first, len(speech.words) - 1)
        starts.append(round(speech.words[index].start, 3))
    scenes = []
    for i, scene in enumerate(script.scenes):
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(starts) else duration
        scenes.append(
            TimedScene(
                index=i,
                start=start,
                end=max(end, start + 0.1),
                headline=scene.headline,
                narration=scene.narration,
                graphic=scene.graphic,
            )
        )
    return Timeline(
        duration=round(duration, 3), scenes=scenes, words=speech.words, palette=palette, loop=script.loop
    )
