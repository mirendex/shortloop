"""Pitching ideas, dropping repeats of recent videos, and picking the one to make."""

from __future__ import annotations

import difflib
import re

from shortloop.config import ChannelConfig
from shortloop.llm import LLMClient, generate
from shortloop.llm.base import Usage
from shortloop.models import Idea, IdeaBatch
from shortloop.prompts import render

REPEAT_RATIO = 0.75
# A format the last videos already used loses this much of its score: the same shape twice in a row
# reads as a template to viewers and to the platform.
RECENT_FORMAT_PENALTY = 1.5
RECENT_FORMAT_WINDOW = 2

_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)


def normalise_title(title: str) -> str:
    return " ".join(_NON_WORD.sub(" ", title.lower()).split())


def is_repeat(title: str, recent: list[str], threshold: float = REPEAT_RATIO) -> bool:
    key = normalise_title(title)
    for other in recent:
        other_key = normalise_title(other)
        if not other_key:
            continue
        if difflib.SequenceMatcher(None, key, other_key).ratio() >= threshold:
            return True
        a, b = set(key.split()), set(other_key.split())
        if a and b and len(a & b) / min(len(a), len(b)) >= 0.8:
            return True
    return False


def generate_ideas(
    llm: LLMClient,
    channel: ChannelConfig,
    *,
    count: int = 6,
    recent_titles: list[str] | None = None,
    evidence: str = "",
    usage: Usage | None = None,
) -> list[Idea]:
    recent_titles = recent_titles or []
    prompt = render(
        "ideas",
        count=count,
        niche=channel.niche,
        audience=channel.audience,
        language=channel.language,
        topics=", ".join(channel.topics) or "any",
        recent="\n".join(f"- {t}" for t in recent_titles[-40:]) or "- (none yet)",
        evidence=evidence,
    )
    batch = generate(llm, IdeaBatch, prompt, usage=usage, step="ideas")
    seen: list[str] = list(recent_titles)
    fresh: list[Idea] = []
    for idea in batch.ideas:
        if is_repeat(idea.title, seen):
            continue
        fresh.append(idea)
        seen.append(idea.title)
    return fresh


def pick_idea(
    ideas: list[Idea],
    *,
    recent_formats: list[str] | None = None,
    format_bias: dict[str, float] | None = None,
) -> Idea | None:
    """The model's own score, minus a penalty for repeating a recent format, plus any bias the
    channel's numbers put on a format. Ties keep the model's order."""
    if not ideas:
        return None
    recent = [f.lower() for f in (recent_formats or [])[:RECENT_FORMAT_WINDOW]]
    bias = {k.lower(): v for k, v in (format_bias or {}).items()}

    def weight(idea: Idea) -> float:
        fmt = idea.format.lower()
        return idea.score - (RECENT_FORMAT_PENALTY if fmt in recent else 0.0) + bias.get(fmt, 0.0)

    return max(ideas, key=weight)
