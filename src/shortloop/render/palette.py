"""Visual looks, one per arm of the `palette` experiment dimension."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    background: str  # hex RGB, no '#'
    text: str
    accent: str
    caption: str
    caption_active: str
    outline: str


PALETTES: dict[str, Palette] = {
    "ink": Palette("ink", "111318", "F5F5F0", "FFC53D", "F5F5F0", "FFC53D", "000000"),
    "paper": Palette("paper", "F4EFE6", "1B1B1B", "E4572E", "1B1B1B", "E4572E", "F4EFE6"),
    "neon": Palette("neon", "0B0F2B", "FFFFFF", "2EF2C8", "FFFFFF", "2EF2C8", "05071A"),
}
DEFAULT_PALETTE = "ink"


def palette_for(name: str | None) -> Palette:
    return PALETTES.get(name or DEFAULT_PALETTE, PALETTES[DEFAULT_PALETTE])


def ass_colour(hex_rgb: str, alpha: int = 0) -> str:
    """'RRGGBB' to ASS's '&HAABBGGRR'."""
    rr, gg, bb = hex_rgb[0:2], hex_rgb[2:4], hex_rgb[4:6]
    return f"&H{alpha:02X}{bb}{gg}{rr}".upper()
