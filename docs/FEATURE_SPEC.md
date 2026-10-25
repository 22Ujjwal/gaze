# Product contract: compare answers against video evidence

The product compares **direct agentic Argon** with **TRACER plus the same
Argon**, using one frozen recording and the same questions. The first scored
pilot asks about **procedure steps and sequence**. A reviewer should see what
each arm answered, the scene it cited, the independent reference, and the time
and usage required to produce it.

The [benchmark protocol](BENCHMARK_PROTOCOL.md) is authoritative for source
selection, question format, tools, scoring and paper claims. There is no EHR in
this pilot. Staffing counts, clinical decision support and operational
optimization are outside its scope.

## Comparison workflow

1. Inspect the source identity, scope and reference-set version before running.
2. Choose a frozen question; see both answers and execution status side by side.
3. Open each cited scene and the independently checked reference interval.
4. Inspect supporting and conflicting evidence, including missing observations.
5. Compare question scores, processing/query latency, all-role usage and failures.

The comparison must distinguish first-question cost, which includes TRACER
indexing, from the cost of later questions over that saved index. References
stay outside model inputs. Review notes never overwrite model responses.

## Current state

| Available | Boundary |
|---|---|
| Direct whole-video Argon and local TRACER execution | Demonstrated separately; no completed matched scored comparison |
| [Exploratory documentary viewer](DOCUMENTARY_WORKFLOW.md) | 12 case stories, 77 events and 21 chapters from edited television; model-generated, not human reference labels |
| [Hosted upload](HOSTED_JOBS.md) | Team-access file/question analysis; 100 MiB / three-hour configured bounds, verified on short footage, not multi-hour uploads |
| [Local upload](LIVE_DEMO.md) | Loopback app, 100 MiB / ten-minute bounds, one worker |
| [Released TRACER tools and evaluation code](TRACER_PARITY.md) | Reused where applicable; clinical inputs and original paper results are not reproduced |

The JOMI procedure recording is only a candidate. Permission, fixed source
media, human-checked questions and matched-run verification are release gates,
not implied by a working video viewer. Detailed execution guides remain in the
links above and [ARGON_VIDEO.md](ARGON_VIDEO.md).

## Evidence and display rules

- A **source timeline** measures position in the recording, not elapsed care.
- A **case story** links documentary scenes according to the model; a
  **chapter** is a broad video section; an **event** is a model-reported
  observation. None is automatically a verified identity or clinical fact.
- A **TRACER activity index** stores its fifteen upstream labels and captions.
  These are not staff headcounts or procedure phases. Do not relabel them.
- Show unknowns and distinguish “not observed” from “did not happen.” Attribute
  narration separately from visible actions. Keep unsupported continuity visible.
- Save prompts, source/settings, returned model, steps, usage and failures.
  Structural validation is not evidence verification. Provider token totals
  are not invoice cost, and a complete-source request does not prove coverage.
- Publish only reviewed exports through the explicit asset list. Keep keys,
  source media, raw private traces and private patient records out of the demo.

## Acceptance

The first comparison is ready when a reviewer can reproduce a paired result
from the frozen source and questions, check the supporting scenes, and account
for preprocessing, tool calls and failures. Synthetic tests must first verify
reference isolation, fixed options, timestamps and recording of failed runs.
They do not measure scene-understanding accuracy.

Use the [README commands](../README.md#test) for checks and
[PRODUCT_PLAN.md](PRODUCT_PLAN.md) for owners and delivery gates.
