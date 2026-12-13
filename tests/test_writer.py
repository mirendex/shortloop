from __future__ import annotations

import json

from shortloop.config import ChannelConfig
from shortloop.llm.fake import ScriptedLLM
from shortloop.models import Idea, Scene, Script, Variant
from shortloop.writer.checks import review
from shortloop.writer.ideas import generate_ideas, is_repeat, pick_idea
from shortloop.writer.script import ScriptWriter, word_budget


def make_script(*narrations: str, loop: bool = False) -> Script:
    return Script(title="t", scenes=[Scene(narration=n, headline="h") for n in narrations], loop=loop)


GOOD = (
    "Bread goes stale faster in the fridge.",
    "Cold air turns its starch back into hard crystals within one single night.",
    "On the counter that same change takes about three whole days to happen.",
    "So freeze the slices you will not eat today and toast them straight from frozen.",
)


def names(script: Script, budget: int) -> set[str]:
    return {p.check for p in review(script, budget)}


def test_good_script_passes() -> None:
    assert names(make_script(*GOOD), 45) == set()


def test_hook_problems() -> None:
    long_hook = make_script("Did you know that bread actually goes stale much faster in a fridge.", *GOOD[1:])
    assert {"hook_too_long", "hook_opens_on_setup"} <= names(long_hook, 45)
    decimal = make_script("Bread stales 6.5 times faster when cold.", *GOOD[1:])
    assert "hook_has_decimal" in names(decimal, 45)


def test_length_and_payoff() -> None:
    assert "wrong_length" in names(make_script(*GOOD), 120)
    echo = make_script(GOOD[0], "Yes, bread goes stale faster in the fridge.", *GOOD[2:])
    assert "payoff_repeats_hook" in names(echo, 45)


def test_ending_shape() -> None:
    assert "ending_shape" in names(make_script(*GOOD, loop=True), 45)
    loop = make_script(*GOOD[:-1], "So freeze the slices and remember why", loop=True)
    assert "ending_shape" not in names(loop, 45)
    unfinished = make_script(*GOOD[:-1], "So freeze the slices and remember why")
    assert "ending_shape" in names(unfinished, 45)


def test_soft_checks_do_not_block() -> None:
    script = make_script(*GOOD)
    script.scenes[0].headline = "one two three four five six seven"
    problems = review(script, 45)
    assert problems and not any(p.hard for p in problems)


def test_repeats_and_pick() -> None:
    assert is_repeat("Bread goes stale faster in the fridge!", ["bread goes stale faster in the fridge"])
    assert not is_repeat("Honey never spoils", ["Bread goes stale faster in the fridge"])
    ideas = [Idea(title="a b c", format="myth", score=8), Idea(title="d e f", format="fact", score=7)]
    assert pick_idea(ideas, recent_formats=["myth"]).title == "d e f"  # type: ignore[union-attr]
    assert pick_idea(ideas).title == "a b c"  # type: ignore[union-attr]
    assert pick_idea([]) is None


def test_generate_ideas_drops_recent_titles() -> None:
    llm = ScriptedLLM([json.dumps({"ideas": [{"title": "Old idea here"}, {"title": "Fresh idea"}]})])
    ideas = generate_ideas(llm, ChannelConfig(), recent_titles=["old idea here"])
    assert [i.title for i in ideas] == ["Fresh idea"]
    assert "old idea here" in llm.calls[0][0][0]["content"]


def as_json(*narrations: str) -> str:
    return json.dumps({"title": "Bread", "scenes": [{"narration": n, "headline": "h"} for n in narrations]})


def test_writer_revises_until_checks_pass() -> None:
    llm = ScriptedLLM([as_json("Did you know bread goes stale?", *GOOD[1:]), as_json(*GOOD)])
    variant = Variant(arms={"length": "17s", "hook": "myth", "ending": "closed"})
    assert word_budget(17, 2.6) == 44
    result = ScriptWriter(llm, ChannelConfig()).write(Idea(title="Bread"), variant)
    assert result.attempts == 2 and not result.open_problems
    assert result.script.hook_kind == "myth"
    revision_prompt = llm.calls[1][0][0]["content"]
    assert "previous draft" in revision_prompt and "did you know" in revision_prompt.lower()
    assert "turn over a common belief" in revision_prompt


def test_writer_uses_the_judge() -> None:
    llm = ScriptedLLM([as_json(*GOOD), as_json(*GOOD)])
    judge = ScriptedLLM(['{"score": 4, "problems": ["flat payoff"]}', '{"score": 8}'])
    variant = Variant(arms={"length": "17s", "ending": "closed"})
    result = ScriptWriter(llm, ChannelConfig(), judge=judge).write(Idea(title="Bread"), variant)
    assert result.attempts == 2 and result.judge_score == 8
    assert "flat payoff" in llm.calls[1][0][0]["content"]


def test_writer_keeps_last_draft_when_out_of_revisions() -> None:
    bad = as_json("Did you know bread goes stale?", *GOOD[1:])
    llm = ScriptedLLM([bad, bad])
    result = ScriptWriter(llm, ChannelConfig(), revisions=1).write(
        Idea(title="Bread"), Variant(arms={"length": "17s", "ending": "closed"})
    )
    assert result.attempts == 2 and result.open_problems
