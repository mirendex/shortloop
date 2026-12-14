"""One drawing function per graphic kind.

Every function draws a whole scene at local time `t` (seconds since the scene started) on the
1080x1920 logical canvas, inside the content zone above the captions. The compositor adds the
scene's entrance, exit and hold push around it; inside, each element enters on its own beat.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field

import skia

from shortloop.models import WordTiming
from shortloop.motion import spec
from shortloop.motion.draw import (
    arc,
    card,
    draw_text,
    fill,
    format_number,
    mix_hex,
    polygon,
    rgb,
    rrect,
    star_burst,
    stroke,
    text_width,
)
from shortloop.motion.ease import (
    COUNT_SEC,
    ENTER_SEC,
    STAGGER_SEC,
    clamp01,
    in_out_cubic,
    mix,
    out_back,
    out_cubic,
    out_expo,
    out_quad,
    pulse,
    tween,
)
from shortloop.motion.fonts import Fonts, fit
from shortloop.motion.theme import Theme

W, H = 1080, 1920
CX = W / 2
CY = 800  # centre of the content zone; captions sit below it
TEXT_WIDTH = 900


@dataclass
class SceneContext:
    theme: Theme
    fonts: Fonts
    duration: float
    words: list[WordTiming] = field(default_factory=list)  # times relative to the scene's start
    index: int = 0

    def spoken(self, t: float) -> float:
        """How far through its narration the voice is at local time `t` (0..1)."""
        if not self.words:
            return clamp01(t / self.duration) if self.duration > 0 else 1.0
        said = sum(1 for w in self.words if w.start <= t)
        if said == 0:
            return 0.0
        current = self.words[said - 1]
        within = clamp01((t - current.start) / max(0.05, current.end - current.start))
        return clamp01((said - 1 + within) / len(self.words))


def _norm(word: str) -> str:
    return re.sub(r"[^\w%$+-]", "", word).upper()


def _shadow(ctx: SceneContext) -> float:
    return 0.45 if ctx.theme.dark else 0.0


# --- kinetic type -------------------------------------------------------------------------------


def draw_kinetic(canvas: skia.Canvas, g: spec.Kinetic, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    text = g.text.upper()
    font, lines = fit(ctx.fonts, text, TEXT_WIDTH, max_size=170, min_size=84, max_lines=4, weight=900)
    size = font.getSize()
    line_h = size * 1.04
    top = CY - line_h * len(lines) / 2
    space = text_width(font, " ")
    all_words = [w for line in lines for w in line]

    target = _norm(g.highlight) if g.highlight else ""
    if not target and len(all_words) >= 3:
        longest = max(all_words, key=lambda w: len(_norm(w)))
        target = _norm(longest) if len(_norm(longest)) >= 4 else ""
    sweep_at = 0.05 + len(all_words) * STAGGER_SEC + 0.15

    # The kicker bar grows above the block once the words are in.
    bar = tween(t, sweep_at - 0.1, 0.5, out_expo)
    rrect(canvas, CX - 90 * bar, top - 60, 180 * bar, 14, 7, fill(theme.accent))

    k = 0
    for i, line in enumerate(lines):
        widths = [text_width(font, w) for w in line]
        x = CX - (sum(widths) + space * (len(line) - 1)) / 2
        baseline = top + line_h * i + size * 0.86
        canvas.save()
        canvas.clipRect(skia.Rect.MakeLTRB(0, baseline - size * 1.0, W, baseline + size * 0.26))
        for word, width in zip(line, widths, strict=True):
            p = tween(t, 0.05 + k * STAGGER_SEC, ENTER_SEC, out_expo)
            dy = (1 - p) * line_h
            paint = fill(theme.text, clamp01(p * 1.6))
            draw_text(canvas, word, x, baseline + dy, font, paint, shadow=_shadow(ctx))
            if target and _norm(word) == target:
                q = tween(t, sweep_at, 0.42, out_cubic)
                if q > 0:
                    # The marker sweeps over the word; the part it covers turns dark.
                    pad = size * 0.12
                    box = skia.Rect.MakeXYWH(
                        x - pad, baseline - size * 0.82 + dy, (width + 2 * pad) * q, size * 0.98
                    )
                    rrect(
                        canvas, box.x(), box.y(), box.width(), box.height(), size * 0.14, fill(theme.accent)
                    )
                    canvas.save()
                    canvas.clipRect(box)
                    draw_text(canvas, word, x, baseline + dy, font, fill(theme.on_accent))
                    canvas.restore()
                    _shine(canvas, box, t - sweep_at - 0.6, size * 0.14)
            x += width + space
            k += 1
        canvas.restore()


SHINE_EVERY = 2.4


def _shine(canvas: skia.Canvas, box: skia.Rect, t: float, radius: float) -> None:
    """A light band crossing a filled box every few seconds, so a held word keeps catching the eye."""
    if t < 0:
        return
    u = (t % SHINE_EVERY) / 0.7
    if u >= 1:
        return
    canvas.save()
    canvas.clipRRect(skia.RRect.MakeRectXY(box, radius, radius), doAntiAlias=True)
    x = box.left() - 120 + (box.width() + 240) * in_out_cubic(u)
    lean = box.height() * 0.35
    band = skia.Paint(
        AntiAlias=True,
        Shader=skia.GradientShader.MakeLinear(
            [skia.Point(x - 70, 0), skia.Point(x + 70, 0)],
            [rgb("FFFFFF", 0), rgb("FFFFFF", 0.5), rgb("FFFFFF", 0)],
        ),
    )
    top, bottom = box.top(), box.bottom()
    canvas.drawPath(
        polygon(
            [(x - 70 + lean, top), (x + 70 + lean, top), (x + 70 - lean, bottom), (x - 70 - lean, bottom)]
        ),
        band,
    )
    canvas.restore()


# --- one big number -----------------------------------------------------------------------------


def draw_stat(canvas: skia.Canvas, g: spec.Stat, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    start, land = 0.12, 0.12 + COUNT_SEC
    p = tween(t, start, COUNT_SEC, out_quad)
    final = f"{g.prefix}{format_number(g.value, g.decimals)}"
    font, _ = fit(ctx.fonts, final + g.suffix, 940, max_size=330, min_size=120, max_lines=1, weight=900)
    big = font.getSize()
    suffix_font = ctx.fonts.font(big * 0.46, 900)
    num_w = text_width(font, final)
    suf_w = text_width(suffix_font, g.suffix) + (big * 0.06 if g.suffix else 0)
    x0 = CX - (num_w + suf_w) / 2
    baseline = CY + big * 0.30

    appear = tween(t, 0, 0.35, out_cubic)
    glow_r = 430 + 40 * math.sin(t * 2.2)
    glow = skia.Paint(
        Shader=skia.GradientShader.MakeRadial(
            skia.Point(CX, CY), glow_r, [rgb(theme.accent, 0.30 * appear), rgb(theme.accent, 0)]
        )
    )
    canvas.drawCircle(CX, CY, glow_r, glow)

    # The landing: a ring bursts out, sparks fly, the number punches.
    burst = tween(t, land - 0.05, 0.8, out_cubic)
    if 0 < burst < 1:
        canvas.drawCircle(
            CX, CY, mix(160, 640, burst), stroke(theme.accent, 3 + 14 * (1 - burst), 0.9 * (1 - burst))
        )
        star_burst(
            canvas, CX, CY, mix(240, 560, burst), 14, stroke(theme.accent2, 8 * (1 - burst), 1 - burst)
        )

    punch = 1 + 0.07 * pulse(t, land - 0.06, 0.34)
    rise = (1 - tween(t, 0, 0.6, out_expo)) * 90
    canvas.save()
    canvas.translate(CX, CY)
    canvas.scale(punch, punch)
    canvas.translate(-CX, -CY + rise)
    shown = f"{g.prefix}{format_number(g.value * p, g.decimals)}"
    draw_text(
        canvas,
        shown,
        x0 + num_w,
        baseline,
        font,
        fill(theme.text, appear),
        align="right",
        shadow=_shadow(ctx),
    )
    if g.suffix:
        draw_text(
            canvas, g.suffix, x0 + num_w + big * 0.06, baseline, suffix_font, fill(theme.accent, appear)
        )
    canvas.restore()

    line = tween(t, land - 0.1, 0.5, out_expo)
    rrect(canvas, CX - 160 * line, baseline + 56, 320 * line, 12, 6, fill(theme.accent))

    if g.label:
        lp = tween(t, 0.35, ENTER_SEC, out_expo)
        label_font, lines = fit(
            ctx.fonts, g.label, 880, max_size=66, min_size=44, max_lines=2, weight=700, display=False
        )
        y = baseline + 150 + (1 - lp) * 40
        for line_words in lines:
            draw_text(canvas, " ".join(line_words), CX, y, label_font, fill(theme.muted, lp), align="center")
            y += label_font.getSize() * 1.25


# --- two values side by side --------------------------------------------------------------------


def _unit(value: float, unit: str) -> str:
    decimals = 0 if abs(value) >= 10 or float(value).is_integer() else 1
    return f"{format_number(value, decimals)}{unit}"


def draw_compare(canvas: skia.Canvas, g: spec.Compare, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    if g.title:
        _title(canvas, g.title, t, ctx, y=350)
    base_y, max_h, bar_w = 1190, 530, 290
    values = [item.value for item in g.items]
    top = max(values) or 1.0
    winner = values.index(max(values))
    value_font = ctx.fonts.font(92, 900)
    unit_font = ctx.fonts.font(46, 800)
    for i, item in enumerate(g.items):
        cx = CX + (-1 if i == 0 else 1) * 235
        p = tween(t, 0.25 + i * 0.14, 1.0, out_cubic)
        h = max(18.0, max_h * item.value / top * p)
        colour, alpha = (theme.accent, 1.0) if i == winner else (theme.muted, 0.45 if theme.dark else 0.55)
        rrect(canvas, cx - bar_w / 2, base_y - max_h, bar_w, max_h, 34, fill(theme.card, theme.card_alpha))
        if i == winner:
            rrect(canvas, cx - bar_w / 2, base_y - h + 18, bar_w, h, 34, fill(theme.accent, 0.35 * p))
        rrect(canvas, cx - bar_w / 2, base_y - h, bar_w, h, 34, fill(colour, alpha))
        number = _unit(item.value * p, "")
        text_colour = theme.text
        nw = text_width(value_font, number) + (text_width(unit_font, g.unit) + 6 if g.unit else 0)
        nx = cx - nw / 2
        ny = base_y - h - 34
        draw_text(canvas, number, nx, ny, value_font, fill(text_colour, clamp01(p * 3)), shadow=_shadow(ctx))
        if g.unit:
            draw_text(
                canvas,
                g.unit,
                nx + text_width(value_font, number) + 6,
                ny,
                unit_font,
                fill(theme.muted, clamp01(p * 3)),
            )
        lp = tween(t, 0.4 + i * 0.14, ENTER_SEC, out_expo)
        label_font, lines = fit(
            ctx.fonts,
            item.label.upper(),
            400,
            max_size=50,
            min_size=34,
            max_lines=2,
            weight=800,
            display=False,
        )
        y = base_y + 74 + (1 - lp) * 30
        for line in lines:
            draw_text(
                canvas,
                " ".join(line),
                cx,
                y,
                label_font,
                fill(theme.text if i == winner else theme.muted, lp),
                align="center",
            )
            y += label_font.getSize() * 1.2

    # VS badge between the bars, popping in once both are growing.
    vs = tween(t, 0.55, 0.5, out_back)
    if vs > 0:
        cy = base_y - max_h * 0.42
        canvas.save()
        canvas.translate(CX, cy)
        canvas.scale(vs, vs)
        canvas.drawCircle(0, 0, 66, fill(theme.accent2))
        draw_text(canvas, "VS", 0, 20, ctx.fonts.font(56, 900), fill(theme.on_accent), align="center")
        canvas.restore()

    low = min(values)
    if low > 0 and top / low >= 1.2:
        chip = tween(t, 1.35, 0.5, out_back)
        if chip > 0:
            ratio = top / low
            label = f"{ratio:.0f}x" if ratio >= 10 else f"{ratio:.1f}x".replace(".0x", "x")
            font = ctx.fonts.font(64, 900)
            cw = text_width(font, label) + 56
            wx = CX + (-1 if winner == 0 else 1) * 235
            wy = base_y - max_h - 168
            canvas.save()
            canvas.translate(wx, wy)
            canvas.scale(chip, chip)
            canvas.rotate(-6)
            rrect(canvas, -cw / 2, -48, cw, 96, 48, fill(theme.accent2))
            draw_text(canvas, label, 0, 22, font, fill(theme.on_accent), align="center")
            canvas.restore()


# --- bar chart ----------------------------------------------------------------------------------


def draw_bars(canvas: skia.Canvas, g: spec.Bars, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    n = len(g.items)
    row_h = 176
    block = row_h * n
    top = CY - block / 2 + 40
    if g.title:
        _title(canvas, g.title, t, ctx, y=top - 120)
    values = [item.value for item in g.items]
    peak = max(values) or 1.0
    highlight = g.highlight if g.highlight is not None and 0 <= g.highlight < n else values.index(peak)
    label_font = ctx.fonts.font(46, 700, display=False)
    value_font = ctx.fonts.font(54, 900)
    left, full = 100.0, 880.0
    for i, item in enumerate(g.items):
        y = top + i * row_h
        p = tween(t, 0.2 + i * 0.13, 0.85, out_cubic)
        appear = tween(t, 0.1 + i * 0.13, 0.4, out_cubic)
        hot = i == highlight
        draw_text(
            canvas, item.label, left, y + 40, label_font, fill(theme.text if hot else theme.muted, appear)
        )
        rrect(canvas, left, y + 64, full, 72, 22, fill(theme.card, theme.card_alpha))
        width = max(28.0, full * 0.78 * item.value / peak * p)
        colour = (
            theme.accent if hot else mix_hex(theme.accent2, theme.top if theme.dark else theme.bottom, 0.35)
        )
        rrect(canvas, left, y + 64, width, 72, 22, fill(colour, appear))
        number = _unit(item.value * p, g.unit)
        number_w = text_width(value_font, number)
        if left + width + 20 + number_w > W - 40:
            draw_text(
                canvas,
                number,
                left + width - 22,
                y + 120,
                value_font,
                fill(theme.on_accent if hot else theme.text, appear),
                align="right",
            )
        else:
            draw_text(
                canvas,
                number,
                left + width + 20,
                y + 120,
                value_font,
                fill(theme.text, appear),
                shadow=_shadow(ctx),
            )


# --- list ---------------------------------------------------------------------------------------


def _check(canvas: skia.Canvas, cx: float, cy: float, r: float, p: float, colour: str) -> None:
    path = skia.Path()
    path.moveTo(cx - r * 0.45, cy + r * 0.02)
    path.lineTo(cx - r * 0.12, cy + r * 0.34)
    path.lineTo(cx + r * 0.48, cy - r * 0.32)
    measure = skia.PathMeasure(path, False)
    partial = skia.Path()
    measure.getSegment(0, measure.getLength() * p, partial, True)
    canvas.drawPath(partial, stroke(colour, r * 0.22))


def item_times(ctx: SceneContext, n: int) -> list[float]:
    """When each list item arrives: spread over the scene so each lands about as the voice reaches it."""
    usable = max(0.6, ctx.duration - 0.9)
    gap = max(0.35, usable / n)
    return [0.15 + i * gap for i in range(n)]


def draw_list(canvas: skia.Canvas, g: spec.Steps, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    n = len(g.items)
    card_h, gap = 168, 30
    block = n * card_h + (n - 1) * gap
    top = CY - block / 2 + (50 if g.title else 0)
    if g.title:
        _title(canvas, g.title, t, ctx, y=top - 110)
    times = item_times(ctx, n)
    badge_font = ctx.fonts.font(54, 900)
    for i, item in enumerate(g.items):
        p = tween(t, times[i], ENTER_SEC, out_expo)
        if p <= 0:
            continue
        done = i + 1 < n and t >= times[i + 1]
        y = top + i * (card_h + gap)
        x = 90 + (1 - p) * 160
        canvas.save()
        card(
            canvas,
            x,
            y,
            900,
            card_h,
            34,
            theme.card,
            theme.card_alpha + (0.04 if not done else 0),
            theme.dark,
        )
        if not done:
            rrect(canvas, x, y, 900, card_h, 34, stroke(theme.accent, 4, 0.9 * p, False))
        pop = tween(t, times[i] + 0.08, 0.45, out_back)
        bx, by = x + 92, y + card_h / 2
        canvas.drawCircle(bx, by, 50 * pop, fill(theme.accent2 if done else theme.accent))
        if done:
            _check(canvas, bx, by, 50, tween(t, times[i + 1], 0.35, out_cubic), theme.on_accent)
        elif pop > 0.3:
            draw_text(canvas, str(i + 1), bx, by + 19, badge_font, fill(theme.on_accent), align="center")
        font, lines = fit(
            ctx.fonts, item, 680, max_size=54, min_size=36, max_lines=2, weight=750, display=False
        )
        line_h = font.getSize() * 1.18
        ty = by - line_h * len(lines) / 2 + font.getSize() * 0.82
        for line in lines:
            draw_text(canvas, " ".join(line), x + 176, ty, font, fill(theme.text, p))
            ty += line_h
        canvas.restore()


# --- myth or fact -------------------------------------------------------------------------------


def draw_myth(canvas: skia.Canvas, g: spec.Myth, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    font, lines = fit(ctx.fonts, g.claim, 760, max_size=80, min_size=48, max_lines=4, weight=800)
    line_h = font.getSize() * 1.2
    card_h = line_h * len(lines) + 150
    top = CY - card_h / 2
    verdict_at = max(0.9, min(ctx.duration * 0.45, ctx.duration - 0.9))
    stamp_at = verdict_at + 0.35
    shake = pulse(t, stamp_at + 0.05, 0.25) * math.sin(t * 90) * 10

    lp = tween(t, 0, 0.4, out_cubic)
    draw_text(
        canvas,
        "YOU'VE HEARD",
        CX,
        top - 46,
        ctx.fonts.font(40, 800, display=False),
        fill(theme.muted, lp),
        align="center",
    )

    appear = tween(t, 0.05, ENTER_SEC, out_expo)
    canvas.save()
    canvas.translate(CX + shake, CY)
    s = mix(0.92, 1.0, appear)
    canvas.scale(s, s)
    canvas.translate(-CX, -CY)
    card(canvas, 90, top, 900, card_h, 40, theme.card, theme.card_alpha + 0.03, theme.dark)
    verdict = tween(t, verdict_at, 0.25 * len(lines) + 0.2, linear_ease)
    struck = g.verdict == "myth"
    y = top + 75 + font.getSize() * 0.82
    for i, line in enumerate(lines):
        text = " ".join(line)
        dim = 1 - 0.45 * verdict if struck else 1.0
        width = draw_text(canvas, text, CX, y, font, fill(theme.text, appear * dim), align="center")
        q = clamp01(verdict * len(lines) - i)
        if struck and q > 0:
            x0 = CX - width / 2 - 14
            canvas.drawLine(
                x0,
                y - font.getSize() * 0.30,
                x0 + (width + 28) * out_cubic(q),
                y - font.getSize() * 0.30,
                stroke(theme.danger, 12),
            )
        elif not struck and q > 0:
            x0 = CX - width / 2
            canvas.drawLine(x0, y + 18, x0 + width * out_cubic(q), y + 18, stroke(theme.accent, 10))
        y += line_h
    canvas.restore()

    stamp = tween(t, stamp_at, 0.45, out_back)
    if stamp > 0:
        word = "MYTH" if struck else "FACT"
        colour = theme.danger if struck else theme.accent
        stamp_font = ctx.fonts.font(132, 900)
        sw = text_width(stamp_font, word) + 70
        canvas.save()
        canvas.translate(CX + 210, top + card_h + 10)
        scale = mix(1.9, 1.0, stamp)
        canvas.scale(scale, scale)
        canvas.rotate(-11)
        alpha = clamp01(stamp * 2)
        rrect(canvas, -sw / 2, -92, sw, 184, 22, fill(theme.top if theme.dark else "FFFFFF", 0.85 * alpha))
        rrect(canvas, -sw / 2, -92, sw, 184, 22, stroke(colour, 12, alpha, False))
        draw_text(canvas, word, 0, 48, stamp_font, fill(colour, alpha), align="center")
        canvas.restore()


def linear_ease(x: float) -> float:
    return x


# --- percentage ring ----------------------------------------------------------------------------


def draw_ring(canvas: skia.Canvas, g: spec.Ring, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    cx, cy, radius, width = CX, CY - 70, 290.0, 46.0
    appear = tween(t, 0, 0.4, out_cubic)
    p = tween(t, 0.2, COUNT_SEC + 0.2, in_out_cubic)
    canvas.drawCircle(cx, cy, radius, stroke(theme.text, width, 0.10 * appear))
    sweep = 360 * g.value / 100 * p
    if sweep > 0.5:
        paint = stroke(theme.accent, width)
        paint.setShader(
            skia.GradientShader.MakeSweep(
                cx,
                cy,
                [rgb(theme.accent2), rgb(theme.accent), rgb(theme.accent2)],
                None,
                skia.TileMode.kClamp,
                0,
                360,
                0,
                skia.Matrix.RotateDeg(-90, skia.Point(cx, cy)),
            )
        )
        arc(canvas, cx, cy, radius, -90, sweep, paint)
        end = math.radians(-90 + sweep)
        ex, ey = cx + math.cos(end) * radius, cy + math.sin(end) * radius
        halo = skia.Paint(
            Shader=skia.GradientShader.MakeRadial(
                skia.Point(ex, ey), 70, [rgb(theme.accent, 0.7), rgb(theme.accent, 0)]
            )
        )
        canvas.drawCircle(ex, ey, 70, halo)
        canvas.drawCircle(ex, ey, width * 0.32, fill(theme.text))
    land = 0.2 + COUNT_SEC + 0.2
    punch = 1 + 0.06 * pulse(t, land - 0.08, 0.3)
    font = ctx.fonts.font(176, 900)
    canvas.save()
    canvas.translate(cx, cy)
    canvas.scale(punch, punch)
    number = f"{round(g.value * p)}"
    nw = text_width(font, number)
    pct = ctx.fonts.font(84, 900)
    total = nw + text_width(pct, "%") + 6
    draw_text(canvas, number, -total / 2, 62, font, fill(theme.text, appear), shadow=_shadow(ctx))
    draw_text(canvas, "%", -total / 2 + nw + 6, 62, pct, fill(theme.accent, appear))
    canvas.restore()
    if g.label:
        lp = tween(t, 0.45, ENTER_SEC, out_expo)
        label_font, lines = fit(
            ctx.fonts, g.label, 860, max_size=62, min_size=42, max_lines=2, weight=700, display=False
        )
        y = cy + radius + 130 + (1 - lp) * 40
        for line in lines:
            draw_text(canvas, " ".join(line), CX, y, label_font, fill(theme.muted, lp), align="center")
            y += label_font.getSize() * 1.25


# --- quote, lit as it is spoken -----------------------------------------------------------------


def draw_quote(canvas: skia.Canvas, g: spec.Quote, t: float, ctx: SceneContext) -> None:
    theme = ctx.theme
    font, lines = fit(ctx.fonts, g.text, 860, max_size=92, min_size=54, max_lines=6, weight=800)
    size = font.getSize()
    line_h = size * 1.22
    block = line_h * len(lines)
    top = CY - block / 2 + 40
    left = 120.0

    mark = tween(t, 0, 0.5, out_back)
    canvas.save()
    canvas.translate(left + 10, top - 80)
    canvas.scale(mark, mark)
    _quote_mark(canvas, 0, 0, fill(theme.accent))
    _quote_mark(canvas, 92, 0, fill(theme.accent))
    canvas.restore()

    bar = tween(t, 0.1, 0.8, out_expo)
    rrect(canvas, left - 46, top + 10, 10, block * bar, 5, fill(theme.accent2, 0.9))

    total = sum(len(line) for line in lines)
    lit = ctx.spoken(t) * total * 1.08
    space = text_width(font, " ")
    k = 0
    y = top + size * 0.86 + 20
    for line in lines:
        x = left
        for word in line:
            appear = tween(t, 0.05 + k * 0.025, 0.35, out_cubic)
            glow = clamp01(lit - k)
            paint = fill(theme.text, appear * mix(0.28, 1.0, glow))
            draw_text(canvas, word, x, y, font, paint, shadow=_shadow(ctx) * glow)
            x += text_width(font, word) + space
            k += 1
        y += line_h


def _quote_mark(canvas: skia.Canvas, x: float, y: float, paint: skia.Paint) -> None:
    """One opening quote mark: a round head with a tail curling up and to the right."""
    canvas.drawCircle(x + 34, y + 30, 34, paint)
    tail = skia.Path()
    tail.moveTo(x + 2, y + 34)
    tail.cubicTo(x - 2, y - 30, x + 30, y - 66, x + 70, y - 72)
    tail.lineTo(x + 72, y - 52)
    tail.cubicTo(x + 44, y - 42, x + 30, y - 12, x + 40, y + 10)
    tail.close()
    canvas.drawPath(tail, paint)


# --- shared ---------------------------------------------------------------------------------------


def _title(canvas: skia.Canvas, title: str, t: float, ctx: SceneContext, y: float) -> None:
    p = tween(t, 0, ENTER_SEC, out_expo)
    font, lines = fit(ctx.fonts, title.upper(), 900, max_size=72, min_size=46, max_lines=2, weight=900)
    yy = y - (len(lines) - 1) * font.getSize() * 1.1 + (1 - p) * 40
    for line in lines:
        draw_text(
            canvas, " ".join(line), CX, yy, font, fill(ctx.theme.text, p), align="center", shadow=_shadow(ctx)
        )
        yy += font.getSize() * 1.1


DRAWERS: dict[str, Callable[..., None]] = {
    "kinetic": draw_kinetic,
    "stat": draw_stat,
    "compare": draw_compare,
    "bars": draw_bars,
    "list": draw_list,
    "myth": draw_myth,
    "ring": draw_ring,
    "quote": draw_quote,
}


def draw_scene(canvas: skia.Canvas, graphic: spec.Graphic, t: float, ctx: SceneContext) -> None:
    DRAWERS[graphic.kind](canvas, graphic, t, ctx)
