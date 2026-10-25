# Argon Hospital: follow the evidence

Choose an original recording, find a case or procedure, inspect its source clips
and compare how three approaches answer the same questions. This repository
extends the released TRACER harness; it does not reproduce its private ICU study.

## Product flow

| Surface | What belongs here |
|---|---|
| Overview | Two original recordings: Emergency documentary and JOMI gastrectomy. Each card opens its saved timeline and identifies available analysis |
| Case evidence | Original video → selectable playable clips → source frame/crop gallery. Findings and accounting expand on demand; the full event timeline remains available below |
| Benchmark | Actual answers, frozen references, tool traces and usage for direct Argon, Argon+TRACER and Argon+TRACER+recursive evidence. Published paper results occupy a separate context row |
| Live demo | An uploaded-video job with saved stage progress, two concurrent model requests, playable clips and owner-only frame/crop images. Small jobs advance on polling; sources over 100 MiB require the local media worker, with the website showing progress |

No generated anatomy or illustrative images are presented as source evidence.
The surgical video includes narration and introductory illustrations as well as
operative footage; the index must distinguish them. A monocular recording does
not establish a validated 3D organ reconstruction.

## Implemented stages

1. Whole-source Argon proposes timed events and case links. The documentary uses
   a YouTube reference; the surgery uses the downloaded, hashed original file.
2. A saved selection policy chooses at most four source clips, each at most
   300 seconds. The original case runner merges case intervals. The new local
   surgery run samples four chronological groups of eligible operative events;
   hosted uploads use the first eligible event in each source quarter. These
   policies are distinct and recorded; none implies exhaustive inspection.
3. The new parallel inspector allows two concurrent clip/frame tasks, up to four
   source frames per clip, and one supported crop per frame. It uses high reasoning
   and records exact settings. Frames are decoded from original source pixels;
   short GIFs show their surrounding motion. The earlier two-frame/one-crop runs
   remain preserved. A missing or failed branch stays visible.
4. Benchmark C adds one read-only `get_case_inspection` tool to the released
   TRACER question loop. A and B retain their existing runners. The agent decides
   whether to use C's extra tool; its actual calls are saved.
5. A separately frozen key scores saved choices with the released deterministic
   scorer. References never enter indexing, inspection or answering.

The current real comparison uses three visible-event questions on 411 seconds of
jockey-case footage. References were prepared by AI-assisted source review,
not independently validated by clinicians. A tiny edited-video pilot cannot
establish a clinical accuracy advantage. The surgery timeline is a separate
exploratory output, not automatically a scored surgical dataset.

## Evidence and accounting

- Timeline events are model observations, not truth. Preserve disagreements
  between a video claim and a frame check.
- Source seconds measure playback, not care duration. Visible staff counts do
  not establish identities, total staffing or productivity.
- Publish complete frames beside crops with timestamps, coordinates and hashes.
  Schema validation checks structure, not whether a finding is medically true.
- Report question answering, TRACER indexing, recursive preparation and shared
  first-pass selection separately. Retain prior failed attempts; unknown usage
  is not zero and token counters are not invoice dollars.
- Local raw videos, credentials and provider traces stay outside Git and the
  public build. Explicit exporters publish reviewed fields and source images.

## Ownership

Raheel owns scope/reference policy (#1, #2); Ujjwal owns frontend/evidence
experience (#3, #4, #8); Ali owns execution/evaluation. The requested UI integration
in this change overlaps Ujjwal's work and needs his review, not reassignment.
Existing teammate TRACER pages and upload internals remain available.

See [benchmark protocol](BENCHMARK_PROTOCOL.md), [inspection implementation](VIDEO_INSPECTION_PLAN.md)
and [hosted job limits](HOSTED_JOBS.md).
