# Argon Hospital

Ask questions about a hospital video and inspect the evidence behind the answer.
This hackathon prototype uses Gemini Argon through
[TRACER](https://github.com/zanedurante/tracer-harness), with a small adapter for
fictional video scenes and inspectable API records.

```text
Local video, with audio
  -> minute clips + source manifest
  -> Argon perception: activity labels and captions
  -> TRACER activity timeline + Argon report
  -> TRACER question agent
       -> timeline and report tools
       -> requested video minute -> Argon video tool
  -> cited answer, tool results and API usage in the viewer
```

The first supplied video is [MAHAspital – SNL](https://www.youtube.com/watch?v=FUBVuvstPCs).
It is an edited comedy sketch, not a real patient case. No fabricated patient
chart is attached. This is a scene-analysis demonstration, not a clinical
accuracy benchmark, diagnosis predictor, or reproduction of SDBench/MAI-DxO.

## Tested locally

The supplied 218.87-second video completed preprocessing and two viewer questions
with `gemini-4-argon`: ten model calls, 99,612 reported tokens, and no model-call
errors. One question inspected the raw video through the Files API. There are
37 passing adapter tests and nine passing upstream tests. These checks establish
that the workflow runs; they do not establish answer accuracy or clinical value.

## What this repository adds

- [Prepare video](scripts/prepare_video.py): retain audio and the last partial
  minute; create empty EHR tables; record source hashes and exact offsets.
- [Run analysis](scripts/run_video.py): reuse upstream perception, timeline and
  report code; validate all activity labels; record source/prompt revisions.
- [Record calls](scripts/model_ledger.py): save model request/response text,
  served model, tokens and latency; hash media instead of logging its bytes;
  record Files API upload/delete outcomes without changing retry behavior.
- [Serve the viewer](scripts/serve_video.py): reuse the upstream viewer, add
  source context, persist chat/tool transcripts, and expose local run details.

The perception prompt and viewer agent/tools remain upstream implementations.
The report prompt has a documented context wrapper: this is edited fictional
footage, coverage is a partial hour, and missing EHR means **unknown**, not
“no medications were administered.” The full prompt is saved with each run.

## Run locally

Use Python 3.12 and a sibling TRACER checkout at the tested revision:

```bash
git clone https://github.com/zanedurante/tracer-harness ../tracer-harness
git -C ../tracer-harness checkout e19c9a2cb937e18c3822153c8ebf364d5471142d
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '../tracer-harness[viewer]' 'google-genai==2.33.0' pytest
cp .env.example .env
# Add your Gemini API key to .env, then load it locally:
set -a
source .env
set +a
```

Supply a local fictional/synthetic video. Downloaded media is not distributed
with this repository. Run these commands from the repository root:

```bash
.venv/bin/python scripts/prepare_video.py \
  --video /absolute/path/to/scene.mp4 \
  --out data/local/scene-run-01 \
  --max-minutes 4

.venv/bin/python scripts/run_video.py \
  --store data/local/scene-run-01 --model gemini-4-argon

.venv/bin/python scripts/serve_video.py \
  --store data/local/scene-run-01 --model gemini-4-argon --port 8096
```

Open <http://127.0.0.1:8096/> for playback and chat, and
<http://127.0.0.1:8096/run-details> for provenance and full call records.
Add `--source-url` and `--start-seconds` to preparation when applicable.
Preparation defaults to at most three minutes; `--max-minutes 4` includes the
whole 3:39 example. Existing run outputs are never overwritten or silently reused.

Tests make no external model calls:

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python -m pytest ../tracer-harness/tests -q
```

## Data and model behavior

All four roles use `gemini-4-argon` when selected as above, through the Google
AI Studio API-key route. Generation/thinking settings follow upstream/provider
defaults. This is TRACER's tool loop, not Gemini Managed Agents or agentic video.

Perception sends each clip inline. A chat request to inspect a minute uploads
that clip to the Gemini Files API, then requests deletion. This configuration
does not use GCS. Delete acceptance is logged; it is not proof about all
provider retention. Repeated video questions may re-upload the same clip.
Local originals, clips and results persist until you remove them.

No dollar cost is inferred from tokens. Missing provider usage counters remain
unknown. Logs capture SDK operations, not hidden HTTP retries. Full text appears
in local traces; do not use this demonstration with private patient records.
Keys, local media and run artifacts are ignored by Git.

## Limits and next work

TRACER was designed for a continuous bedside view. Film cuts and different
characters violate that assumption. Its binary activity timeline treats unknown
labels as zero; original perception responses retain them. The viewer's dates
are synthetic indexing coordinates, and four minute slots do not mean four full
minutes were observed. Audio is preserved; no separate transcript is generated.

The server is local and single-user. Shared deployment needs authentication,
per-user state, a production server and job limits. Saved transcripts are
inspectable, but upstream conversation memory is lost when the server restarts.
Human-labeled questions and fixed reference timestamps are still needed for an
accuracy evaluation.

See the [feature specification](docs/FEATURE_SPEC.md) for requirements, source
links, and remaining gaps. Harbor, Langfuse and SDBench integration are separate
future work; they are not implemented in this video adapter.

TRACER remains in its own checkout under its authors' Apache-2.0 license. This
repository does not vendor its implementation, prompts, or the source video.
