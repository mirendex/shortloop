"""HTTP API and a one-page panel over the same pieces the CLI uses.

Everything the panel shows comes from `/api/*`, so the API can drive other front ends too. There is
no authentication: bind it to localhost, or put it behind a proxy that has some.
"""

from __future__ import annotations

import json
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from shortloop.analytics.retention import half_life
from shortloop.analytics.sources import JsonFileSource, MetricsError
from shortloop.config import Settings
from shortloop.experiments.insights import evidence_lines
from shortloop.experiments.learning import Leaderboard
from shortloop.experiments.planner import Planner
from shortloop.experiments.stats import find_effects
from shortloop.store import Repository, VideoRecord
from shortloop.web.jobs import JobManager, PipelineFactory


class JobRequest(BaseModel):
    topic: str | None = Field(default=None, max_length=200, description="Skip idea generation.")
    arms: dict[str, str] = Field(default_factory=dict, description="Force arms, e.g. {'hook': 'question'}.")


class PublishRequest(BaseModel):
    platform_id: str = Field(min_length=1, max_length=120)


def _default_factory(settings: Settings) -> PipelineFactory:
    def build() -> Any:
        from shortloop.llm.factory import build_llm
        from shortloop.pipeline import Pipeline
        from shortloop.render.factory import make_renderer
        from shortloop.voice.factory import build_voice

        return Pipeline(
            settings,
            llm=build_llm(settings.llm),
            voice=build_voice(settings.voice),
            renderer=make_renderer(settings.render),
            repository=Repository.at(settings.database),
        )

    return build


def _job_dir(video: VideoRecord) -> Path | None:
    return Path(video.output_path).parent if video.output_path else None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def create_app(settings: Settings, pipeline_factory: PipelineFactory | None = None) -> FastAPI:
    repo = Repository.at(settings.database)
    jobs = JobManager(pipeline_factory or _default_factory(settings))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        jobs.shutdown()

    app = FastAPI(title="shortloop", version="0.1.0", lifespan=lifespan)
    app.state.jobs = jobs
    app.state.repo = repo

    def video_summary(video: VideoRecord) -> dict[str, Any]:
        stored = repo.metrics(video.id)
        has_file = bool(video.output_path and Path(video.output_path).is_file())
        return {
            "id": video.id,
            "title": video.title,
            "format": video.format,
            "arms": video.arms,
            "duration": round(video.duration, 2),
            "platform_id": video.platform_id,
            "status": "measured" if stored else "published" if video.platform_id else "made",
            "metrics": stored[0] if stored else {},
            "file": f"/api/videos/{video.id}/file" if has_file else None,
        }

    def video_or_404(video_id: str) -> VideoRecord:
        video = repo.get(video_id)
        if video is None:
            raise HTTPException(404, f"no video {video_id!r}")
        return video

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "llm": settings.llm.provider, "render": settings.render.engine}

    @app.get("/api/videos")
    def list_videos() -> list[dict[str, Any]]:
        return [video_summary(v) for v in repo.videos()]

    @app.get("/api/videos/{video_id}")
    def video_detail(video_id: str) -> dict[str, Any]:
        video = video_or_404(video_id)
        job_dir = _job_dir(video)
        manifest = _read_json(job_dir / "manifest.json") if job_dir else None
        script = _read_json(job_dir / "script.json") if job_dir else None
        stored = repo.metrics(video.id)
        return {
            **video_summary(video),
            "decisions": (manifest or {}).get("decisions", []),
            "llm": (manifest or {}).get("llm"),
            "script": script,
            "retention": [list(p) for p in stored[1]] if stored else [],
        }

    @app.get("/api/videos/{video_id}/file")
    def video_file(video_id: str) -> FileResponse:
        video = video_or_404(video_id)
        if not video.output_path or not Path(video.output_path).is_file():
            raise HTTPException(404, "the video file is missing")
        return FileResponse(video.output_path, media_type="video/mp4")

    @app.post("/api/videos/{video_id}/publish")
    def publish(video_id: str, body: PublishRequest) -> dict[str, Any]:
        video_or_404(video_id)
        try:
            repo.mark_published(video_id, body.platform_id)
        except Exception as exc:  # a platform id can only belong to one video
            raise HTTPException(409, f"could not publish: {exc}") from exc
        return video_summary(video_or_404(video_id))

    @app.get("/api/jobs")
    def list_jobs() -> list[dict[str, object]]:
        return [j.as_dict() for j in jobs.list()]

    @app.post("/api/jobs", status_code=202)
    def start_job(body: JobRequest) -> dict[str, object]:
        known = {d.name: d.arms for d in settings.experiments.dimensions}
        for name, arm in body.arms.items():
            if name not in known or arm not in known[name]:
                raise HTTPException(422, f"unknown arm {name}={arm}")
        return jobs.submit(body.topic, body.arms).as_dict()

    @app.get("/api/jobs/{job_id}")
    def job_detail(job_id: str) -> dict[str, object]:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, f"no job {job_id!r}")
        return job.as_dict()

    @app.post("/api/metrics/import")
    def import_metrics(data: dict[str, Any]) -> dict[str, Any]:
        """Same shape as `shortloop import-metrics --json`, keyed by platform id."""
        try:
            source = JsonFileSource(data)
            updated, unknown = [], []
            published = {v.platform_id: v for v in repo.videos(published=True)}
            for platform_id in source.ids():
                video = published.get(platform_id)
                if video is None:
                    unknown.append(platform_id)
                    continue
                metrics = source.fetch(platform_id, video.duration)
                if metrics is not None:
                    repo.save_metrics(video.id, metrics)
                    updated.append(video.id)
        except MetricsError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"updated": updated, "unknown": unknown}

    @app.get("/api/report")
    def report() -> dict[str, Any]:
        cfg = settings.experiments
        observations = repo.observations()
        dimensions = []
        for dimension in cfg.dimensions:
            board = Leaderboard.build(observations, dimension, cfg.min_group)
            leader = board.leader()
            effects = find_effects(observations, dimension, min_group=cfg.min_group, max_p=cfg.max_p)
            dimensions.append(
                {
                    "name": dimension.name,
                    "metrics": list(dimension.metrics),
                    "leader": leader.arm if leader else None,
                    "arms": [
                        {"arm": arm, "n": board.arms[arm].n, "means": board.arms[arm].means}
                        for arm in dimension.arms
                    ],
                    "effects": [
                        {"arm": e.arm, "metric": e.metric, "gap": e.gap, "p": e.p, "text": e.describe()}
                        for e in effects
                    ],
                }
            )
        measured = {o.video_id for o in observations}
        pending = [v.arms for v in repo.videos() if v.id not in measured]
        # A fixed seed keeps the preview stable between refreshes; `make` draws its own.
        nxt = Planner(cfg, rng=random.Random(len(observations))).plan(observations, pending=pending)
        curves = repo.curves()
        return {
            "measured": len(observations),
            "made": len(repo.videos()),
            "half_life": half_life(curves),
            "dimensions": dimensions,
            "findings": evidence_lines(observations, cfg, curves=curves, drops=repo.drops()),
            "next": [d.model_dump() for d in nxt.decisions],
        }

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> str:
        return resources.files("shortloop.web").joinpath("static/index.html").read_text(encoding="utf-8")

    return app
