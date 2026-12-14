"""Settings: a YAML file for what describes the channel, environment variables for secrets and overrides.

Secrets never live in the YAML: a provider names the environment variable that holds its key
(`api_key_env`). Any value can also be overridden from the environment, e.g.
`SHORTLOOP_LLM__MODEL=claude-sonnet-5-5`.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict


class ChannelConfig(BaseModel):
    niche: str = "surprising everyday science"
    audience: str = "curious adults scrolling on their phone"
    language: str = "English"
    topics: list[str] = Field(default_factory=lambda: ["food", "the human body", "home", "animals"])


class LLMConfig(BaseModel):
    provider: Literal["anthropic", "openai", "demo"] = "demo"
    model: str = "claude-opus-5-5"
    base_url: str | None = None
    api_key_env: str | None = None
    # Anthropic only: reasoning effort and the server-side refusal fallback.
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = "medium"
    fallbacks: bool = True
    temperature: float | None = None
    max_tokens: int = 16000
    timeout: float = 300.0

    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) if self.api_key_env else None


class VoiceConfig(BaseModel):
    provider: Literal["silent", "openai"] = "silent"
    model: str = "gpt-4o-mini-tts"
    voice: str = "marin"
    base_url: str = "https://api.openai.com/v1"
    api_key_env: str | None = "OPENAI_API_KEY"
    words_per_second: float = Field(default=2.6, gt=0.5, lt=6)

    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) if self.api_key_env else None


class RenderConfig(BaseModel):
    # motion: every frame drawn with Skia (animated scenes, transitions); basic: one ffmpeg filter graph.
    engine: Literal["motion", "basic"] = "motion"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    font: str = "Inter"
    font_file: str | None = None
    music_path: str | None = None
    music_volume: float = Field(default=0.12, ge=0, le=1)
    crf: int = 23
    preset: str = "veryfast"
    ffmpeg: str = "ffmpeg"
    workers: int = Field(default=0, ge=0, description="Frame-drawing processes; 0 means one per CPU.")


class DimensionConfig(BaseModel):
    name: str
    arms: list[str] = Field(min_length=2)
    # Metrics the arms are ranked on, most important first.
    metrics: list[str] = Field(min_length=1)


def default_dimensions() -> list[DimensionConfig]:
    return [
        DimensionConfig(
            name="length", arms=["22s", "27s", "33s"], metrics=["avg_view_percentage", "survival_10s"]
        ),
        DimensionConfig(
            name="hook",
            arms=["danger", "number", "order", "myth", "stake"],
            metrics=["survival_3s", "survival_10s"],
        ),
        DimensionConfig(
            name="ending", arms=["loop", "closed"], metrics=["avg_view_percentage", "survival_10s"]
        ),
        DimensionConfig(
            name="palette", arms=["ink", "paper", "neon"], metrics=["survival_3s", "avg_view_percentage"]
        ),
    ]


class ExperimentConfig(BaseModel):
    # Share of videos that use the current winner once there is one; the rest keep testing the others.
    exploit_share: float = Field(default=0.7, ge=0, le=1)
    # Videos an arm needs before its numbers count.
    min_group: int = Field(default=3, ge=1)
    # Significance threshold for the permutation test that promotes a leader to a winner.
    max_p: float = Field(default=0.1, gt=0, le=1)
    dimensions: list[DimensionConfig] = Field(default_factory=default_dimensions)

    @model_validator(mode="after")
    def _unique(self) -> ExperimentConfig:
        names = [d.name for d in self.dimensions]
        if len(names) != len(set(names)):
            raise ValueError("experiment dimension names must be unique")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHORTLOOP_", env_nested_delimiter="__", extra="forbid")

    channel: ChannelConfig = Field(default_factory=ChannelConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    render: RenderConfig = Field(default_factory=RenderConfig)
    experiments: ExperimentConfig = Field(default_factory=ExperimentConfig)
    output_dir: Path = Path("output")
    database: Path = Path("output/shortloop.db")
    script_revisions: int = Field(default=2, ge=0, le=5)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # The environment wins over the YAML file, which arrives as init kwargs.
        return env_settings, init_settings


def load_settings(path: str | Path | None = None) -> Settings:
    """Settings from `path` (or $SHORTLOOP_CONFIG, or defaults) with environment overrides applied."""
    path = path or os.environ.get("SHORTLOOP_CONFIG")
    data: dict[str, Any] = {}
    if path:
        loaded = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if loaded is not None and not isinstance(loaded, dict):
            raise ValueError(f"{path}: the top level must be a mapping")
        data = loaded or {}
    return Settings(**data)
