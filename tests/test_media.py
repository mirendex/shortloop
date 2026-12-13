from __future__ import annotations

import subprocess
from pathlib import Path

import httpx
import pytest

from shortloop.config import RenderConfig
from shortloop.models import Scene, Script, Speech, WordTiming
from shortloop.render.captions import build_ass, chunks
from shortloop.render.ffmpeg import FfmpegRenderer
from shortloop.render.palette import ass_colour, palette_for
from shortloop.render.timeline import CLOSED_TAIL_SEC, build_timeline
from shortloop.voice.base import estimate_word_timings, natural_duration, wav_duration, write_silence
from shortloop.voice.openai_tts import OpenAICompatibleVoice, VoiceError
from shortloop.voice.silent import SilentVoice

SCRIPT = Script(
    title="Bread",
    scenes=[
        Scene(narration="Bread goes stale faster in the fridge.", headline="Fridge = stale"),
        Scene(narration="Starch turns to crystals overnight, so freeze it.", headline="Freeze it"),
    ],
)


def test_word_timings_are_ordered_and_fill_the_audio() -> None:
    timings = estimate_word_timings(SCRIPT.narration, 5.0)
    assert [t.word for t in timings][:2] == ["Bread", "goes"]
    assert all(a.end <= b.start + 1e-9 for a, b in zip(timings, timings[1:], strict=False))
    assert timings[-1].end <= 5.0 and timings[-1].end > 4.5
    assert natural_duration("one two three, four.", 2.0) > 2.0


def test_silent_voice_writes_a_wav(tmp_path: Path) -> None:
    speech = SilentVoice(2.6).synthesize(SCRIPT.narration, tmp_path / "v.wav")
    assert abs(wav_duration(tmp_path / "v.wav") - speech.duration) < 0.01
    assert len(speech.words) == SCRIPT.word_count


def test_openai_voice(tmp_path: Path) -> None:
    write_silence(tmp_path / "ref.wav", 1.5)
    audio = (tmp_path / "ref.wav").read_bytes()
    voice = OpenAICompatibleVoice(
        model="tts",
        voice="alloy",
        base_url="https://tts.test/v1",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=audio)),
    )
    speech = voice.synthesize("Hello there world.", tmp_path / "out.wav")
    assert speech.duration == 1.5 and len(speech.words) == 3
    broken = OpenAICompatibleVoice(
        model="tts",
        voice="alloy",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"mp3")),
    )
    with pytest.raises(VoiceError):
        broken.synthesize("Hi.", tmp_path / "bad.wav")


def _speech(duration: float = 6.0) -> Speech:
    return Speech(
        audio_path="v.wav", duration=duration, words=estimate_word_timings(SCRIPT.narration, duration)
    )


def test_timeline_splits_scenes_on_word_timings() -> None:
    timeline = build_timeline(SCRIPT, _speech(), "neon")
    first, second = timeline.scenes
    assert first.start == 0 and first.end == second.start
    assert second.start == timeline.words[7].start  # "Starch" is the 8th spoken word
    assert timeline.duration == pytest.approx(6.0 + CLOSED_TAIL_SEC)
    looped = build_timeline(SCRIPT.model_copy(update={"loop": True}), _speech(), "neon")
    assert looped.duration == pytest.approx(6.0)


def test_captions() -> None:
    words = [
        WordTiming(word=w, start=i, end=i + 0.5)
        for i, w in enumerate(["one", "two,", "three", "four", "five"])
    ]
    assert [len(c) for c in chunks(words)] == [2, 3]
    ass = build_ass(words, palette_for("ink"), width=1080, height=1920, font="DejaVu Sans")
    assert "PlayResY: 1920" in ass and ass.count("Dialogue:") == len(words)
    assert "0:00:01.00,0:00:02.00" in ass  # the last word of a chunk stays up through a short pause
    assert ass_colour("FF8800") == "&H000088FF"


def test_ffmpeg_command(tmp_path: Path) -> None:
    timeline = build_timeline(SCRIPT, _speech(), "paper")
    renderer = FfmpegRenderer(RenderConfig(music_path="music.mp3"))
    renderer.prepare(timeline, tmp_path)
    assert (tmp_path / "headline_1.txt").read_text().strip() == "FREEZE IT"
    command = renderer.build_command(timeline, tmp_path / "v.wav", tmp_path / "o.mp4")
    graph = command[command.index("-filter_complex") + 1]
    assert "subtitles=captions.ass" in graph and "amix" in graph and "-stream_loop" in command
    assert command[-1].endswith("o.mp4")


@pytest.mark.ffmpeg
def test_real_render(tmp_path: Path) -> None:
    speech = SilentVoice(2.6).synthesize(SCRIPT.narration, tmp_path / "v.wav")
    timeline = build_timeline(SCRIPT, speech, "ink")
    config = RenderConfig(width=270, height=480, fps=10, preset="ultrafast")
    out = FfmpegRenderer(config).render(timeline, tmp_path / "v.wav", tmp_path, tmp_path / "o.mp4")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "270,480" in probe.stdout
