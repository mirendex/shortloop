from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from shortloop.config import RenderConfig
from shortloop.llm.fake import DemoLLM
from shortloop.models import Script, WordTiming
from shortloop.motion import ease, spec
from shortloop.motion.captions import chunk_words
from shortloop.motion.fonts import Fonts
from shortloop.motion.renderer import FramePainter, MotionRenderer, render_still
from shortloop.motion.scenes import SceneContext, item_times
from shortloop.motion.theme import theme_for
from shortloop.render.factory import make_renderer
from shortloop.render.ffmpeg import FfmpegRenderer
from shortloop.render.timeline import TimedScene, Timeline
from shortloop.voice.silent import SilentVoice
from shortloop.writer.checks import review

GRAPHICS: list[dict[str, Any]] = [
    {"kind": "kinetic", "text": "Your brain cleans itself", "highlight": "cleans"},
    {"kind": "stat", "value": 60, "suffix": "%", "label": "more waste cleared"},
    {
        "kind": "compare",
        "title": "Recall",
        "items": [{"label": "6 h", "value": 38}, {"label": "8 h", "value": 81}],
    },
    {
        "kind": "bars",
        "items": [{"label": "A", "value": 3}, {"label": "B", "value": 1}, {"label": "C", "value": 2}],
    },
    {"kind": "list", "title": "Tonight", "items": ["Same bedtime", "Dark room", "No screens"]},
    {"kind": "myth", "claim": "You can catch up at the weekend"},
    {"kind": "ring", "value": 35, "label": "of adults"},
    {"kind": "quote", "text": "Sleep resets the brain and the body"},
]


def _timeline(graphics: list[dict[str, Any] | None], seconds: float = 2.0, palette: str = "ink") -> Timeline:
    scenes, words = [], []
    for i, graphic in enumerate(graphics):
        start = i * seconds
        for k, word in enumerate(["one", "two", "three,", "four"]):
            words.append(WordTiming(word=word, start=start + k * 0.4, end=start + k * 0.4 + 0.35))
        scenes.append(
            TimedScene(
                index=i,
                start=start,
                end=start + seconds,
                headline=f"Scene {i}",
                narration="one two three four",
                graphic=graphic,
            )
        )
    return Timeline(duration=seconds * len(graphics), scenes=scenes, words=words, palette=palette, loop=False)


def test_every_kind_validates() -> None:
    assert [spec.validate_graphic(g).kind for g in GRAPHICS] == list(spec.KINDS)


def test_bad_graphic_falls_back_to_kinetic() -> None:
    with pytest.raises(spec.GraphicError, match="items"):
        spec.validate_graphic({"kind": "compare", "items": [{"label": "only one", "value": 1}]})
    fallback = spec.parse_graphic({"kind": "ring", "value": 250}, "Most adults", "")
    assert isinstance(fallback, spec.Kinetic) and fallback.text == "Most adults"
    assert isinstance(spec.parse_graphic(None, "", "a b c d e f g"), spec.Kinetic)
    assert spec.parse_graphic({"kind": "nope"}, "x").kind == "kinetic"


def test_writer_flags_bad_graphic_as_soft() -> None:
    script = Script.model_validate(
        {"title": "t", "scenes": [{"narration": "One two three.", "graphic": {"kind": "stat"}},
                                  {"narration": "Four five six."}]}
    )  # fmt: skip
    problem = next(p for p in review(script, 6) if p.check == "bad_graphic")
    assert not problem.hard and "Scene 1" in problem.message


def test_demo_script_graphics_are_valid() -> None:
    prompt = (
        '<task name="script">\n- idea: venus\n'
        "- length: 40 seconds, about 130 spoken words in total\n- ending: closed"
    )
    text = DemoLLM().complete([{"role": "user", "content": prompt}]).text
    script = Script.model_validate_json(text)
    kinds = [spec.validate_graphic(s.graphic or {}).kind for s in script.scenes]
    assert sorted(kinds) == sorted(spec.KINDS)
    assert not [p for p in review(script, 130) if p.hard]


def test_captions_skip_what_the_scene_already_says() -> None:
    graphics: list[dict[str, Any] | None] = [
        {"kind": "kinetic", "text": "Anything at all"},
        {"kind": "stat", "value": 5, "label": "nothing spoken here"},
        {"kind": "myth", "claim": "one two three"},
    ]
    compositor = FramePainter(_timeline(graphics), RenderConfig(width=108, height=192)).compositor
    chunks = compositor.captions.chunks
    shown = [
        " ".join(w.word for w in c.words) for k, c in enumerate(chunks) if k not in compositor.captions.muted
    ]
    # Kinetic type is its own caption; the myth's claim is on screen, its last word is not.
    assert all(len({compositor.scene_at(w.start) for w in c.words}) == 1 for c in chunks)
    assert shown == ["one two three,", "four", "four"]


def test_easing() -> None:
    assert ease.tween(0, 1, 1) == 0 and ease.tween(5, 1, 1) == 1
    assert 0 < ease.tween(1.5, 1, 1) < 1
    assert max(ease.out_back(x / 100) for x in range(101)) > 1  # overshoots, then settles
    assert ease.out_back(1) == pytest.approx(1)
    assert ease.pulse(1.5, 1, 1) == pytest.approx(1) and ease.pulse(3, 1, 1) == 0


def test_captions_chunks() -> None:
    words = [WordTiming(word=w, start=i * 0.3, end=i * 0.3 + 0.25) for i, w in enumerate(
        ["Bread", "goes", "stale,", "six", "times", "faster", "in", "the", "fridge."])]  # fmt: skip
    chunks = chunk_words(words)
    assert [len(c.words) for c in chunks] == [3, 3, 3]
    assert chunks[0].end == pytest.approx(chunks[1].start)
    assert chunks[-1].end == pytest.approx(words[-1].end + 0.6)


def test_spoken_fraction_and_list_timing() -> None:
    ctx = SceneContext(theme_for("ink"), Fonts(), 4.0, [WordTiming(word="a", start=0, end=1),
                                                        WordTiming(word="b", start=2, end=3)])  # fmt: skip
    assert ctx.spoken(-1) == 0 and ctx.spoken(0.5) == pytest.approx(0.25) and ctx.spoken(10) == 1
    times = item_times(ctx, 3)
    assert times == sorted(times) and times[-1] < ctx.duration


def test_every_kind_draws(tmp_path: Path) -> None:
    timeline = _timeline([*GRAPHICS, None], palette="neon")
    painter = FramePainter(timeline, RenderConfig(width=108, height=192))
    background = painter.paint(0.0).tobytes()
    for scene in timeline.scenes:
        for local in (0.05, 0.6, 1.9):
            frame = painter.paint(scene.start + local).tobytes()
            assert len(frame) == 108 * 192 * 4
        assert painter.paint(scene.start + 1.5).tobytes() != background
    still = render_still(timeline, 1.0, RenderConfig(width=108, height=192), tmp_path / "f.png")
    assert still.read_bytes()[:4] == b"\x89PNG"


def test_motion_command_and_factory() -> None:
    timeline = _timeline([GRAPHICS[0]])
    renderer = MotionRenderer(RenderConfig(width=540, height=960, music_path="m.mp3"))
    command = renderer.build_command(timeline, Path("v.wav"), Path("o.mp4"), "bgra")
    assert command[command.index("-s") + 1] == "540x960" and "pipe:0" in command
    assert "amix" in command[command.index("-filter_complex") + 1]
    assert renderer.frame_count(timeline) == 60
    assert isinstance(make_renderer(RenderConfig()), MotionRenderer)
    assert isinstance(make_renderer(RenderConfig(engine="basic")), FfmpegRenderer)


@pytest.mark.ffmpeg
@pytest.mark.parametrize("workers", [1, 2])
def test_real_motion_render(tmp_path: Path, workers: int) -> None:
    timeline = _timeline([GRAPHICS[1], GRAPHICS[4]], seconds=0.8)
    SilentVoice().synthesize("one two", tmp_path / "v.wav")
    config = RenderConfig(width=108, height=192, fps=10, preset="ultrafast", workers=workers)
    out = MotionRenderer(config).render(timeline, tmp_path / "v.wav", tmp_path, tmp_path / "o.mp4")
    entries = "stream=codec_name,width,height"
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0", str(out)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "h264,108,192" in probe.stdout and "aac" in probe.stdout
