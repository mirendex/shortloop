<task name="script">
Write the voiceover script of a short vertical video in $language.

- idea: $idea
- angle: $angle
- format: $format
- length: $seconds seconds, about $word_budget spoken words in total
- hook: $hook_rule
- ending: $ending_rule

Structure:
1. Scene 1 is the hook. Its first sentence is the claim itself, at most 9 words, no greeting, no setup,
   no "did you know". Round numbers only, no decimals.
2. Scene 2 pays the hook off right away with a new concrete detail. It must not restate the hook.
3. Every following scene adds one new reason to keep watching. No filler, no summary of what was said.
4. Split the narration into 3 to 6 scenes. Each scene has:
   - narration: the words spoken
   - headline: 2 to 5 words shown on screen, the key of the scene
   - visual: one line describing what the scene shows
   - graphic: the animated graphic on screen, one of these shapes:
     {"kind": "kinetic", "text": "3 to 7 words", "highlight": "one of those words"}
     {"kind": "stat", "value": 6, "prefix": "", "suffix": "x", "label": "what the number means"}
     {"kind": "compare", "title": "...", "items": [{"label": "...", "value": 3}, {"label": "...", "value": 12}], "unit": ""}
     {"kind": "bars", "title": "...", "items": [3 to 5 of {"label": "...", "value": 1}], "unit": "", "highlight": 0}
     {"kind": "list", "title": "...", "items": ["2 to 4 items of a few words"]}
     {"kind": "myth", "claim": "the belief in one sentence", "verdict": "myth"}
     {"kind": "ring", "value": 40, "label": "what the percentage is of"}
     {"kind": "quote", "text": "a line worth reading on screen"}
   Show only numbers the narration says. Vary the kinds across scenes; a number counting up is the
   strongest visual, so use one when the scene has a figure.
$evidence
Answer with JSON only: {"title": ..., "scenes": [{"narration": ..., "headline": ..., "visual": ..., "graphic": {...}}]}
