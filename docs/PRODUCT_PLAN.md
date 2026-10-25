# Argon Hospital: build plan

The product target is the full released TRACER workflow: complete-stay video
and optional clinical records, minute-level actions and captions, hourly
reports, evidence tools, question answering and reproducible evaluation.
The [paper feature map](TRACER_PARITY.md) defines the scope against actual code.
The team should be able to inspect each answer's evidence in a shared application.
The current public site is a saved-result demonstration; a local upload app now
runs new whole-video analyses.

The immediate experiment is narrower: does giving Argon the complete video
answer our questions better, faster, or more cheaply than TRACER's minute-level
index and retrieval workflow? We will measure that difference rather than assume
that a longer context is better.

## What exists

The local adapter prepares a video without inventing an EHR, preserves audio and
the final partial minute, and reuses TRACER's perception, timeline, reports,
tools and viewer. It records source hashes, prompts, model responses, tool
results, usage and file operations. The supplied SNL scene completed the local
workflow; [FEATURE_SPEC.md](FEATURE_SPEC.md) records the checks and limitations.

The SNL example is fictional, edited footage with multiple characters. TRACER
assumes a continuous bedside scene. Its activity labels and reports have not
been validated for this example. A successful API call is not an accuracy result.

## Two paths through the same evidence

```text
Original video + source metadata + fixed questions
                    |
          verified source manifest
                    |
        +-----------+------------------+
        |                              |
        v                              v
Whole-video Argon                 TRACER + Argon
complete selected video           minute clips, audio retained
+ question                        -> perception and timeline
-> answer with source offsets     -> report
                                  -> question agent and tools
                                  -> answer with source offsets
        |                              |
        +---------------+--------------+
                        v
                 comparison record
     answer, returned evidence, references, latency,
     all preprocessing/question calls, tokens and errors
                        |
                        v
           shared evidence viewer / evaluation
```

“Whole video” means the complete selected interval is supplied to the model in
one video context. It does not mean every frame was inspected. Save the actual
duration, audio handling, sampling settings, requested/served model and usage.
Model limits must come from the current official documentation and a real API
check, not from the model name or an assumed context length.

Both paths use the same original source interval, audio policy and question
wording. Their prompts and settings are saved. TRACER's index construction is
part of its cost: report first-question cost including preprocessing and
additional-question cost separately. Give neither path reference answers or
future evidence unavailable to the other. Keep the current TRACER adapter as a
named baseline instead of silently changing it while comparing results.

## What we will demonstrate

- Answers to visible or audible events, with source-relative timestamps.
- The evidence actually returned to the answering model, distinct from the
  whole source available for inspection.
- Side-by-side answers from whole-video Argon and TRACER + Argon.
- Latency, complete provider-reported token usage and failures for each path.
- A clear distinction between saved demonstrations and newly executed runs.

There is no real-patient diagnosis or outcome claim in this milestone. We are
not recreating MAI-DxO, implementing a clinical judge, or validating treatment
decisions. Private patient records, a public video library, Harbor and Langfuse
integration remain outside this delivery.

## Team ownership

| Owner | GitHub | Responsibility |
|---|---|---|
| Raheel | `raheeldeal` | Product scope, source permissions, evaluation questions and acceptance review |
| Ujjwal | `22Ujjwal` | Shared frontend, evidence comparison, upload/job states |
| Ali | `Ali-Maq` | Video ingestion, Argon integration, execution, usage and caching |

`uagarwal310` has repository access; a work area has not been assigned yet.
The issue owner coordinates the work and review even when another contributor
implements part of it.

## Delivery sequence

| Milestone | Exit condition | Tickets |
|---|---|---|
| Share the working prototype | Repository instructions work; Vercel opens a clearly labeled saved demo; pushes produce deploy previews | AH-01, AH-03 |
| Compare the two video paths | Whole-video inference completes; frozen questions run on both paths; evidence and usage can be compared | AH-02, AH-04, AH-05, AH-06 |
| Import a complete stay | Two aligned synthetic camera streams and optional EHR pass schema/provenance checks; missing intervals stay inspectable | AH-10 |
| Expose the complete TRACER workflow | Actions, captions, hourly reports, EHR queries and all eleven tool traces can be inspected in the shared UI | AH-04, AH-08, AH-10 |
| Make released research workflows runnable | Perception, MCQ, baseline/ablation and cohort workflows run on synthetic fixtures with documented inputs and limitations | AH-11 |
| Run new jobs through the website | Authenticated users submit bounded media jobs; progress, failure and results survive page reload; media cleanup is recorded | AH-07, AH-08, AH-09 |
| Process growing recordings | Closed-minute ingestion, partial-hour reporting, duplicate/restart behavior and evidence cutoffs are tested | AH-12 |

The local upload path and a bounded hosted slice of AH-07/08 are implemented.
The hosted path uses shared team access, session-bound private jobs and one
active job; it is not a general multi-user clinical service. Production runs
covered a synthetic clip and the complete fictional source. See
[verification](VERIFICATION_2026-10-25.md) and [remaining hosted limits](HOSTED_JOBS.md).
Frontend work can use versioned synthetic stay fixtures while Ali builds the
full-stay importer. Raheel can freeze the question set in parallel.
Dependencies in [TICKETS.json](TICKETS.json) identify completion gates, not a
reason to wait before agreeing on interfaces.

## Hosting boundary

The Vercel deployment serves public saved results and a separate gated
whole-video upload workflow. It must not expose local raw traces, environment variables,
patient data or copyrighted video files by copying the run directory. A link or
permitted embed of the original source is different from redistributing it.
Use a synthetic fixture if an export is not cleared for sharing.

```text
GitHub pull request -> Vercel preview
GitHub main update  -> Vercel production frontend + API

Current hosted execution:
browser -> team session -> scoped private Blob upload
        -> job API -> Gemini Files -> background Interaction
        <- authorized result, processing steps and usage
        -> polling/cancellation -> cleanup requests
```

Vercel hosting alone does not move the local Flask process or its files online.
The original local viewer is single-user and stores selected-scene state
globally. The hosted path instead uses the separate job API described in
[HOSTED_JOBS.md](HOSTED_JOBS.md). Saved TRACER replay and fresh whole-video
results remain visibly distinct; uploads do not build a new TRACER index.

## Paper parity and extensions

Reuse the released perception runner, timeline builder, report generator,
eleven tools, agent and viewer before writing alternatives. Reuse the released
evaluation and cohort scripts with their expected schemas. The original
videos, clinical tables, annotations and question set are not published, so
synthetic tests establish interface correctness, not reproduction of the
paper's reported clinical performance.

Whole-video Argon and the bounded hosted job path are implemented extensions;
incremental recording input remains planned. Keep them distinct from paper
reproduction and keep known upstream limits visible: unknown/missing
observations can become zero in the packed timeline; tool budgets are checked
after batches; one activity window is centered rather than strictly historical.
A stricter implementation must have a distinct configuration and comparison.

## Evaluation contract

Before collecting comparison answers, freeze 5–10 questions with human-written
reference answers, supporting source intervals and a scoring rubric. Include
sequence/order questions, audio-dependent questions where intelligible, and
questions that cannot be answered from the footage. Keep references separate
from inference inputs. Save the dataset version and source hash with every run.

Score answer correctness, evidence support and timestamp accuracy separately.
A reference author reviews disputed examples; an optional model judge is a
separate, named measurement rather than the sole ground truth. Report each
question and failure, not just an average. A handful of questions is a pilot,
not evidence of general or clinical superiority.

Token totals are not dollar cost. If pricing is available, save the dated rate
source and distinguish a calculated estimate from an invoice. Unknown counters
stay unknown; cached and thinking counters are not added to totals twice.

## Definition of done

Each issue has one owner, a small reviewable change and concrete acceptance
checks. The pull request links the issue, states what now works and includes
test evidence. Changes to inputs, prompts, settings or result schemas are
versioned. Failure paths are visible, and incomplete runs are not shown as
successful. Secrets, downloaded media and private run directories stay out of
Git. Documentation describes shipped behavior and clearly names what remains.

The initial GitHub ticket payloads are in [TICKETS.json](TICKETS.json). GitHub
issues and the [project board](https://github.com/users/Ali-Maq/projects/2/)
are the live status source; [ISSUES.json](ISSUES.json) includes the expanded
paper-parity tickets. This plan describes the current delivery scope.
