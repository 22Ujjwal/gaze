# Matched-run verification — 25 October 2026

This is an integration check with a generated six-second color video, not a
surgical benchmark or evidence of clinical performance. No patient footage was
used. The first procedure comparison remains unrun.

## Fixture and contract

The 320 × 180, 5-FPS silent recording is blue during source interval `[0, 3)`
and red during `[3, 6)`. Before any inference, the answer file was written as
`{"1":"A"}`. Both arms received the same question and five options:

> Which sequence of full-screen colors appears in the recording?

A. Blue, then red; B. Red, then blue; C. Green, then red; D. Blue throughout;
E. Black throughout.

Both arms used the complete source, `gemini-4-argon`, fixed option order and no
EHR. TRACER used the clean pinned upstream revision, original fifteen-label
perception, one report, and the `reports_video` agent configuration. Its report
prompt identifies the synthetic source and absent EHR. Google GenAI SDK was
2.33.0. Returned model identifiers were `gemini-4-argon`; this alias is not an
immutable dated model snapshot.

| Frozen object | SHA-256 |
|---|---|
| Source video | `39bef9788557592dc132f826dc87cae8f82b49fe956c2ffd95e7483784f2afd5` |
| Inference manifest | `00d66b4c01b51812e9f1737125cd91dc971fe5ab191d97bbfebc3a33d1bbd700` |
| Reference file | `8eeb5ceb5ce14ad0745c9f8db5d0bfb3c32cfab97b4e5aa414f2a6ba9561a487` |

## What the first run caught

Both answers were correct, but `list_hourly_reports` returned an empty list
although the report existed. The prepared store records the final minute key
inclusively; upstream report discovery interpreted it as an exclusive end.
For a six-second clip, both keys were midnight, hiding the only report.

The original run, scores and store were retained. The
[report adapter](../scripts/tracer_report_tools.py) now uses manifest intervals
for discovery and exact partial-minute coverage. Only the two report handlers
change: their declarations and saved report bodies remain intact. Its hash and
the affected handlers are recorded in the new run. No upstream file was edited.

## Fresh paired rerun

| Stage | Result | Provider total tokens | Wall seconds |
|---|---|---:|---:|
| Reusable TRACER index | One perception call and one report call | 4,233 | 17.45 |
| Direct agentic Argon | Answer A; one recorded video-navigation call | 2,525 | 15.56 |
| TRACER + Argon answering | Answer A; three agent calls and one nested video call | 21,184 | 28.90 |

The index was reused without modifying its contents. Including that index, the
TRACER path accounts for 25,417 tokens for this first question. These timings
exclude local source generation and transcoding. Usage includes returned token
counters; missing thought/cache counters remain unknown. Dollar cost is unknown.
SDK-internal retry attempts are not necessarily separately visible in the ledger.

The live TRACER trace called `get_patient_metadata`, `query_video_minute`,
`list_hourly_reports` and `get_atomic_actions`. Report listing returned
`[{"date":"2000-01-01","hour":0}]`. The model answered from raw video; it did
not request the report body in this run. Report retrieval was checked by
preflight and by the offline integration test using the actual upstream loop.
No failed/incomplete model trials or ledger-recording errors were observed.
The uploaded clip's deletion request was accepted; remote deletion was not
independently verified.

Both final answers selected A. TRACER cited blue at 00:00:00–00:00:03 and red
at 00:00:03–00:00:06. Direct Argon described blue through 00:00:02 with the
clarifier “up to just before 00:00:03,” then red through 00:00:06. Raw text was
preserved; deterministic answer scoring does not grade citation precision.

For completeness, the original attempt used 1,995 direct tokens and 21,859
TRACER-answering tokens. Across both paired attempts and the one index build,
returned totals sum to **51,796 tokens**. Changes in token counts between two
stochastic trials are not an estimate of the adapter's effect.

## Inspect and reproduce

Private working artifacts are under
`data/local/matched-smoke-20261025-01/`: `run/` and `scores.json` preserve the
first attempt; `run-report-coverage/` and `scores-report-coverage.json` preserve
the rerun. Each contains prompts, results, provider steps and usage. These
ignored artifacts and source media are not shipped to the public website.

Follow [the protocol](BENCHMARK_PROTOCOL.md) for `plan`, `run` and `score`.
Preflight now rejects missing/unreadable reports before either paid arm. Offline
checks exercise actual upstream list→fetch→video→answer execution with a fake
SDK, reference isolation, source/store changes, timeouts, incomplete scoring,
partial minutes and exact hour boundaries.

Final local validation: **198 Python tests, 54 subtests and 41 JavaScript tests
passed**. A single obvious synthetic question verifies plumbing only. Frozen
surgical media, independently checked references and evidence review are still
needed before making a comparative quality claim.
