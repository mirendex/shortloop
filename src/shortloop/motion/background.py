"""The moving backdrop: a gradient, slow colour fields, a drifting dot grid, vignette and film grain.

It never stops moving, so even a long hold on one number does not read as a still image.
"""

from __future__ import annotations

import math

import numpy as np
import skia

from shortloop.motion.draw import fill, rgb
from shortloop.motion.theme import Theme

W, H = 1080, 1920
GRID_STEP = 54
GRAIN_SIZE = 256
# The smooth layers (gradient, colour fields, vignette) are drawn at this fraction of the frame and
# scaled up: they have no detail to lose, and full-size gradients are the slowest thing on a CPU.
SMOOTH_SCALE = 0.25


def _grain(seed: int) -> skia.Image:
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 256, size=(GRAIN_SIZE, GRAIN_SIZE), dtype=np.uint8)
    rgba = np.empty((GRAIN_SIZE, GRAIN_SIZE, 4), dtype=np.uint8)
    rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = noise
    rgba[..., 3] = 255
    return skia.Image.fromarray(rgba, colorType=skia.kRGBA_8888_ColorType)


class Background:
    def __init__(self, theme: Theme, seed: int = 7) -> None:
        self.theme = theme
        self.grain = _grain(seed)
        self.gradient = skia.Paint(
            Shader=skia.GradientShader.MakeLinear(
                [skia.Point(0, 0), skia.Point(W * 0.3, H)], [rgb(theme.top), rgb(theme.bottom)]
            )
        )
        self.vignette = skia.Paint(
            Shader=skia.GradientShader.MakeRadial(
                skia.Point(W / 2, H * 0.45),
                H * 0.78,
                [rgb("000000", 0), rgb("000000", 0), rgb("000000", theme.vignette)],
                [0.0, 0.55, 1.0],
            )
        )
        self.dot = fill(theme.text, 0.07 if theme.dark else 0.09)
        self.smooth = skia.Surface.MakeRasterN32Premul(round(W * SMOOTH_SCALE), round(H * SMOOTH_SCALE))
        self.sampling = skia.SamplingOptions(skia.FilterMode.kLinear)

    def draw(self, canvas: skia.Canvas, t: float, energy: float = 0.0) -> None:
        """`energy` (0..1) briefly brightens the colour fields at a scene change."""
        theme = self.theme
        small = self.smooth.getCanvas()
        small.save()
        small.scale(SMOOTH_SCALE, SMOOTH_SCALE)
        small.drawRect(skia.Rect.MakeWH(W, H), self.gradient)

        # Three colour fields on slow, out-of-phase orbits.
        orbits = ((0.22, 0.20, 0.13, 0.0), (0.80, 0.55, 0.09, 2.1), (0.35, 0.86, 0.11, 4.2))
        for (bx, by, speed, phase), colour in zip(orbits, theme.blobs, strict=True):
            cx = W * bx + math.sin(t * speed * 2 * math.pi / 3 + phase) * W * 0.16
            cy = H * by + math.cos(t * speed * 2 * math.pi / 4 + phase) * H * 0.07
            radius = W * (0.62 + 0.06 * math.sin(t * 0.7 + phase))
            alpha = theme.blob_alpha * (1 + 0.35 * energy)
            paint = skia.Paint(
                Shader=skia.GradientShader.MakeRadial(
                    skia.Point(cx, cy), radius, [rgb(colour, alpha), rgb(colour, 0)]
                )
            )
            small.drawCircle(cx, cy, radius, paint)
        small.drawRect(skia.Rect.MakeWH(W, H), self.vignette)
        small.restore()
        canvas.drawImageRect(self.smooth.makeImageSnapshot(), skia.Rect.MakeWH(W, H), self.sampling)

        # A dot grid drifting up, fading towards the edges of the frame.
        offset = (t * 18) % GRID_STEP
        canvas.save()
        y = -offset
        while y < H + GRID_STEP:
            row_fade = 1 - abs(y / H - 0.45) * 1.4
            if row_fade > 0:
                self.dot.setAlphaf(row_fade * (0.08 if theme.dark else 0.10))
                x = GRID_STEP / 2
                while x < W:
                    canvas.drawCircle(x, y, 2.2, self.dot)
                    x += GRID_STEP
            y += GRID_STEP
        canvas.restore()

        # Grain: the noise tile, shifted every frame, blended softly over everything.
        frame = int(t * 24)
        dx, dy = (frame * 73) % GRAIN_SIZE, (frame * 151) % GRAIN_SIZE
        shader = self.grain.makeShader(
            skia.TileMode.kRepeat,
            skia.TileMode.kRepeat,
            skia.SamplingOptions(),
            skia.Matrix.Translate(-dx, -dy),
        )
        grain = skia.Paint(Shader=shader, BlendMode=skia.BlendMode.kOverlay)
        grain.setAlphaf(0.10 if theme.dark else 0.14)
        canvas.drawRect(skia.Rect.MakeWH(W, H), grain)
