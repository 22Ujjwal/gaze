# Argon Hospital

Ask questions about a hospital video and inspect the evidence behind the answer.
This hackathon prototype uses Gemini Argon in two ways: a whole-video analysis
and a video retrieval workflow built on
[TRACER](https://github.com/zanedurante/tracer-harness).

**[Open the recording timeline](https://argon-hospital.vercel.app/tracer/)** ·
[Explore the documentary](https://argon-hospital.vercel.app/documentary/) ·
[Analyze a demonstration video](https://argon-hospital.vercel.app/analyze/) ·
[Workspace and source reuse](docs/WEB_WORKSPACE.md) ·
[Team board](https://github.com/users/Ali-Maq/projects/2/) ·
[Deployment and contribution guide](docs/DEPLOYMENT.md)

```text
Original video with audio
  ├─ Whole-video Argon -> one timestamped scene analysis
  └─ TRACER + Argon    -> minute clips -> perception -> timeline/report
                          -> question agent -> evidence tools -> answer

Both paths -> saved model inputs/outputs, provenance and API usage
          -> local live viewer or curated shared demo
```

The first video is [MAHAspital – SNL](https://www.youtube.com/watch?v=FUBVuvstPCs),
an edited comedy sketch. No patient chart is attached. This demonstrates scene
analysis; it is not clinical validation, outcome prediction or a reproduction of
SDBench/MAI-DxO.

## Product scope

The target is the full workflow described in the
[TRACER paper](https://arxiv.org/abs/2610.21266): aligned video and clinical
records, minute-level actions and captions, hourly reports, an evidence-seeking
agent, and the released evaluation workflows. We reuse the authors' code.
[TRACER_PARITY.md](docs/TRACER_PARITY.md) maps each capability to its source,
current status and acceptance checks. The original study data are not released;
this project has not reproduced its clinical results.

Whole-video Argon is an additional comparison path. A long context window does
not replace the timeline, evidence tools or evaluation dataset.

## What works

- **Whole-video analysis:** [analyze_full_video.py](scripts/analyze_full_video.py)
  uploads the complete original audiovisual file and records one Argon generation.
- **New video uploads:** [serve_live.py](scripts/serve_live.py) and [live/](live/)
  accept a recording and optional question, run a fresh whole-video analysis,
  and show progress, playback, timestamps and API usage. This is a local,
  single-user app. The separate [hosted route](docs/HOSTED_JOBS.md) runs
  whole-video background analysis with team access and private Blob storage.
- **TRACER workflow:** [prepare_video.py](scripts/prepare_video.py) retains audio
  and partial minutes, creates empty EHR tables and records source offsets.
  [run_video.py](scripts/run_video.py) reuses upstream perception, timeline and
  report code.
- **Documentary evidence:** [documentary_analysis.py](scripts/documentary_analysis.py)
  sends a complete public YouTube reference through the existing agentic runner.
  It validates a source-linked index of separate case stories, chapters and
  events. The [documentary workflow](docs/DOCUMENTARY_WORKFLOW.md) explains the
  schema, saved attempts, evidence limits and reused TRACER event viewer.
- **Inspectable local runs:** [model_ledger.py](scripts/model_ledger.py) records
  model and Files API operations. [serve_video.py](scripts/serve_video.py) adds
  provenance, saved chat/tool transcripts and usage to the upstream viewer.
- **Shared frontend:** [web/](web/README.md) includes the saved TRACER timeline
  with official source playback and a separate protected whole-video upload
  page. The saved timeline makes no model calls; uploaded analyses use the API.

On the complete 218.87-second source, whole-video analysis used one generation,
24,436 reported tokens and 27.25 seconds of generation time. The earlier TRACER
build plus two interactive questions used ten model calls and 99,612 tokens.
**These performed different work and are not a matched cost or accuracy
comparison.** Dollar cost and answer accuracy remain unverified. See the
[whole-video report](docs/ARGON_VIDEO.md) for settings, measurements and limits.

## Run locally

Use Python 3.12 and the tested TRACER revision:

```bash
git clone https://github.com/zanedurante/tracer-harness ../tracer-harness
git -C ../tracer-harness checkout e19c9a2cb937e18c3822153c8ebf364d5471142d
uv sync --no-install-project
uv pip install --python .venv/bin/python -e '../tracer-harness[viewer]' pytest
cp .env.example .env
# Add your Gemini API key to .env, then load it locally:
set -a
source .env
set +a
```

To analyze a new recording in the browser:

```bash
.venv/bin/python scripts/serve_live.py --port 8098
```

Open <http://127.0.0.1:8098/live/>. The app accepts general, fictional or synthetic
video, up to 100 MiB and 10 minutes, and runs one job at a time. These are app
limits. It is a recording-upload workflow, not a continuous camera connection.
See [LIVE_DEMO.md](docs/LIVE_DEMO.md) for persistence and access details.

For one complete-video analysis from the command line, supply a local video and
a new output directory:

```bash
.venv/bin/python scripts/analyze_full_video.py \
  --video /absolute/path/to/scene.mp4 \
  --out data/local/whole-video-01 \
  --media-kind fictional
```

This produces `analysis.md`, `result.json` and `model-calls.jsonl`. It uses static
video processing at 1 FPS with medium thinking; `--processing agentic` requests
the alternative mode. See [ARGON_VIDEO.md](docs/ARGON_VIDEO.md) before changing
settings. Full-file input does not guarantee that every frame is inspected.

For TRACER's interactive timeline and question agent:

```bash
.venv/bin/python scripts/prepare_video.py \
  --video /absolute/path/to/scene.mp4 \
  --out data/local/tracer-run-01 --max-minutes 4

.venv/bin/python scripts/run_video.py \
  --store data/local/tracer-run-01 --model gemini-4-argon

.venv/bin/python scripts/serve_video.py \
  --store data/local/tracer-run-01 --model gemini-4-argon --port 8096
```

Open <http://127.0.0.1:8096/> for live local chat and
<http://127.0.0.1:8096/run-details> for saved records. Preparation defaults to a
maximum of three minutes; `--max-minutes 4` includes the whole 3:39 example.
`--source-url` and `--start-seconds` preserve source provenance when applicable.
Existing run artifacts are never silently overwritten or reused.

To preview the saved frontend without Gemini credentials:

```bash
npm ci
node web/build.mjs
python3 -m http.server 8097 --bind 127.0.0.1 --directory web/dist
```

Open <http://127.0.0.1:8097/>. [Frontend instructions](web/README.md) explain the
Vercel build and safe export boundary. This local static server cannot execute
the hosted upload API; see [HOSTED_JOBS.md](docs/HOSTED_JOBS.md) for that separate
deployment. The public saved TRACER viewer does not expose mutable chat.

Tests make no external model calls:

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python -m pytest ../tracer-harness/tests -q
python3 -m unittest discover -s web/tests -v
node --test live/tests/*.test.mjs
node --test tests/*.mjs web/tests/*.mjs
```

## Data and model behavior

Both paths use `gemini-4-argon` through the Google AI Studio API-key route.
Whole-video analysis uploads the original file once through the Files API.
The documentary route instead passes the public YouTube URL directly; it does
not download, upload or redistribute the recording.
TRACER sends minute clips inline for perception and uses the Files API when the
agent requests a raw minute. Neither configuration uses GCS. Uploads receive
deletion requests; API acceptance is recorded, not treated as proof about all
provider retention. Local artifacts persist until removed.

TRACER's perception and chat prompts remain upstream. The report prompt has a
saved context wrapper identifying fictional edited footage, partial-hour
coverage and missing EHR as unknown. The whole-video prompt is separate and
saved with its result. Model aliases, unknown usage, incomplete output and
cleanup errors are reported rather than hidden.

Keep private patient records out of this demonstration. Keys, media and local
run directories are Git-ignored. The shared frontend contains only a curated
export; raw model traces are not published in that export. Reusable context
caching is not yet implemented. The local viewer is single-user, and its conversation
memory is not restored after a restart.

## Team and next work

Use the [project board](https://github.com/users/Ali-Maq/projects/2/) for status
and the [issues](https://github.com/Ali-Maq/argon-hospital/issues) for acceptance
checks and dependencies:

| Owner | Work |
|---|---|
| Raheel (`raheeldeal`) | Product/source scope and frozen evaluation questions: #1–2 |
| Ujjwal (`22Ujjwal`) | Shared frontend, evidence comparison and live-job states: #3–4, #8 |
| Ali (`Ali-Maq`) | Video execution, evaluation, backend, caching and full-stay integration: #5–7, #9–12 |

The [product plan](docs/PRODUCT_PLAN.md) defines the delivery sequence;
[ISSUES.json](docs/ISSUES.json) maps the plan to assigned GitHub tickets.
[FEATURE_SPEC.md](docs/FEATURE_SPEC.md) records the implemented behavior and
remaining gaps. The [paper feature map](docs/TRACER_PARITY.md) defines full-stay
requirements and the distinction between released code and verified behavior.
The next comparison needs frozen questions and source intervals so both video
paths perform the same work.

The TRACER execution workflow uses a separate checkout under its authors'
Apache-2.0 license. Its pinned viewer template and selected viewer functions are
vendored with [documented provenance](vendor/tracer-viewer/README.md); source
video and upstream prompts are not republished here.
Harbor, Langfuse and SDBench integration are separate future work.
