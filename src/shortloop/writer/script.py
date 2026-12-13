"""Writing a script for one idea and one variant, checked and revised until it passes."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from shortloop.config import ChannelConfig
from shortloop.llm import LLMClient, generate
from shortloop.llm.base import Usage
from shortloop.models import Idea, Script, Variant
from shortloop.prompts import render
from shortloop.writer.checks import review

logger = logging.getLogger(__name__)

# The kinds of first sentence the hook experiment tests, by arm name.
HOOK_KINDS = {
    "danger": "name the danger or the cost outright",
    "number": "lead with the number that shocks",
    "order": "give the viewer an instruction or a promise",
    "myth": "turn over a common belief",
    "stake": "put the viewer's own body, home or money at stake",
}

LOOP_RULE = (
    "loop. The video replays automatically, so its last sentence is left unfinished and leads straight "
    "back into the first sentence: read together they make one sentence. Do not end it with a full stop."
)
CLOSED_RULE = "closed. End on a complete sentence that leaves the viewer one thing they can use."


def word_budget(seconds: int, words_per_second: float) -> int:
    return max(20, round(seconds * words_per_second))


class Verdict(BaseModel):
    score: int = Field(ge=1, le=10)
    problems: list[str] = Field(default_factory=list)


@dataclass
class ScriptResult:
    script: Script
    attempts: int
    open_problems: list[str] = field(default_factory=list)
    judge_score: int | None = None


class ScriptWriter:
    def __init__(
        self,
        llm: LLMClient,
        channel: ChannelConfig,
        *,
        words_per_second: float = 2.6,
        revisions: int = 2,
        judge: LLMClient | None = None,
        judge_threshold: int = 6,
        usage: Usage | None = None,
    ) -> None:
        self._llm = llm
        self._channel = channel
        self._wps = words_per_second
        self._revisions = revisions
        self._judge = judge
        self._judge_threshold = judge_threshold
        self._usage = usage

    def write(self, idea: Idea, variant: Variant, *, evidence: str = "") -> ScriptResult:
        seconds = variant.length_sec
        budget = word_budget(seconds, self._wps)
        hook_arm = variant.get("hook")
        base = render(
            "script",
            language=self._channel.language,
            idea=idea.title,
            angle=idea.angle or "-",
            format=idea.format,
            seconds=seconds,
            word_budget=budget,
            hook_rule=HOOK_KINDS.get(hook_arm or "", "open on the strongest fact of the video"),
            ending_rule=LOOP_RULE if variant.loop else CLOSED_RULE,
            evidence=evidence,
        )
        prompt = base
        script: Script | None = None
        problems: list[str] = []
        score: int | None = None
        for attempt in range(1, self._revisions + 2):
            script = generate(self._llm, Script, prompt, usage=self._usage, step="script")
            script = script.model_copy(update={"hook_kind": hook_arm, "loop": variant.loop})
            hard = [p for p in review(script, budget) if p.hard]
            problems = [p.message for p in hard]
            score = None
            if not problems and self._judge is not None:
                verdict = self._judge_script(script)
                score = verdict.score
                if verdict.score < self._judge_threshold:
                    problems = verdict.problems or [f"A reviewer scored this {verdict.score}/10."]
            if not problems:
                return ScriptResult(script, attempt, [], score)
            logger.info("script attempt %d: %s", attempt, "; ".join(problems))
            prompt = (
                base
                + "\nYour previous draft:\n"
                + script.model_dump_json(include={"title", "scenes"})
                + "\nRewrite it to fix every one of these problems:\n"
                + "\n".join(f"- {p}" for p in problems)
                + "\n"
            )
        assert script is not None
        return ScriptResult(script, self._revisions + 1, problems, score)

    def _judge_script(self, script: Script) -> Verdict:
        assert self._judge is not None
        prompt = render(
            "judge",
            title=script.title,
            scenes="\n".join(f"{i}. {s.narration}" for i, s in enumerate(script.scenes, 1)),
        )
        return generate(self._judge, Verdict, prompt, usage=self._usage, step="judge")
