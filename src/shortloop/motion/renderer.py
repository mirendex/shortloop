"""MotionRenderer: draws every frame with Skia in a pool of worker processes and streams the raw
frames into one ffmpeg process that encodes them together with the voice (and music, if set)."""

from __future__ import annotations

import math
import multiprocessing as mp
import os
import subprocess
from pathlib import Path
from typing import IO

import skia

from shortloop.config import RenderConfig
from shortloop.motion.compositor import Compositor, H, W
from shortloop.motion.fonts import Fonts
from shortloop.render.ffmpeg import RenderError
from shortloop.render.timeline import Timeline

_PIX_FMT = {skia.kBGRA_8888_ColorType: "bgra", skia.kRGBA_8888_ColorType: "rgba"}


class FramePainter:
    """Draws frames of one timeline at the output size."""

    def __init__(self, timeline: Timeline, config: RenderConfig) -> None:
        self.config = config
        self.compositor = Compositor(timeline, Fonts(config.font, config.font_file))
        self.surface = skia.Surface.MakeRaster(skia.ImageInfo.MakeN32Premul(config.width, config.height))
        if self.surface is None:
            raise RenderError(f"cannot allocate a {config.width}x{config.height} frame")

    @property
    def pix_fmt(self) -> str:
        return _PIX_FMT[self.surface.imageInfo().colorType()]

    def paint(self, t: float) -> skia.Image:
        canvas = self.surface.getCanvas()
        canvas.save()
        canvas.scale(self.config.width / W, self.config.height / H)
        self.compositor.draw(canvas, t)
        canvas.restore()
        return self.surface.makeImageSnapshot()

    def frame_bytes(self, index: int) -> bytes:
        return bytes(self.paint(index / self.config.fps).tobytes())


_worker: FramePainter | None = None


def _init_worker(timeline_json: str, config_json: str) -> None:
    global _worker
    _worker = FramePainter(
        Timeline.model_validate_json(timeline_json), RenderConfig.model_validate_json(config_json)
    )


def _render_frame(index: int) -> bytes:
    assert _worker is not None
    return _worker.frame_bytes(index)


def render_still(timeline: Timeline, t: float, config: RenderConfig, output: Path) -> Path:
    """One frame as a PNG: for previews, docs and tests."""
    image = FramePainter(timeline, config).paint(t)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(str(output), skia.kPNG)
    return output


class MotionRenderer:
    def __init__(self, config: RenderConfig) -> None:
        self.config = config

    def frame_count(self, timeline: Timeline) -> int:
        return max(1, math.ceil(timeline.duration * self.config.fps))

    def build_command(self, timeline: Timeline, audio: Path, output: Path, pix_fmt: str) -> list[str]:
        cfg = self.config
        total = f"{timeline.duration:.3f}"
        inputs = [
            "-f", "rawvideo", "-pix_fmt", pix_fmt, "-s", f"{cfg.width}x{cfg.height}", "-r", str(cfg.fps),
            "-i", "pipe:0",
            "-i", str(audio),
        ]  # fmt: skip
        if cfg.music_path:
            inputs += ["-stream_loop", "-1", "-i", str(Path(cfg.music_path).resolve())]
            fade = f"{max(0.0, timeline.duration - 1):.3f}"
            audio_filter = (
                f"[2:a]volume={cfg.music_volume},afade=t=out:st={fade}:d=1[m];"
                "[1:a]apad[v];[v][m]amix=inputs=2:duration=first:dropout_transition=0[a]"
            )
        else:
            audio_filter = "[1:a]apad[a]"
        return [
            cfg.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            *inputs,
            "-filter_complex", audio_filter,
            "-map", "0:v", "-map", "[a]",
            "-t", total,
            "-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart",
            str(output),
        ]  # fmt: skip

    def render(self, timeline: Timeline, audio: Path, work_dir: Path, output: Path) -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        output.parent.mkdir(parents=True, exist_ok=True)
        frames = self.frame_count(timeline)
        workers = self.config.workers or os.cpu_count() or 1
        painter_info = skia.ImageInfo.MakeN32Premul(1, 1).colorType()
        command = self.build_command(timeline, audio.resolve(), output.resolve(), _PIX_FMT[painter_info])
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        except FileNotFoundError as exc:
            raise RenderError(f"{self.config.ffmpeg} not found; install ffmpeg") from exc
        assert process.stdin is not None
        try:
            if workers <= 1:
                painter = FramePainter(timeline, self.config)
                for index in range(frames):
                    self._write(process.stdin, painter.frame_bytes(index))
            else:
                context = mp.get_context("spawn")
                args = (timeline.model_dump_json(), self.config.model_dump_json())
                with context.Pool(workers, initializer=_init_worker, initargs=args) as pool:
                    for data in pool.imap(_render_frame, range(frames), chunksize=4):
                        self._write(process.stdin, data)
        finally:
            process.stdin.close()
            stderr = process.stderr.read().decode(errors="replace") if process.stderr else ""
            code = process.wait(timeout=900)
        if code != 0:
            raise RenderError(f"ffmpeg failed: {stderr.strip()[-800:]}")
        return output

    @staticmethod
    def _write(stream: IO[bytes], data: bytes) -> None:
        try:
            stream.write(data)
        except BrokenPipeError as exc:
            raise RenderError("ffmpeg stopped reading frames") from exc
