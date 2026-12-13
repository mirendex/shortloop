"""Offline LLM clients: one replays scripted answers in tests, the other writes demo content."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable

from shortloop.llm.base import ChatMessage, Completion, LLMError
from shortloop.models import words

Responder = Callable[[list[ChatMessage], str | None], str]


class ScriptedLLM:
    """Returns the given answers in order (or from a function) and records every call."""

    def __init__(self, answers: Iterable[str] | Responder, model: str = "scripted") -> None:
        self._model = model
        self._responder: Responder | None = None
        self._answers: list[str] = []
        if callable(answers):
            self._responder = answers
        else:
            self._answers = list(answers)
        self.calls: list[tuple[list[ChatMessage], str | None]] = []

    @property
    def model(self) -> str:
        return self._model

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: str | None = None,
        max_tokens: int | None = None,
    ) -> Completion:
        self.calls.append((list(messages), system))
        if self._responder is not None:
            text = self._responder(messages, system)
        elif self._answers:
            text = self._answers.pop(0)
        else:
            raise LLMError("ScriptedLLM ran out of answers")
        return Completion(
            text=text, model=self._model, stop_reason="end_turn", input_tokens=10, output_tokens=10
        )


_TASK = re.compile(r'<task name="([a-z_]+)"')
_FIELD = re.compile(r"^- (\w[\w ]*): (.*)$", re.MULTILINE)

_DEMO_IDEAS = [
    ("Bread goes stale faster in the fridge", "myth", "the fridge speeds up staling", 8.0),
    ("Your phone screen is dirtier than a toilet seat", "comparison", "a daily object you trust", 7.5),
    ("Honey found in tombs is still edible", "fact", "food that never spoils", 7.0),
    ("Cold water does not burn more calories", "myth", "a fitness belief turned over", 6.5),
]

_DEMO_SCENES = [
    ("Bread goes stale six times faster in the fridge.", "6x faster", "a loaf next to an open fridge"),
    (
        "Cold makes starch crystallise, the same thing that happens over days on the counter.",
        "starch crystallises",
        "starch molecules locking together",
    ),
    (
        "At fridge temperature that process runs at its fastest.",
        "fridge = fastest",
        "a thermometer at 4 degrees",
    ),
    (
        "Freeze the slices instead and they toast back to fresh in two minutes.",
        "freeze, then toast",
        "frozen slices going into a toaster",
    ),
]


# Middle scenes the demo adds, in order, until the script reaches the requested length.
_DEMO_EXTRA = [
    (
        "A loaf on the counter stays soft for about three days.",
        "3 days on the counter",
        "a loaf on a wooden board",
    ),
    (
        "In the fridge the same loaf feels dry after one night.",
        "dry by morning",
        "a hand squeezing a hard slice",
    ),
    (
        "It is not losing water, the crumb is turning back into crystals.",
        "not water, crystals",
        "a close-up of crumb texture",
    ),
    (
        "Mould does slow down in the cold, which is why the myth survives.",
        "why the myth lives",
        "a mouldy slice beside a fresh one",
    ),
    (
        "Bakeries never store bread in a fridge for exactly this reason.",
        "bakers know",
        "a baker sliding loaves onto a shelf",
    ),
]
_BUDGET = re.compile(r"about (\d+) spoken words")


class DemoLLM:
    """Deterministic, offline answers shaped like a real model's, so the whole pipeline runs without keys."""

    model = "demo"

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: str | None = None,
        max_tokens: int | None = None,
    ) -> Completion:
        prompt = messages[0]["content"]
        match = _TASK.search(prompt)
        task = match.group(1) if match else ""
        fields = {k.strip().lower(): v.strip() for k, v in _FIELD.findall(prompt)}
        if task == "ideas":
            body: object = {
                "ideas": [
                    {"title": t, "format": f, "angle": a, "score": s, "reason": "concrete, visual, everyday"}
                    for t, f, a, s in _DEMO_IDEAS
                ]
            }
        elif task == "script":
            body = self._script(fields)
        elif task == "judge":
            body = {"score": 8, "problems": []}
        else:
            raise LLMError(f"DemoLLM has no answer for task {task!r}")
        text = json.dumps(body)
        return Completion(text=text, model=self.model, stop_reason="end_turn")

    @staticmethod
    def _script(fields: dict[str, str]) -> dict[str, object]:
        loop = fields.get("ending", "").startswith("loop")
        match = _BUDGET.search(fields.get("length", ""))
        budget = int(match.group(1)) if match else 0
        rows = list(_DEMO_SCENES)
        extra = iter(_DEMO_EXTRA)
        while budget and sum(len(words(n)) for n, _, _ in rows) < 0.85 * budget:
            row = next(extra, None)
            if row is None:
                break
            rows.insert(len(rows) - 1, row)
        scenes = [{"narration": n, "headline": h, "visual": v} for n, h, v in rows]
        if loop:
            scenes[-1]["narration"] = "Freeze the slices instead, because in the fridge"
        return {"title": fields.get("idea", _DEMO_IDEAS[0][0]), "scenes": scenes}
