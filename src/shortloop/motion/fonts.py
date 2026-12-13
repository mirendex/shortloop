"""Typefaces: a configured font file, else the first installed family of a short list."""

from __future__ import annotations

from collections.abc import Sequence
from functools import cache

import skia

# Inter Display is drawn for large sizes; Inter for captions and labels.
DISPLAY_FAMILIES = ("Inter Display", "Inter", "Montserrat", "Roboto", "DejaVu Sans")
TEXT_FAMILIES = ("Inter", "Inter Display", "Montserrat", "Roboto", "DejaVu Sans")


@cache
def _match(families: tuple[str, ...], weight: int) -> skia.Typeface:
    manager = skia.FontMgr()
    style = skia.FontStyle(weight, skia.FontStyle.kNormal_Width, skia.FontStyle.kUpright_Slant)
    for family in families:
        typeface = manager.matchFamilyStyle(family, style)
        if typeface is not None:
            return typeface
    fallback = manager.legacyMakeTypeface(None, style)
    if fallback is None:
        raise RuntimeError("no font found: install Inter or DejaVu Sans, or set render.font_file")
    return fallback


@cache
def _from_file(path: str) -> skia.Typeface:
    typeface = skia.Typeface.MakeFromFile(path)
    if typeface is None:
        raise RuntimeError(f"cannot load font file {path}")
    return typeface


class Fonts:
    def __init__(self, family: str | None = None, font_file: str | None = None) -> None:
        self.font_file = font_file
        first = (family,) if family else ()
        self.display_families = first + tuple(f for f in DISPLAY_FAMILIES if f != family)
        self.text_families = first + tuple(f for f in TEXT_FAMILIES if f != family)

    def typeface(self, weight: int = 800, display: bool = True) -> skia.Typeface:
        if self.font_file:
            return _from_file(self.font_file)
        return _match(self.display_families if display else self.text_families, weight)

    def font(self, size: float, weight: int = 800, display: bool = True) -> skia.Font:
        font = skia.Font(self.typeface(weight, display), size)
        font.setEdging(skia.Font.Edging.kAntiAlias)
        font.setSubpixel(True)
        return font

    def family_name(self) -> str:
        return str(self.typeface().getFamilyName())


def wrap(font: skia.Font, words: Sequence[str], max_width: float) -> list[list[str]]:
    """Greedy word wrap; a word wider than the line gets a line of its own."""
    space = font.measureText(" ")
    lines: list[list[str]] = []
    line: list[str] = []
    width = 0.0
    for word in words:
        w = font.measureText(word)
        if line and width + space + w > max_width:
            lines.append(line)
            line, width = [word], w
        else:
            width = width + space + w if line else w
            line.append(word)
    if line:
        lines.append(line)
    return lines


def fit(
    fonts: Fonts,
    text: str,
    max_width: float,
    *,
    max_size: float,
    min_size: float,
    max_lines: int,
    weight: int = 800,
    display: bool = True,
) -> tuple[skia.Font, list[list[str]]]:
    """The largest font size at which `text` wraps into `max_lines` lines of `max_width`."""
    words = text.split() or [" "]
    size = max_size
    while True:
        font = fonts.font(size, weight, display)
        lines = wrap(font, words, max_width)
        widest = max(sum(font.measureText(w) for w in line) for line in lines)
        if (len(lines) <= max_lines and widest <= max_width) or size <= min_size:
            return font, lines
        size = max(min_size, size * 0.92)
