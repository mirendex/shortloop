"""What the numbers say, written for the model that writes the next script.

Only findings that change a script are passed on: significant winners, the running leaders, how
fast this channel's viewers leave, and the exact sentences people left on recently.
"""

from __future__ import annotations

from shortloop.analytics.retention import RetentionCurve, half_life
from shortloop.analytics.transcript import DropLine
from shortloop.config import ExperimentConfig
from shortloop.experiments.learning import Leaderboard
from shortloop.experiments.stats import find_effects
from shortloop.models import Observation

MAX_DROPS = 3


def evidence_lines(
    observations: list[Observation],
    config: ExperimentConfig,
    *,
    curves: list[RetentionCurve] | None = None,
    drops: list[DropLine] | None = None,
) -> list[str]:
    lines: list[str] = []
    for dimension in config.dimensions:
        effects = find_effects(observations, dimension, min_group=config.min_group, max_p=config.max_p)
        if effects:
            lines.append(effects[0].describe() + ".")
            continue
        leader = Leaderboard.build(observations, dimension, config.min_group).leader()
        if leader is not None:
            lines.append(
                f"{dimension.name}={leader.arm} leads so far, not yet significant ({leader.n} videos)."
            )
    life = half_life(curves or [])
    if life is not None:
        lines.append(
            f"Half of the viewers are gone by second {life:.0f}: "
            "put the strongest detail before it, not after."
        )
    for drop in (drops or [])[:MAX_DROPS]:
        lines.append(f"Viewers left fastest on this line, write differently: {drop}")
    return lines


def evidence_block(
    observations: list[Observation],
    config: ExperimentConfig,
    *,
    curves: list[RetentionCurve] | None = None,
    drops: list[DropLine] | None = None,
) -> str:
    lines = evidence_lines(observations, config, curves=curves, drops=drops)
    if not lines:
        return ""
    return "\nWhat this channel's numbers show so far:\n" + "\n".join(f"- {line}" for line in lines) + "\n"
