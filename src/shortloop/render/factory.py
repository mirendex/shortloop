"""The renderer the config asks for."""

from __future__ import annotations

from shortloop.config import RenderConfig
from shortloop.render.ffmpeg import FfmpegRenderer, Renderer


def make_renderer(config: RenderConfig) -> Renderer:
    if config.engine == "basic":
        return FfmpegRenderer(config)
    from shortloop.motion.renderer import MotionRenderer  # imports Skia

    return MotionRenderer(config)
