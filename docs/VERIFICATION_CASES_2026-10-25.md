# Real-video verification — 25 October 2026

The comparison uses actual model calls on one edited documentary case. All three
approaches returned the correct option on all three questions. **This pilot
provides no evidence of an accuracy improvement.** Direct Argon used fewer
reported tokens than either TRACER path for this input.

## Paired case result

The same 411 seconds of audiovisual content and the same three five-option
questions were used in each arm. Reference letters were frozen before answering.
They were prepared through AI-assisted source-frame review, not independent
human annotation. No EHR was supplied.

| Approach | Correct | Answer tokens | Index tokens | Recursive preparation | Answering + method preparation |
|---|---:|---:|---:|---:|---:|
| Direct Argon | 3/3 | 31,637 | 0 | 0 | 31,637 |
| Argon + TRACER | 3/3 | 420,619 | 58,894 | 0 | 479,513 |
| Argon + TRACER + recursive evidence | 3/3 | 115,346 | 58,894 | 64,351 | 238,591 |

These are provider token counters, not verified dollar costs. Whole-documentary
case selection is shared: 198,082 tokens, plus 126,692 reported tokens from prior
discovery and one historical failed request with unknown usage. Therefore a
complete all-in total is unknown. The UI retains these components separately;
it does not replace unknown usage with zero or count the failed recursive
attempt twice.

C actually called `get_case_inspection` on every question; the third answer also
called the original video tool. All nine attempted answers completed. No answer
was resampled after scoring. Option order was fixed, and compute/encoding differ
between pipelines. Three easy visible-event questions do not establish clinical
performance, robustness or general superiority.

The grade checks the final option, not every tool observation. In the third
question, TRACER's video tool says the patient appears “sedated/intubated.”
Visible stillness alone does not establish sedation, and no EHR was supplied.
The [evidence review](../web/benchmark/jockey/quality-review.json) preserves the
quote and source link as a claim needing review. This is a selected post-hoc
example, not an unbiased error rate or a changed question score. The third
answer also uses a time range that is ambiguous in context; we do not count
that ambiguity as a verified timing error.

- [Comparison and actual answers](../web/benchmark/jockey/comparison.json)
- [Source, frozen-reference and usage provenance](../web/benchmark/jockey/provenance.json)
- [Actual seven-bin TRACER index](../web/benchmark/jockey/timeline.json)
- [Protocol](BENCHMARK_PROTOCOL.md)

## Sources and deeper inspection

The Emergency documentary index contains 12 case stories, 77 events and 21
chapters. The jockey case selects original intervals 288–588, 588–632 and
2398–2465 seconds. Its second pass returned 47 observations, six independently
prompted frame checks and three actual pixel crops.

The first recursive attempt stopped on a string-valued coordinate. Its raw
output and eight requests remain unchanged. A separate recovery normalized only
the canonical integer string, then made the one previously unstarted crop call.
The combined nine requests used 64,351 tokens, including the failed attempt.

The complete JOMI gastrectomy rendition is 6,484.92 seconds with audio. One
whole-file call returned 55 proposed events and 18 chapters using 235,872 tokens.
Its raw JSON failed the schema: 18 chapter titles were absent and two event IDs
were too long. A separate mechanical display adaptation derives titles from the
existing IDs and shortens two IDs; it changes no narrative or timestamps and
makes no extra model call. The original failed validation is retained.

Six source-frame spot checks were made before publishing the surgery index.
They are not exhaustive annotation or clinician review. The public review notes
include an apparent phase-boundary mismatch at 1900 seconds and distinguish
narrated pathology/outcome claims from verified records.

The deeper surgical pass used the 2935–3200-second source interval (265 seconds).
A policy frozen before reading the full-video result chose the longest eligible
operative event of at most 300 seconds; ties used earliest time then event ID.
The selected first-pass prose was not included in the inspection prompts.

This pass returned 15 observations, two actual 960×540 source frames and one
pixel crop. Total usage was 31,525 tokens across three generation requests:
25,180 for video, 3,365 for frame checks and 2,980 for the crop. Combined with the
whole-file index, reported usage was 267,397 tokens. The source frames decoded
at 3025.024288888889 and 3183.015611111111 seconds; the second visibly contains
an accelerated-sequence label. Neither duration nor visible hands establishes
operative elapsed time, staffing counts or efficiency.

The video stage initially stopped because its top-level key was `" observations"`
with a leading space. A separate audited recovery renamed exactly that key,
revalidated the entire result and made only the two previously unstarted image
requests. The raw response and original directory remain byte-identical. No
clinical claim, timestamp, score or desired answer was used to repair it.

The surgical video and second frame check disagree about the visible instrument
(scissors versus needle driver). Both model observations remain visible; the
export does not resolve the disagreement by rewriting either answer.

- [Surgical phase evidence](../web/cases/gastrectomy-inspection/analysis.json)
- [Selection and recovery provenance](../web/cases/gastrectomy-inspection/provenance.json)

## What the website proves

The public site renders reviewed saved outputs. Its overview contains both
original publisher players. A surgery event at 2935 seconds was selected in the
browser and the publisher player displayed 48:55. The documentary inspection
loaded all nine verified images. At a 390-pixel viewport, the overview had no
horizontal overflow. The benchmark maps its montage clock to original footage;
its activity matrix is the actual saved TRACER output.

At the time of that initial deployment, the live upload flow ran one whole-video
job. The update below adds a separate hosted recursive workflow. There is no validated 3D anatomy reconstruction, real-time
camera stream, staffing-efficiency measurement, clinical outcome evaluation or
scored surgical benchmark. Original downloaded video and raw provider traces
remain local; source embeds and reviewed evidence excerpts are published.

## Checks for the initial deployment

- `python -m pytest -q tests web/tests`: 383 tests and 67 subtests passed.
- `node --test live/tests/*.test.mjs tests/*.mjs web/tests/*.mjs`: 54 passed.
- Ruff undefined/unused checks for the new Python modules: passed.
- Explicit build allowlist, private-path/credential scan and `git diff --check`: passed.
- Browser checks: both source players, 55-event surgery timeline, 77-event
  documentary timeline, all 12 evidence images, four comparison rows, tool I/O,
  original-source mapping and mobile overview.

The upstream TRACER checkout remains clean at the pinned revision. The local
recursive workflow and published saved artifacts were exercised on actual
source footage. Automated tests alone are not the evidence for those runs.

## Visual workflow update

The new case workspace shows playable excerpts beside a selectable source-image
and crop gallery. Findings, prompts, usage and the full first-pass event timeline
remain expandable. The jockey's original three clips now have playback copies;
the saved answers, references and scores have not changed.

A separate surgical inspection sampled four chronological groups of eligible
operative events. Its policy was frozen before the deeper calls and did not use
benchmark questions or expected answers. Selected source intervals were 970–1198,
1980–2215, 2935–3200 and 6035–6290 seconds: **983 seconds total**. These excerpts
are not exhaustive coverage of the 108-minute recording.

| Source interval | Result | Video observations | Source frames | Crops | Reported tokens |
|---|---|---:|---:|---:|---:|
| 16:10–19:58 | Completed | 19 | 4 | 4 | 96,284 |
| 33:00–36:55 | Incomplete JSON | — | 0 | 0 | 90,817 |
| 48:55–53:20 | Completed | 28 | 4 | 4 | 86,157 |
| 1:40:35–1:44:50 | Completed | 14 | 4 | 4 | 81,188 |

All four clips are playable, including the incomplete phase. The gallery contains
12 source frames, 12 pixel crops and 12 six-second muted GIF previews. The second
phase's provider response ended inside a JSON string; it was not repaired,
resampled or replaced with a successful answer. The other phases continued.

The run took 608.56 seconds, made 19 generation requests with peak concurrency
two, and reported **354,446 tokens**. It used high reasoning, 16,384 output tokens
for video and 8,192 for image calls, with high-resolution image input. The reused
first-pass 235,872 tokens remain a separate cost component. No dollar conversion
or new benchmark score is claimed.

All 40 media artifacts passed saved hash and dimension checks. AI-assisted
publication review inspected the 24 frames/crops; masked staff faces appear in
wide shots, but no patient identifiers were observed. This is not clinical
validation. The model sometimes estimates staff from visible hands; those counts
remain uncertain. Source chapter overlays, blur and occlusion remain intact.
Playback copies are smaller video derivatives; image checks used the original
source excerpt pixels. Earlier surgical artifacts remain available unchanged.

- [New four-phase evidence](../web/cases/gastrectomy-workflow/analysis.json)
- [Hosted execution contract](HOSTED_JOBS.md)

The browser verified real excerpt playback, source-time advancement, crop
selection without resetting playback, and loaded gallery images. Mobile checks
at 390 pixels found no horizontal page overflow. The default view contains media;
long explanations and API counters expand on demand.

## Hosted image routing and deployment verification

The first two real hosted checks are preserved as incomplete runs. The first
stopped on whitespace around a known event category. The parser now trims only
recognized category/evidence enum values and records each format correction.
The second produced four playable clips and ten frames, but its three image
requests were rejected: Argon's agent Interactions route did not enable image
input. It reported 67,756 tokens; total usage remains unknown for the rejected
requests. No successful result has been substituted into either old run.

Videos now use background Interactions; frames and crops use GenerateContent
with the same Argon model. A separate call on the same four real frames passed
strict validation in 33.17 seconds, using 7,805 reported tokens. Image requests
have a 60-second timeout and no automatic retry. The hosted workflow preserves
uncertain outcomes for operator recovery.

The new media initially caused the Python function to exceed Vercel's bundle
limit. Function-specific exclusions now keep website assets in the static CDN
output. An isolated build retained all 130 public files byte-for-byte and
imported the API successfully; the cloud deployment then reached Ready.
Request-local caching cuts repeated JSON state reads without sharing private
state between requests or changing provider calls.

The integrated code, including the team's six-episode Pitt workspace and local
video library, passed 476 Python tests plus 67 subtests and 71 JavaScript tests, including the final
progress-badge correction. Ruff, the public build and a tracked-text credential
pattern scan passed.

A fresh hosted run on an **eight-second real surgical excerpt** then completed
all nine generation tasks: one whole pass, two clips, two frame batches and four
crops. It produced two playable clips, seven source frames and four crops,
reported **74,583 tokens**, returned `gemini-4-argon` on every task, and needed
no format correction or retry. Cleanup requests completed and the active job
slot was released; retained media stayed private for inspection.

This was an authenticated API exercise on the deployed Vercel preview, with
source bytes placed directly into its reserved private Blob path. It verifies
the deployed workflow and media service; it does not by itself retest the
browser's client-upload exchange, validate three-hour uploads, or measure
clinical accuracy. The earlier 983-second local inspection remains the larger
real-video exercise. Original incomplete attempts remain unchanged.

The authenticated media endpoint returned HTTP 206 for a 65,536-byte playable
MP4 prefix and for a complete frame and crop; both image hashes matched their
saved manifests. This checks that generated artifacts can actually be retrieved,
not merely that task metadata says they exist.
