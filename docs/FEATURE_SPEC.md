# Argon Hospital: video evidence workflow

Status: implementation plan and source audit, 2026-10-25.

## Goal

Let a user ask what happened in a hospital scene and inspect the exact evidence
used to answer. Start with a short fictional or synthetic clip. Clinical outcome
prediction and diagnosis validation require separate data and evaluations.

The initial implementation should reuse TRACER's perception, timeline, tools,
reports, viewer, and evaluation code. Preserve upstream attribution and its
Apache-2.0 license when incorporating code. Do not replace its agent loop merely
to change the model.

## Verified starting point

- Upstream: `zanedurante/tracer-harness`, commit
  `e19c9a2cb937e18c3822153c8ebf364d5471142d`.
- Separate local checkout; no application code is vendored into this repository.
- Python 3.12, Google GenAI SDK 2.33.0, native Gemini backend.
- Nine offline tests passed, with one NumPy warning in a synthetic cohort test.
- Offline demo completed using mock models and fabricated data.
- Live `gemini-4-argon` timeline test: correct synthetic answer, three tool calls,
  three model turns, 20,865 reported tokens, 12.722 seconds. This is a connectivity
  and tool-integration check, not a benchmark result.
- Viewer chat also answered the synthetic timeline question using Argon.
- A separate four-second generated test pattern (50,956 bytes; no patient footage)
  passed Argon video inference through both native inline input and Files API input.
  Inline used 383 total tokens; Files API with a 5 fps hint used 1,644. These are two
  individual test calls with different sampling, not a universal cost ratio.
- The Files API deletion request succeeded and the file was absent from a subsequent
  file listing. Direct readback returned 403 rather than 404. This is an API-level
  cleanup check, not proof about all provider-side retention.
- A full new-scene perception-to-answer run remains untested.

## Current model and API configuration

| Setting | Current behavior |
|---|---|
| Model | `gemini-4-argon` |
| Authentication | Google AI Studio API key |
| Agent interface | Native `google-genai` `models.generate_content` |
| Agent endpoint | `generativelanguage.googleapis.com`, `v1alpha` in upstream |
| Video-tool client | Separate Files API client using SDK defaults |
| Thinking | Not set by TRACER; Google documents Argon's default as `medium` |
| Video mode | No agentic-video mode configured; Google documents default `static` |
| Agent orchestration | TRACER's own tool loop; not Gemini Managed Agents |
| Agent limits | Benchmark: 25 model turns; viewer: 30 model turns. Both use a 25-tool-call budget checked after each returned batch |
| Hosting | Local Flask development server on loopback |

The local launcher selects Argon for the agent and raw-video tool. The current
demo's perception labels and reports were prepared offline; they were not produced
by Argon. A future video run must record the model used by each role explicitly.

## Existing workflow

```text
Local video
  -> one-minute clips
  -> perception model: 15 activity labels + caption per minute
  -> deterministic activity timeline
  -> report model: hourly summary

Activity timeline + reports + optional matching EHR
  -> question-answering agent
     -> context / timeline / report / EHR tools
     -> requested video minute -> video model
  -> answer + timestamp citations + tool activity in viewer
```

Perception, report generation, question answering, and video inspection are four
roles. They can use the same model with separate calls and contexts.

## Features already in TRACER

| Feature | Available behavior |
|---|---|
| Video preparation | Local file split into one-minute H.264 clips, default 540px height |
| Perception | Fifteen movement/contact labels and a caption per minute |
| Timeline | Per-minute action matrix, first occurrences, counts, event search |
| Reports | Hourly summaries with medication context when supplied |
| EHR tools | Medication administrations and flowsheet measurements |
| Viewer | Playback, timeline heatmap, captions, reports, medication/RASS displays |
| Agent chat | Model selection, tool inputs/results, answer, timestamp navigation |
| Evaluation | Multiple-choice tool ablations, option rotation, saved results and comparisons |

The eleven tools are:

- Context: `get_patient_metadata`, `convert_utc_local`.
- Timeline: `get_atomic_actions`, `query_actions`, `find_first_occurrence`,
  `find_moments_of_interest`.
- Reports: `list_hourly_reports`, `get_hourly_report`.
- EHR: `query_medications`, `query_flowsheet`.
- Video: `query_video_minute`.

## Where video goes

| Step | Current API-key path | Duration/sampling |
|---|---|---|
| Preparation | Original and encoded clips remain on local disk | Complete 60-second intervals; trailing partial minute dropped |
| Perception | Clip bytes included inline in a Gemini request | One minute per call; fps not explicitly set by default (upstream assumes 1 fps) |
| Agent video tool | Clip uploaded to Gemini Files API, file URI passed to inference | Requested minute, default 5 fps hint; up to two camera views |
| Cleanup | Requests deletion of uploaded Files API objects after inference | Best effort; deletion failure is not surfaced |

GCS is not used by this API-key configuration. The separate Vertex/ADC path tries
inline media first and may stage a clip in a configured GCS bucket on failure.
Switching to Vertex/GCS is not necessary for the first demonstration.

For example, five minutes from one camera produces five initial perception calls.
There can be additional report, agent, video-tool, and retry calls. Five minutes
does not mean five calls total or a fixed API bill.

## Storage and caching audit

| Data | Actual behavior | Gap |
|---|---|---|
| Local clips and analysis | Files persist; existing names can be reused | No content-hash invalidation or retention policy |
| Files API media | Temporary upload followed by deletion attempt | Polling failures can leave uploaded files; deletion is not verified |
| Repeated video answers | Not persistently cached | Same minute can be uploaded and analyzed again |
| Gemini prefix cache | Benchmark harness attempts explicit system/tool caching | Argon rejects explicit caching; upstream falls back |
| Argon implicit cache | Provider feature, not controlled by the viewer | Cache-hit usage is not surfaced in the UI |
| Viewer conversation | Server process memory | Lost on restart; no durable run record |
| Usage | Perception saves usage; agent totals exclude nested video calls | Viewer and raw-video calls discard usage metadata |
| Sweep resume | Result key excludes model identity | Reusing a run directory across models can reuse old answers |

Google documents automatic Files API deletion after 48 hours. That is a media-file
expiry policy, not proof of immediate deletion or a statement covering all prompt
retention or training policies. We must record actual deletion outcomes ourselves.

## First extension: a scene with no fabricated clinical context

| ID | Requirement | Acceptance check |
|---|---|---|
| V1 | Import a specified local clip or supported public video source into a new store | Save source URL, media hash, duration, chosen interval and fictional/synthetic status |
| V2 | Video-only context | EHR tables, medication events and patient demographics remain empty unless actually supplied; no demo records copied |
| V3 | Reliable source timestamps | Citations map to original media offsets; short clips and trailing partial minutes are retained |
| V4 | Explicit audio handling | State whether audio was used; any transcript has timestamps and is labeled as dialogue evidence |
| V5 | Source-aware cache | Cache identity includes media hash, interval, model, prompt and relevant settings; changed inputs do not reuse stale results |
| V6 | Full call and upload ledger | Record role, requested/served model, interval, bytes, transport, latency, tokens, cached tokens, retries, upload ID and cleanup status |
| V7 | Inspectable run | Persist user question, model/tool I/O, returned evidence and answer; show uncertainty and missing evidence |
| V8 | Bounded evaluation | Freeze 5–10 questions and reference time ranges before running; reuse existing ablations and scoring where applicable |

V2 is essential: upstream `quickstart --video` currently copies and shifts the
fabricated demo EHR onto every supplied video. It must not be used as-is for an
unrelated scene. Upstream also strips audio, so it currently misses spoken clinical
information. Film edits and changing characters violate its continuous bedside
camera assumptions; the first test should use one short, coherent scene.

The action matrix also treats unidentifiable or absent label outputs as zero. A
future evidence view must preserve unknown separately from an observed absence.

## What we can evaluate

Good first targets are visible movement, patient/clinician contact, handling of
equipment, sequence of events, and retrieval of the minute supporting an answer.
Spoken statements can be another evidence source once audio is processed.

A scene alone does not provide reliable lab values, medication identity/dose,
verified diagnosis, future clinical outcomes, or treatment-effect ground truth.
The released harness is primarily retrospective question answering. A prospective
risk predictor would need explicit future targets, temporal holdouts and labeled
outcomes. A TV scene is a fictional demonstration, not real-patient validation.

## Deployment milestone

The existing local viewer works. Before publishing a shared service, add per-user
selected-scene state, authentication, persistent run storage, a production server,
and job limits. Current selected-patient state is global across clients. Credentials
must remain server-side. No public deployment is claimed yet.

Harbor execution and Langfuse tracing are later integrations. They are not present
in this TRACER checkout. SDBench's diagnostic workflow remains a separate evaluation
track; this scene-analysis demonstration does not reproduce its results.

## Sources

- [Pinned TRACER source](https://github.com/zanedurante/tracer-harness/tree/e19c9a2cb937e18c3822153c8ebf364d5471142d).
- [Quickstart video and demo-EHR handling](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/quickstart/__main__.py).
- [Video transport and cleanup](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/video.py).
- [Perception video input](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/video.py).
- [Viewer state and endpoints](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/viewer/app.py).
- [Agent usage accounting](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/agent.py).
- [Argon capabilities](https://ai.google.dev/gemini-api/docs/models/gemini-4-argon).
- [Argon configuration and caching](https://ai.google.dev/gemini-api/docs/generate-content/latest-model).
- [Files API lifecycle](https://ai.google.dev/gemini-api/docs/files).
