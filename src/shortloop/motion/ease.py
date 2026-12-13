"""The motion language: entrances that decelerate, quicker exits, one punch per beat.

Every animation in the renderer takes its curve and duration from here, so the feel of the whole
video is tuned in one place.
"""

from __future__ import annotations

import math
from collections.abc import Callable

Ease = Callable[[float], float]

ENTER_SEC = 0.55
EXIT_SEC = 0.28
STAGGER_SEC = 0.08
COUNT_SEC = 1.0
HOLD_PUSH = 0.02  # how much a held scene grows while it is read: alive, but not a move


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def linear(t: float) -> float:
    return t


def out_expo(t: float) -> float:
    return 1.0 if t >= 1 else 1 - 2 ** (-10 * t)


def out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def out_quad(t: float) -> float:
    return 1 - (1 - t) ** 2


def in_quad(t: float) -> float:
    return t * t


def in_out_cubic(t: float) -> float:
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def out_back(t: float, overshoot: float = 2.2) -> float:
    c3 = overshoot + 1
    return 1 + c3 * (t - 1) ** 3 + overshoot * (t - 1) ** 2


def tween(t: float, at: float, duration: float, ease: Ease = out_expo) -> float:
    """0 to 1 progress at time `t` of a move that starts at `at` and lasts `duration`."""
    if duration <= 0:
        return 1.0 if t >= at else 0.0
    return ease(clamp01((t - at) / duration))


def mix(a: float, b: float, p: float) -> float:
    return a + (b - a) * p


def pulse(t: float, at: float, duration: float) -> float:
    """0 -> 1 -> 0 over the window: a flash, a punch."""
    if duration <= 0 or not at < t < at + duration:
        return 0.0
    return math.sin(math.pi * (t - at) / duration)
