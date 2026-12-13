"""Motion-graphics render with a single ffmpeg call.

Each scene's headline slides and fades in over a flat background in the video's palette, an accent
bar marks the scene, captions follow the voice word by word, and a progress bar runs along the
bottom. The command is built as a list (`build_command`) so it can be tested without running ffmpeg.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from functools import cache
from pathlib import Path
from typing import Protocol

from shortloop.config import RenderConfig
from shortloop.render.captions import build_ass
from shortloop.render.palette import palette_for
from shortloop.render.timeline import Timeline

HEADLINE_SIZE = 96
HEADLINE_WRAP = 14
SLIDE_PX = 70
FADE_SEC = 0.3
PROGRESS_PX = 14


class RenderError(RuntimeError):
    pass


class Renderer(Protocol):
    def render(self, timeline: Timeline, audio: Path, work_dir: Path, output: Path) -> Path: ...


def _num(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


@cache
def bold_font_file(family: str) -> str | None:
    """The bold face of `family` through fontconfig, or None when fontconfig is not available."""
    if not shutil.which("fc-match"):
        return None
    try:
        found = subprocess.run(
            ["fc-match", "-f", "%{file}", f"{family}:bold"], capture_output=True, text=True, timeout=10
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return found if found and "'" not in found else None


class FfmpegRenderer:
    def __init__(self, config: RenderConfig) -> None:
        self.config = config

    def prepare(self, timeline: Timeline, work_dir: Path) -> None:
        """Write the files the filter graph reads: captions and one text file per headline."""
        cfg = self.config
        palette = palette_for(timeline.palette)
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "captions.ass").write_text(
            build_ass(timeline.words, palette, width=cfg.width, height=cfg.height, font=cfg.font),
            encoding="utf-8",
        )
        for scene in timeline.scenes:
            text = "\n".join(textwrap.wrap(scene.headline.upper(), HEADLINE_WRAP)) or " "
            (work_dir / f"headline_{scene.index}.txt").write_text(text, encoding="utf-8")

    def build_command(self, timeline: Timeline, audio: Path, output: Path) -> list[str]:
        """The ffmpeg argument list. File names in the filter graph are relative: run it from the work dir."""
        cfg = self.config
        palette = palette_for(timeline.palette)
        total = _num(timeline.duration)
        size = f"{cfg.width}x{cfg.height}"
        # A configured font file is used as given; otherwise the bold face of the font family.
        font_file = cfg.font_file or bold_font_file(cfg.font)
        font = f"fontfile='{font_file}'" if font_file else f"font='{cfg.font}'"

        filters = []
        chain = "[0:v]"
        for scene in timeline.scenes:
            s, e = _num(scene.start), _num(scene.end)
            enable = f"enable='between(t,{s},{e})'"
            ease = f"max(0,1-(t-{s})/{FADE_SEC})"
            filters.append(
                f"{chain}drawbox=x=(iw-240)/2:y=ih*0.24:w=240:h=14:color=0x{palette.accent}:t=fill:{enable}[b{scene.index}]"
            )
            filters.append(
                f"[b{scene.index}]drawtext={font}:textfile=headline_{scene.index}.txt:fontsize={HEADLINE_SIZE}:"
                f"fontcolor=0x{palette.text}:line_spacing=18:x=(w-text_w)/2:"
                f"y='h*0.28+{SLIDE_PX}*{ease}':alpha='min(1,(t-{s})/{FADE_SEC})':{enable}[h{scene.index}]"
            )
            chain = f"[h{scene.index}]"
        filters.append(f"{chain}subtitles=captions.ass[sub]")
        filters.append(
            f"[sub][1:v]overlay=x='-W+W*t/{total}':y=H-{PROGRESS_PX}:eval=frame:shortest=1,format=yuv420p[v]"
        )

        inputs = [
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x{palette.background}:s={size}:r={cfg.fps}:d={total}",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x{palette.accent}:s={cfg.width}x{PROGRESS_PX}:r={cfg.fps}:d={total}",
            "-i",
            str(audio),
        ]
        if cfg.music_path:
            inputs += ["-stream_loop", "-1", "-i", str(Path(cfg.music_path).resolve())]
            filters.append(
                f"[3:a]volume={cfg.music_volume},afade=t=out:st={_num(max(0, timeline.duration - 1))}:d=1[m]"
            )
            filters.append("[2:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]")
        else:
            filters.append("[2:a]anull[a]")

        return [
            cfg.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            *inputs,
            "-filter_complex", ";".join(filters),
            "-map", "[v]", "-map", "[a]",
            "-t", total,
            "-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf), "-r", str(cfg.fps),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart",
            str(output),
        ]  # fmt: skip

    def render(self, timeline: Timeline, audio: Path, work_dir: Path, output: Path) -> Path:
        self.prepare(timeline, work_dir)
        command = self.build_command(timeline, audio.resolve(), output.resolve())
        try:
            subprocess.run(command, cwd=work_dir, check=True, capture_output=True, text=True, timeout=900)
        except FileNotFoundError as exc:
            raise RenderError(f"{self.config.ffmpeg} not found; install ffmpeg") from exc
        except subprocess.CalledProcessError as exc:
            raise RenderError(f"ffmpeg failed: {exc.stderr.strip()[-800:]}") from exc
        return output
