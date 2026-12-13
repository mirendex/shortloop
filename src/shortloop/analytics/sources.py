"""Where retention numbers come from.

A source returns, for one published video, its headline numbers and its retention curve. Any
platform fits behind `MetricsSource`; two come with the package: a JSON file you export or write by
hand, and YouTube Analytics.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx

from shortloop.analytics.retention import RetentionCurve, metrics_from_curve


@dataclass
class VideoMetrics:
    platform_id: str
    metrics: dict[str, float] = field(default_factory=dict)
    curve: RetentionCurve | None = None

    def all_metrics(self) -> dict[str, float]:
        """Platform numbers, completed with what can be read off the curve."""
        derived = metrics_from_curve(self.curve) if self.curve else {}
        return {**derived, **self.metrics}


class MetricsSource(Protocol):
    def fetch(self, platform_id: str, duration_sec: float) -> VideoMetrics | None: ...


class MetricsError(RuntimeError):
    pass


class JsonFileSource:
    """Reads a file shaped like:

        {"<platform id>": {"metrics": {"views": 1200, "avg_view_percentage": 81.5},
                           "retention": [[0.0, 1.0], [0.1, 0.82], ...]}}

    `retention` pairs are (elapsed share of the video, watch ratio).
    """

    def __init__(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            raise MetricsError("expected an object keyed by video id")
        self._data = data

    @classmethod
    def from_file(cls, path: str | Path) -> JsonFileSource:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise MetricsError(f"{path}: expected an object keyed by video id")
        return cls(raw)

    def ids(self) -> list[str]:
        return list(self._data)

    def fetch(self, platform_id: str, duration_sec: float) -> VideoMetrics | None:
        entry = self._data.get(platform_id)
        if not isinstance(entry, dict):
            return None
        try:
            metrics = {str(k): float(v) for k, v in (entry.get("metrics") or {}).items()}
            points = [(float(r), float(v)) for r, v in entry.get("retention") or []]
        except (TypeError, ValueError) as exc:
            raise MetricsError(
                f"{platform_id}: metrics must be numbers and retention [ratio, value] pairs"
            ) from exc
        curve = RetentionCurve(duration_sec, points) if points else None
        return VideoMetrics(platform_id, metrics, curve)


class YouTubeAnalyticsSource:
    """YouTube Analytics API v2. `token` returns a valid OAuth access token with the
    yt-analytics.readonly scope; refreshing it is left to the caller."""

    URL = "https://youtubeanalytics.googleapis.com/v2/reports"

    def __init__(
        self,
        token: Callable[[], str],
        *,
        channel: str = "MINE",
        since: date | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._token = token
        self._channel = channel
        self._since = since or (date.today() - timedelta(days=365))
        self._http = httpx.Client(transport=transport, timeout=timeout)

    def _report(self, **params: str) -> list[list[Any]]:
        query = {
            "ids": f"channel=={self._channel}",
            "startDate": self._since.isoformat(),
            "endDate": date.today().isoformat(),
            **params,
        }
        response = self._http.get(
            self.URL, params=query, headers={"Authorization": f"Bearer {self._token()}"}
        )
        if response.status_code != 200:
            raise MetricsError(f"YouTube Analytics answered {response.status_code}: {response.text[:300]}")
        rows = response.json().get("rows") or []
        return [list(row) for row in rows]

    def fetch(self, platform_id: str, duration_sec: float) -> VideoMetrics | None:
        totals = self._report(metrics="views,averageViewPercentage", filters=f"video=={platform_id}")
        if not totals:
            return None
        views, avg = totals[0][0], totals[0][1]
        retention = self._report(
            metrics="audienceWatchRatio",
            dimensions="elapsedVideoTimeRatio",
            filters=f"video=={platform_id};audienceType==ORGANIC",
        )
        curve = (
            RetentionCurve(duration_sec, [(float(r), float(v)) for r, v in retention]) if retention else None
        )
        return VideoMetrics(platform_id, {"views": float(views), "avg_view_percentage": float(avg)}, curve)
