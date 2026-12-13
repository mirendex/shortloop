"""Is an arm really better, or just lucky?

Groups are small (a channel publishes a few videos a day), so instead of a t-test with assumptions
nobody checks, arms are compared with a permutation test on the difference of means. A difference
also has to be large enough to matter in practice: a 1% lift in average view percentage is noise
no matter what the p-value says.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from statistics import fmean

from shortloop.config import DimensionConfig
from shortloop.models import Observation

PERMUTATIONS = 4000

# Smallest difference worth acting on, per metric. Survival metrics are shares (0..1),
# average view percentage is in percent.
MIN_GAP: dict[str, float] = {
    "survival_3s": 0.05,
    "survival_10s": 0.05,
    "avg_view_percentage": 5.0,
}
DEFAULT_MIN_GAP = 0.0


def permutation_p(
    a: list[float], b: list[float], *, rounds: int = PERMUTATIONS, rng: random.Random | None = None
) -> float:
    """Two-sided p-value for the difference of means between `a` and `b`."""
    if not a or not b:
        return 1.0
    rng = rng or random.Random(0)
    observed = abs(fmean(a) - fmean(b))
    pooled = a + b
    k = len(a)
    hits = 0
    for _ in range(rounds):
        rng.shuffle(pooled)
        if abs(fmean(pooled[:k]) - fmean(pooled[k:])) >= observed - 1e-12:
            hits += 1
    # The +1 keeps an exact zero impossible: 4000 shuffles cannot prove a p of 0.
    return (hits + 1) / (rounds + 1)


@dataclass(frozen=True)
class Effect:
    dimension: str
    arm: str
    metric: str
    mean: float
    rest_mean: float
    n: int
    rest_n: int
    p: float

    @property
    def gap(self) -> float:
        return self.mean - self.rest_mean

    def describe(self) -> str:
        return (
            f"{self.dimension}={self.arm} beats the other arms on {self.metric}: "
            f"{_fmt(self.metric, self.mean)} vs {_fmt(self.metric, self.rest_mean)} "
            f"(n={self.n} vs {self.rest_n}, p={self.p:.3f})"
        )


def _fmt(metric: str, value: float) -> str:
    return f"{value:.1f}%" if metric.endswith("percentage") else f"{value:.0%}"


def values(observations: list[Observation], dimension: str, metric: str) -> dict[str, list[float]]:
    groups: dict[str, list[float]] = {}
    for obs in observations:
        arm = obs.arms.get(dimension)
        value = obs.metric(metric)
        if arm is not None and value is not None:
            groups.setdefault(arm, []).append(value)
    return groups


def find_effects(
    observations: list[Observation],
    dimension: DimensionConfig,
    *,
    min_group: int = 3,
    max_p: float = 0.1,
    rng: random.Random | None = None,
) -> list[Effect]:
    """Arms that beat the pooled other arms by a meaningful, significant margin, best p first."""
    effects: list[Effect] = []
    for metric in dimension.metrics:
        groups = values(observations, dimension.name, metric)
        for arm in dimension.arms:
            mine = groups.get(arm, [])
            rest = [v for other, vs in groups.items() if other != arm and other in dimension.arms for v in vs]
            if len(mine) < min_group or len(rest) < min_group:
                continue
            gap = fmean(mine) - fmean(rest)
            if gap < MIN_GAP.get(metric, DEFAULT_MIN_GAP) or gap <= 0:
                continue
            p = permutation_p(mine, rest, rng=rng or random.Random(f"{dimension.name}:{arm}:{metric}"))
            if p <= max_p:
                effects.append(
                    Effect(dimension.name, arm, metric, fmean(mine), fmean(rest), len(mine), len(rest), p)
                )
    # A metric listed first matters more; within it, the clearest result wins.
    order = {m: i for i, m in enumerate(dimension.metrics)}
    return sorted(effects, key=lambda e: (order[e.metric], e.p))
