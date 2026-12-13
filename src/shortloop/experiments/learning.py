"""Running leader per dimension, before anything is significant.

Each arm with enough videos is ranked on every metric of its dimension; the arm with the lowest
rank sum leads. Ranking instead of averaging metrics keeps a metric in percent from drowning out
one that is a share.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import fmean

from shortloop.config import DimensionConfig
from shortloop.models import Observation


@dataclass
class ArmStats:
    arm: str
    n: int = 0
    means: dict[str, float] = field(default_factory=dict)


@dataclass
class Leaderboard:
    dimension: DimensionConfig
    arms: dict[str, ArmStats]
    min_group: int = 3

    @classmethod
    def build(
        cls, observations: list[Observation], dimension: DimensionConfig, min_group: int = 3
    ) -> Leaderboard:
        arms = {arm: ArmStats(arm) for arm in dimension.arms}
        samples: dict[str, dict[str, list[float]]] = {arm: {} for arm in dimension.arms}
        for obs in observations:
            arm = obs.arms.get(dimension.name)
            if arm not in arms:
                continue
            arms[arm].n += 1
            for metric in dimension.metrics:
                value = obs.metric(metric)
                if value is not None:
                    samples[arm].setdefault(metric, []).append(value)
        for arm, by_metric in samples.items():
            arms[arm].means = {m: fmean(vs) for m, vs in by_metric.items() if vs}
        return cls(dimension, arms, min_group)

    def counts(self) -> dict[str, int]:
        return {arm: s.n for arm, s in self.arms.items()}

    def ready(self) -> list[ArmStats]:
        """Arms with enough videos for their numbers to count."""
        return [s for s in self.arms.values() if s.n >= self.min_group and s.means]

    def leader(self) -> ArmStats | None:
        ready = self.ready()
        if len(ready) < 2:
            return None
        rank_sum = {s.arm: 0.0 for s in ready}
        for metric in self.dimension.metrics:
            scored = [s for s in ready if metric in s.means]
            for rank, s in enumerate(sorted(scored, key=lambda s: -s.means[metric]), start=1):
                rank_sum[s.arm] += rank
            for s in ready:
                if metric not in s.means:
                    rank_sum[s.arm] += len(ready)  # missing a metric counts as last place
        # Ties go to the arm with more evidence, then to config order.
        order = {arm: i for i, arm in enumerate(self.dimension.arms)}
        return min(ready, key=lambda s: (rank_sum[s.arm], -s.n, order[s.arm]))

    def least_tested(self) -> list[str]:
        fewest = min(s.n for s in self.arms.values())
        return [arm for arm in self.dimension.arms if self.arms[arm].n == fewest]
