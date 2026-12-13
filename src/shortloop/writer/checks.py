"""Rule-based checks on a script: cheap, deterministic, run before any money is spent on voice or render.

Each check returns a problem in plain words (fed back to the model on revision) or None.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from shortloop.models import Script, first_sentence, words
from shortloop.motion.spec import GraphicError, validate_graphic

MAX_HOOK_WORDS = 9
MAX_HEADLINE_WORDS = 6
MAX_NUMBERS = 4
LENGTH_TOLERANCE = (0.75, 1.15)
PAYOFF_OVERLAP = 0.6

_DECIMAL = re.compile(r"\d+[.,]\d+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_SETUP_OPENERS = ("did you know", "have you ever", "in this video", "today", "hey", "so,", "let's", "imagine")
_TERMINAL = (".", "!", "?", "…")
_STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "is",
    "are",
    "it",
    "that",
    "this",
    "your",
}


@dataclass(frozen=True)
class Problem:
    check: str
    message: str
    hard: bool = True

    def __str__(self) -> str:
        return self.message


def hook_too_long(script: Script, budget: int) -> str | None:
    count = len(words(script.hook))
    if count > MAX_HOOK_WORDS:
        return f"The first sentence has {count} words; cut it to {MAX_HOOK_WORDS} or fewer, claim first."
    return None


def hook_opens_on_setup(script: Script, budget: int) -> str | None:
    hook = script.hook.lower()
    for opener in _SETUP_OPENERS:
        if hook.startswith(opener):
            return f'The hook opens with "{opener}"; open on the claim itself.'
    return None


def hook_has_decimal(script: Script, budget: int) -> str | None:
    if _DECIMAL.search(script.hook):
        return "The hook has a decimal number; say a round figure in the hook."
    return None


def wrong_length(script: Script, budget: int) -> str | None:
    count = script.word_count
    low, high = LENGTH_TOLERANCE
    if count > budget * high:
        return f"The narration has {count} words for a budget of {budget}; cut it."
    if count < budget * low:
        return f"The narration has {count} words for a budget of {budget}; add a concrete detail."
    return None


def payoff_repeats_hook(script: Script, budget: int) -> str | None:
    hook = _content_words(script.hook)
    payoff = _content_words(first_sentence(script.scenes[1].narration))
    if hook and payoff and len(hook & payoff) / len(payoff) >= PAYOFF_OVERLAP:
        return "Scene 2 restates the hook; it must pay it off with a new detail."
    return None


def headline_too_long(script: Script, budget: int) -> str | None:
    for index, scene in enumerate(script.scenes, 1):
        if len(words(scene.headline)) > MAX_HEADLINE_WORDS:
            return f"Scene {index}'s headline is too long; keep it to {MAX_HEADLINE_WORDS} words."
    return None


def too_many_numbers(script: Script, budget: int) -> str | None:
    count = len(_NUMBER.findall(script.narration))
    if count > MAX_NUMBERS:
        return f"The narration says {count} numbers; keep the {MAX_NUMBERS} that matter most."
    return None


def ending_shape(script: Script, budget: int) -> str | None:
    """A looping video ends mid-thought so its last words run on into the first sentence on replay;
    a closed one ends on a full stop."""
    last = script.scenes[-1].narration.rstrip()
    if script.loop and last.endswith(_TERMINAL):
        return (
            "This video loops: the last sentence must stay unfinished so that, read straight into the "
            "first sentence, it makes one sentence. Drop its final full stop and rewrite it to lead in."
        )
    if not script.loop and not last.endswith(_TERMINAL):
        return "The last sentence is unfinished; end the video on a complete sentence."
    if script.loop and _content_words(last) and _content_words(last) <= _content_words(script.hook):
        return "The loop ending only repeats the hook; it must lead into it with new words."
    return None


def bad_graphic(script: Script, budget: int) -> str | None:
    for index, scene in enumerate(script.scenes, 1):
        if scene.graphic is None:
            continue
        try:
            validate_graphic(scene.graphic)
        except GraphicError as exc:
            return f"Scene {index}'s graphic is not usable ({exc}); fix it or use a kinetic graphic."
    return None


Check = Callable[[Script, int], str | None]

CHECKS: dict[str, Check] = {
    "hook_too_long": hook_too_long,
    "hook_opens_on_setup": hook_opens_on_setup,
    "hook_has_decimal": hook_has_decimal,
    "wrong_length": wrong_length,
    "payoff_repeats_hook": payoff_repeats_hook,
    "headline_too_long": headline_too_long,
    "too_many_numbers": too_many_numbers,
    "ending_shape": ending_shape,
    "bad_graphic": bad_graphic,
}
# Soft problems are fixed when the model revises anyway; a bad graphic falls back to kinetic type.
SOFT_CHECKS = {"headline_too_long", "too_many_numbers", "bad_graphic"}


def review(script: Script, word_budget: int) -> list[Problem]:
    problems = []
    for name, check in CHECKS.items():
        message = check(script, word_budget)
        if message:
            problems.append(Problem(name, message, hard=name not in SOFT_CHECKS))
    return problems


def _content_words(text: str) -> set[str]:
    return {w.lower() for w in words(text) if w.lower() not in _STOPWORDS}
