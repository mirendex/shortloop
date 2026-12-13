from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from shortloop.analytics.retention import RetentionCurve, compare, half_life, metrics_from_curve
from shortloop.analytics.sources import JsonFileSource, MetricsError, YouTubeAnalyticsSource
from shortloop.analytics.transcript import explain_drop, line_at, sentences
from shortloop.models import WordTiming


def curve(duration: float, values: list[float]) -> RetentionCurve:
    step = 1 / (len(values) - 1)
    return RetentionCurve(duration, [(i * step, v) for i, v in enumerate(values)])


def test_curve_basics() -> None:
    c = curve(10, [1.2, 0.9, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6])
    assert c.at_second(5) == pytest.approx(0.6)
    assert c.survival(0) == 1.0 and c.survival(2) == pytest.approx(0.5)
    drop = c.steepest_drop()
    assert drop is not None and 0.5 <= drop.at_sec <= 1.0
    metrics = metrics_from_curve(c)
    assert metrics["survival_3s"] == pytest.approx(0.5) and metrics["survival_10s"] == pytest.approx(0.5)
    assert 50 < metrics["avg_view_percentage"] < 70
    assert not RetentionCurve(10, [(0, 1)])


def test_half_life_and_compare() -> None:
    falling = [curve(20, [1, 0.8, 0.6, 0.45, 0.4, 0.3]) for _ in range(5)]
    assert half_life(falling) == 11  # 52% left at 10 s, 49% at 11 s
    assert half_life(falling[:2]) is None
    strong = [curve(20, [1, 0.95, 0.9, 0.85, 0.8, 0.75])] * 3
    weak = [curve(20, [1, 0.6, 0.55, 0.5, 0.45, 0.4])] * 3
    divergence = compare(strong, weak)
    assert divergence is not None and divergence.at_sec <= 4 and divergence.left > divergence.right


def test_transcript_maps_a_drop_to_its_sentence() -> None:
    words = [
        WordTiming(word=w, start=i * 0.5, end=i * 0.5 + 0.45)
        for i, w in enumerate(
            ["Bread", "stales", "fast.", "Starch", "turns", "to", "crystals.", "Freeze", "it."]
        )
    ]
    assert [s.text for s in sentences(words)][1] == "Starch turns to crystals."
    assert line_at(words, 2.2).text.startswith("Starch")  # type: ignore[union-attr]
    c = RetentionCurve(5, [(0, 1), (0.3, 0.95), (0.4, 0.5), (1, 0.45)])
    drop = explain_drop(c, words)
    assert drop is not None and "Starch" in drop.text and drop.lost > 0.3


def test_json_source(tmp_path: Path) -> None:
    path = tmp_path / "m.json"
    path.write_text(
        json.dumps({"abc": {"metrics": {"views": 10}, "retention": [[0, 1], [0.5, 0.5], [1, 0.4]]}})
    )
    source = JsonFileSource.from_file(path)
    metrics = source.fetch("abc", 20)
    assert metrics is not None
    values = metrics.all_metrics()
    assert values["views"] == 10 and "survival_3s" in values
    assert source.fetch("missing", 20) is None
    path.write_text("[]")
    with pytest.raises(MetricsError):
        JsonFileSource.from_file(path)


def test_youtube_source() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.params.get("dimensions") == "elapsedVideoTimeRatio":
            return httpx.Response(200, json={"rows": [[0.0, 1.1], [0.5, 0.7], [1.0, 0.5]]})
        return httpx.Response(200, json={"rows": [[1500, 72.5]]})

    source = YouTubeAnalyticsSource(
        lambda: "tok", since=date(2026, 1, 1), transport=httpx.MockTransport(handler)
    )
    metrics = source.fetch("vid1", 30)
    assert metrics is not None and metrics.metrics == {"views": 1500.0, "avg_view_percentage": 72.5}
    assert metrics.curve is not None and len(metrics.curve.points) == 3
    assert seen[0].headers["authorization"] == "Bearer tok"
    assert seen[0].url.params["filters"] == "video==vid1"
    failing = YouTubeAnalyticsSource(
        lambda: "t", transport=httpx.MockTransport(lambda r: httpx.Response(403))
    )
    with pytest.raises(MetricsError):
        failing.fetch("x", 30)
