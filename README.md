<h1 align="center">shortloop</h1>

<p align="center">
  <b>Short vertical videos that write, voice and render themselves,<br>then learn from retention what to make next.</b>
</p>

<p align="center">
  <a href="https://github.com/mirendex/shortloop/actions/workflows/ci.yml"><img src="https://github.com/mirendex/shortloop/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white" alt="Python 3.11 to 3.13">
  <img src="https://img.shields.io/badge/mypy-strict-2A6DB2" alt="mypy strict">
  <img src="https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black" alt="ruff">
  <img src="https://img.shields.io/badge/render-Skia%20%2B%20ffmpeg-F25022" alt="Skia and ffmpeg">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#demo">Demo</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#motion-graphics">Motion graphics</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#web-panel">Web panel</a> ·
  <a href="#architecture">Architecture</a>
</p>

---

shortloop turns a topic into a finished 1080x1920 video: an LLM writes the script, a TTS voice reads
it, and a Skia renderer animates every scene with word-by-word captions. Each video records which
variant of each creative choice it used (length, hook, ending, palette). Once it is live, shortloop
pulls the retention curve, tests the variants against each other and steers the next videos towards
what keeps people watching.

The whole pipeline runs offline with a built-in demo model and a silent voice, so `shortloop demo`
works without any API key.

## Demo

<p align="center">
  <img src="docs/demo.gif" alt="Demo video about Venus: a count-up number, a speed comparison and a myth stamp" height="430">
  &nbsp;
  <img src="docs/scenes.jpg" alt="The eight animated scene types" height="430">
</p>

<p align="center">
  <sub>Rendered by <code>scripts/showcase.py</code> from the built-in demo model.
  <a href="docs/demo.mp4">Full video with all eight scene types (MP4, 48 s)</a></sub>
</p>

## At a glance

| | |
| --- | --- |
| **Writes** | Scripts with a hook, a payoff and an optional loop ending, checked by rules and revised until they pass. |
| **Renders** | Pure motion graphics: 8 animated scene types, 3 transition styles, captions that follow the voice. |
| **Learns** | A/B tests every creative choice on real retention, with a permutation test and a minimum practical effect. |
| **Explains** | Maps the steepest drop on a retention curve to the sentence spoken at that second and feeds it back to the writer. |
| **Any model** | Claude through the Anthropic SDK, or any OpenAI-compatible endpoint (OpenAI, OpenRouter, Ollama, vLLM). |
| **Resumable** | Every step writes a JSON artifact, so a failed render never pays for the script twice. |

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/pipeline-dark.svg">
    <img src="docs/pipeline-light.svg" alt="Pipeline: plan, idea, script, voice and render make a video; publish, retention and analysis feed winning arms and drop sentences back into the plan" width="860">
  </picture>
</p>

Every step writes its result to `output/jobs/<job id>/`. Running the job again skips finished steps,
so you can edit `script.json` by hand and only re-render.

### The learning loop

Each experiment **dimension** (for example `hook`) has **arms** (`danger`, `number`, `myth`, ...)
and the metrics it is judged on, most important first. For the next video the planner decides each
dimension on its own:

| Mode | When | What it does |
| --- | --- | --- |
| `warmup` | an arm has fewer than `min_group` measured videos | tests the least-tested arm, counting videos made but not measured yet |
| `exploit` | an arm wins with p ≤ `max_p` and a meaningful gap | uses it for `exploit_share` of videos |
| `lead` | enough data, nothing significant | follows the rank-sum leader just as often |
| `explore` | the remaining share | keeps testing the other arms, fewest videos first |

Significance comes from a two-sided permutation test on the difference of means, which makes no
assumptions about small, skewed groups. A difference also has to clear a practical minimum (5 points
of survival, 5 points of average view percentage), because a significant 1% lift is still noise.

The numbers go back into the prompts too. The writer is told which arms are winning, by which second
half of the audience is gone, and the exact sentences viewers left on in recent videos.

### Script quality

Before anything is voiced, rules check the script: the hook states the claim in nine words or fewer,
it does not open on setup ("did you know...") or a decimal, the payoff does not repeat the hook, the
length fits the target, and a looping video ends mid-sentence so it runs straight back into its first
line. Failed checks go back to the model as a revision request, and an optional second model can
score the draft as a judge.

## Motion graphics

No stock footage and no generated images. For each scene the script model picks a graphic and fills
it with numbers and words from its own narration. A malformed graphic goes back to the model with the
other revision notes, and one that is still broken falls back to kinetic type.

| Kind | What moves |
| --- | --- |
| `kinetic` | the line is revealed through a mask, a marker sweeps under the key words |
| `stat` | the number counts up, then a ring burst and a punch |
| `compare` | two bars grow side by side with a ratio chip |
| `bars` | a ranked bar chart with one highlighted row |
| `list` | cards arrive as each item is spoken, numbers turn into checkmarks |
| `myth` | the claim is struck through and stamped MYTH or FACT |
| `ring` | a percentage fills a gradient ring |
| `quote` | words light up as they are spoken |

Around the scenes: a slow gradient background with drifting light and film grain, shutter, zoom and
slide transitions that rotate between cuts, a progress bar, and captions with a highlight that slides
to the spoken word. Captions stay off scenes that already show the spoken words, so the same line
never appears twice.

Frames are drawn in a pool of worker processes and piped to ffmpeg. A 30-second video takes about as
long to render as it lasts on four cores. `render.engine: basic` switches to a single ffmpeg filter
graph for machines without Skia.

## Quick start

Needs Python 3.11+, ffmpeg and libEGL (`apt install ffmpeg libegl1` on Debian or Ubuntu). The Inter
font (`fonts-inter`) is used when installed.

```bash
pip install -e ".[dev]"
shortloop demo
```

The video lands in `output-demo/jobs/<id>/video.mp4`.

### Real models

Copy [`examples/config.yaml`](examples/config.yaml) and keep keys in the environment. The YAML only
names the variable that holds each key.

```bash
pip install -e ".[anthropic]"
export ANTHROPIC_API_KEY=...
shortloop make --config config.yaml
```

<details>
<summary><b>Claude</b></summary>

```yaml
llm:
  provider: anthropic
  model: claude-opus-5-5
  effort: medium
  fallbacks: true
```

`fallbacks: true` (the default) turns on the API's server-side fallback: if the model declines a
request, a fallback model answers the same call instead of failing.

</details>

<details>
<summary><b>Any OpenAI-compatible endpoint</b></summary>

OpenAI, OpenRouter, a local Ollama or vLLM server:

```yaml
llm:
  provider: openai
  base_url: http://localhost:11434/v1
  model: qwen3.5:9b
  api_key_env: null
```

</details>

<details>
<summary><b>Voice</b></summary>

`voice.provider: openai` uses any `/audio/speech` endpoint that returns WAV, with `gpt-4o-mini-tts`
and the `marin` voice by default. OpenAI retires its speech-endpoint models on January 6, 2027, so
after that date point `base_url` at a self-hosted server with the same API. `silent` writes a silent
track with estimated word timings, enough to test the pipeline and the render.

</details>

<details>
<summary><b>Environment overrides</b></summary>

Every setting can be overridden with `SHORTLOOP_` variables, nested with `__`:

```bash
SHORTLOOP_LLM__MODEL=claude-sonnet-5-5 SHORTLOOP_EXPERIMENTS__EXPLOIT_SHARE=0.5 shortloop plan
```

</details>

### Commands

| Command | What it does |
| --- | --- |
| `shortloop make` | plan, write, voice and render one video (`--topic`, `--arm hook=myth`, `--job <id>` to resume) |
| `shortloop videos` | list made videos |
| `shortloop publish <job> <platform id>` | record where a video went live |
| `shortloop import-metrics` | load retention from `--json` ([format](examples/metrics.json)) or `--youtube` |
| `shortloop report` | arms, winners, half-life and drop sentences |
| `shortloop plan` | what the next video would use, and why |
| `shortloop serve` | the web panel on `http://127.0.0.1:8000` |

All commands take `-c config.yaml`. Uploading is left to whatever tool you already use: `publish`
only records the platform id. `--youtube` reads the YouTube Analytics API with an OAuth token in
`YOUTUBE_ACCESS_TOKEN`.

## Web panel

`shortloop serve` runs a FastAPI app with a one-page panel: plain HTML and JavaScript, no build step.

- start a job with an optional topic and forced arms, and watch its steps finish;
- play made videos, read the script and why each arm was chosen;
- mark a video as published and import metrics;
- see the experiment report: leaders, significant effects, findings and the next plan.

<details>
<summary><b>JSON API</b> (also documented at <code>/docs</code>)</summary>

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

</details>

## Architecture

```
src/shortloop/
├── config.py        settings: YAML file + environment overrides
├── models.py        pydantic models passed between steps
├── pipeline.py      job runner with resumable steps
├── store.py         SQLAlchemy record of videos and their metrics
├── cli.py           typer command line
├── llm/             provider protocol, Anthropic SDK, OpenAI-compatible HTTP, JSON repair, fakes
├── writer/          ideas and deduplication, script writer, rule checks
├── voice/           TTS backends and word timing estimation
├── render/          timeline, palettes, ASS captions, basic ffmpeg renderer
├── motion/          Skia renderer: scenes, easing, background, captions, transitions
├── web/             FastAPI app, background jobs, the panel page
├── analytics/       retention curves, drop-to-sentence mapping, metrics sources
├── experiments/     permutation test, leaderboard, planner, prompt evidence
└── prompts/         prompt templates
```

Each external dependency sits behind a small protocol, so a new backend is one class:

| Protocol | Method |
| --- | --- |
| `llm.base.LLMClient` | `complete(messages, system=..., max_tokens=...) -> Completion` |
| `voice.base.Voice` | `synthesize(text, output_path) -> Speech` |
| `render.ffmpeg.Renderer` | `render(timeline, audio, work_dir, output) -> Path` |
| `analytics.sources.MetricsSource` | `fetch(platform_id, duration_sec) -> VideoMetrics \| None` |

New experiment dimensions need only config. The writer reads `length`, `hook` and `ending`, the
renderer reads `palette`, and any other dimension is recorded and analysed for your own code to use.

## Development

```bash
ruff check src tests && ruff format --check src tests
mypy src                                # strict
pytest                                  # no network; ffmpeg tests skip without ffmpeg
python scripts/showcase.py --out docs   # re-render the demo media above
python scripts/pipeline_diagram.py      # redraw the pipeline diagram
```

## License

[MIT](LICENSE)
