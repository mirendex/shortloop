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
    ("A day on Venus is longer than its year", "fact", "a planet that breaks every rule", 8.5),
    ("Your phone screen is dirtier than a toilet seat", "comparison", "a daily object you trust", 7.5),
    ("Honey found in tombs is still edible", "fact", "food that never spoils", 7.0),
    ("Cold water does not burn more calories", "myth", "a fitness belief turned over", 6.5),
]

# (narration, headline, visual, graphic). The base scenes make the shortest video; the extra
# middle scenes are added in order until the script reaches the requested length.
DemoRow = tuple[str, str, str, dict[str, object]]

_DEMO_SCENES: list[DemoRow] = [
    (
        "A day on Venus outlasts its whole year. One turn takes 243 Earth days.",
        "243-day days",
        "Venus turning slowly against the Sun",
        {"kind": "stat", "value": 243, "label": "Earth days in one Venus day"},
    ),
    (
        "Earth's equator spins at almost seventeen hundred kilometres an hour. Venus manages six and a half.",
        "barely turning",
        "two globes spinning side by side",
        {
            "kind": "compare",
            "title": "Spin at the equator",
            "items": [{"label": "Earth", "value": 1670}, {"label": "Venus", "value": 6.5}],
            "unit": "km/h",
        },
    ),
    (
        "And the hottest planet is not Mercury, closest to the Sun. It is Venus, at 465 degrees.",
        "hotter than Mercury",
        "the inner planets lined up by heat",
        {"kind": "myth", "claim": "Mercury is the hottest planet", "verdict": "myth"},
    ),
    (
        "Stand on the surface and you would feel 92 times our air pressure and watch lead melt.",
        "no place to land",
        "a probe glowing on a cracked plain",
        {
            "kind": "list",
            "title": "On Venus you would",
            "items": ["Feel 92x the pressure", "Breathe carbon dioxide", "Watch lead melt"],
        },
    ),
]

_DEMO_EXTRA: list[DemoRow] = [
    (
        "It even spins backwards, so the Sun comes up in the west.",
        "sunrise in the west",
        "a sunrise over a yellow horizon",
        {"kind": "kinetic", "text": "The Sun rises in the west", "highlight": "west"},
    ),
    (
        "Its air is ninety-six percent carbon dioxide, a blanket that never lets the heat out.",
        "a heat blanket",
        "thick yellow clouds wrapping the planet",
        {"kind": "ring", "value": 96, "label": "of the air is carbon dioxide"},
    ),
    (
        "No other planet in the solar system comes close to a day that long.",
        "the slowest day",
        "planets lined up with clocks",
        {
            "kind": "bars",
            "title": "One day, in Earth days",
            "items": [
                {"label": "Venus", "value": 243},
                {"label": "Mercury", "value": 59},
                {"label": "Mars", "value": 1},
                {"label": "Earth", "value": 1},
            ],
            "highlight": 0,
        },
    ),
    (
        "Astronomers call it our twin, and yet it is the least friendly world nearby.",
        "Earth's twin",
        "Earth and Venus side by side",
        {"kind": "quote", "text": "Our twin is the least friendly world nearby"},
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
        while budget and sum(len(words(row[0])) for row in rows) < 0.85 * budget:
            row = next(extra, None)
            if row is None:
                break
            rows.insert(len(rows) - 1, row)
        scenes = [{"narration": n, "headline": h, "visual": v, "graphic": g} for n, h, v, g in rows]
        if loop:
            scenes[-1]["narration"] = "Stay long enough for one sunrise and you will see why"
        return {"title": fields.get("idea", _DEMO_IDEAS[0][0]), "scenes": scenes}
