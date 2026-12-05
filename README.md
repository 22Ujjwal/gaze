# Argon Hospital

**[▶ Watch the demo video (Loom)](https://www.loom.com/share/40faa934fe0149598790979f79cbf1ac)**

Follow a case through an original recording, inspect its source evidence, and
compare three ways of answering the same questions: direct Argon, Argon with
TRACER, and TRACER with a second pass over clips, frames and pixel crops.

[Open the site](https://argon-hospital.vercel.app/) ·
[Actual comparison](https://argon-hospital.vercel.app/benchmark/) ·
[Product contract](docs/FEATURE_SPEC.md) · [Protocol](docs/BENCHMARK_PROTOCOL.md)

## What the product does

```text
Original documentary / surgery → whole-source event timeline
  → selected case clips → dense video observations
    → independently inspected source frames → optional actual pixel crop
      → saved evidence tool in the released TRACER question loop
```

The overview contains the Emergency documentary and JOMI gastrectomy recording.
The first real comparison uses three visible-event questions on 411 seconds of
jockey-case footage. Its AI-assisted source references were frozen before
answering; they are not clinician labels. The paper's published results are
shown separately because its private ICU video/EHR, questions and models differ.
A correct answer on this small pilot does not establish clinical superiority.

We reuse the pinned [TRACER pipeline](https://github.com/zanedurante/tracer-harness),
its question loop and deterministic scorer, plus its timeline renderer. Our
changes are source-context/report coverage adapters and one read-only tool for
frozen recursive evidence. Exact prompts, source clocks, frames, tool I/O and
usage remain inspectable. The original incomplete parsing attempt is preserved;
any deterministic format recovery is recorded rather than silently rewriting it.

| Surface | Available workflow |
|---|---|
| Overview / case evidence | Original playback, selectable video excerpts, frame/crop gallery, and expandable findings |
| Benchmark | Three approach results, per-question answers, frozen references, actual TRACER activity index and separate preparation/answer usage |
| Live demo | Saved whole-video → clips → frames/crops jobs, with two model requests in flight and owner-only media playback |
| Local CLI | Whole-video indexing, parallel clip inspection, real-frame/GIF extraction and matched three-approach evaluation |

The documentary is edited television; source time is not clinical elapsed time.
The surgical recording mixes illustrations, narration and real operative footage.
Neither supplies an EHR or establishes validated 3D anatomy. Full-source input
does not prove every frame was inspected.

[Inspection implementation](docs/VIDEO_INSPECTION_PLAN.md) explains prompts and
bounds. [TRACER parity](docs/TRACER_PARITY.md) maps the paper to the released code.
Earlier [synthetic checks](docs/BENCHMARK_SMOKE.md) remain as execution history,
not the public benchmark's headline result.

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

Open <http://127.0.0.1:8097/>. The static server cannot run the hosted
upload API. [Deployment instructions](docs/DEPLOYMENT.md) cover Vercel and team
previews.

The public Library and TRACER pages can also play a recording from your device:
choose an episode, then **Open your recording**. No file is uploaded. An exact
SHA-256 match enables playback immediately. A different copy requires an explicit
choice and stays labeled **alignment unverified**; the saved analysis and its
source hash are never changed. Reloading or switching episodes clears playback.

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
job persistence. The separate [hosted service](docs/HOSTED_JOBS.md) accepts sources
up to 2 GiB and three hours. Sources above 100 MiB require the local media worker;
the website shows its saved clips, frames and crops as they finish. These are
resource limits, not a guarantee that every recording succeeds. The documentary
was analyzed through the CLI's YouTube route. Neither app is a continuous camera stream.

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

Keys, full source recordings and local runs stay outside Git. The public build
publishes an explicit list of reviewed exports, playable source excerpts, frames
and crops. It excludes private traces and original downloaded recordings. Keep private patient records out of this demo. The shared
access code is a spending boundary, not institutional patient-data access.

Usage records are provider counters, not verified dollar costs. Cleanup records
show accepted deletion requests, not independently verified retention. Hosted
orchestration and provider cleanup advance through polling. Closing the page
pauses new work; reopening resumes saved progress. Source and derived media stay
private until explicit deletion. An unattended worker and reusable source cache
remain open. [Hosted lifecycle details](docs/HOSTED_JOBS.md)
and [real-video verification](docs/VERIFICATION_CASES_2026-10-25.md) record the limits.

## Team

| Owner | Responsibility |
|---|---|
| Raheel (`raheeldeal`) | Source scope and reference questions: [#1](https://github.com/Ali-Maq/argon-hospital/issues/1), [#2](https://github.com/Ali-Maq/argon-hospital/issues/2) |
| Ujjwal (`22Ujjwal`) | Frontend, evidence comparison and job states: [#3](https://github.com/Ali-Maq/argon-hospital/issues/3), [#4](https://github.com/Ali-Maq/argon-hospital/issues/4), [#8](https://github.com/Ali-Maq/argon-hospital/issues/8) |
| Ali (`Ali-Maq`) | Video execution, evaluation, backend and data integration: #5–7, #9–12 |

Use the [board](https://github.com/users/Ali-Maq/projects/2/) for current status,
[assigned issues](docs/ISSUES.json) for ownership, and
[deployment guide](docs/DEPLOYMENT.md#make-a-change) for the PR workflow.
The next study needs independent human references across more cases and procedure
stages; the current three-question pilot is exploratory.

TRACER is pinned to the revision above and used under Apache-2.0. Vendored viewer
code has [source provenance and license records](vendor/tracer-viewer/README.md).
