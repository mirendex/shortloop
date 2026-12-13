"""Audience retention curves: who is still watching at each second, and where they leave.

Platforms report retention as a curve of "watch ratio" against the elapsed share of the video
(YouTube's `audienceWatchRatio` by `elapsedVideoTimeRatio`). A ratio can exceed 1 when people replay,
so curves are normalised to their opening value before they are compared.
"""

from __future__ import annotations

from dataclasses import dataclass, field

HOOK_WINDOW_SEC = 10.0


@dataclass(frozen=True)
class Drop:
    at_sec: float
    lost: float  # share of the opening audience lost across the window

    def __str__(self) -> str:
        return f"-{self.lost:.0%} at {self.at_sec:.1f}s"


@dataclass
class RetentionCurve:
    duration_sec: float
    points: list[tuple[float, float]] = field(default_factory=list)  # (elapsed ratio 0..1, watch ratio)

    def __post_init__(self) -> None:
        self.points = sorted((float(r), float(v)) for r, v in self.points if 0 <= r <= 1)

    def __bool__(self) -> bool:
        return len(self.points) >= 2 and self.duration_sec > 0

    def at_ratio(self, ratio: float) -> float | None:
        """Linear interpolation; None outside the measured range."""
        if not self or ratio < self.points[0][0] or ratio > self.points[-1][0]:
            return None
        for (r0, v0), (r1, v1) in zip(self.points, self.points[1:], strict=False):
            if r0 <= ratio <= r1:
                return v0 if r1 == r0 else v0 + (v1 - v0) * (ratio - r0) / (r1 - r0)
        return self.points[-1][1]

    def at_second(self, sec: float) -> float | None:
        return self.at_ratio(sec / self.duration_sec) if self else None

    @property
    def opening(self) -> float:
        return self.points[0][1] if self.points and self.points[0][1] > 0 else 1.0

    def survival(self, sec: float) -> float | None:
        """Share of the opening audience still watching at `sec`."""
        value = self.at_second(sec)
        return None if value is None else value / self.opening

    def average_view_percentage(self) -> float | None:
        """Mean of the curve over the video, in percent: the platform's average share watched."""
        if not self:
            return None
        grid = [i / 100 for i in range(101)]
        values = [v for v in (self.at_ratio(r) for r in grid) if v is not None]
        return 100 * sum(values) / len(values) if values else None

    def steepest_drop(
        self, window_sec: float = 1.0, start_sec: float = 0.5, step_sec: float = 0.25
    ) -> Drop | None:
        """The window where the most viewers leave at once, ignoring the first instant (autoplay noise)."""
        if not self:
            return None
        best: Drop | None = None
        sec = start_sec
        while sec + window_sec <= self.duration_sec:
            a, b = self.survival(sec), self.survival(sec + window_sec)
            if a is not None and b is not None and (best is None or a - b > best.lost):
                best = Drop(at_sec=round(sec, 2), lost=round(a - b, 4))
            sec += step_sec
        return best


def average_survival(curves: list[RetentionCurve], seconds: list[float]) -> list[float | None]:
    """Mean survival across curves at each second; normalising first keeps one replayed video from
    dominating the shape."""
    out: list[float | None] = []
    for sec in seconds:
        kept = [v for v in (c.survival(sec) for c in curves) if v is not None]
        out.append(sum(kept) / len(kept) if kept else None)
    return out


def half_life(curves: list[RetentionCurve], *, min_curves: int = 5, max_sec: int = 60) -> float | None:
    """The second by which half of the opening audience has left, on the average curve."""
    usable = [c for c in curves if c]
    if len(usable) < min_curves:
        return None
    seconds = [float(s) for s in range(1, max_sec + 1)]
    for sec, value in zip(seconds, average_survival(usable, seconds), strict=True):
        if value is not None and value < 0.5:
            return sec
    return None


@dataclass(frozen=True)
class Divergence:
    at_sec: float
    left: float
    right: float


def compare(
    left: list[RetentionCurve],
    right: list[RetentionCurve],
    step_sec: float = 0.5,
    window_sec: float = HOOK_WINDOW_SEC,
) -> Divergence | None:
    """The second at which group `left` pulls away from group `right` fastest.

    Both groups start at 100%, and two curves that keep diverging are always widest apart at the end,
    so the useful answer is where the gap grows fastest: that is the moment worth editing.
    """
    if not left or not right:
        return None
    seconds = [round(i * step_sec, 3) for i in range(int(window_sec / step_sec) + 1)]
    rows = [
        (sec, a, b)
        for sec, a, b in zip(
            seconds, average_survival(left, seconds), average_survival(right, seconds), strict=True
        )
        if a is not None and b is not None
    ]
    if len(rows) < 2:
        return None
    best: tuple[float, float, float, float] | None = None
    previous = rows[0][1] - rows[0][2]
    for sec, a, b in rows[1:]:
        growth = (a - b) - previous
        previous = a - b
        if best is None or growth > best[0]:
            best = (growth, sec, a, b)
    assert best is not None
    return Divergence(at_sec=best[1], left=round(best[2], 4), right=round(best[3], 4))


def metrics_from_curve(curve: RetentionCurve) -> dict[str, float]:
    """The retention metrics experiments rank on, read off one curve."""
    out: dict[str, float] = {}
    for name, sec in (("survival_3s", 3.0), ("survival_10s", 10.0)):
        value = curve.survival(min(sec, curve.duration_sec))
        if value is not None:
            out[name] = round(value, 4)
    avg = curve.average_view_percentage()
    if avg is not None:
        out["avg_view_percentage"] = round(avg, 2)
    return out
