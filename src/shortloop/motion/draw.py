"""Small Skia drawing helpers shared by the scenes."""

from __future__ import annotations

import math

import skia


def rgb(hex_rgb: str, alpha: float = 1.0) -> int:
    r, g, b = int(hex_rgb[0:2], 16), int(hex_rgb[2:4], 16), int(hex_rgb[4:6], 16)
    return int(skia.ColorSetARGB(max(0, min(255, round(alpha * 255))), r, g, b))


def mix_hex(a: str, b: str, p: float) -> str:
    ca = [int(a[i : i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i : i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(x + (y - x) * p):02X}" for x, y in zip(ca, cb, strict=True))


def fill(hex_rgb: str, alpha: float = 1.0) -> skia.Paint:
    return skia.Paint(AntiAlias=True, Color=rgb(hex_rgb, alpha))


def stroke(hex_rgb: str, width: float, alpha: float = 1.0, round_cap: bool = True) -> skia.Paint:
    paint = skia.Paint(AntiAlias=True, Color=rgb(hex_rgb, alpha), Style=skia.Paint.kStroke_Style)
    paint.setStrokeWidth(width)
    if round_cap:
        paint.setStrokeCap(skia.Paint.kRound_Cap)
    return paint


def soft(hex_rgb: str, alpha: float, blur: float) -> skia.Paint:
    """A fill with blurred edges: glows and shadows."""
    paint = fill(hex_rgb, alpha)
    paint.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return paint


def text_width(font: skia.Font, text: str) -> float:
    return float(font.measureText(text))


def cap_height(font: skia.Font) -> float:
    metrics = font.getMetrics()
    return float(metrics.fCapHeight or -metrics.fAscent * 0.72)


def draw_text(
    canvas: skia.Canvas,
    text: str,
    x: float,
    y: float,
    font: skia.Font,
    paint: skia.Paint,
    align: str = "left",
    shadow: float = 0.0,
) -> float:
    """Draw `text` with its baseline at `y`; returns its width. `shadow` is the shadow's alpha."""
    width = text_width(font, text)
    if align == "center":
        x -= width / 2
    elif align == "right":
        x -= width
    if shadow > 0:
        canvas.drawString(
            text, x, y + font.getSize() * 0.05, font, soft("000000", shadow, font.getSize() * 0.06)
        )
    canvas.drawString(text, x, y, font, paint)
    return width


def rrect(canvas: skia.Canvas, x: float, y: float, w: float, h: float, r: float, paint: skia.Paint) -> None:
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r), paint)


def card(
    canvas: skia.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
    colour: str,
    alpha: float,
    dark: bool,
) -> None:
    """A rounded panel with a soft shadow and a hairline edge."""
    rrect(canvas, x, y + 14, w, h, r, soft("000000", 0.35 if dark else 0.12, 22))
    rrect(canvas, x, y, w, h, r, fill(colour, alpha))
    rrect(canvas, x, y, w, h, r, stroke("FFFFFF" if dark else "000000", 2, 0.10 if dark else 0.06, False))


def arc(
    canvas: skia.Canvas,
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    sweep_deg: float,
    paint: skia.Paint,
) -> None:
    oval = skia.Rect.MakeLTRB(cx - radius, cy - radius, cx + radius, cy + radius)
    path = skia.Path()
    path.addArc(oval, start_deg, sweep_deg)
    canvas.drawPath(path, paint)


def format_number(value: float, decimals: int = 0) -> str:
    """12345.6 -> '12,346'; keeps up to `decimals` digits."""
    if decimals <= 0:
        return f"{round(value):,}"
    return f"{value:,.{decimals}f}"


def polygon(points: list[tuple[float, float]]) -> skia.Path:
    path = skia.Path()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.close()
    return path


def star_burst(
    canvas: skia.Canvas, cx: float, cy: float, radius: float, rays: int, paint: skia.Paint
) -> None:
    """Short rays around a point: the spark when a counter lands."""
    for i in range(rays):
        angle = 2 * math.pi * i / rays
        inner, outer = radius * 0.78, radius
        canvas.drawLine(
            cx + math.cos(angle) * inner,
            cy + math.sin(angle) * inner,
            cx + math.cos(angle) * outer,
            cy + math.sin(angle) * outer,
            paint,
        )
