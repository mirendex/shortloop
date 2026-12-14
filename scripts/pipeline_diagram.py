"""Draw the pipeline diagram in the README, one SVG for GitHub's light theme and one for dark."""

from __future__ import annotations

import argparse
from pathlib import Path

W, BOX_W, BOX_H, GAP, LEFT = 960, 160, 88, 30, 20
TOP_Y, LOW_Y = 56, 276

MAKE = [
    ("Plan", "explore or exploit", "per dimension"),
    ("Idea", "deduplicated against", "past titles"),
    ("Script", "rule checks and", "a revision loop"),
    ("Voice", "speech with", "word timings"),
    ("Render", "Skia frames", "piped to ffmpeg"),
]
# Drawn right to left under the last three columns.
LEARN = [
    ("Publish", "record the", "platform id"),
    ("Retention", "JSON or", "YouTube Analytics"),
    ("Analyse", "permutation test,", "drop sentences"),
]

THEMES = {
    "light": {
        "make_fill": "#FFF6DB", "make_line": "#E0A100", "make_label": "#9A6B00",
        "learn_fill": "#E3FAF4", "learn_line": "#14B392", "learn_label": "#0B7F68",
        "title": "#1B1B1B", "sub": "#5C6069", "arrow": "#8A8F98",
    },
    "dark": {
        "make_fill": "#211D10", "make_line": "#FFC53D", "make_label": "#FFC53D",
        "learn_fill": "#0F2420", "learn_line": "#2EF2C8", "learn_label": "#2EF2C8",
        "title": "#F5F5F0", "sub": "#A6AAB2", "arrow": "#6E737C",
    },
}  # fmt: skip

FONT = "Inter, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def col_x(i: int) -> int:
    return LEFT + i * (BOX_W + GAP)


def box(x: int, y: int, title: str, a: str, b: str, fill: str, line: str, c: dict[str, str]) -> str:
    cx = x + BOX_W // 2
    return (
        f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="14" fill="{fill}" '
        f'stroke="{line}" stroke-width="1.5"/>'
        f'<text x="{cx}" y="{y + 32}" text-anchor="middle" font-size="17" font-weight="700" '
        f'fill="{c["title"]}">{title}</text>'
        f'<text x="{cx}" y="{y + 55}" text-anchor="middle" font-size="13" fill="{c["sub"]}">{a}</text>'
        f'<text x="{cx}" y="{y + 72}" text-anchor="middle" font-size="13" fill="{c["sub"]}">{b}</text>'
    )


def arrow(points: list[tuple[int, int]], colour: str, marker: str, width: float = 1.8) -> str:
    d = "M" + " L".join(f"{x} {y}" for x, y in points)
    return (
        f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}" '
        f'stroke-linejoin="round" marker-end="url(#{marker})"/>'
    )


def svg(theme: str) -> str:
    c = THEMES[theme]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 400" width="{W}" height="400" '
        f'font-family="{FONT}">',
        "<defs>",
        *(
            f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0 0 L10 5 L0 10 z" fill="{fill}"/></marker>'
            for name, fill in (("a", c["arrow"]), ("loop", c["make_line"]))
        ),
        "</defs>",
        f'<text x="{LEFT}" y="34" font-size="14" font-weight="700" '
        f'fill="{c["make_label"]}">Make a video</text>',
        f'<text x="{col_x(2)}" y="{LOW_Y - 18}" font-size="14" font-weight="700" '
        f'fill="{c["learn_label"]}">Learn from it</text>',
    ]
    for i, (title, a, b) in enumerate(MAKE):
        parts.append(box(col_x(i), TOP_Y, title, a, b, c["make_fill"], c["make_line"], c))
        if i:
            y = TOP_Y + BOX_H // 2
            parts.append(arrow([(col_x(i) - GAP + 3, y), (col_x(i) - 3, y)], c["arrow"], "a"))
    for j, (title, a, b) in enumerate(LEARN):
        i = len(MAKE) - 1 - j
        parts.append(box(col_x(i), LOW_Y, title, a, b, c["learn_fill"], c["learn_line"], c))
        if j:
            y = LOW_Y + BOX_H // 2
            parts.append(arrow([(col_x(i + 1) - 3, y), (col_x(i) + BOX_W + 3, y)], c["arrow"], "a"))
    render_cx = col_x(len(MAKE) - 1) + BOX_W // 2
    parts.append(arrow([(render_cx, TOP_Y + BOX_H + 3), (render_cx, LOW_Y - 3)], c["arrow"], "a"))
    plan_cx = col_x(0) + BOX_W // 2
    mid = LOW_Y + BOX_H // 2
    loop = [(col_x(2) - 3, mid), (plan_cx, mid), (plan_cx, TOP_Y + BOX_H + 3)]
    parts.append(arrow(loop, c["make_line"], "loop", 2.2))
    parts += [
        f'<text x="{plan_cx + 14}" y="{TOP_Y + BOX_H + 58}" font-size="13" font-weight="600" '
        f'fill="{c["make_label"]}">winning arms</text>',
        f'<text x="{plan_cx + 14}" y="{TOP_Y + BOX_H + 76}" font-size="13" font-weight="600" '
        f'fill="{c["make_label"]}">and the sentences</text>',
        f'<text x="{plan_cx + 14}" y="{TOP_Y + BOX_H + 94}" font-size="13" font-weight="600" '
        f'fill="{c["make_label"]}">viewers left on</text>',
        "</svg>",
    ]
    return "".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs"))
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        (out / f"pipeline-{theme}.svg").write_text(svg(theme))


if __name__ == "__main__":
    main()
