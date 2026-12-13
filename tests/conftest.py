from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from shortloop.config import Settings
from shortloop.models import Observation
from shortloop.store import Repository


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(output_dir=tmp_path / "out", database=tmp_path / "out" / "db.sqlite")


@pytest.fixture
def repo(settings: Settings) -> Repository:
    return Repository.at(settings.database)


def obs(i: int, arms: dict[str, str], **metrics: float) -> Observation:
    return Observation(video_id=f"v{i}", arms=arms, metrics=metrics)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if shutil.which("ffmpeg"):
        return
    skip = pytest.mark.skip(reason="ffmpeg is not installed")
    for item in items:
        if "ffmpeg" in item.keywords:
            item.add_marker(skip)
