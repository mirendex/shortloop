"""Word-by-word captions with an accent pill that slides to the word being spoken."""

from __future__ import annotations

from dataclasses import dataclass

import skia

from shortloop.models import WordTiming
from shortloop.motion.draw import draw_text, fill, rrect, text_width
from shortloop.motion.ease import mix, out_back, out_cubic, tween
from shortloop.motion.fonts import Fonts
from shortloop.motion.theme import Theme

W = 1080
BASELINE = 1430
SIZE = 72
MAX_WORDS = 3
MAX_CHARS = 18
HOLD_SEC = 0.6  # a chunk stays up this long after its last word when the next one is not due yet
SLIDE_SEC = 0.12
PAD_X = 16  # the pill's margin around the active word


@dataclass
class Chunk:
    words: list[WordTiming]
    start: float
    end: float


def chunk_words(words: list[WordTiming]) -> list[Chunk]:
    groups: list[list[WordTiming]] = []
    group: list[WordTiming] = []
    for word in words:
        chars = sum(len(w.word) + 1 for w in group) + len(word.word)
        if group and (len(group) >= MAX_WORDS or chars > MAX_CHARS):
            groups.append(group)
            group = []
        group.append(word)
        if word.word.rstrip()[-1:] in ".,!?;:":
            groups.append(group)
            group = []
    if group:
        groups.append(group)
    chunks = []
    for i, g in enumerate(groups):
        end = g[-1].end + HOLD_SEC
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0].start)
        chunks.append(Chunk(g, g[0].start, max(end, g[-1].end)))
    return chunks


class Captions:
    def __init__(self, words: list[WordTiming], theme: Theme, fonts: Fonts) -> None:
        self.chunks = chunk_words(words)
        self.theme = theme
        self.font = fonts.font(SIZE, 850, display=False)

    def draw(self, canvas: skia.Canvas, t: float) -> None:
        chunk = next((c for c in self.chunks if c.start <= t < c.end), None)
        if chunk is None:
            return
        theme = self.theme
        texts = [w.word.upper().rstrip(",.;:") or w.word.upper() for w in chunk.words]
        widths = [text_width(self.font, s) for s in texts]
        space = text_width(self.font, " ") + PAD_X
        x = W / 2 - (sum(widths) + space * (len(texts) - 1)) / 2
        lefts = []
        for width in widths:
            lefts.append(x)
            x += width + space

        active = max((i for i, w in enumerate(chunk.words) if w.start <= t), default=0)
        slide = tween(t, chunk.words[active].start, SLIDE_SEC, out_cubic)
        prev = max(active - 1, 0)
        px = mix(lefts[prev], lefts[active], slide) if active > 0 else lefts[0]
        pw = mix(widths[prev], widths[active], slide) if active > 0 else widths[0]

        pop = tween(t, chunk.start, 0.2, out_back)
        canvas.save()
        canvas.translate(W / 2, BASELINE - SIZE * 0.35)
        scale = mix(0.86, 1.0, pop)
        canvas.scale(scale, scale)
        canvas.translate(-W / 2, -(BASELINE - SIZE * 0.35))
        pad_y = 14
        rrect(
            canvas,
            px - PAD_X,
            BASELINE - SIZE * 0.80 - pad_y,
            pw + 2 * PAD_X,
            SIZE * 0.96 + 2 * pad_y,
            20,
            fill(theme.accent, min(1.0, pop * 1.5)),
        )
        for i, (text, left) in enumerate(zip(texts, lefts, strict=True)):
            on_pill = i == active and slide > 0.5
            colour = theme.on_accent if on_pill else theme.text
            draw_text(
                canvas,
                text,
                left,
                BASELINE,
                self.font,
                fill(colour, min(1.0, pop * 1.5)),
                shadow=0 if on_pill else (0.6 if theme.dark else 0.0),
            )
        canvas.restore()
