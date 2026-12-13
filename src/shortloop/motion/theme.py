"""Colour themes, one per `palette` experiment arm."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    top: str  # background gradient
    bottom: str
    blobs: tuple[str, str, str]  # soft colour fields drifting behind everything
    blob_alpha: float
    accent: str
    accent2: str
    text: str
    muted: str
    on_accent: str  # text drawn on an accent fill
    card: str
    card_alpha: float
    danger: str
    vignette: float
    dark: bool


THEMES: dict[str, Theme] = {
    "ink": Theme(
        "ink", "0B0F1F", "171C42", ("5B5BF7", "00C2A8", "FF4D8D"), 0.42,
        "2EF2C2", "7C6CFF", "FFFFFF", "AEB4DA", "07121A", "FFFFFF", 0.07, "FF5470", 0.45, True,
    ),
    "paper": Theme(
        "paper", "F7F2E8", "EADFCB", ("FFB86B", "E4572E", "7FB7BE"), 0.30,
        "E4572E", "1B998B", "17130E", "6B645A", "FFFFFF", "FFFFFF", 0.72, "D7263D", 0.14, False,
    ),
    "neon": Theme(
        "neon", "07040F", "160733", ("FF2E97", "7A00FF", "00E5FF"), 0.46,
        "FF2E97", "00E5FF", "FFFFFF", "BDAEE8", "12021C", "FFFFFF", 0.06, "FF3B5C", 0.5, True,
    ),
}  # fmt: skip

DEFAULT_THEME = "ink"


def theme_for(name: str | None) -> Theme:
    return THEMES.get(name or DEFAULT_THEME, THEMES[DEFAULT_THEME])
