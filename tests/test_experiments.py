from __future__ import annotations

import random
from collections import Counter

from shortloop.config import DimensionConfig, ExperimentConfig
from shortloop.experiments.insights import evidence_block
from shortloop.experiments.learning import Leaderboard
from shortloop.experiments.planner import Planner
from shortloop.experiments.stats import find_effects, permutation_p

from .conftest import obs

HOOK = DimensionConfig(name="hook", arms=["myth", "number"], metrics=["survival_3s"])


def config(**kwargs: object) -> ExperimentConfig:
    return ExperimentConfig(dimensions=[HOOK], **kwargs)  # type: ignore[arg-type]


def clear_winner(n: int = 6) -> list:
    rng = random.Random(1)
    return [obs(i, {"hook": "myth"}, survival_3s=0.8 + rng.uniform(-0.02, 0.02)) for i in range(n)] + [
        obs(100 + i, {"hook": "number"}, survival_3s=0.6 + rng.uniform(-0.02, 0.02)) for i in range(n)
    ]


def test_permutation_p() -> None:
    assert permutation_p([1, 1.1, 0.9, 1.05], [2, 2.1, 1.9, 2.05]) < 0.05
    assert permutation_p([1, 2, 3], [1, 2, 3]) > 0.5
    assert permutation_p([], [1]) == 1.0


def test_find_effects_needs_significance_and_a_real_gap() -> None:
    effects = find_effects(clear_winner(), HOOK)
    assert [(e.arm, e.metric) for e in effects] == [("myth", "survival_3s")]
    assert "myth beats" in effects[0].describe()
    tiny = [obs(i, {"hook": "myth"}, survival_3s=0.61) for i in range(8)] + [
        obs(10 + i, {"hook": "number"}, survival_3s=0.60) for i in range(8)
    ]
    assert find_effects(tiny, HOOK) == []  # significant but 1 point is below the 5 point minimum
    assert find_effects(clear_winner(2), HOOK) == []  # too few videos


def test_leaderboard_rank_sum() -> None:
    dimension = DimensionConfig(name="hook", arms=["a", "b", "c"], metrics=["m1", "m2"])
    data = [obs(i, {"hook": "a"}, m1=0.9, m2=0.1) for i in range(3)]
    data += [obs(10 + i, {"hook": "b"}, m1=0.8, m2=0.8) for i in range(3)]
    data += [obs(20 + i, {"hook": "c"}, m1=0.1, m2=0.9) for i in range(2)]
    board = Leaderboard.build(data, dimension, min_group=3)
    assert board.counts() == {"a": 3, "b": 3, "c": 2}
    assert board.leader().arm == "a"  # type: ignore[union-attr]  # a and b tie on ranks; a comes first
    assert board.least_tested() == ["c"]


def test_planner_warms_up_the_least_tested_arm_and_counts_pending() -> None:
    planner = Planner(config(), rng=random.Random(0))
    data = [obs(i, {"hook": "myth"}, survival_3s=0.7) for i in range(3)]
    decision = planner.plan(data).decisions[0]
    assert (decision.arm, decision.mode) == ("number", "warmup")
    for seed in range(20):
        plan = Planner(config(), rng=random.Random(seed)).plan([], pending=[{"hook": "myth"}])
        assert plan.variant.arms == {"hook": "number"}


def test_planner_exploits_a_winner_but_keeps_exploring() -> None:
    planner = Planner(config(exploit_share=0.7), rng=random.Random(3))
    modes = Counter((d.mode, d.arm) for d in (planner.plan(clear_winner()).decisions[0] for _ in range(200)))
    assert set(modes) == {("exploit", "myth"), ("explore", "number")}
    assert 0.6 < modes[("exploit", "myth")] / 200 < 0.8


def test_planner_follows_leader_without_significance_and_respects_fixed() -> None:
    data = [obs(i, {"hook": "myth"}, survival_3s=v) for i, v in enumerate([0.7, 0.5, 0.65])]
    data += [obs(10 + i, {"hook": "number"}, survival_3s=v) for i, v in enumerate([0.6, 0.55, 0.62])]
    planner = Planner(config(exploit_share=1.0), rng=random.Random(0))
    decision = planner.plan(data).decisions[0]
    assert (decision.mode, decision.arm) == ("lead", "myth")
    fixed = planner.plan(data, fixed={"hook": "number"}).decisions[0]
    assert (fixed.mode, fixed.arm) == ("fixed", "number")


def test_evidence_block() -> None:
    text = evidence_block(clear_winner(), config())
    assert text.startswith("\nWhat this channel's numbers show so far:") and "hook=myth" in text
    assert evidence_block([], config()) == ""
