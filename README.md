# shortloop

Generate short vertical videos with an LLM, publish them, and let retention numbers decide what the
next video looks like.

<p align="center">
  <img src="docs/demo.gif" alt="Demo video about Venus: a count-up number, a speed comparison and a myth stamp" width="270">
</p>

<p align="center"><a href="docs/demo.mp4">Full demo video with all eight scene types (MP4, 48 s)</a></p>

shortloop writes a script, voices it, renders a 1080x1920 motion-graphics video with word-by-word
captions, and records which variant of each creative choice the video used: its length, the kind of
hook, whether it loops, the palette. Once the video is live, shortloop pulls its retention curve,
compares variants with a permutation test, and steers the next videos towards what keeps people
watching, while still testing the alternatives.

It runs end to end offline (built-in demo model, silent voice) so you can try it without any API key.

## How it works

```
                ┌──────────── observations (arms + metrics) ◄──────────────┐
                ▼                                                          │
  plan ──► ideas ──► script ──► speech ──► timeline ──► render ──► publish ──► import metrics
  │         │          │          │                       │
  │         │          │          └ TTS + word timings    └ Skia frames: animated scene,
  │         │          └ rule checks, revision loop,        transitions, captions → ffmpeg
  │         │            optional LLM judge
  │         └ deduplicated against past titles
  └ explore / exploit per experiment dimension
```

Every step writes a JSON artifact into `output/jobs/<job id>/`. Running a job again skips the steps
that already have one, so a failed render does not pay for the script twice, and you can edit
`script.json` by hand and render again.

### The learning loop

Each experiment **dimension** (for example `hook`) has **arms** (`danger`, `number`, `myth`, ...)
and the metrics it is judged on, most important first. For the next video, the planner decides each
dimension independently:

| Mode | When | What it does |
| --- | --- | --- |
| `warmup` | an arm has fewer than `min_group` measured videos | tests the least-tested arm, counting videos made but not measured yet |
| `exploit` | an arm beats the others with p ≤ `max_p` and a meaningful gap | uses it for `exploit_share` of videos |
| `lead` | enough data, nothing significant | follows the rank-sum leader just as often |
| `explore` | the remaining share | keeps testing the other arms, fewest videos first |

Significance comes from a two-sided permutation test on the difference of means, which needs no
assumptions about small, skewed groups. A difference also has to clear a practical minimum (5 points
of survival, 5 points of average view percentage), because a significant 1% lift is still noise.

The numbers also go back into the prompts. The script writer is told which arms are winning, by which
second half of the audience is gone on this channel, and the exact sentences viewers left on in recent
videos: the pipeline keeps every video's word timings, so the steepest drop on a retention curve maps
to the sentence being spoken at that moment.

### Script quality

Scripts are checked by rules before anything is voiced: the hook is the claim itself in nine words
or fewer, it does not open on setup ("did you know...") or a decimal, the payoff does not repeat the
hook, the length fits the target duration, and a looping video ends mid-sentence so it runs straight
back into its first line. Failed checks go back to the model as a revision request; an optional
second model can score the draft as a judge.

### Motion graphics

Every video is pure motion graphics: no stock footage and no generated images. For each scene the
script model also picks a graphic and fills it with numbers and words from its own narration. A
malformed graphic goes back to the model with the rest of the revision notes, and one that is still
broken falls back to kinetic type.

![The eight scene types](docs/scenes.jpg)

| Kind | What moves |
| --- | --- |
| `kinetic` | the line is revealed through a mask, a marker sweeps under the key words |
| `stat` | the number counts up, then a ring burst and a punch |
| `compare` | two bars grow side by side with a "3x" chip for the ratio |
| `bars` | a ranked bar chart with one highlighted row |
| `list` | cards arrive as each item is spoken, numbers turn into checkmarks |
| `myth` | the claim is struck through and stamped MYTH or FACT |
| `ring` | a percentage fills a gradient ring |
| `quote` | words light up as they are spoken |

Around the scenes: a slow gradient background with drifting light and film grain, three transition
styles (shutter, zoom, slide) that rotate between cuts, word-by-word captions with a highlight that
slides to the spoken word, and a progress bar. Captions stay off scenes that already show the
spoken words, such as kinetic type and quotes, so the same line never appears twice. Frames are
drawn with Skia in a pool of worker processes and piped to ffmpeg; a 30-second 1080x1920 video
takes about as long to render as it lasts on four cores. `render.engine: basic` switches to a single
ffmpeg filter graph with static headlines, for machines where Skia is not available.

## Quick start

Requires Python 3.11+, ffmpeg and libEGL (`apt install ffmpeg libegl1` on Debian or Ubuntu). The
Inter font (`fonts-inter`) is used when installed, otherwise the system sans-serif.

```bash
pip install -e ".[dev]"
shortloop demo
```

This makes one video in `output-demo/jobs/<id>/video.mp4` with the built-in demo model and a silent
voice track.

## Using real models

Copy [`examples/config.yaml`](examples/config.yaml) and set the key for each provider in the
environment. Keys never go in the YAML: each provider names the variable that holds its key.

### Claude

```bash
pip install -e ".[anthropic]"
export ANTHROPIC_API_KEY=...
shortloop make --config config.yaml
```

```yaml
llm:
  provider: anthropic
  model: claude-opus-5-5
  effort: medium
  fallbacks: true
```

`fallbacks: true` (the default) turns on the API's server-side fallback: if the model declines a
request, the same call is answered by a fallback model instead of failing. Set it to `false` to get
a refusal error instead.

### Any OpenAI-compatible endpoint

OpenAI, OpenRouter, a local Ollama or vLLM server:

```yaml
llm:
  provider: openai
  base_url: http://localhost:11434/v1
  model: llama3.1
  api_key_env: null
```

### Voice

`voice.provider: openai` uses any `/audio/speech` endpoint that returns WAV. `silent` writes a
silent track with estimated word timings, which is enough to test the pipeline and render.

### Overriding from the environment

Every setting can be overridden with `SHORTLOOP_` variables, nested with `__`:

```bash
SHORTLOOP_LLM__MODEL=claude-sonnet-5-5 SHORTLOOP_EXPERIMENTS__EXPLOIT_SHARE=0.5 shortloop plan
```

## Workflow

```bash
shortloop make -c config.yaml                     # plan, write, voice, render one video
shortloop make -c config.yaml --topic "Why ice floats" --arm hook=myth
shortloop make -c config.yaml --job 20261213-101500-ab12cd   # resume a job
shortloop videos -c config.yaml                   # list made videos
shortloop publish 20261213-101500-ab12cd <platform video id> -c config.yaml
shortloop import-metrics --json metrics.json -c config.yaml  # or --youtube
shortloop report -c config.yaml                   # arms, winners, half-life, drop sentences
shortloop plan -c config.yaml                     # what the next video would use, and why
shortloop serve -c config.yaml                    # web panel on http://127.0.0.1:8000
```

Metrics come from a JSON file (format in [`examples/metrics.json`](examples/metrics.json)) or from the
YouTube Analytics API with an OAuth token in `YOUTUBE_ACCESS_TOKEN`. Uploading is left to you or to
whatever tool you already use; `publish` only records the platform id.

## Web panel

`shortloop serve` starts a FastAPI app with a one-page panel on top of it. The panel has no build
step: one HTML file with plain JavaScript.

- start a job with an optional topic and forced arms, and watch its steps complete;
- browse made videos, play them, read the script and why each arm was chosen;
- mark a video as published and import metrics as JSON;
- see the experiment report: arms per dimension, the leader, significant effects, findings, and what
  the next video will use.

Everything goes through the JSON API, documented at `/docs`:

| Method | Path | |
| --- | --- | --- |
| `GET` | `/api/videos`, `/api/videos/{id}` | videos with status, metrics, script and decisions |
| `GET` | `/api/videos/{id}/file` | the MP4, with range requests for seeking |
| `POST` | `/api/videos/{id}/publish` | `{"platform_id": "..."}` |
| `GET` `POST` | `/api/jobs` | list jobs, or start one: `{"topic": "...", "arms": {"hook": "myth"}}` |
| `GET` | `/api/jobs/{id}` | status, finished steps, error |
| `POST` | `/api/metrics/import` | same JSON as `import-metrics --json` |
| `GET` | `/api/report` | leaderboards, effects, findings, next plan |

Jobs run one at a time in a background thread, since rendering already uses every core. The API has
no authentication, so it binds to localhost by default.

## Project layout

```
src/shortloop/
  config.py           settings: YAML file + environment overrides
  models.py           pydantic models passed between steps
  pipeline.py         the job runner with resumable steps
  store.py            SQLAlchemy record of videos and their metrics
  cli.py              typer command line
  llm/                provider-neutral client protocol, Anthropic SDK, OpenAI-compatible HTTP,
                      structured JSON generation with repair and retry, offline fakes
  writer/             idea generation and deduplication, script writer, rule checks
  voice/              TTS backends and word timing estimation
  render/             timeline, palettes, ASS captions, basic ffmpeg renderer
  motion/             Skia renderer: scene graphics, easing, background, captions, transitions
  web/                FastAPI app, background job runner, the panel page
  analytics/          retention curves, drop-to-sentence mapping, metrics sources
  experiments/        permutation test, leaderboard, planner, prompt evidence
  prompts/            prompt templates
```

### Extending

Each external dependency sits behind a small protocol, so a new backend is one class:

- `llm.base.LLMClient`: `complete(messages, system=..., max_tokens=...) -> Completion`
- `voice.base.Voice`: `synthesize(text, output_path) -> Speech`
- `render.ffmpeg.Renderer`: `render(timeline, audio, work_dir, output) -> Path`
- `analytics.sources.MetricsSource`: `fetch(platform_id, duration_sec) -> VideoMetrics | None`

New experiment dimensions need only config. The writer reads `length`, `hook` and `ending`, and the
renderer reads `palette`; any other dimension is recorded and analysed, ready for your own code to use.

## Development

```bash
ruff check src tests && ruff format --check src tests
mypy src          # strict
pytest            # no network; tests marked `ffmpeg` are skipped when ffmpeg is missing
python scripts/showcase.py --out docs   # re-render the demo media in this README
```

## License

MIT
