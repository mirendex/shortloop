"""Choose the arms of the next video.

For each dimension, independently:
- warm-up: while some arm has fewer than `min_group` videos, test the least-tested arms;
- exploit: once an arm beats the rest significantly, use it for `exploit_share` of videos;
- lead: with enough data but nothing significant, follow the running leader just as often;
- explore: the remaining videos keep testing the other arms, fewest videos first,
  so a winner can still lose its place when the audience changes.

Videos made but not measured yet ("pending") count when choosing the least-tested arm, so a batch
made in one sitting spreads across arms instead of repeating the same one.
"""

from __future__ import annotations

import random

from shortloop.config import DimensionConfig, ExperimentConfig
from shortloop.experiments.learning import Leaderboard
from shortloop.experiments.stats import find_effects
from shortloop.models import Decision, Observation, Plan, Variant


class Planner:
    def __init__(self, config: ExperimentConfig, rng: random.Random | None = None) -> None:
        self._config = config
        self._rng = rng or random.Random()
        self._pending: list[dict[str, str]] = []

    def plan(
        self,
        observations: list[Observation],
        *,
        fixed: dict[str, str] | None = None,
        pending: list[dict[str, str]] | None = None,
    ) -> Plan:
        fixed = fixed or {}
        self._pending = pending or []
        decisions: list[Decision] = []
        for dimension in self._config.dimensions:
            if dimension.name in fixed:
                decisions.append(
                    Decision(
                        dimension=dimension.name,
                        arm=fixed[dimension.name],
                        mode="fixed",
                        note="set by the caller",
                    )
                )
            else:
                decisions.append(self.decide(dimension, observations))
        return Plan(variant=Variant(arms={d.dimension: d.arm for d in decisions}), decisions=decisions)

    def decide(self, dimension: DimensionConfig, observations: list[Observation]) -> Decision:
        cfg = self._config
        board = Leaderboard.build(observations, dimension, cfg.min_group)
        measured = board.counts()
        counts = dict(measured)
        for arms in self._pending:
            if arms.get(dimension.name) in counts:
                counts[arms[dimension.name]] += 1

        if min(measured.values()) < cfg.min_group:
            fewest = min(counts.values())
            arm = self._rng.choice([a for a in dimension.arms if counts[a] == fewest])
            return Decision(
                dimension=dimension.name,
                arm=arm,
                mode="warmup",
                note=f"{arm} has {measured[arm]} of {cfg.min_group} measured videos needed",
            )

        effects = find_effects(observations, dimension, min_group=cfg.min_group, max_p=cfg.max_p)
        if effects:
            best = effects[0]
            if self._rng.random() < cfg.exploit_share:
                return Decision(dimension=dimension.name, arm=best.arm, mode="exploit", note=best.describe())
            return self._explore(dimension, counts, exclude=best.arm)

        leader = board.leader()
        if leader is not None and self._rng.random() < cfg.exploit_share:
            return Decision(
                dimension=dimension.name,
                arm=leader.arm,
                mode="lead",
                note=f"{leader.arm} leads on rank but nothing is significant yet",
            )
        return self._explore(dimension, counts, exclude=leader.arm if leader else None)

    def _explore(self, dimension: DimensionConfig, counts: dict[str, int], exclude: str | None) -> Decision:
        candidates = [a for a in dimension.arms if a != exclude] or list(dimension.arms)
        fewest = min(counts[a] for a in candidates)
        arm = self._rng.choice([a for a in candidates if counts[a] == fewest])
        return Decision(
            dimension=dimension.name,
            arm=arm,
            mode="explore",
            note=f"keeps testing {arm} ({counts[arm]} videos so far)",
        )
