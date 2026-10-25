# Argon Hospital: video evidence workflow

Status: local TRACER workflow, whole-video Argon CLI, local recording-upload app,
saved public TRACER timeline and gated hosted whole-video jobs implemented,
October 25, 2026. Full-stay data integration, new-upload TRACER indexing and
matched accuracy evaluation remain open work. Hosted lifecycle limits remain;
see [the deployed verification](VERIFICATION_2026-10-25.md).

## Goal and boundaries

Deliver the released TRACER workflow as an inspectable application: aligned
camera views and optional clinical records; minute-level actions and captions;
hourly reports; eleven evidence tools; a question-answering agent; and the
paper's evaluation and cohort-analysis workflows. Every answer should be
traceable to the evidence actually returned by tools.

[TRACER_PARITY.md](TRACER_PARITY.md) is the complete source-backed capability
map. It includes data contracts, evaluation requirements and upstream behavior
that needs to stay visible. A capability available upstream is not automatically
integrated or validated here. Original clinical study data are unavailable.

Add a complete-video Argon comparison using the same source and questions. This
is an extension, not a replacement for the paper's structured workflow.
The [product plan](PRODUCT_PLAN.md) defines team ownership and milestones; the
[project board](https://github.com/users/Ali-Maq/projects/2/) tracks delivery.

The supplied example is a fictional SNL sketch with cuts and different
characters. TRACER was designed for continuous bedside footage, so its activity
labels have not been validated for this source. No patient chart, diagnosis
reference or clinical outcome target is attached. The demonstration does not
reproduce SDBench or MAI-DxO.

## Implemented paths

```text
Original audiovisual file
  |
  +-> Whole-video CLI / local upload job
  |     -> Files upload -> token preflight -> one Argon generation
  |     -> timestamped scene analysis + source/configuration/call records
  |     -> deletion request
  |
  +-> Hosted upload job
  |     -> private Blob -> Files upload -> token preflight
  |     -> background Argon Interaction -> provider steps + answer + usage
  |     -> cleanup requests; private result persists
  |
  +-> TRACER adapter
        -> minute clips, including audio and trailing partial minute
        -> Argon perception -> activity timeline -> contextualized report
        -> question agent -> timeline/report/EHR/video tools -> answer
        -> local live viewer + saved tool/model records

Curated saved outputs -> public summary + reused TRACER timeline

Public documentary URL -> same agentic runner -> validated case/event JSON
                      -> reviewed export -> TRACER event lanes/list and source playback
```

The saved frontend uses the official source embed and curated JSON exports.
Those pages make no model calls. The separate `/analyze/` route runs protected
hosted jobs; its private results are accessible only to the owning session.
The existing TRACER Flask viewer remains a local, single-user service. Hosting
the saved timeline does not host that process or its mutable question agent.

## Model and transport

| Setting | Whole-video CLI | TRACER adapter |
|---|---|---|
| Model | `gemini-4-argon` | Same model for perception, reports, chat and raw-video inspection |
| Client | Native Google GenAI SDK, API key, `v1beta` | Native SDK, API key, `v1alpha`; video-tool client uses SDK defaults |
| Video input | Complete original file via Files API | Minute clips inline for perception; requested raw minute via Files API |
| Audio | Original audio retained | Audio retained in encoded clips |
| Processing | Static 1 FPS default; optional agentic mode | No agentic mode configured; perception leaves FPS unset |
| Thinking | Explicit medium default | Upstream/provider default |
| Output setting | 8,192 by default; not a total thought/tool-use budget | Upstream/provider settings |
| Call behavior | One generation; automatic continuation and HTTP retries disabled | Upstream tool loop and retry behavior retained |
| GCS | Not used | Not used in this API-key path |

Google documents a 1,048,576-token unified input/thinking/output window for Argon.
That capacity does not imply that every frame is inspected. The complete
capability review, source links, CLI settings and token-preflight limitations are
in [ARGON_VIDEO.md](ARGON_VIDEO.md).

The whole-video adapter requests deletion after success or failure and records
cleanup problems. TRACER's video tool also requests deletion, but upstream
polling failures can leave uploads behind. API delete acceptance is not an
independent retention guarantee. Local media and traces persist until removed.

## What the repository adds

| Component | Behavior |
|---|---|
| `prepare_video.py` | Source manifest, hashes and exact offsets; empty EHR; preserved audio and partial minutes |
| `run_video.py` | Reuses upstream perception/timeline/report code; validates labels and saves revisions/prompts |
| `analyze_full_video.py` | Complete-file baseline with token preflight, explicit settings, one generation and cleanup records |
| `agentic_video.py` | Background Interactions adapter with saved processing steps, usage and cleanup outcomes |
| `documentary_analysis.py` | Direct-URL documentary index, bounded evidence schema and separately reviewed public export |
| `api/` + `hosted_storage.py` | Session-scoped uploads and private jobs, one team job at a time, fail-closed recovery |
| `serve_live.py` + `live/` | Local validated uploads, persistent job states, optional questions, source playback and saved results |
| `model_ledger.py` | Sanitized request/response records, served model, usage, latency and Files API operations |
| `serve_video.py` | Upstream local viewer plus source banner, durable chat/tool transcripts and run-detail pages |
| `web/` | Saved TRACER timeline, protected hosted upload form, source-relative evidence navigation and full feature catalog |

The TRACER perception and question-agent prompts are unchanged. Its report
prompt has a documented wrapper identifying edited fictional footage and partial
coverage, and treating missing EHR as unknown. The upstream assertion that no
medications were administered is not supported by an empty table. The final
prompt is saved with each run. Whole-video analysis uses a separate saved prompt.

Upstream remains pinned to
`e19c9a2cb937e18c3822153c8ebf364d5471142d`; the tested runtime uses Python 3.12 and
Google GenAI SDK 2.33.0. Its eleven tools cover patient metadata and timezone,
activity queries and first occurrences, reports, medication/flowsheet queries,
and requested video minutes. No replacement agent framework is introduced.

## New recording workflow

The local browser app accepts a general, fictional or synthetic video and an
optional question. It validates the source before enqueueing one complete-file
Argon run. The job stores the exact prompt, source hash, model settings, answer,
usage and cleanup outcome. Real phase callbacks drive the UI. Reloading a job
never triggers another model request; interrupted jobs are not automatically
repeated. Bounds are 100 MiB, 10 minutes, one running job and two queued.

This path does not construct TRACER's clinical timeline or use its question
agent. A complete-stay importer and its viewer integration are tracked in
[#10](https://github.com/Ali-Maq/argon-hospital/issues/10). The separate hosted
path accepts up to 100 MiB and three hours, but only six-second synthetic and
218.87-second fictional inputs have been verified on production. These limits
are bounds, not demonstrated capacity. Its code and remaining lifecycle work
contribute to [#7](https://github.com/Ali-Maq/argon-hospital/issues/7) and
[#8](https://github.com/Ali-Maq/argon-hospital/issues/8); those tickets remain open.
See [HOSTED_JOBS.md](HOSTED_JOBS.md) for exact isolation and recovery behavior.

## Evidence from completed runs

| Run | Work performed | Measured usage |
|---|---|---|
| TRACER + Argon | Four audio-preserving clips, one report, two interactive questions including raw-video inspection | Ten model calls; 99,612 reported tokens; no model-call errors |
| Whole-video Argon | One broad timestamped scene analysis of the original 218.87-second, 14,419,308-byte file | One generation; 24,436 reported tokens; 27.25 seconds generation time; `STOP` |
| Hosted agentic Argon | Complete 218.87-second fictional recording uploaded through the Vercel browser form | Four returned processing calls/results; 31,763 reported tokens; all three cleanup requests accepted |

These are successful functionality checks, not a matched comparison. The
whole-video run did different work from building a TRACER index and answering
two questions. It cannot establish a cost or quality advantage. Reference
annotations, answer accuracy and dollar cost have not been established. The
whole-video output and all recorded limitations are described in
[ARGON_VIDEO.md](ARGON_VIDEO.md).

Offline tests cover media preparation, model/file logging, build validation,
saved chat streams, uploads and job persistence, whole-file requests, failure cleanup, incomplete responses
and the public fixture/build boundary. Upstream tests are run separately. Tests
verify behavior; they do not measure clinical or scene-understanding accuracy.

## Requirements and remaining gaps

| Requirement | Current state | Next work |
|---|---|---|
| Source provenance | Hashes, exact interval/duration and fictional/synthetic type saved | Source publication policy: [#1](https://github.com/Ali-Maq/argon-hospital/issues/1) |
| Video-only context | EHR tables and demographics remain empty; no demo chart copied | Keep missing evidence distinct from a negative finding |
| Whole-video input | Complete audiovisual file supplied without trimming or transcoding | Matched questions and configuration: [#5](https://github.com/Ali-Maq/argon-hospital/issues/5), [#6](https://github.com/Ali-Maq/argon-hospital/issues/6) |
| Source timestamps | Exact offsets retained; partial minute included | Human-check citations and timestamp scoring: [#2](https://github.com/Ali-Maq/argon-hospital/issues/2) |
| Audio | Preserved in both paths | No independent transcript or dialogue-accuracy evaluation |
| Inspectable evidence | Full local records; curated static evidence view | Side-by-side answers/references: [#4](https://github.com/Ali-Maq/argon-hospital/issues/4) |
| Usage | Provider counters, latency, model identity and file operations recorded | Matched totals, pricing provenance and failure accounting: #6 |
| Reuse and cleanup | Fresh run directories; stale artifacts rejected; deletion outcomes recorded | Source-aware caching, cleanup retries and verification: [#9](https://github.com/Ali-Maq/argon-hospital/issues/9) |
| Shared frontend | [Vercel workspace](https://argon-hospital.vercel.app) includes saved timeline and protected analysis; browser flows verified | Teammate review and broader evidence UI: [#3](https://github.com/Ali-Maq/argon-hospital/issues/3), [#4](https://github.com/Ali-Maq/argon-hospital/issues/4); [deployment guide](DEPLOYMENT.md) |
| New hosted jobs | Verified direct private upload, background analysis, result retrieval and cleanup requests | Scheduled orphan cleanup, multi-hour validation and stronger access controls: [#7](https://github.com/Ali-Maq/argon-hospital/issues/7); broader upload experience: [#8](https://github.com/Ali-Maq/argon-hospital/issues/8) |

Raheel owns product scope and evaluation references (#1–2), Ujjwal owns the
frontend (#3–4, #8), and Ali owns video execution, comparison, jobs and caching
(#5–7, #9). [ISSUES.json](ISSUES.json) maps these to assigned GitHub issues.

The TRACER binary timeline still maps unknown labels to zero; raw perception
records preserve the original output. Its displayed dates are synthetic index
coordinates, and a final minute slot may represent less than 60 seconds. The
local viewer uses global selected-scene state and loses in-memory conversation
history on restart, although saved transcripts remain inspectable.

No reusable media/result cache exists yet. Repeated video questions may upload
the same clip again. Argon explicit context caching is unsupported; implicit
cache counters remain unknown when absent from the response. Cached/thinking
counters are subsets, not extra tokens to add to totals. SDK operation logs do
not reveal hidden network retries in the upstream path or establish invoice
cost. A served model alias is not an immutable snapshot guarantee.

## Comparison contract

Freeze 5–10 questions, reference answers, evidence intervals and scoring rules
before running the comparison. Include visible events, ordering, intelligible
dialogue and unanswerable questions. Keep references out of inference inputs.
Use the same source interval, audio policy and question wording for both paths;
save each prompt, model/configuration and code revision.

Score answer correctness, evidence support and timestamp accuracy separately.
Report failures and per-question results. Include TRACER preprocessing in the
first-question total, then report additional-question work separately. Publish
dollar estimates only with dated pricing sources and label them estimates.
This pilot cannot support general or clinical superiority claims.

## Source references

- [Pinned TRACER code](https://github.com/zanedurante/tracer-harness/tree/e19c9a2cb937e18c3822153c8ebf364d5471142d).
- [Upstream quickstart and demo-EHR handling](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/quickstart/__main__.py).
- [Video transport and cleanup](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/video.py).
- [Viewer state and endpoints](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/viewer/app.py).
- [Argon capabilities](https://ai.google.dev/gemini-api/docs/models/gemini-4-argon), [video processing](https://ai.google.dev/gemini-api/docs/generate-content/video-understanding), and [Files lifecycle](https://ai.google.dev/gemini-api/docs/files).

Harbor, Langfuse and SDBench are separate future integrations, not components of
this video implementation.

## Delivery gates for the full paper scope

| Gate | Required evidence | Owner / issue |
|---|---|---|
| Complete-stay input | Synthetic two-camera stay, aligned optional EHR, explicit missing intervals, provenance and timezone checks | Ali / [#10](https://github.com/Ali-Maq/argon-hospital/issues/10) |
| Paper workflow in the UI | Minute actions and captions, hourly report navigation, all eleven tools, actual tool trace and source playback | Ujjwal / [#4](https://github.com/Ali-Maq/argon-hospital/issues/4), [#8](https://github.com/Ali-Maq/argon-hospital/issues/8) |
| Reproducible evaluation | Released perception, MCQ, ablation, baseline and cohort commands exposed with synthetic fixtures; no claim of original clinical replication | Ali / [#11](https://github.com/Ali-Maq/argon-hospital/issues/11) |
| Incremental recordings | Closed minute windows, late/duplicate input policy, partial-hour reports, restart recovery and a strict evidence cutoff | Ali / [#12](https://github.com/Ali-Maq/argon-hospital/issues/12) |

Argon currently does not support Google's Live API. Incremental ingestion would
send completed recording segments through ordinary generation calls. Actual
camera streaming is a separate interface and model decision. Large context,
agentic video, implicit caching and tool support are described with their
limits in [ARGON_VIDEO.md](ARGON_VIDEO.md); none establishes clinical accuracy.
