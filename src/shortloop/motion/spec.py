"""What a scene shows: the graphic kinds a script can ask for, validated before anything is drawn.

The script model keeps a scene's graphic as a plain dict so that one odd field from the model does
not throw away the whole script; `parse_graphic` turns it into one of these, and the writer's checks
send an unusable graphic back to the model with the validation error.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator


class _Graphic(BaseModel):
    model_config = {"extra": "ignore"}


class Kinetic(_Graphic):
    """Words of the headline slamming in, one keyword marked."""

    kind: Literal["kinetic"] = "kinetic"
    text: str = Field(min_length=1, max_length=60)
    highlight: str | None = None


class Stat(_Graphic):
    """One big number counting up to its value."""

    kind: Literal["stat"]
    value: float
    prefix: str = Field(default="", max_length=3)
    suffix: str = Field(default="", max_length=6)
    label: str = Field(default="", max_length=60)
    decimals: int = Field(default=0, ge=0, le=2)


class Item(_Graphic):
    label: str = Field(min_length=1, max_length=30)
    value: float = Field(ge=0)


class Compare(_Graphic):
    """Two values side by side, bars growing to scale."""

    kind: Literal["compare"]
    title: str = Field(default="", max_length=40)
    items: list[Item] = Field(min_length=2, max_length=2)
    unit: str = Field(default="", max_length=8)


class Bars(_Graphic):
    """A small bar chart, the highlighted bar in the accent colour."""

    kind: Literal["bars"]
    title: str = Field(default="", max_length=40)
    items: list[Item] = Field(min_length=3, max_length=5)
    unit: str = Field(default="", max_length=8)
    highlight: int | None = None


class Steps(_Graphic):
    """A short list, each item arriving as the voice says it."""

    kind: Literal["list"]
    title: str = Field(default="", max_length=40)
    items: list[str] = Field(min_length=2, max_length=4)

    @field_validator("items")
    @classmethod
    def _short(cls, items: list[str]) -> list[str]:
        if any(not item.strip() or len(item) > 48 for item in items):
            raise ValueError("each list item needs 1 to 48 characters")
        return [item.strip() for item in items]


class Myth(_Graphic):
    """A common claim, struck through and stamped MYTH (or confirmed and stamped FACT)."""

    kind: Literal["myth"]
    claim: str = Field(min_length=3, max_length=80)
    verdict: Literal["myth", "fact"] = "myth"


class Ring(_Graphic):
    """A percentage filling a ring."""

    kind: Literal["ring"]
    value: float = Field(ge=0, le=100)
    label: str = Field(default="", max_length=60)


class Quote(_Graphic):
    """A line set large and lit word by word in time with the voice."""

    kind: Literal["quote"]
    text: str = Field(min_length=3, max_length=140)


Graphic = Annotated[
    Kinetic | Stat | Compare | Bars | Steps | Myth | Ring | Quote, Field(discriminator="kind")
]
KINDS = ("kinetic", "stat", "compare", "bars", "list", "myth", "ring", "quote")

_ADAPTER: TypeAdapter[Graphic] = TypeAdapter(Graphic)


class GraphicError(ValueError):
    pass


def validate_graphic(raw: dict[str, Any]) -> Graphic:
    """The graphic `raw` describes; GraphicError with a short reason when it is unusable."""
    try:
        return _ADAPTER.validate_python(raw)
    except ValidationError as exc:
        reasons = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'][1:]) or 'kind'}: {e['msg']}" for e in exc.errors()[:3]
        )
        raise GraphicError(reasons) from exc


def parse_graphic(raw: dict[str, Any] | None, headline: str, narration: str = "") -> Graphic:
    """The scene's graphic, falling back to kinetic type on its headline when there is none or it is
    unusable, so a render never fails on a graphic."""
    if raw:
        try:
            return validate_graphic(raw)
        except GraphicError:
            pass
    text = headline.strip() or " ".join(narration.split()[:5]) or "..."
    return Kinetic(text=text[:60])


# Kinds whose whole job is to put the spoken line on screen; captions under them would say it twice.
TEXT_KINDS = frozenset({"kinetic", "quote"})
_WORD = re.compile(r"[a-z0-9]+")


def screen_words(graphic: Graphic) -> set[str]:
    """Lower-case words the graphic writes on screen, to keep captions from repeating them."""
    parts: list[str] = []
    for name, value in graphic.model_dump().items():
        if name == "kind":
            continue
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(v["label"] if isinstance(v, dict) else str(v) for v in value)
    return set(_WORD.findall(" ".join(parts).lower()))
