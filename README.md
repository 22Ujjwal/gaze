# Argon Hospital

Inspect a long hospital recording, follow separate case stories, and open the
scene behind each model-reported event.

The current [documentary viewer](https://argon-hospital.vercel.app/documentary/)
covers **2 hours 6 minutes of Emergency S4 E1–3**, organized by Gemini Argon into
**12 case stories, 77 events and 21 chapters**. Select a story, filter events,
then click a timestamp to check the original video. Five visible review notes
flag problems in the model's text; the original response is preserved.

[Open the documentary](https://argon-hospital.vercel.app/documentary/) ·
[Upload a demo video](https://argon-hospital.vercel.app/analyze/) ·
[TRACER example](https://argon-hospital.vercel.app/tracer/) ·
[Team board](https://github.com/users/Ali-Maq/projects/2/)

## What is running

| Path | What it does | Where it runs |
|---|---|---|
| Documentary viewer | Replays the saved case stories, chapters, events, review notes and usage alongside the official YouTube player | Public website; browsing makes no model calls |
| New video analysis | Accepts a file and optional question, then returns a fresh whole-video answer with processing steps and usage | Hosted team-access form; this does not create a documentary or TRACER index |
| TRACER example | Replays minute-level activity labels, captions and a report for a 3:39 fictional SNL sketch | Public website; live question-agent tools are available in the local viewer |
| Local tools | Run documentary extraction, whole-file analysis, or TRACER indexing and interactive questions | Python CLI and loopback browser apps |

The documentary uses a complete YouTube reference with Argon's agentic video
processing. We reuse [TRACER's](https://github.com/zanedurante/tracer-harness)
event lanes, filters, list and zoom controls to display the result. The separate
TRACER pipeline builds its own minute index and report before answering questions
with evidence tools.

```text
Public documentary URL
  -> Argon background analysis -> saved JSON, processing steps and usage
  -> structural validation -> review notes -> case stories and source playback

Local video -> TRACER perception -> minute index and report
            -> question agent -> evidence tools -> answer
```

These paths have not been compared on matched questions. The documentary is
edited television, not a continuous patient stay. Model timestamps and case
links have not been checked against every scene, and clinical accuracy is
unmeasured. Full-source input does not establish full-frame inspection. See the
[product contract](docs/FEATURE_SPEC.md),
[documentary run and review](docs/DOCUMENTARY_WORKFLOW.md), and
[paper capability map](docs/TRACER_PARITY.md) for the exact scope.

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
