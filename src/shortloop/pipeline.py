"""One video from plan to MP4, one step at a time.

Every step writes its result to the job directory as JSON before the next one starts. Running the
same job again skips the steps that already have an artifact, so a failed render does not pay for
the script twice, and a script can be edited by hand and rendered again.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from shortloop.config import Settings
from shortloop.experiments.insights import evidence_block
from shortloop.experiments.planner import Planner
from shortloop.llm.base import LLMClient, Usage
from shortloop.models import Idea, IdeaBatch, Plan, Script, Speech
from shortloop.render.ffmpeg import Renderer
from shortloop.render.timeline import Timeline, build_timeline
from shortloop.store import Repository, VideoRecord
from shortloop.voice.base import Voice
from shortloop.writer.ideas import generate_ideas, pick_idea
from shortloop.writer.script import ScriptWriter

logger = logging.getLogger(__name__)

STEPS = ("plan", "ideas", "script", "speech", "timeline", "render")
M = TypeVar("M", bound=BaseModel)


class PipelineError(RuntimeError):
    pass


@dataclass
class JobResult:
    job_id: str
    job_dir: Path
    plan: Plan
    idea: Idea
    script: Script
    speech: Speech
    timeline: Timeline
    video: Path
    skipped: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        *,
        llm: LLMClient,
        voice: Voice,
        renderer: Renderer,
        repository: Repository,
        planner: Planner | None = None,
        judge: LLMClient | None = None,
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.voice = voice
        self.renderer = renderer
        self.repo = repository
        self.planner = planner or Planner(settings.experiments)
        self.judge = judge

    def run(
        self,
        job_id: str | None = None,
        *,
        topic: str | None = None,
        arms: dict[str, str] | None = None,
        on_step: Callable[[str, bool], None] | None = None,
    ) -> JobResult:
        job_id = job_id or datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        job_dir = self.settings.output_dir / "jobs" / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        usage = Usage()
        skipped: list[str] = []

        def step(name: str, model: type[M], make: Callable[[], M]) -> M:
            path = job_dir / f"{name}.json"
            if path.exists():
                skipped.append(name)
                if on_step:
                    on_step(name, True)
                return model.model_validate_json(path.read_text(encoding="utf-8"))
            value = make()
            path.write_text(value.model_dump_json(indent=2), encoding="utf-8")
            if on_step:
                on_step(name, False)
            return value

        observations = self.repo.observations()
        evidence = evidence_block(
            observations, self.settings.experiments, curves=self.repo.curves(), drops=self.repo.drops()
        )

        pending = [v.arms for v in self.repo.videos() if v.id not in {o.video_id for o in observations}]
        plan = step("plan", Plan, lambda: self.planner.plan(observations, fixed=arms, pending=pending))

        def make_ideas() -> IdeaBatch:
            if topic:
                return IdeaBatch(ideas=[Idea(title=topic, score=10, reason="given by the caller")])
            ideas = generate_ideas(
                self.llm,
                self.settings.channel,
                recent_titles=self.repo.recent_titles(),
                evidence=evidence,
                usage=usage,
            )
            if not ideas:
                raise PipelineError("every idea the model offered repeats a recent video")
            return IdeaBatch(ideas=ideas)

        batch = step("ideas", IdeaBatch, make_ideas)
        idea = pick_idea(batch.ideas, recent_formats=self.repo.recent_formats())
        assert idea is not None  # an IdeaBatch is never empty

        def make_script() -> Script:
            writer = ScriptWriter(
                self.llm,
                self.settings.channel,
                words_per_second=self.settings.voice.words_per_second,
                revisions=self.settings.script_revisions,
                judge=self.judge,
                usage=usage,
            )
            result = writer.write(idea, plan.variant, evidence=evidence)
            if result.open_problems:
                logger.warning(
                    "script kept after %d attempts with: %s", result.attempts, "; ".join(result.open_problems)
                )
            return result.script

        script = step("script", Script, make_script)
        speech = step(
            "speech", Speech, lambda: self.voice.synthesize(script.narration, job_dir / "voice.wav")
        )
        timeline = step(
            "timeline", Timeline, lambda: build_timeline(script, speech, plan.variant.get("palette") or "ink")
        )

        video = job_dir / "video.mp4"
        if video.exists():
            skipped.append("render")
            if on_step:
                on_step("render", True)
        else:
            self.renderer.render(timeline, Path(speech.audio_path), job_dir, video)
            if on_step:
                on_step("render", False)

        self.repo.add_video(
            VideoRecord(
                id=job_id,
                title=script.title,
                format=idea.format,
                arms=plan.variant.arms,
                duration=timeline.duration,
                words=speech.words,
                output_path=str(video),
            )
        )
        manifest = {
            "job_id": job_id,
            "title": script.title,
            "arms": plan.variant.arms,
            "decisions": [d.model_dump() for d in plan.decisions],
            "duration": timeline.duration,
            "video": video.name,
            "llm": {
                "model": self.llm.model,
                "calls": usage.calls,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "by_step": usage.by_step,
            },
        }
        (job_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return JobResult(job_id, job_dir, plan, idea, script, speech, timeline, video, skipped, usage)
