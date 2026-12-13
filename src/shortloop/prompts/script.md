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
$evidence
Answer with JSON only: {"title": ..., "scenes": [{"narration": ..., "headline": ..., "visual": ...}]}
