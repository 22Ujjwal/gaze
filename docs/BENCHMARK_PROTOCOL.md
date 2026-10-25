# Benchmark protocol: procedure steps and sequence

**Question:** does TRACER's reusable index help Argon answer questions about a
long procedure recording compared with direct agentic Argon? Compare answer
quality, supporting evidence, time and usage; either approach may perform better.

The first scored pilot targets **procedure steps and their order**. It has not
run. Source permission, frozen local media and human-checked references are
still required. The documentary extraction is exploratory, not a reference set.

## Two arms, one source

| Arm | Execution |
|---|---|
| A — direct Argon | Whole source + question/options → `gemini-4-argon` agentic video processing → answer |
| B — TRACER + Argon | Same source → minute perception, activity index and reports → Argon question agent using released `reports_video` tools → answer |

B uses Argon for perception, reporting, question answering and nested video
inspection. Its tools cover scaffold, timeline, reports and raw-video retrieval;
EHR tools are excluded. Two report handlers have a small, explicit
[coverage adapter](../scripts/tracer_report_tools.py): upstream timeline tools
use an inclusive final-minute key, while report discovery treats that key as an
exclusive endpoint. The adapter uses exact manifest intervals, preserves the
original declarations and saved report text, and records its code hash. Other
tools and the agent loop remain upstream. Build the index once without
evaluation questions or references. Each question gets fresh reasoning context, identical question text
and options in both arms, and no previous answers. A hybrid arm comes later.

Both arms have the same audio access and **no EHR**. A later EHR study must expose the same
records and cutoff to both. The current driver uses upstream generation defaults
for TRACER and medium thinking / an 8,192-output-token cap for direct Argon.
TRACER uses transcoded minute clips and a 5-FPS video tool; direct Argon uses
provider-controlled navigation. Disclose these differences: this is a pipeline
comparison, not a compute-matched retrieval ablation. A complete-source request
does not prove every frame was inspected.

## Relation to the paper

The [TRACER paper, v1][paper] reports **61.0% versus 49.3%** with the same Gemini
3.1 Flash Lite backbone. Its strongest baseline used 475 sampled frames plus
EHR, not agentic whole-video Argon. **76.9%** is the best TRACER result with a
different backbone, Gemini 3.5 Flash. Its 144 questions concern two ICU stays
with 264 hours of video/EHR; those original inputs are not released.

This is a new transfer test, not reproduction of those scores. TRACER's fifteen
patient activity/interaction labels are not staff counts or surgical phases.
Keep them unchanged and test whether captions, reports and video retrieval
recover procedure evidence. [TRACER_PARITY.md](TRACER_PARITY.md) maps the broader
paper architecture, all eleven tools and implementation gaps.

## Source and human references

The [JOMI gastrectomy recording][candidate] is a candidate, not an analyzed or
permission-cleared dataset. Select one coherent permitted procedure recording;
save URL, duration, local byte hash, audio policy and encoding/sampling settings.
Both arms must cover that same complete source. Keep offsets and trailing partial
minutes. The existing documentary URL analysis has no verified local byte hash;
its matching local media are not yet available for TRACER.

Before reading model answers, a reviewer watches the source and freezes 8–10
questions across early, middle and late stages, including distant sequences:

| Family | Question template, to fill after source review |
|---|---|
| Step | Which action is shown in the specified scene? |
| Sequence | Which step follows an action, or in what order are several steps shown? |
| Attribution | Is the claimed step visible, narrated, or unsupported by this recording? |
| Missing evidence | Which conclusion cannot be established from the available view? |

Use five distinct options for the study; the runner permits 2–8. Include an
explicit insufficient-evidence option when appropriate: the upstream prompt
requires one choice even when uncertain. Do not imply it supports free abstention.
Keep supporting intervals, visible/narrated basis, reviewer and ambiguity notes
in a separate, manually versioned reference sidecar; the driver checks only the
answer-key hash. External articles, transcripts and chapter answers are withheld unless provided identically to both arms; narration and
text already in the recording remain source evidence. Model-generated documentary
events can help locate candidate scenes but cannot supply the reference answers.

## Current runner and inputs

[`benchmark_video.py`](../scripts/benchmark_video.py) provides `plan`, `run` and
`score` commands. It reuses released `build_message`,
`extract_choice` and `score_system`. The initial pilot keeps **fixed option
order**. Released [CSV ingestion][ingest] and [five-position rotation][mcq] are
available for a later integration; they are not implemented by this driver.
Rotated trials would remain repeated measurements of each question, not extra
independent questions or patients.

Create `data/local/procedure-study/manifest.json`. Paths resolve relative to it.
This is a schema example: replace all illustrative values with the frozen source,
completed store and reviewed questions; the shown duration is not a measured case.

```json
{
  "schema_version": 1, "references_sha256": "REFERENCES_FILE_SHA256",
  "source": {"path": "source.mp4", "sha256": "SOURCE_SHA256", "duration_seconds": 123.45,
             "media_kind": "published", "url": "https://publisher.example/recording"},
  "tracer_store": {"path": "tracer-store", "sha256": "STORE_FINGERPRINT"},
  "questions": [{"id": 0, "question": "Which action occurs first?",
                 "options": {"A": "Step one", "B": "Step two", "C": "Step three",
                             "D": "Step four", "E": "Not established by the recording"}}]
}
```

The completed store must cover the entire source; preparation defaults to only
three minutes, so explicitly select the full duration when building it. Use the
[README setup](../README.md#run-locally), `--media-kind published` and
`--source-url` during preparation. Provenance does not verify permission.
Compute the source hash with `shasum -a 256 source.mp4`. Compute the store value
from the repository root after its build has completed. Freeze the separate
reference-file hash before inference with `shasum -a 256 references.json`:

```bash
.venv/bin/python -c "from scripts.benchmark_video import store_fingerprint; print(store_fingerprint('data/local/procedure-study/tracer-store'))"
.venv/bin/python scripts/benchmark_video.py plan --manifest data/local/procedure-study/manifest.json
.venv/bin/python scripts/benchmark_video.py run --manifest data/local/procedure-study/manifest.json --out data/local/procedure-run-01
```

`plan` makes no model calls; `run` makes billed calls and requires a new output
directory. It does not auto-resume or resubmit uncertain attempts. The clean
pinned sibling TRACER checkout is the default; override with `--tracer-repo`.
Keep scoring letters in a separate `references.json`, e.g. `{"0":"B"}` only if
that is the reviewed answer. Inference never opens this file; scoring rejects a
file whose hash differs from the manifest. After the run:

```bash
.venv/bin/python scripts/benchmark_video.py score --run data/local/procedure-run-01 --references data/local/procedure-study/references.json --out data/local/procedure-score-01.json
```

## Measurement and release gate

| Measure | Rule |
|---|---|
| Answer | Deterministic extraction, no LLM extractor. Attempted failures/unparseable answers count wrong. Missing trials make the plan incomplete, with no aggregate accuracy; show per-question results |
| Evidence | Manually check returned citations/traces against reference intervals. Record supported, partly supported, unsupported or no citation; no automatic evidence score is implemented |
| Localization | Review cited bounds and span separately; a whole-recording citation is not precise localization |
| Time | Report preparation/indexing, first-answer and later-question latency separately; disclose concurrency |
| Usage/cost | Include perception, report, question-agent and nested-video calls, retries and failures. Report first-query and amortized study totals; unknown usage stays unknown. Dollar estimates need dated prices and are not invoices |

Save exact prompts, requested/returned models, settings, tool calls, provider
steps and failures. Nominal TRACER tool limits can be exceeded by batched calls;
record actual calls. Argon processing steps are not equivalent to TRACER tools.
Output limits do not cap all reasoning/tool spend. The ledger records SDK model
invocations and returned usage; upstream SDK-internal HTTP retries may not be
separately visible. Save returned model identifiers, but an alias without a dated
provider version does not pin the backend indefinitely. Optional LLM judging is a
separate secondary measurement and expense; it cannot rewrite the reference.

The [synthetic verification record](BENCHMARK_SMOKE.md) documents actual calls,
usage and the report-boundary fix; it is not a surgical result.

Before a scored run: freeze source/references, verify both arms with synthetic
media and check reference isolation/accounting. Preserve attempted runs and mark
unrun trials. Review paired disagreements before averages. This single-recording pilot
cannot establish general clinical performance. Staff counting is deferred;
visible people, unique staff and total headcount differ. Edited source time is
not care duration, and observed sequences alone cannot justify operational or
clinical optimization. [PRODUCT_PLAN.md](PRODUCT_PLAN.md) assigns these gates.

[paper]: https://arxiv.org/html/2610.21266v1
[candidate]: https://jomi.com/article/336/prophylactic-total-gastrectomy-for-cdh1-gene-mutation
[ingest]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/ingest.py
[mcq]: https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/eval/mcq.py
