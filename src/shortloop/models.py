"""Domain models shared by every stage of the pipeline.

Everything that crosses a module boundary (an idea, a script, a plan, a measured video) is a
pydantic model, so artifacts written to a job directory can be read back and validated on resume.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[\w'’-]+", re.UNICODE)


def words(text: str) -> list[str]:
    """Spoken words in `text`, punctuation dropped."""
    return _WORD.findall(text)


def first_sentence(text: str) -> str:
    parts = _SENTENCE_END.split(text.strip(), maxsplit=1)
    return parts[0] if parts else ""


class Idea(BaseModel):
    title: str = Field(min_length=3)
    angle: str = ""
    format: str = "fact"
    score: float = Field(default=0.0, ge=0, le=10, description="The model's own 1-10 estimate of retention.")
    reason: str = ""


class IdeaBatch(BaseModel):
    ideas: list[Idea] = Field(min_length=1)


class Scene(BaseModel):
    narration: str = Field(min_length=1, description="What the voice says during the scene.")
    headline: str = Field(default="", description="Short on-screen text, a few words.")
    visual: str = Field(default="", description="What the scene shows, for the renderer or an image model.")
    graphic: dict[str, Any] | None = Field(
        default=None, description="The motion graphic for the scene; see shortloop.motion.spec for the kinds."
    )

    @field_validator("narration", "headline", "visual")
    @classmethod
    def _strip(cls, value: str) -> str:
        return " ".join(value.split())


class Script(BaseModel):
    title: str
    scenes: list[Scene] = Field(min_length=2)
    hook_kind: str | None = None
    loop: bool = False

    @property
    def narration(self) -> str:
        return " ".join(s.narration for s in self.scenes)

    @property
    def hook(self) -> str:
        return first_sentence(self.scenes[0].narration)

    @property
    def word_count(self) -> int:
        return len(words(self.narration))


class Variant(BaseModel):
    """The values of every experiment dimension one video is made with."""

    arms: dict[str, str]

    def get(self, dimension: str, default: str | None = None) -> str | None:
        return self.arms.get(dimension, default)

    @property
    def length_sec(self) -> int:
        raw = self.arms.get("length", "30s").rstrip("s")
        return int(raw) if raw.isdigit() else 30

    @property
    def loop(self) -> bool:
        return self.arms.get("ending") == "loop"


class Decision(BaseModel):
    """Why the planner picked an arm: exploit a winner, follow the running leader, or explore."""

    dimension: str
    arm: str
    mode: str
    note: str = ""


class Plan(BaseModel):
    variant: Variant
    decisions: list[Decision] = Field(default_factory=list)


class WordTiming(BaseModel):
    word: str
    start: float
    end: float


class Speech(BaseModel):
    audio_path: str
    duration: float
    words: list[WordTiming]


class Observation(BaseModel):
    """One published video with its arms and the retention numbers it earned."""

    video_id: str
    arms: dict[str, str]
    metrics: dict[str, float]
    published_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def metric(self, name: str) -> float | None:
        return self.metrics.get(name)


def model_dump_json(model: BaseModel) -> str:
    return model.model_dump_json(indent=2)


def jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value
