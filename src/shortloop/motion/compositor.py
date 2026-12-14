"""Puts a frame together: backdrop, the current scene with its entrance and exit, the cut between
scenes, captions and a progress bar."""

from __future__ import annotations

import math
import re

import skia

from shortloop.motion import spec
from shortloop.motion.background import Background
from shortloop.motion.captions import Captions
from shortloop.motion.draw import fill, polygon, rrect
from shortloop.motion.ease import (
    ENTER_SEC,
    EXIT_SEC,
    HOLD_PUSH,
    in_out_cubic,
    in_quad,
    mix,
    out_expo,
    pulse,
    tween,
)
from shortloop.motion.fonts import Fonts
from shortloop.motion.scenes import CX, CY, SceneContext, draw_scene
from shortloop.motion.theme import Theme, theme_for
from shortloop.render.timeline import Timeline

W, H = 1080, 1920
CUT_SEC = 0.46  # how long the shutter takes to cross the frame, centred on the cut
CONTENT = skia.Rect.MakeLTRB(0, 150, W, 1330)
TRANSITIONS = ("shutter", "zoom", "slide")
_WORD = re.compile(r"[a-z0-9]+")


class Compositor:
    def __init__(self, timeline: Timeline, fonts: Fonts, theme: Theme | None = None) -> None:
        self.timeline = timeline
        self.theme = theme or theme_for(timeline.palette)
        self.fonts = fonts
        self.background = Background(self.theme)
        self.cuts = [s.start for s in timeline.scenes[1:]]
        self.captions = Captions(timeline.words, self.theme, fonts, self.cuts)
        self.graphics = [spec.parse_graphic(s.graphic, s.headline, s.narration) for s in timeline.scenes]
        self.contexts = []
        for scene in timeline.scenes:
            words = [
                w.model_copy(update={"start": w.start - scene.start, "end": w.end - scene.start})
                for w in timeline.words
                if scene.start <= w.start < scene.end
            ]
            self.contexts.append(SceneContext(self.theme, fonts, scene.end - scene.start, words, scene.index))
        self.captions.muted = self._repeated_chunks()

    def _repeated_chunks(self) -> set[int]:
        """Caption chunks that would repeat what the scene already writes on screen.

        Text scenes (kinetic type, quotes) are the caption, so they get none. Elsewhere a chunk is
        dropped when most of its words are already on screen, as when the voice reads a myth's claim.
        """
        screens = [spec.screen_words(g) for g in self.graphics]
        muted = set()
        for k, chunk in enumerate(self.captions.chunks):
            i = self.scene_at(chunk.start)
            if self.graphics[i].kind in spec.TEXT_KINDS:
                muted.add(k)
                continue
            said = [w for c in chunk.words for w in _WORD.findall(c.word.lower()) if len(w) > 2]
            if said and sum(w in screens[i] for w in said) / len(said) >= 0.6:
                muted.add(k)
        return muted

    def scene_at(self, t: float) -> int:
        for i, scene in enumerate(self.timeline.scenes):
            if t < scene.end:
                return i
        return len(self.timeline.scenes) - 1

    def transition(self, index: int) -> str:
        """The style of the cut into scene `index`."""
        return TRANSITIONS[(index - 1) % len(TRANSITIONS)]

    def draw(self, canvas: skia.Canvas, t: float) -> None:
        energy = max((pulse(t, cut - 0.1, 0.8) for cut in self.cuts), default=0.0)
        self.background.draw(canvas, t, energy)

        i = self.scene_at(t)
        scene = self.timeline.scenes[i]
        local = t - scene.start
        duration = scene.end - scene.start
        last = i == len(self.timeline.scenes) - 1
        enter = tween(local, 0, ENTER_SEC, out_expo)
        leave = 0.0 if last and not self.timeline.loop else tween(t, scene.end - EXIT_SEC, EXIT_SEC, in_quad)
        style_in = self.transition(i) if i > 0 else "zoom"
        style_out = self.transition(i + 1) if not last else "zoom"

        held = min(1.0, local / max(duration, 0.1))
        scale = 1 + HOLD_PUSH * held
        # A slow float keeps a long hold alive without pulling the eye.
        dx = math.sin(local * 0.9 + i) * 6
        dy = -18 * held + math.sin(local * 1.3 + i * 2) * 5
        alpha = min(enter, 1 - leave) if style_in != "shutter" else 1 - leave
        if style_in == "zoom":
            scale *= mix(0.86, 1.0, enter)
        elif style_in == "slide":
            dx += (1 - enter) * W * 0.35
        else:
            dy += (1 - enter) * 70
        if style_out == "zoom":
            scale *= 1 + 0.12 * leave
        elif style_out == "slide":
            dx -= leave * W * 0.35
        else:
            dy -= leave * 50

        if alpha > 0.002:
            if alpha < 0.999:
                canvas.saveLayerAlpha(CONTENT, round(alpha * 255))
            else:
                canvas.save()
            canvas.translate(CX + dx, CY + dy)
            canvas.scale(scale, scale)
            canvas.translate(-CX, -CY)
            draw_scene(canvas, self.graphics[i], local, self.contexts[i])
            canvas.restore()

        for k, cut in enumerate(self.cuts, start=1):
            if abs(t - cut) < CUT_SEC and self.transition(k) == "shutter":
                self._shutter(canvas, t, cut, k)
            elif abs(t - cut) < 0.3 and self.transition(k) == "zoom":
                flash = pulse(t, cut - 0.12, 0.3)
                canvas.drawRect(
                    skia.Rect.MakeWH(W, H),
                    fill(self.theme.text if self.theme.dark else "FFFFFF", 0.16 * flash),
                )

        self.captions.draw(canvas, t)
        self._progress(canvas, t)

    def _shutter(self, canvas: skia.Canvas, t: float, cut: float, k: int) -> None:
        """Two slanted bands sweep across the frame and hide the cut."""
        direction = 1 if k % 2 else -1
        for lag, colour in ((0.0, self.theme.accent), (0.07, self.theme.accent2)):
            u = (t - (cut - CUT_SEC / 2) - lag) / CUT_SEC
            if not 0 < u < 1:
                continue
            centre = mix(-W * 0.9, W * 1.9, in_out_cubic(u))
            if direction < 0:
                centre = W - centre
            half, skew = W * 0.42, 380
            canvas.drawPath(
                polygon(
                    [
                        (centre - half + skew, 0),
                        (centre + half + skew, 0),
                        (centre + half - skew, H),
                        (centre - half - skew, H),
                    ]
                ),
                fill(colour),
            )

    def _progress(self, canvas: skia.Canvas, t: float) -> None:
        total = self.timeline.duration or 1.0
        rrect(canvas, 0, 0, W, 10, 0, fill(self.theme.text, 0.10))
        rrect(canvas, 0, 0, W * min(1.0, t / total), 10, 0, fill(self.theme.accent))
