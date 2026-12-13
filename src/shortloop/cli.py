"""Command line: make videos, record where they were published, pull their numbers, read the results."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Annotated

import typer

from shortloop.analytics.retention import half_life
from shortloop.analytics.sources import JsonFileSource, MetricsSource, YouTubeAnalyticsSource
from shortloop.config import Settings, load_settings
from shortloop.experiments.insights import evidence_lines
from shortloop.experiments.learning import Leaderboard
from shortloop.experiments.planner import Planner
from shortloop.llm.factory import build_llm
from shortloop.pipeline import Pipeline
from shortloop.render.factory import make_renderer
from shortloop.store import Repository
from shortloop.voice.factory import build_voice

app = typer.Typer(
    add_completion=False, no_args_is_help=True, help="Short vertical videos that learn from retention."
)

ConfigOpt = Annotated[Path | None, typer.Option("--config", "-c", help="YAML settings file.", exists=True)]


def _settings(config: Path | None) -> Settings:
    return load_settings(config)


def _repo(settings: Settings) -> Repository:
    return Repository.at(settings.database)


def _parse_arms(values: list[str]) -> dict[str, str]:
    arms: dict[str, str] = {}
    for value in values:
        name, sep, arm = value.partition("=")
        if not sep or not name or not arm:
            raise typer.BadParameter(f"expected dimension=arm, got {value!r}")
        arms[name.strip()] = arm.strip()
    return arms


def _make(settings: Settings, job: str | None, topic: str | None, arm: list[str]) -> None:
    pipeline = Pipeline(
        settings,
        llm=build_llm(settings.llm),
        voice=build_voice(settings.voice),
        renderer=make_renderer(settings.render),
        repository=_repo(settings),
    )

    def report(name: str, cached: bool) -> None:
        typer.echo(f"  {name:<9} {'reused' if cached else 'done'}")

    result = pipeline.run(job, topic=topic, arms=_parse_arms(arm), on_step=report)
    typer.echo(f"\n{result.script.title}")
    for decision in result.plan.decisions:
        typer.echo(f"  {decision.dimension}={decision.arm} ({decision.mode}: {decision.note})")
    typer.echo(f"\nvideo: {result.video}\njob:   {result.job_id}")


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s"
    )


@app.command()
def demo(
    output: Annotated[Path, typer.Option(help="Where to write the demo job.")] = Path("output-demo"),
) -> None:
    """Make one video offline: built-in demo model, silent voice, local render. No keys needed."""
    settings = Settings(output_dir=output, database=output / "shortloop.db")
    settings.llm.provider = "demo"
    settings.voice.provider = "silent"
    _make(settings, None, None, [])


@app.command()
def make(
    config: ConfigOpt = None,
    job: Annotated[str | None, typer.Option(help="Resume this job id instead of starting a new one.")] = None,
    topic: Annotated[str | None, typer.Option(help="Skip idea generation and write about this.")] = None,
    arm: Annotated[list[str], typer.Option(help="Force an arm, e.g. --arm hook=myth. Repeatable.")] = [],  # noqa: B006
) -> None:
    """Plan, write, voice and render one video."""
    _make(_settings(config), job, topic, arm)


@app.command()
def plan(config: ConfigOpt = None) -> None:
    """Show which arms the next video would use, and why."""
    settings = _settings(config)
    repo = _repo(settings)
    observations = repo.observations()
    measured = {o.video_id for o in observations}
    pending = [v.arms for v in repo.videos() if v.id not in measured]
    result = Planner(settings.experiments).plan(observations, pending=pending)
    for decision in result.decisions:
        typer.echo(f"{decision.dimension}={decision.arm}  [{decision.mode}] {decision.note}")


@app.command()
def publish(video_id: str, platform_id: str, config: ConfigOpt = None) -> None:
    """Record that a made video is live under `platform_id`, so its numbers can be pulled."""
    _repo(_settings(config)).mark_published(video_id, platform_id)
    typer.echo(f"{video_id} -> {platform_id}")


@app.command()
def videos(config: ConfigOpt = None) -> None:
    """List made videos, newest first."""
    for video in _repo(_settings(config)).videos():
        arms = " ".join(f"{k}={v}" for k, v in video.arms.items())
        typer.echo(f"{video.id}  {video.platform_id or '-':<14} {video.title}  [{arms}]")


@app.command("import-metrics")
def import_metrics(
    config: ConfigOpt = None,
    json_file: Annotated[
        Path | None, typer.Option("--json", help="Metrics file, see JsonFileSource.", exists=True)
    ] = None,
    youtube: Annotated[
        bool, typer.Option(help="Pull from YouTube Analytics, token in $YOUTUBE_ACCESS_TOKEN.")
    ] = False,
) -> None:
    """Fetch retention for every published video and store it."""
    settings = _settings(config)
    repo = _repo(settings)
    source: MetricsSource
    if json_file:
        source = JsonFileSource.from_file(json_file)
    elif youtube:
        token = os.environ.get("YOUTUBE_ACCESS_TOKEN")
        if not token:
            raise typer.BadParameter("set YOUTUBE_ACCESS_TOKEN to an OAuth token with yt-analytics.readonly")
        source = YouTubeAnalyticsSource(lambda: token)
    else:
        raise typer.BadParameter("give --json FILE or --youtube")
    updated = 0
    for video in repo.videos(published=True):
        assert video.platform_id is not None
        metrics = source.fetch(video.platform_id, video.duration)
        if metrics is not None:
            repo.save_metrics(video.id, metrics)
            updated += 1
    typer.echo(f"updated {updated} video(s)")


@app.command()
def report(config: ConfigOpt = None) -> None:
    """Arms per dimension, what is significant, and where viewers leave."""
    settings = _settings(config)
    repo = _repo(settings)
    observations = repo.observations()
    typer.echo(f"{len(observations)} measured video(s)\n")
    for dimension in settings.experiments.dimensions:
        board = Leaderboard.build(observations, dimension, settings.experiments.min_group)
        leader = board.leader()
        typer.echo(f"{dimension.name}" + (f"  (leader: {leader.arm})" if leader else ""))
        for arm in dimension.arms:
            stats = board.arms[arm]
            means = ", ".join(f"{m} {v:.3g}" for m, v in stats.means.items()) or "no data"
            typer.echo(f"  {arm:<10} n={stats.n:<3} {means}")
    life = half_life(repo.curves())
    if life is not None:
        typer.echo(f"\nhalf of viewers gone by {life:.0f}s")
    lines = evidence_lines(observations, settings.experiments, drops=repo.drops())
    if lines:
        typer.echo("\nfindings:")
        for line in lines:
            typer.echo(f"  - {line}")


@app.command()
def serve(
    config: ConfigOpt = None,
    host: Annotated[
        str, typer.Option(help="Interface to bind. There is no auth, keep it local.")
    ] = "127.0.0.1",
    port: Annotated[int, typer.Option()] = 8000,
) -> None:
    """Run the web panel and the HTTP API."""
    import uvicorn

    from shortloop.web.app import create_app

    typer.echo(f"shortloop panel on http://{host}:{port}")
    uvicorn.run(create_app(_settings(config)), host=host, port=port, log_level="warning")
