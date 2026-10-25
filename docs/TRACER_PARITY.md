# TRACER feature coverage and acceptance criteria

This is the implementation checklist for extending TRACER with Argon. It is not
a claim that the paper has been reproduced. The current working example is an
edited, fictional video with no patient chart. A successful model response on
that video establishes that the plumbing works; it does not establish clinical
accuracy, longitudinal reasoning quality or superiority to another method.

Sources were inspected on October 25, 2026: the [TRACER paper, version 1][paper]
and the [released source at `e19c9a2`][upstream]. All upstream implementation
links below point to that full pinned revision. The release is
[Apache-2.0 licensed][license]; its [porting notes][porting] identify changes
from the internal research implementation and components that were not released.

## What we are reusing

The paper describes three model roles: minute perception, hourly reporting and
question answering. Our ledger has four call roles because the question agent
can ask a video model to inspect a selected minute. That nested video call is
recorded separately; it is not an extra independent reasoning agent.
[Paper §2.2–2.5][paper], [agent][agent], [video tool][video].

```text
Stay definition + camera clips                       Structured EHR
  |                                                    |
  +-> perception model, per minute and camera           +-> medication rows
  |     -> 15 labels + caption                          +-> flowsheet rows
  |             |                                      +-> metadata/events
  |             +-> OR merge -> binary action timeline       |
  |             |                                            |
  |             +-> hourly report model <--- medication events
  |                         |
  |                         v
  |                  timestamped reports
  |                         |
Question -> question agent <+---- timeline/report/EHR/scaffold tools
                |
                +-> query_video_minute -> video model -> left/right answers
                |          ^
                |          +-------------------- original camera clips
                |
                +-> answer + tool-call record

Reference answers -> separate evaluation scripts -> scores and comparisons
```

The eleven tools are ordinary registered functions with model-readable schemas,
not eleven agents or eleven MCP servers. Most retrieve or calculate over local
data. Only `query_video_minute` invokes another model. The evaluation code scores
answers separately; TRACER does not require an SDBench-style diagnostic
gatekeeper and judge. See [registry][registry], [tool configurations][configs]
and [evaluation map][results].

## Reading the status columns

- **Implemented, public:** the described scope works on the shared site; this
  is not a claim of clinical validation.
- **Partial, public:** a working subset is available on the shared site; the
  row identifies missing or unvalidated parts.
- **Local, exercised:** Argon Hospital code has a saved functionality run.
- **Local code:** present in this repository; its acceptance check below is not
  implied to have passed on real clinical data.
- **Upstream only:** reusable code exists in the pinned release, but this
  product has not demonstrated the feature end to end.
- **Missing:** needs new integration, authorized data, human work or an
  unreleased component.

“Acceptance check” describes what must be demonstrated before closing that
feature, including features for which some implementation already exists.

## Data preparation and the temporal hierarchy

| ID | Feature and source | Current state | Acceptance check |
|---|---|---|---|
| D1 | Stay registry, room, camera paths and UTC/local-time conversion: [data layout][layout], [data resolver][data] | Local, exercised with one fictional scene and a synthetic time anchor. No clinical ADT importer. | Round-trip a known UTC/local timestamp; map each source second to its clip, view and stay. Show actual observation bounds separately from admission time. Test daylight-saving transitions for a clinical deployment. |
| D2 | Two camera views per minute: [perception runner][perception], [timeline builder][timeline-build] | Upstream supports both views. Our supplied video has one view; it is not a bilateral-camera validation. | A synthetic two-view fixture must preserve both outputs. A positive in either view sets the merged label; a missing view remains visible in provenance. |
| D3 | Fifteen action labels and a free-text caption per clip: [taxonomy][taxonomy], [perception prompt][perception-prompt] | Local, exercised on four clips. `run_video.py` validates required labels and allowed values. Accuracy is unmeasured. | Reject malformed/missing labels; retain the raw response and caption. Compare predictions against independent annotations before reporting accuracy. |
| D4 | Minute sampling and duration: [video loader][video-loader], [perception runner][perception] | Local, exercised. Clips preserve audio and include the trailing partial minute. Our runner leaves perception FPS unset, so the provider default applies. | Record requested sampling, original duration and exact clip offsets; verify no gap or dropped tail. Do not describe a partial minute as 60 seconds of observed footage. |
| D5 | Compact action timeline: [timeline builder][timeline-build], [common readers][common] | Local, exercised; hourly arrays contain packed 15-label minute rows. | Unpack a fixture and reproduce the input labels, view OR and hour boundaries exactly. Distinguish padded slots from observed minutes in any derived statistic. |
| D6 | Unknown and missing observations: [timeline builder][timeline-build], [perception evaluator][perception-eval] | Upstream behavior retained: `UNABLE TO IDENTIFY` and absent outputs become binary zero. Raw perception outputs retain uncertainty. | Explicitly display this loss of information. Test absent clip, blocked view and explicit negative separately. Any future coverage mask must be a documented extension, not a silent change to benchmark semantics. |
| D7 | Hourly behavioral report with medication context: [report generator][reports-code], [report prompt][report-prompt] | Local, exercised for one partial hour, with an explicit fictional/partial-coverage wrapper and empty-EHR handling. This is a prompt adaptation. | All six sections must be present; inspect cited minutes and medication facts against the saved inputs. Save the exact prompt. Never turn “no records available” into “no medication administered.” |
| D8 | Report source records and view-specific captions: [report generator][reports-code], [viewer][viewer] | Local code and upstream reader available. | A report must link to its minute records and EHR event inputs. A reviewer must be able to locate the caption for either available view and distinguish it from a human annotation. |
| D9 | Incremental ingestion while a stay is being recorded | Missing. The paper describes minute/hour processing in the background; the released drivers operate on supplied files/directories. [Paper §2][paper], [runner][perception], [generator][reports-code] | Feed new minutes out of order and with retries; process each source revision once, track incomplete camera coverage, finalize an hour under an explicit lateness rule, and keep querying already indexed history during ingestion. |
| D10 | Clinical EHR ingestion: [layout][layout], [porting notes][porting] | Missing importer. The release accepts prepared tables/event lists; it does not ingest a hospital EHR or FHIR/OMOP export itself. | Produce a documented field/time mapping, stay linkage and source-row provenance. Verify a small hand-checked fixture before any clinical run. |

The exact action keys are part of the data contract. Do not rename them in the
stored timeline without also migrating tools, prompts and evaluation:

| Group | Keys from the [released taxonomy][taxonomy] |
|---|---|
| Arm/object activity | `patient_grabbing_medical_equipment`, `patient_using_non_medical_objects`, `patient_gesticulating`, `patient_adjusting_bedding`, `patient_other_arm_movements` |
| Torso | `patient_position_change`, `patient_other_torso_movement` |
| Head | `patient_looking_at_others`, `patient_head_turning` |
| Legs | `patient_leg_ADL_movement`, `patient_leg_in_bed_movement` |
| Interaction/restraint | `patient_communication`, `clinician_patient_contact`, `clinician_patient_object_exchange`, `patient_restrained` |

The [report prompt][report-prompt] requires movement, interaction, significant
moments, medication context, observational activity–medication alignment and a
brief summary. It prohibits inferring clinical state or causal medication
effects from visible behavior. These are prompt instructions, not guarantees
that every generated sentence follows them.

## The eleven tool contracts

The complete `tracer` configuration is the scaffold pair plus four timeline,
two report, two EHR and one video tool. `list_patients` is an additional
convenience function, not one of the paper's eleven. A historical chart-directive
tool was dropped in the release. [Configurations][configs], [porting notes][porting].

All eleven are available through the reused upstream code. The SNL run exercised
a subset; an existing schema is not evidence that every branch has been tested.
The following checks can use synthetic data without inventing a patient chart
for the SNL video.

| ID | Tool | Input → returned evidence | Required acceptance check |
|---|---|---|---|
| T1 | [`get_patient_metadata`][scaffold] | Stay ID → demographics, encounter information and observation window | Keep an admission timestamp outside the video window distinct from observed time; missing demographic fields remain missing. |
| T2 | [`convert_utc_local`][scaffold] | Datetime and target timezone → converted time | Round-trip timestamps through the configured IANA timezone; test an offset boundary. |
| T3 | [`get_atomic_actions`][timeline] | Zero-based hour index → minute rows with active labels | Confirm exact label decoding and `outside_video_coverage` flags; reject an invalid hour. |
| T4 | [`query_actions`][timeline] | Label subset and half-open hour range → counts per label/hour | Recompute counts independently from a small matrix. Check the exclusive end boundary, coverage window and unknown label error. |
| T5 | [`find_first_occurrence`][timeline] | Labels and hour range → first matching minute, labels and timestamp | Place positives at boundaries; verify the earliest in-range match and explicit `found: false` when absent. |
| T6 | [`find_moments_of_interest`][timeline] | Labels, time range, rise threshold and medication window → activity peaks with nearby medications and clip paths | Verify a known synthetic peak and nearby event; expose selected labels. The code uses a centered 15-minute rolling window, while the description says preceding minutes: preserve and document this discrepancy until an explicit compatibility decision. |
| T7 | [`list_hourly_reports`][report-tools] | Stay ID → available report dates/hours | Return only files that exist; no fabricated report for a missing hour. |
| T8 | [`get_hourly_report`][report-tools] | Date and hour → report text | Retrieve the expected file across a date boundary; make an absent report an explicit error. |
| T9 | [`query_medications`][meds] | Time, drug/class filters and row cap → timestamped MAR rows | Validate dose, route, action and units against fixture rows; use literal substring matching and disclose truncation. Missing rows are not proof of no treatment. |
| T10 | [`query_flowsheet`][flowsheet] | Optional measurement/time filter → discovery list or measurement rows | Discovery must reveal actual names. A RASS/CAM query must return recorded values and timestamps, not values inferred from video. Check row caps, missingness and empty filters. |
| T11 | [`query_video_minute`][video] | Minute and an agent-authored question → per-view model answers/errors | Query both available views with the same question; retain missing-view errors, actual video/model usage and requested minute. Check upload cleanup on failure as well as success. |

The raw-video tool uses 5 FPS by default on the Gemini route and 2 FPS on its
OpenAI-compatible route. `VIDEO_TOOL_MODEL` can override the question agent's
model. A single tool call may therefore cause two model calls, one per camera.
Count these calls and tokens when comparing systems. [Video implementation][video].

## Agent execution, provenance and the viewer

| ID | Feature and source | Current state | Acceptance check |
|---|---|---|---|
| A1 | Guided question prompt with observation window and tool instructions: [prompt assembly][prompt], [system prompt][system-prompt] | Reused by the local viewer; the open-ended chat removes the MCQ answer-letter rule. | Save the assembled prompt and allowed tool list. Verify that a viewer conversation is not mislabeled as a benchmark MCQ trial. |
| A2 | Iterative function calls and retained results: [agent][agent], [viewer chat][chat] | Local, exercised, including a raw-video question. No LangGraph rewrite. | Replay a synthetic tool sequence; inspect every argument/result, final response and error. Verify that returned native Gemini content is preserved across turns. |
| A3 | Turn/call budget and forced final answer: [agent][agent], [serving settings][serving] | Upstream default benchmark: 25 model turns and 25 tool calls. Viewer: 30 turns and 25 calls. Checks happen after each returned batch of calls. | Exercise exhaustion and multi-call batches; report actual counts and forced-final flag. Do not advertise a strict 25-call ceiling without preventing a batch from crossing it. |
| A4 | Gemini and OpenAI-compatible model backends, separate video perceiver: [backends][backends], [serving settings][serving] | Argon route exercised; other model configurations upstream only for this project. | Keep source data, prompt and tool set fixed when changing a model. Record requested/served model and the nested video-model setting. |
| A5 | Malformed calls, tool errors and context limits: [agent][agent], [porting notes][porting] | Upstream code available. OpenAI-compatible context caps differ from Gemini's full payload path. | Inject unknown tools, bad arguments, malformed calls and context overflow. Preserve explicit failed trials; never score a failed response as an ordinary correct answer. |
| A6 | Reuse, caches and resume: [tool cache][tool-cache], [prompt cache][prompt-cache], [sweep][sweep] | Upstream caches exist; local build/whole-file paths require fresh outputs. No general source-aware media cache has been implemented. | A changed source, prompt, model or setting must invalidate cached results. Restart must preserve finished work without quietly mixing experiments. Verify the key before enabling reuse. |
| A7 | Full model/tool records and total usage: [local ledger](../scripts/model_ledger.py), [local viewer adapter](../scripts/serve_video.py) | Local, exercised. Four model-call roles and Files operations recorded. | Sum preprocessing, question-agent and nested-video usage separately, then together. Include errors/retries where observable. Keep provider counters distinct from invoice dollars and avoid double-counting cached/thinking subsets. |
| V1 | Clip player: previous/next, view swap, play/pause, fullscreen, overlays and captions: [viewer template][viewer-template] | Partial, public: The public saved-recording page supports source playback, interval seeking and captions for one camera. Dual-camera switching and missing-view behavior are not validated. See [viewer reuse](WEB_WORKSPACE.md). | A click on the timeline must open the correct interval; two-view test must retain synchronized minute identity. Missing clips must be visible. |
| V2 | Action heatmap, rolling curves, selected labels, zoom and hourly shading: [viewer template][viewer-template], [viewer data endpoints][viewer] | Partial, public: The public page displays all 15 saved action labels, an accessible value table, zoom, pan and reset. Label toggles, rolling-window curves and the full clinical dashboard are not exposed. See [viewer reuse](WEB_WORKSPACE.md). | Compare displayed counts with the stored matrix; verify zoom/reset, label toggles, rolling-window choices and unknown/coverage explanation. |
| V3 | Report panel, medication lanes/table and RASS markers: [viewer][viewer], [viewer template][viewer-template] | Partial, public: The public page shows a timestamp-linked excerpt of the saved report. No medication lanes, medication table or RASS records are supplied for the fictional scene. See [viewer reuse](WEB_WORKSPACE.md). | Load a synthetic fixture with known medications and RASS rows; click through to the exact record/time. Empty EHR must stay empty. |
| V4 | Chat panel, tool disclosure, model selection and reset: [viewer chat][chat], [viewer template][viewer-template] | Local, exercised. Wrapper saves transcripts; upstream in-memory conversation state does not survive restart. | Show tool I/O and final answer; verify reset and durable transcript retrieval. Do not expose this global selected-stay, single-user app as a multi-user service. |
| V5 | Human annotation/inspection panels: [viewer template][viewer-template], [porting notes][porting] | UI hooks exist; annotations and the original internal browsing application are not released. | Use a clearly labeled synthetic annotation fixture. Never present a model caption as a human reference or claim the original internal application was reproduced. |

RASS, CAM-ICU, medications and encounter facts come from imported records.
They are not extra “diagnostic agents.” The [data layout][layout] defines
`rass`, `cam_icu_delirium_test`, medication and ventilation events. The
[cohort code][cohort-fr] assigns its group from documented positive CAM-ICU
events; it does not diagnose delirium from the video. No such clinical label
exists for the fictional demonstration.

## Evaluation: what is reusable and what remains untested

The release's [results map][results] is the starting point for every experiment
below. Reuse those drivers rather than building an unrelated judge harness.
Reference data must be frozen independently of the model's responses. Our
existing whole-file summary and two TRACER questions are different tasks, so
their token totals cannot establish a matched quality or cost advantage.

| ID | Experiment feature and implementation | Current state | Acceptance check |
|---|---|---|---|
| E1 | Five-option MCQs, deduplication and all five gold-answer placements: [MCQ construction][mcq], [sweep][sweep], [position statistics][position] | Upstream only; original questions unavailable. | Create an independent, reviewed question set; validate five distinct options. Run all placements, preserve failures and show position-level scores before averaging. |
| E2 | Video/EHR/cross-modal and temporal-category breakdowns: [breakdown][breakdown], [layout][layout] | Upstream only; original category CSV unavailable. | Freeze category labels with the references. Report counts, per-stay and per-category performance; do not imply a video-only example evaluates EHR reasoning. |
| E3 | Text-only control and full harness: [tool configurations][configs] | Upstream only as a matched Argon experiment. | Same questions, placements, model and scoring; verify text-only receives no patient tools/data. Report the full configuration for each result. |
| E4 | Single-family ablations: timeline, reports, EHR, video: [tool configurations][configs] | Upstream only. | Assert the exact allowed tool set for each row. Scaffold is present except in text-only. Keep background records fixed. |
| E5 | Cumulative ablations: timeline → reports → EHR → video: [tool configurations][configs] | Upstream only. | Change only the permitted tool families, retain identical trials, and show each step rather than comparing unrelated runs. |
| E6 | Long-context sampled-frame baseline: [frame bundle][bundle], [baseline drivers][standalone] | Upstream only. Argon's complete-file CLI is a separate extension, not this baseline. | Reproduce the chosen frame count, spacing, size and optional EHR inclusion. Save frame indices and counted input tokens. |
| E7 | Socratic caption-then-answer baseline: [caption driver][socratic], [baseline drivers][standalone], [baseline prompts][baseline-prompts] | Upstream only. | Build captions once, record any context-driven subsampling, and answer matched questions with/without EHR. Include captioning cost. |
| E8 | Different agent/video models: [serving settings][serving], [results map][results] | Argon functionality exercised; controlled cross-model study missing. | Freeze the temporal hierarchy and separately name the question model and raw-video model. Record actual tool budgets and sampling settings. |
| E9 | Paired statistics and answer-position sensitivity: [comparison driver][compare], [score helpers][score], [position statistics][position] | Upstream only for our data. | Pair identical question/position/sample IDs; report shared/missing trials, discordant counts and exact method. Do not treat repeated positions as independent patients. |
| E10 | Perception benchmark, five repeats, micro/macro and per-label metrics: [perception evaluator][perception-eval] | Upstream evaluator available; independent annotations missing. | Run against a held-out annotated clip set. Report abstentions separately, all 15 labels by default, and explicitly identify the optional 13-label rare-category exclusion. |
| E11 | Perception cost/latency and model settings: [runner][perception], [serving settings][serving], [results map][results] | Provider usage recorded locally; clinical cost-performance plot not reproduced. Upstream plotting script and open-weight perception cluster driver were not released. | Publish measured tokens/time plus dated pricing, sampling and hardware assumptions. Implement or obtain missing drivers explicitly; do not substitute an unmarked configuration. |
| E12 | Hourly report faithfulness and omissions: [results map][results], [report generator][reports-code] | Manual audit required; not completed for our outputs. | Review each claim's source/timing, medication fields, unsupported absence and causal language. Also inspect omissions. Save reviewed examples and disagreements, not only a model-produced score. |
| E13 | Cohort action frequencies and CAM-ICU group association: [frequency/sensitivity analysis][cohort-fr] | Upstream only; cohort unavailable. | Check observed-minute denominators, group labels and missing assessments; reproduce minute-weighted and equal-patient estimates with patient-level resampling. Do not interpret association as diagnosis or causality. |
| E14 | Cohort statistical sensitivity: [exact tests][cohort-tests] | Upstream only. | Reproduce per-patient tests, label permutations, multiple-testing adjustments and documented composite action definitions; inspect LOS, RASS and ventilation summaries. |
| E15 | Open-ended evaluation and tool-selection diagnostics: [open sweep][sweep-open], [greedy diagnostic][greedy] | Additional released research utilities, not a demonstrated product feature. | Freeze a reference/rubric and judge configuration separately from inference; disclose judge disagreement. Keep these results distinct from five-option accuracy. |

The published 61.0% result uses Gemini 3.1 Flash Lite as agent; 76.9% uses
Gemini 3.5 Flash. They are different configurations. Neither number describes
our Argon implementation. [Paper Table 1][paper].

## Argon extensions and deployment surfaces

| ID | Extension | Current state | Acceptance check |
|---|---|---|---|
| X1 | Complete audiovisual file → one Argon response | Local, exercised via [`analyze_full_video.py`](../scripts/analyze_full_video.py). See [measured run/settings](ARGON_VIDEO.md). | Preserve full duration/audio/hash; save prompt, settings, served model, usage, finish reason and cleanup outcome. Reject a stale output directory before a billable call. |
| X2 | Optional user question and general/fictional/synthetic recording type | Implemented, public: The gated public upload form accepts an optional question up to 2,000 characters and general, fictional or synthetic recording type. A 6-second synthetic browser run verified prompt persistence and returned evidence. No clinical accuracy claim. See [production verification](VERIFICATION_2026-10-25.md). | Question limit, nonclinical public footage, timestamped evidence, uncertainty, exact prompt persistence and malformed-input tests. Do not invent patient identity or EHR facts. |
| X3 | Local browser upload, durable job and result playback | Local, exercised: synthetic and full SNL uploads via [`serve_live.py`](../scripts/serve_live.py), [verified workflow](LIVE_DEMO.md). This is a recording upload, not continuous streaming. | Validate actual media, one-worker queue, idempotency, restart interruption, source playback, error states and real callbacks; run the full browser flow before claiming live verification. |
| X4 | Public Vercel demo | Implemented, public: Public site displays curated saved evidence and usage. Public assets exclude source recordings and private raw traces. | Built output must contain no source recordings, raw private traces, credentials or local paths. Show saved-result status; do not imply buttons run Gemini. |
| X5 | Hosted analysis jobs for multiple users | Partial, public: A production browser run verified private upload, per-session job access, one active team job, result retrieval and accepted cleanup requests. Shared team access; polling or explicit cancellation drives cleanup. No unattended cleanup sweep or long-recording validation yet. See [production verification](VERIFICATION_2026-10-25.md). | Enforce isolation, quotas, job ownership, durable private storage and lifecycle controls before accepting public uploads. Static hosting alone does not provide these. |
| X6 | Audio-based evaluation | Audio is retained in both local video paths; no separately validated transcription or audio accuracy study. | Use independently annotated audible events and identical audio access for both systems. Retaining an audio track is not evidence that every word was understood. |
| X7 | Argon agentic video processing | Partial, public: Production runs completed for a 6-second synthetic source (2,551 tokens, one processing call/result) and the full 218.87-second fictional recording (31,763 tokens, four processing calls/results). The separate CLI YouTube route completed a 2:06:06 documentary with 77 events and 198,082 reported tokens. Neither establishes multi-hour hosted capacity, clinical accuracy or a matched advantage over TRACER. See [production verification](VERIFICATION_2026-10-25.md) and [documentary evidence](DOCUMENTARY_WORKFLOW.md). | Record requested mode and returned media-processing activity. Compare on frozen questions; do not label the request flag itself as observed agentic navigation. |
| X8 | Ongoing camera/Live API | Not implemented; Argon's model card lists Live API as unsupported. [Official model card][argon], [video guide][argon-video] | Treat incremental recorded clips (D9) and a separate Live-capable model as separate designs. A streamed text response or repeated uploads is not continuous Argon camera input. |
| X9 | Matched Argon full-file versus TRACER experiment | Missing frozen question/reference set and matched runs. | Same source interval, question and evidence access; report correctness, evidence support, timestamp error, failures and total preprocessing/query cost separately. |

Argon's documented 1,048,576-token unified window is not an unlimited video
duration guarantee. Sampling, audio, resolution, prompt, reasoning and output
share a finite budget. The current whole-file path has token preflight and
explicit generation limits; its local upload UI imposes smaller application
limits. [Official model card][argon], [our configuration](ARGON_VIDEO.md),
[local application limits](LIVE_DEMO.md).

## Delivery order and completion gates

These phases cover the features above without pretending they are all shipped.
The [project board](https://github.com/users/Ali-Maq/projects/2/) should link
implementation tickets to these IDs; an acceptance result, fixture or artifact
is needed to close a feature.

| Phase | Scope | Deliverable that closes the phase |
|---|---|---|
| 1. Inspectable local recording | X1–X4, A7, source/timestamp parts of D1/D4 | A fresh browser submission with source playback, actual progress, answer, settings and usage; offline failure tests; public asset audit. |
| 2. Complete TRACER demonstration | D2–D8, T1–T11, A1–A6, V1–V5 | A separate synthetic two-camera, multi-hour fixture with synthetic EHR and hand-checked expectations. Every tool and viewer control exercised. No fictional-scene chart fabrication. |
| 3. Matched evaluation | E1–E12, E15, X6/X7/X9 | Frozen independently reviewed references, all placements/ablations/baselines, per-trial failures and usage, and a report-faithfulness audit. |
| 4. Continuous and shared operation | D9, X5/X8 | Incremental minute/hour scheduler with coverage/watermarks and recovery, plus authenticated deployment if public jobs are wanted. Explicitly identify the model/API used for any real-time stream. |
| 5. Clinical and cohort study | D10, E13/E14 plus validated earlier phases | Authorized synchronized video/EHR exports, documented cohort construction, checked clinical labels, held-out evaluation and patient-level analysis. The current SNL demo cannot satisfy this phase. |

The original videos, EHR exports, cohort minute records, hourly reports,
annotations, question bank, category assignments, result caches and transcripts
are not in the public release. The internal browsing app, EHR importer,
open-weight perception cluster driver and some plotting code are also missing
or replaced as described in the [porting notes][porting] and [results map][results].
We can reuse the released machinery and evaluate new, explicitly identified
data. Exact reproduction of the original numbers needs the original inputs and
matching configurations; it cannot be manufactured from the public demo.

[paper]: https://arxiv.org/html/2610.21266v1
[upstream]: https://github.com/zanedurante/tracer-harness/tree/e19c9a2cb937e18c3822153c8ebf364d5471142d
[license]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/LICENSE
[porting]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/docs/PORTING_NOTES.md
[layout]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/docs/DATA_LAYOUT.md
[results]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/docs/RESULTS.md
[data]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/data.py
[taxonomy]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/taxonomy/activity_key.csv
[perception-prompt]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/prompts/perception_prompt.yaml
[perception]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/run_perception.py
[video-loader]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/video.py
[timeline-build]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/build_timeline.py
[perception-eval]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/evaluate.py
[common]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/common.py
[reports-code]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/reports/generate_reports.py
[report-prompt]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/prompts/report_hourly_v1.yaml
[registry]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/registry.py
[configs]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/configs/tool_configs.yaml
[scaffold]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/scaffold.py
[timeline]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/timeline.py
[report-tools]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/report.py
[meds]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/ehr_med.py
[flowsheet]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/ehr_flowsheet.py
[video]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/tools/video.py
[agent]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/agent.py
[prompt]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/prompt.py
[system-prompt]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/prompts/system_prompt.md
[serving]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/configs/serving_settings.yaml
[backends]: https://github.com/zanedurante/tracer-harness/tree/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/backends
[tool-cache]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/tool_cache.py
[prompt-cache]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/prompt_cache.py
[sweep]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/sweep.py
[chat]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/viewer/chat.py
[viewer]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/viewer/app.py
[viewer-template]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/viewer/templates/index.html
[mcq]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/mcq.py
[position]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/position_stats.py
[breakdown]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/breakdown.py
[bundle]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/bundle.py
[standalone]: https://github.com/zanedurante/tracer-harness/tree/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/standalone
[socratic]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/socratic_caption.py
[baseline-prompts]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/prompts/baselines.md
[compare]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/compare_sweeps.py
[score]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/score.py
[cohort-fr]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/cohort/delirium_fr_sensitivity.py
[cohort-tests]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/cohort/delirium_exact_tests.py
[sweep-open]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/sweep_open.py
[greedy]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/harness/greedy.py
[argon]: https://ai.google.dev/gemini-api/docs/models/gemini-4-argon
[argon-video]: https://ai.google.dev/gemini-api/docs/generate-content/video-understanding
