"""Render the README media from the demo script: docs/demo.mp4, docs/demo.gif and docs/scenes.jpg.

    python scripts/showcase.py [--palette ink] [--out docs]

Offline and deterministic: the demo model writes the script, the silent voice times it.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import skia

from shortloop.config import RenderConfig
from shortloop.llm.fake import DemoLLM
from shortloop.models import Script
from shortloop.motion.renderer import FramePainter, MotionRenderer
from shortloop.render.timeline import build_timeline
from shortloop.voice.silent import SilentVoice

GIF_START = 0.9
GIF_WIDTH = 320
PROMPT = (
    '<task name="script">\n- idea: A day on Venus is longer than its year\n'
    "- length: 40 seconds, about 130 spoken words in total\n- ending: closed\n"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--palette", default="ink")
    parser.add_argument("--out", type=Path, default=Path("docs"))
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    script = Script.model_validate(json.loads(DemoLLM().complete([{"role": "user", "content": PROMPT}]).text))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        speech = SilentVoice(2.8).synthesize(script.narration, work / "voice.wav")
        timeline = build_timeline(script, speech, args.palette)
        video = MotionRenderer(RenderConfig(width=540, height=960, crf=24, preset="slow")).render(
            timeline, work / "voice.wav", work, out / "demo.mp4"
        )
        print(f"{video}: {timeline.duration:.1f}s, {len(timeline.scenes)} scenes")

        # The opening as a GIF for the README, up to the third scene's payoff. It starts once the
        # first number is on screen, because GitHub shows the first frame before the GIF loads.
        third = timeline.scenes[min(2, len(timeline.scenes) - 1)]
        gif_end = min(third.end, third.start + 3.0)
        clip = ["-ss", f"{GIF_START}", "-t", f"{gif_end - GIF_START:.2f}", "-i", str(video)]
        scale = f"fps=12,scale={GIF_WIDTH}:-1:flags=lanczos"
        palette_png = work / "palette.png"
        palettegen = f"{scale},palettegen=max_colors=128:stats_mode=diff"
        paletteuse = f"{scale}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle"
        ffmpeg = ["ffmpeg", "-loglevel", "error", "-y"]
        subprocess.run([*ffmpeg, *clip, "-vf", palettegen, str(palette_png)], check=True)
        gif = out / "demo.gif"
        subprocess.run([*ffmpeg, *clip, "-i", str(palette_png), "-lavfi", paletteuse, str(gif)], check=True)
        print(f"{gif}: {gif.stat().st_size / 1e6:.1f} MB")

    # One frame of every scene, as each settles, in a grid.
    cell_w, cell_h, cols = 360, 640, 4
    painter = FramePainter(timeline, RenderConfig(width=cell_w, height=cell_h))
    rows = -(-len(timeline.scenes) // cols)
    sheet = skia.Surface.MakeRasterN32Premul(cell_w * cols, cell_h * rows)
    canvas = sheet.getCanvas()
    canvas.clear(skia.ColorBLACK)
    for i, scene in enumerate(timeline.scenes):
        moment = max(scene.start + 1.2, scene.end - 0.4)
        canvas.drawImage(painter.paint(moment), (i % cols) * cell_w, (i // cols) * cell_h)
    jpeg = sheet.makeImageSnapshot().encodeToData(skia.kJPEG, 88)
    (out / "scenes.jpg").write_bytes(bytes(jpeg))
    print(f"{out / 'scenes.jpg'}, {out / 'demo.gif'}")


if __name__ == "__main__":
    main()
