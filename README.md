# Argon Hospital

Compare two ways of answering questions about a long procedure recording:
**Argon inspects the whole video agentically**, or **TRACER builds a reusable
index and the same Argon answers with evidence tools**. The first scored test
will focus on procedure steps and their order. Show the answers beside the
supporting scenes, human-checked references, latency and usage.

The surgical comparison has not run. It needs a permitted frozen recording and reference
questions. The [benchmark protocol](docs/BENCHMARK_PROTOCOL.md) defines the two
arms, evidence access, scoring and full-pipeline accounting. This is a new test
of the released approach, not a reproduction of TRACER's clinical study.
A [live synthetic check](docs/BENCHMARK_SMOKE.md) verified both execution paths
and caught a report-boundary bug that is now covered by regression tests.

[Study protocol](docs/BENCHMARK_PROTOCOL.md) ·
[Exploratory documentary](https://argon-hospital.vercel.app/documentary/) ·
[Upload a demo video](https://argon-hospital.vercel.app/analyze/) ·
[Team board](https://github.com/users/Ali-Maq/projects/2/)

## What is running

| Path | What it does | Where it runs |
|---|---|---|
| Documentary viewer | Replays 12 model-linked case stories, 77 events and 21 chapters from a 2-hour-6-minute Emergency compilation, with five review notes and source playback | Public saved-result page; exploratory, not benchmark references |
| New video analysis | Accepts a file and optional question, then returns a fresh whole-video answer, processing steps and usage | Hosted team-access form; does not create a documentary or TRACER index |
| TRACER example | Replays minute activity labels, captions and a report for a 3:39 fictional SNL sketch | [Public saved result](https://argon-hospital.vercel.app/tracer/); live question-agent tools run locally |
| Local tools | Prepare/index video, ask TRACER questions, or run direct Argon analysis | Python CLI and loopback browser apps |
| Matched runner | Freeze source/store/reference hashes, run both question-answering arms, then score with released TRACER functions | [Local CLI protocol](docs/BENCHMARK_PROTOCOL.md); surgical study not run |

We reuse [TRACER's released pipeline](https://github.com/zanedurante/tracer-harness)
and its viewer components. The matched runner adapts only the two report
handlers to preserve exact source coverage at partial-minute boundaries; their
declarations and saved report bodies remain intact. Earlier demos performed different work, so their
usage totals cannot establish a quality or cost advantage. Full-source input
does not prove every frame was inspected. The documentary is edited television;
its scene links and clinical claims are not verified patient records.

The [product contract](docs/FEATURE_SPEC.md) describes the three-tab interface;
[the inspection plan](docs/VIDEO_INSPECTION_PLAN.md) walks through actual prompts
and proposes a separate hierarchical Argon arm with source frames and crops.
The [documentary run notes](docs/DOCUMENTARY_WORKFLOW.md) preserve the exploratory
result, and [TRACER_PARITY.md](docs/TRACER_PARITY.md) maps the paper to released
code and remaining gaps.

## Run locally

Commands below run from this repository's root. Use Python 3.12, `uv`, and a
[Node version supported by the UI tests](live/package.json).

```bash
git clone https://github.com/zanedurante/tracer-harness ../tracer-harness
git -C ../tracer-harness checkout e19c9a2cb937e18c3822153c8ebf364d5471142d
uv sync --no-install-project
uv pip install --python .venv/bin/python -e '../tracer-harness[viewer]' pytest
npm ci
npm --prefix live ci
```

Preview the saved website without model credentials:

```bash
node web/build.mjs
python3 -m http.server 8097 --bind 127.0.0.1 --directory web/dist
```

Open <http://127.0.0.1:8097/documentary/>. The static server cannot run the hosted
upload API. [Deployment instructions](docs/DEPLOYMENT.md) cover Vercel and team
previews.

For new model runs, configure the key locally:

```bash
cp -n .env.example .env
# Add your Gemini API key to .env, then load it:
set -a
source .env
set +a
```

Start the local recording-upload app:

```bash
.venv/bin/python scripts/serve_live.py --port 8098
```

Open <http://127.0.0.1:8098/live/>. It accepts files up to **100 MiB and 10 minutes**
and processes one job at a time. The [local app guide](docs/LIVE_DEMO.md) covers
job persistence. The separate [hosted service](docs/HOSTED_JOBS.md) permits
100 MiB and three hours, but that is an enforced limit, not verified multi-hour
upload capacity. The long documentary was analyzed through the CLI's YouTube
route. Neither upload app is a continuous camera stream.

To build a local TRACER index and use its question agent:

```bash
.venv/bin/python scripts/prepare_video.py \
  --video /absolute/path/to/scene.mp4 \
  --out data/local/tracer-run-01 --max-minutes 4
.venv/bin/python scripts/run_video.py \
  --store data/local/tracer-run-01 --model gemini-4-argon
.venv/bin/python scripts/serve_video.py \
  --store data/local/tracer-run-01 --model gemini-4-argon --port 8096
```

Open <http://127.0.0.1:8096/>; saved calls and usage are under `/run-details`.
Preparation defaults to three minutes; the example selects up to four. Use a
fresh output directory. For the other CLI paths, follow the
[documentary commands](docs/DOCUMENTARY_WORKFLOW.md#running-and-publishing) or
[whole-file guide](docs/ARGON_VIDEO.md).

## Test

These checks use fixtures and mocks, without external model calls:

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python -m pytest ../tracer-harness/tests -q
.venv/bin/python -m unittest discover -s web/tests -v
node --test live/tests/*.test.mjs
node --test tests/*.mjs web/tests/*.mjs
```

## Data and operations

The model is `gemini-4-argon` through the Google AI Studio API. Documentary runs
pass a public YouTube URL; file-based runs use Gemini Files, and hosted uploads
first pass through private Vercel Blob. TRACER also sends minute clips inline.
No GCS bucket is used in these paths.

Keys, source media and local runs stay outside Git. The public build publishes
an explicit asset list, including reviewed exports, but no raw private traces
or downloaded video. Keep private patient records out of this demo. The shared
access code is a spending boundary, not institutional patient-data access.

Usage records are provider counters, not verified dollar costs. Cleanup records
show accepted deletion requests, not independently verified retention. Hosted
cleanup requires polling or explicit cancellation; unattended cleanup and
reusable source caching remain open. [Hosted lifecycle details](docs/HOSTED_JOBS.md)
and [deployment verification](docs/VERIFICATION_2026-10-25.md) record the limits.

## Team

| Owner | Responsibility |
|---|---|
| Raheel (`raheeldeal`) | Source scope and reference questions: [#1](https://github.com/Ali-Maq/argon-hospital/issues/1), [#2](https://github.com/Ali-Maq/argon-hospital/issues/2) |
| Ujjwal (`22Ujjwal`) | Frontend, evidence comparison and job states: [#3](https://github.com/Ali-Maq/argon-hospital/issues/3), [#4](https://github.com/Ali-Maq/argon-hospital/issues/4), [#8](https://github.com/Ali-Maq/argon-hospital/issues/8) |
| Ali (`Ali-Maq`) | Video execution, evaluation, backend and data integration: #5–7, #9–12 |

Use the [board](https://github.com/users/Ali-Maq/projects/2/) for current status,
[assigned issues](docs/ISSUES.json) for ownership, and
[deployment guide](docs/DEPLOYMENT.md#make-a-change) for the PR workflow.
The next experiment needs frozen questions and checked source intervals so both
video paths perform the same work.

TRACER is pinned to the revision above and used under Apache-2.0. Vendored viewer
code has [source provenance and license records](vendor/tracer-viewer/README.md).
