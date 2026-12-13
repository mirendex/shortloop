"""Word-by-word captions as an ASS subtitle file: a few words on screen, the spoken one highlighted."""

from __future__ import annotations

from shortloop.models import WordTiming
from shortloop.render.palette import Palette, ass_colour

WORDS_PER_CHUNK = 3
FONT_SIZE = 74
MAX_HOLD_SEC = 0.6


def _ass_time(sec: float) -> str:
    centis = max(0, round(sec * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    seconds, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def chunks(words: list[WordTiming], size: int = WORDS_PER_CHUNK) -> list[list[WordTiming]]:
    """Groups of up to `size` words, broken early after a sentence ends so a chunk never spans two."""
    groups: list[list[WordTiming]] = []
    current: list[WordTiming] = []
    for word in words:
        current.append(word)
        if len(current) >= size or word.word.rstrip().endswith((".", "!", "?", ",")):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def build_ass(words: list[WordTiming], palette: Palette, *, width: int, height: int, font: str) -> str:
    base = ass_colour(palette.caption)
    active = ass_colour(palette.caption_active)
    outline = ass_colour(palette.outline)
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Caption,{font},{FONT_SIZE},{base},{base},{outline},&H00000000,1,0,0,0,100,100,0,0,1,5,0,"
            f"2,80,80,{int(height * 0.22)},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    lines = [header]
    groups = chunks(words)
    for g, group in enumerate(groups):
        # A short breath between chunks keeps the last chunk on screen instead of flashing an empty frame.
        following = groups[g + 1][0].start if g + 1 < len(groups) else None
        hold = following if following is not None and following - group[-1].end <= MAX_HOLD_SEC else None
        for i, word in enumerate(group):
            end = group[i + 1].start if i + 1 < len(group) else (hold or word.end)
            parts = []
            for j, other in enumerate(group):
                text = _escape(other.word)
                parts.append(f"{{\\c{active}}}{text}{{\\c{base}}}" if j == i else text)
            lines.append(
                f"Dialogue: 0,{_ass_time(word.start)},{_ass_time(max(end, word.start + 0.05))}"
                ",Caption,,0,0,0,," + " ".join(parts)
            )
    return "\n".join(lines) + "\n"
