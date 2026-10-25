# Product contract: inspect and compare video evidence

Answer questions about a long recording, then let a reviewer inspect the
supporting scenes. The first surgical study concerns **procedure steps and
sequence**: direct agentic Argon versus TRACER with the same Argon. A proposed
third arm would explicitly index the whole recording, select relevant spans,
inspect source clips/frames and answer from that evidence.

[The A/B protocol](BENCHMARK_PROTOCOL.md) defines the frozen comparison.
[The inspection plan](VIDEO_INSPECTION_PLAN.md) explains actual prompts, what
TRACER adds and the proposed C workflow. C is not integrated into the benchmark
or hosted service. There is no EHR in this study.

## Three tabs

| Tab | What the user should see | Acceptance |
|---|---|---|
| Overview | A short purpose statement, the methods and current proof/limits | Separate a successful synthetic execution check from an unrun surgical comparison; link the exploratory documentary without making it the benchmark |
| Benchmark comparison | Frozen source/question, A/B answers, held-out reference, supporting scenes, prompts/tool trace, time and usage | Report actual trials and failures; distinguish preprocessing from question cost; never invent a score for an unrun arm |
| Live demo | New recording/question, actual job stages, answer and source playback | Distinguish fresh jobs from saved results. Add segment/frame/crop inspection only when connected to real execution; do not display the proposed C flow as running |

In the future inspection view, selecting a claim should open its source interval,
full frame and optional crop. Show model observations, uncertainty and human
review separately. A returned image must be extracted from the source, with
recorded timestamps and coordinates, not generated to illustrate the answer.

## Current evidence and limits

| Working part | What it establishes |
|---|---|
| [Matched synthetic A/B runs](BENCHMARK_SMOKE.md) | Both arms answered one six-second color-sequence question; the first run exposed a report-boundary bug, and a fresh run verified its fix. This is execution evidence, not a surgical result or model ranking |
| [Documentary viewer](DOCUMENTARY_WORKFLOW.md) | Saved model-linked 12 case stories, 77 events and 21 chapters from edited television, with review notes; not human reference annotations |
| [Hosted analysis](HOSTED_JOBS.md) | Team-access file/question analysis; configured 100 MiB / three-hour bounds, exercised on short footage, not multi-hour uploads or the C workflow |
| [Local upload](LIVE_DEMO.md) | Loopback app, 100 MiB / ten-minute bounds and one worker |
| [Local source-evidence extraction](VIDEO_INSPECTION_PLAN.md#real-frames-and-regions-not-generated-pictures) | Implemented and tested with synthetic FFmpeg media: clips, full frames and crops. C selection, reasoning and hosted execution are not connected |

The surgical recording, source permission, frozen local media and independently
checked reference questions remain prerequisites. The JOMI recording is a
candidate, not a completed dataset. The original paper's clinical inputs and
published results have not been reproduced.

## Evidence rules

- **Source time** is position in the recording, not elapsed care. An edited
  scene cannot establish an unobserved duration or absent treatment.
- **Case stories** group scenes according to the model; they do not verify
  patient identity. **Events** are reported observations, and **chapters** are
  broad sections. A TRACER activity index has fifteen upstream labels/captions,
  not staff headcounts or a surgery-phase taxonomy.
- Distinguish visible evidence, narration and unknowns. Keep the original
  answer and review notes separate. A schema-valid JSON object is not a verified
  observation; a correct MCQ letter does not verify its explanation.
- Preserve source/settings, exact prompts, returned model, steps, failures and
  usage. Full-source input is not proof of exhaustive inspection. Token counts
  are not invoice dollars. Include every stage in method comparisons.
- Freeze held-out references before inference. Do not change prompts,
  selections or answers in response to correctness feedback. Improvements to
  the method require a separately versioned arm or experiment.
- Publish only reviewed exports through the asset allowlist. Keep credentials,
  downloaded media, private traces and private patient records out of the demo.

## Delivery acceptance

The [four work packages](VIDEO_INSPECTION_PLAN.md#four-work-packages) assign
source/reference review to Raheel, execution/evaluation to Ali and the interface
to Ujjwal. Before C receives a benchmark score, test real-pixel extraction,
source/crop bounds, reference isolation, bounded stopping and failure accounting
on synthetic media. Then run the frozen surgical study with human evidence
review. Staff counting, continuous cameras and clinical optimization remain
outside this first study.

Use [README checks](../README.md#test) for verification and the
[team board](https://github.com/users/Ali-Maq/projects/2/) for delivery status.
