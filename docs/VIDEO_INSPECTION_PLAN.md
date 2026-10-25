# Whole video → selected case → clips → source frames

The recursive inspection is implemented in
[`case_inspection.py`](../scripts/case_inspection.py). It operates on real local
source excerpts. It is not a hosted streaming service.

```text
Original recording
  └─ Argon whole-source index → proposed cases and timed events
       └─ deterministic selection of one case's indexed intervals
            └─ original clips, hashes and original-time offsets
                 └─ Argon dense clip observations + up to 2 frame proposals
                      └─ FFmpeg actual full frames
                           └─ independent Argon image descriptions + optional box
                                └─ FFmpeg pixel crop + full frame
                                     └─ Argon crop check

Frozen observations → get_case_inspection tool → released TRACER answer loop
Separate frozen reference key ─────────────────→ scoring AFTER answering
```

## Prompts and stopping

The exact templates are `clip_prompt`, `frame_prompt` and `crop_prompt`; each
run saves their rendered text and SHA256. Clip and image prompts receive no
question, options, reference, first-pass prose or desired diagnosis. A case ID
selects intervals but is not sent in the inspection prompt.

- Clip: chronological visible actions, narration, screen text, visible staff
  counts and uncertainty; at most two useful source frames.
- Frames: describe each actual image independently. The video model's proposed
  description is withheld. Return a region only if a closer view could help.
- Crop: inspect the actual crop beside its complete parent. State added visible
  detail, unsupported conclusions and disagreements.

No reference-guided retry or automatic continuation exists. A failed request,
invalid JSON or invalid timestamp stops the run and retains artifacts/usage.
Per-case limits: four 300-second clips, at most three generation calls per clip,
8,192 output tokens for video and 4,096 for each image stage. These are request/output
limits, not total reasoning-token or dollar limits.

The real jockey run uses 288–588, 588–632 and 2398–2465 seconds of the documentary,
411 seconds total. These are the frozen first-pass case links, not an independent
claim that all of this patient's care is covered. The surgical demonstration uses
one preselected 265-second operative phase (2935–3200 seconds), with its measured
frame-clock offset retained. An explicit event-ID subset is recorded in the plan.

## What is reused

- Existing Argon Interactions runner for uploaded video, polling and cleanup.
- Existing `video_evidence.py` for decoded timestamps, full frames and crops.
- Existing TRACER minute perception, 15-label index, report templates, tools,
  question loop and deterministic scorer, pinned at
  `e19c9a2cb937e18c3822153c8ebf364d5471142d`.
- Existing documentary event-lane renderer for the public case timeline.

C adds a single read-only evidence tool; it does not rewrite the released agent
or manufacture a separate judge. The published TRACER system retains ICU
assumptions, so a documentary/procedure recording is a transfer test.

## Coordinates, clocks and publication

Every image records the requested time, actual decoded time, source SHA256,
dimensions and image hash. Boxes use `[ymin,xmin,ymax,xmax]` on a 0–1000 scale;
invalid bounds are rejected. The parent image must match before cropping.

The paired benchmark concatenates the selected excerpts into 411 seconds.
`composition.json` maps that clock back to the original documentary. This is
recorded acquisition/encoding provenance, not a claim that transcoded pixels
are byte-identical. All approaches receive the same source coverage and audio;
B additionally resizes minute clips to 540px and uses its upstream 5-FPS video tool.

Explicit reviewed exporters copy only listed JSON fields and verified source
images. Full provider traces and original media remain local. The UI exposes
source playback, independent observations and actual tool usage. It never
uses generated images as evidence of anatomy or before/after change.

## Why this may help—and why it may not

A smaller clip can reveal detail missed in a long context. Independent image
checks can contradict an earlier claim. But repeated model calls can also
repeat the same error, select the wrong moment or amplify a bad first-pass case
link. More words, more calls and a valid JSON object are not accuracy evidence.
The [comparison](BENCHMARK_PROTOCOL.md) measures answers and costs separately.
