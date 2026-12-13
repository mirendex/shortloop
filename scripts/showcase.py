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

PROMPT = (
    '<task name="script">\n- idea: Bread goes stale faster in the fridge\n'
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

        # A short GIF of the opening for the README.
        palette_png = work / "palette.png"
        clip = ["-ss", "0", "-t", "6.5", "-i", str(video)]
        scale = "fps=12,scale=270:-1:flags=lanczos"
        palettegen = f"{scale},palettegen=max_colors=96:stats_mode=diff"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *clip, "-vf", palettegen, str(palette_png)],
                       check=True)  # fmt: skip
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", *clip, "-i", str(palette_png),
             "-lavfi", f"{scale}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", str(out / "demo.gif")],
            check=True,
        )  # fmt: skip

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
