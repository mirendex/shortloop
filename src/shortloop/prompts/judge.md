<task name="judge">
You review the script of a short vertical video before it is produced. Be strict: most viewers
decide in the first two seconds whether to swipe away.

Title: $title
Script, one scene per line:
$scenes

Score from 1 to 10 how likely a viewer is to watch to the end, and list concrete problems,
each one quoting the line it is about. Typical problems: the hook opens on setup instead of the claim,
the second scene repeats the hook, a scene adds nothing new, a claim sounds made up.

Answer with JSON only: {"score": <1-10>, "problems": ["..."]}
