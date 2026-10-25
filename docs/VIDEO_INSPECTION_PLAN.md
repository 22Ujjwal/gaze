# Video inspection: prompts, evidence and the next arm

We want to answer a question about a long recording and let a reviewer inspect
why the answer is supported. The first surgical study concerns procedure steps
and sequence. It does not measure treatment quality or staffing efficiency.

The existing A/B benchmark is defined in [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md).
This document explains its actual prompts and proposes **C: hierarchical Argon**.
C is not integrated into the benchmark or hosted application. New prompts and
selection policies below are proposals, not descriptions of a completed run.

## What has been demonstrated

Both A/B paths answered the same six-second synthetic color-sequence question.
The first run found a report-discovery bug; a fresh run verified the corrected
adapter. Original answers, traces and scores were preserved.

| Paired attempt | Direct Argon tokens | TRACER answering tokens |
|---|---:|---:|
| Original, report-listing bug present | 1,995 | 21,859 |
| Corrected report adapter | 2,525 | 21,184 |

TRACER indexing used another 4,233 tokens once, reused by both attempts. These
are provider counters, not dollar charges. Both arms chose the correct option;
this trivial fixture verifies execution, not a winner or clinical performance.
[The verification report](BENCHMARK_SMOKE.md) contains the source, timings,
actual tool sequence and remaining limits. The surgical comparison is unrun.

## What TRACER adds beyond the model

Argon supplies the visual/language reasoning. TRACER supplies a reusable memory
of the recording, retrieval functions and the loop that connects a question to
those functions. It does not supply a second source of clinical truth.

```text
A: complete recording + question
   → Argon chooses its internal video inspections → answer

B: recording → minute clips → Argon labels/captions → activity index
                                                 → Argon hourly reports
   question → Argon requests a tool → Python returns stored evidence
                                  ↘ selected minute → Argon inspection
            ← repeat with tool result ← answer

Reference answers stay outside both paths → deterministic scoring afterward
```

Most B tools are ordinary functions over saved data. Only the raw-video tool
adds another model call. Every model call in this pilot uses `gemini-4-argon`; the
roles describe different inputs and responsibilities, not different trained
models. Indexing can be reused for later questions, but its errors can also be
reused. That tradeoff is what the comparison should measure.

## Exact current message flow

The code links identify message construction, rather than a rewritten account
of what we wish the model had received. Each run also saves its actual prompt.

| Step | What is sent or computed | Code |
|---|---|---|
| Shared question | Source kind/duration, synthetic-clock mapping, no EHR/second camera, request for source citations, question and options | [question_prompt](../scripts/benchmark_video.py#L205) |
| A request | Whole video plus that text; background Interactions, agentic processing, medium resolution/thinking, 8,192 output-token cap. No application system prompt | [interaction_request](../scripts/agentic_video.py#L72), [run_agentic](../scripts/benchmark_video.py#L217) |
| B preparation | FFmpeg cuts up-to-60-second clips, default 540px height, retains audio and the final partial minute; saves hashes and original offsets | [prepare_video](../scripts/prepare_video.py#L121) |
| B perception | Each clip plus unchanged ICU prompt → fifteen labels and a short caption | [build loop](../scripts/run_video.py#L191), [upstream perception prompt][perception] |
| B timeline | Python converts labels into a minute activity index; no model call. Upstream binary packing maps unknown labels to zero | [timeline build](../scripts/run_video.py#L208) |
| B reporting | Minute outputs plus six-section report template and our source/coverage/no-EHR wrapper → Argon report | [report_context](../scripts/run_video.py#L45), [report call](../scripts/run_video.py#L214) |
| B question loop | Shared question plus upstream ICU system prompt, metadata and tool declarations. Model function requests become Python calls; returned results enter the next model turn | [run_tracer](../scripts/benchmark_video.py#L225), [system prompt][system], [upstream loop][loop] |
| B minute inspection | Requested minute plus a 5-FPS hint, ICU video preamble and the question agent's custom inspection question | [upstream video tool][video-tool] |
| Score | Separate answer-key hash check, deterministic answer extraction and released scorer; no LLM judge | [score](../scripts/benchmark_video.py#L304) |

Short excerpts from the actual prompts:

- Shared question: **“Cite supporting source-relative intervals in HH:MM:SS.”**
- TRACER system: **“Investigate with your tools BEFORE deciding; base your answer on what the tools actually return, not on priors.”**
- Perception: **“whether the corresponding patient action or patient–clinician interaction is present”**
- Video tool: **“list ONLY movements you can actually see”**
- Answer contract: **`Answer: <LETTER>`**, with one choice required even if uncertain.

The perception prompt assumes a fixed corner ICU camera and sixty sampled
frames. Our adapter leaves perception FPS unset, so that wording is not a
measurement of the frames supplied. Its fifteen labels describe patient
activity/interactions, not surgery phases or staff headcount. The system and
video prompts also retain ICU assumptions. Procedure footage is therefore a
transfer test with known mismatches. Rewriting those prompts would change B.

Our declared B adaptations are the report source-context wrapper and two
[report handlers](../scripts/tracer_report_tools.py#L61) that use exact source
bounds. The handler names/declarations and saved report body remain unchanged.
The original pinned TRACER checkout is not edited.

The [documentary prompt](../scripts/documentary_analysis.py#L82) is another
workflow: it asks for a chronological index of case stories and events. It does
not automatically become either a benchmark reference or the new C prompt.

## A JSON schema checks format, not truth

A valid event can have an in-range timestamp, unique ID and allowed category
while describing something that never happened. Our
[documentary validator](../scripts/documentary_analysis.py#L119) checks those
structural properties; it does not watch the footage or verify the claim.
Similarly, a correctly formatted MCQ answer may be wrong, and a correct letter
may be backed by an incorrect explanation. Keep answer scoring, source-evidence
review and structural validation as separate results.

## Proposed C: index, select, inspect, answer

C would expose the coarse-to-fine investigation as application stages instead
of relying only on a provider's internal navigation. That adds inspectability
and calls; it is not a promised accuracy or cost improvement.

| Stage | Input → output | Model or code |
|---|---|---|
| 0. Freeze | Original local media → hash, duration, audiovisual metadata | Deterministic |
| 1. Index | Complete source, no evaluation questions → proposed segments, observable actions, evidence type and uncertainty | Argon |
| 2. Select | Question/options plus index → candidate source spans and neutral inspection questions | Argon |
| 3. Materialize | Validated spans → original-source excerpt, full frames and optional crops with provenance | FFmpeg/code |
| 4. Inspect | Full-context excerpts/frames, optional crops → observations, supporting/conflicting evidence and gaps | Argon |
| 5. Answer | Frozen question/options plus inspected evidence → answer and evidence references | Argon |
| 6. Evaluate | Saved answer plus separately loaded held-out key → unchanged primary scoring; independent evidence review | Deterministic + human review |

The index is a navigation aid, not ground truth. Save it before question trials
and reuse it without updating it from scores. A selection can inspect evidence
for or against an option. It must not treat the question's premise as an event
that necessarily occurred. A crop is an additional view, never a replacement
for full-scene inspection or temporal context.

### New prompt examples — proposals only

These illustrate the contract; exact templates and budgets must be versioned
before any scored C run.

**Index:** “Map observable scene changes and procedural actions across the
recording. Return source intervals and uncertainty. Distinguish visible actions
from narration. Do not infer an expected procedure sequence or fill gaps.”

**Select:** “Choose intervals that could support or contradict each candidate
answer. The index may be incomplete or wrong. State what each inspection would
resolve. Do not assume a named action occurred. Stay within the supplied budget.”

**Inspect:** “Describe what this source interval shows, with original-source
timestamps. Check the full scene before using a crop. Separate visible evidence
from narrated claims. State unreadable, off-screen or ambiguous details.”

**Answer:** “Use the inspected evidence to answer the supplied question. Cite
source intervals and evidence IDs; state conflicts or missing support. Do not
use a reference answer or expected workflow. End with `Answer: <LETTER>`.”

For scored MCQs, the same forced-choice contract applies to all arms. An
insufficient-evidence option can be part of the frozen choices. An exploratory
live-demo answer may instead explain that the evidence is insufficient; do not
mix that output contract into benchmark scores.

## Real frames and regions, not generated pictures

[Argon's model card][argon] describes text output. Our evidence images come
from **actual source pixels extracted with FFmpeg**, not image generation.
Provider processing-step IDs/signatures are not downloadable frame images.
A YouTube reference alone does not supply local frame bytes or a source hash.
The [local extractor](../scripts/video_evidence.py) is a component for C, not
a hosted C workflow. Its CLI passed 27 tests covering synthetic FFmpeg media,
variable frame rates, rotation, pixel-exact crops, invalid bounds and source
dependencies. It accepts detected self-contained MOV/MP4-family and
Matroska/WebM containers only. Playlists and manifests are rejected even when
renamed; MOV external-track references are disabled. The model-driven
selection/inspection controller is not connected.

An evidence manifest must preserve the source hash, requested and decoded frame
timestamps, dimensions, extraction settings, output hashes, clip source bounds
and crop coordinates. The UI shows the complete frame beside a crop and links
both to the original interval. Coordinates are a selection, not a verified
object label. Retain audio in temporal excerpts; a still frame cannot establish
an action's order or duration. [Image coordinates][images] and
[video input controls][video-guide] have different contracts; do not assume
static clipping/FPS settings control the provider's agentic navigation.

A local invocation, after choosing a valid interval in a permitted source:

```bash
.venv/bin/python scripts/video_evidence.py --video /absolute/path/to/source.mp4 \
  --out data/local/evidence-01 --start-seconds 60 --end-seconds 90 \
  --frame-times 61 75
```

The Python API is `extract_evidence(video, out, start_seconds, end_seconds,
frame_times=None, boxes=None)`. It extracts the first decoded frame at or after
each requested time, before the exclusive end. The manifest records the actual decoded timestamp. Optional
`--boxes crops.json` accepts, for example,
`[{"frame_index":0,"box_2d":[250,250,750,750]}]`: coordinates are
`[ymin,xmin,ymax,xmax]` on a 0–1000 scale in the autorotated full frame. Invalid
boxes are rejected, not clamped. Each extraction is limited to 300 seconds,
16 frames and 32 crops; these are local operation limits, not a C model budget.
Frames keep decoded resolution; clips are re-encoded and retain audio when
present. A new output directory is required. No model call is made.

This is a local tool, not yet a scalable hosted worker. Frame extraction can
repeatedly decode the source prefix. The 180-second timeout applies to each
FFmpeg command, not the complete job, and input-byte/pixel caps are not yet
enforced. Those resource bounds are required before exposing it to hosted uploads.

**Verified synthetic check (25 October 2026).** A four-second, 320 × 240,
5-FPS quadrant video with audio produced decoded frames at 0.4 and 2.4 seconds
for requests at 0.21 and 2.21 seconds. The manually chosen box
`[0,0,500,500]` yielded the original 160 × 120 red region, and the excerpt retained
audio. Source SHA-256:
`b2ee0a03156b51474578cd2b1d503a858eb2ade1465e2319ff5c0c10009e5e29`.

One real GenerateContent call supplied the full frame and crop to
`gemini-4-argon`, with high image resolution, low thinking, a JSON schema and a
2,048-token output cap. It returned 2,461 input / 131 output / 2,592 total tokens
in 4.91 seconds, with no ledger errors. It correctly described the quadrants and
red crop, noted that the exact crop extent was ambiguous within uniform red,
and returned `can_establish_motion=false`. Private artifacts are in
`data/local/video-inspection-check-20261025/evidence` and `image-probe` beneath
that run directory. This verifies image input and JSON-schema output on this
endpoint, not Interactions schema compatibility or static-video offsets. The
crop was manually selected: no automatic selector, C controller or surgical
score was involved.

**Original-documentary check (25 October 2026).** A private exploratory run
used the earliest procedure-category event in the saved index, with context:
source **17:10–20:06**. Prior event descriptions, diagnoses and review notes
were withheld from the prompts. Clip analysis selected **18:14**, claiming a
useful view of a manual interaction. The exact extracted frame was an interview
cutaway; the independent image pass returned `region:null`. The run stopped as
`completed_without_crop`: no replacement frame, forced crop, answer retry or
third model call. This preserves a cross-stage disagreement rather than hiding it.

The two new Argon calls reported **14,503 tokens**, excluding the earlier
whole-documentary pass, with zero trace-recording errors and unknown invoice
cost. Frames came from a re-encoded source excerpt; the full recording's byte
hash remains unknown. Details are retained privately in
`data/local/documentary-inspection-20261025/inspection-review.json`. This is a
component proof with no clinical score or independent clinical truth label;
it does not establish a deployed or complete C controller.

## Fair evaluation and stopping

- Keep A/B source, prompts, configuration and results frozen. Add C under a new
  arm/configuration ID; do not relabel an improved rerun as the original arm.
- Freeze questions, answer key and human evidence intervals before model
  outputs. Inference cannot open reference files. Development examples and
  held-out examples must be separate.
- Define maximum selections, total inspected seconds, frames/crops, model
  calls, timeouts and follow-up rounds before running. Do not keep inspecting
  until a scorer accepts the answer. Output caps are not total-spend caps.
- Permit follow-up only under a declared uncertainty/conflict rule, within the
  fixed budget. Neither the answer key nor correctness feedback enters the loop.
- Count discovery, selection, inspection, answer calls, retries and failures.
  Report one-time indexing and later-question costs separately. Preserve unknown
  usage and unresolved requests rather than assigning zero cost.
- A human correction remains a separate review record. It cannot silently
  replace the original model answer or retroactively improve a score. A changed
  reference requires a new version and transparent re-scoring of every arm.

## Four work packages

| Work | Owner | Acceptance |
|---|---|---|
| Source and references | Raheel / #1–2 | Permitted fixed recording; independently watched step/sequence questions and supporting intervals; answer-key hash frozen; no model output used as gold |
| Evidence extraction | Ali / #5–6 | Real excerpt/full-frame/crop files; hashes and requested/decoded timestamps; source-bound, crop-bound and failure tests; no model or hosted integration implied |
| C orchestration and evaluation | Ali / #6, #11 | Reuse existing Argon client/ledger; stage-specific artifacts, fixed budgets, no reference access, preserved failures; synthetic end-to-end check before surgical data; A/B unaffected |
| Three-tab evidence UI | Ujjwal / #3–4, #8 | Overview stays short; comparison shows actual answers/references/usage; live demo shows real job stages and source evidence. Unimplemented C is not presented as runnable; saved results and fresh jobs are distinct |

The [feature spec](FEATURE_SPEC.md) defines the three tabs. The broader
[TRACER capability map](TRACER_PARITY.md) stays separate from this next delivery.

[perception]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/prompts/perception_prompt.yaml#L4
[system]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/prompt.py#L26
[loop]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/agent.py#L193
[video-tool]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/video.py#L184
[argon]: https://ai.google.dev/gemini-api/docs/models/gemini-4-argon
[images]: https://ai.google.dev/gemini-api/docs/image-understanding
[video-guide]: https://ai.google.dev/gemini-api/docs/video-understanding
