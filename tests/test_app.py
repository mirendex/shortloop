from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from shortloop.analytics.retention import RetentionCurve
from shortloop.analytics.sources import VideoMetrics
from shortloop.cli import app
from shortloop.config import Settings, load_settings
from shortloop.llm.fake import DemoLLM
from shortloop.pipeline import Pipeline
from shortloop.render.timeline import Timeline
from shortloop.store import Repository, VideoRecord
from shortloop.voice.silent import SilentVoice


class RecordingRenderer:
    def __init__(self) -> None:
        self.calls = 0

    def render(self, timeline: Timeline, audio: Path, work_dir: Path, output: Path) -> Path:
        self.calls += 1
        output.write_bytes(b"video")
        return output


def pipeline(settings: Settings, repo: Repository, renderer: RecordingRenderer) -> Pipeline:
    return Pipeline(settings, llm=DemoLLM(), voice=SilentVoice(), renderer=renderer, repository=repo)


def test_pipeline_runs_and_resumes(settings: Settings, repo: Repository) -> None:
    renderer = RecordingRenderer()
    steps: list[tuple[str, bool]] = []
    result = pipeline(settings, repo, renderer).run(
        "job1", on_step=lambda name, cached: steps.append((name, cached))
    )
    assert [s for s, _ in steps] == ["plan", "ideas", "script", "speech", "timeline", "render"]
    assert not any(cached for _, cached in steps)
    for name in ("plan", "ideas", "script", "speech", "timeline", "manifest"):
        assert (result.job_dir / f"{name}.json").exists()
    manifest = json.loads((result.job_dir / "manifest.json").read_text())
    assert manifest["arms"] == result.plan.variant.arms and manifest["llm"]["calls"] >= 2
    stored = repo.get("job1")
    assert stored is not None and stored.title == result.script.title and stored.words

    (result.job_dir / "video.mp4").unlink()
    again = pipeline(settings, repo, renderer).run("job1")
    assert again.skipped == ["plan", "ideas", "script", "speech", "timeline"]
    assert renderer.calls == 2 and again.script == result.script


def test_pipeline_topic_and_forced_arms(settings: Settings, repo: Repository) -> None:
    result = pipeline(settings, repo, RecordingRenderer()).run(
        topic="Why ice floats", arms={"ending": "loop"}
    )
    assert result.idea.title == "Why ice floats"
    assert result.plan.variant.loop and result.script.loop
    assert not result.script.scenes[-1].narration.endswith(".")


def test_store_round_trip(repo: Repository) -> None:
    record = VideoRecord(id="a", title="T", format="myth", arms={"hook": "myth"}, duration=20, words=[])
    repo.add_video(record)
    repo.add_video(
        VideoRecord(id="b", title="U", format="fact", arms={"hook": "number"}, duration=20, words=[])
    )
    assert repo.recent_titles() == ["T", "U"] and repo.recent_formats() == ["fact", "myth"]
    assert repo.observations() == []
    repo.mark_published("a", "yt1")
    assert [v.id for v in repo.videos(published=True)] == ["a"]
    curve = RetentionCurve(20, [(0, 1), (0.5, 0.6), (1, 0.4)])
    repo.save_metrics("a", VideoMetrics("yt1", {"views": 5}, curve))
    [observation] = repo.observations()
    assert observation.arms == {"hook": "myth"} and observation.metrics["views"] == 5
    assert "survival_3s" in observation.metrics and len(repo.curves()) == 1
    with pytest.raises(KeyError):
        repo.mark_published("missing", "x")


def test_config_yaml_and_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "c.yaml"
    path.write_text("channel:\n  niche: kitchen physics\nllm:\n  provider: openai\n  model: some-model\n")
    monkeypatch.setenv("SHORTLOOP_LLM__MODEL", "other-model")
    settings = load_settings(path)
    assert settings.channel.niche == "kitchen physics"
    assert (settings.llm.provider, settings.llm.model) == ("openai", "other-model")
    path.write_text("- a list\n")
    with pytest.raises(ValueError):
        load_settings(path)


def test_cli_publish_import_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    repo = Repository.at(tmp_path / "output" / "shortloop.db")
    for i, hook in enumerate(["myth", "myth", "myth", "number", "number", "number"]):
        repo.add_video(
            VideoRecord(id=f"v{i}", title=f"T{i}", format="fact", arms={"hook": hook}, duration=20, words=[])
        )
    data = {
        f"yt{i}": {
            "metrics": {"avg_view_percentage": 80 if i < 3 else 60},
            "retention": [[0, 1], [0.15, 0.9 if i < 3 else 0.6], [1, 0.5]],
        }
        for i in range(6)
    }
    (tmp_path / "m.json").write_text(json.dumps(data))
    runner = CliRunner()
    for i in range(6):
        assert runner.invoke(app, ["publish", f"v{i}", f"yt{i}"]).exit_code == 0
    result = runner.invoke(app, ["import-metrics", "--json", "m.json"])
    assert result.exit_code == 0 and "updated 6" in result.output
    report = runner.invoke(app, ["report"])
    assert report.exit_code == 0 and "6 measured" in report.output and "myth" in report.output
    plan = runner.invoke(app, ["plan"])
    assert plan.exit_code == 0 and "hook=" in plan.output
    assert "v0" in runner.invoke(app, ["videos"]).output
    assert runner.invoke(app, ["import-metrics"]).exit_code != 0
