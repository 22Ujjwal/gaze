# Delivery plan

The [product contract](FEATURE_SPEC.md) defines the reader workflow and evidence
rules. The [paper capability map](TRACER_PARITY.md) tracks the broader TRACER
scope. This file assigns the next work; GitHub issues and the
[team board](https://github.com/users/Ali-Maq/projects/2/) hold its live status.

## Current delivery

The documentary viewer lets a reader follow case stories, select events and
check the source scene. Its saved output has 12 stories, 77 events, 21 chapters
and five review notes. The original TRACER example and protected upload service
remain separate paths. See [run evidence](DOCUMENTARY_WORKFLOW.md) and
[hosted limits](HOSTED_JOBS.md).

## Ownership

| Owner | Work | Issues |
|---|---|---|
| Raheel (`raheeldeal`) | Product scope, source permissions, reference questions and acceptance review | #1, #2 |
| Ujjwal (`22Ujjwal`) | Frontend, evidence comparison and upload/job states | #3, #4, #8 |
| Ali (`Ali-Maq`) | Video ingestion, model execution, evaluation, hosting and caching | #5–7, #9–12 |

`uagarwal310` has repository access; no work area has been assigned yet.
Changes that cross these boundaries should identify the affected issue and
owner in the pull request. The [initial ticket payloads](TICKETS.json) and
[issue mapping](ISSUES.json) preserve the original assignments.

## Next experiment: same source, same questions

Compare whole-video Argon with TRACER's minute index and retrieval workflow.
The existing runs performed different work, so their token totals do not show
that either approach is more accurate or cheaper.

```text
Source + fixed questions + audio policy
                 |
        +--------+---------+
        |                  |
 Whole-video Argon    TRACER indexing
        |            -> question agent and tools
        +--------+---------+
                 |
 Answers + returned evidence + latency + usage + failures
                 |
 Compare against held-out reference answers and source intervals
```

1. **Raheel / #2:** freeze 5–10 questions with independently checked answers,
   source intervals and a rubric. Include sequence, audio-dependent and
   unanswerable questions. Keep references out of inference inputs.
2. **Ujjwal / #4:** show each answer beside its cited scene, reference and review
   findings. Preserve source offsets across both paths.
3. **Ali / #6:** run both paths with the same source interval, audio access and
   question wording. Save prompts, settings, source identity and all failures.
   Include TRACER preprocessing in first-question cost; report additional
   questions separately.
4. Score answer correctness, evidence support and timestamp error separately.
   Resolve disputed examples with the reference author. A model judge, if used,
   is an additional measurement. Report individual results as well as averages.

Provider token totals are not invoice cost. Any dollar estimate needs a dated
pricing source. Full-video input does not prove every frame was inspected.
This small comparison is a pilot, not a clinical-performance claim.

## Remaining delivery gates

| Area | Acceptance gate | Issues |
|---|---|---|
| Hosted jobs | Larger permitted recordings, interruption recovery and unattended cleanup are verified without duplicate billed submissions | #7–9 |
| Complete stays | Two aligned synthetic camera streams and optional EHR pass provenance/schema checks; missing intervals stay visible | #10 |
| Full TRACER interface | Actions, captions, hourly reports, EHR queries and all eleven tool traces can be inspected | #4, #8, #10 |
| Released evaluations | Perception, MCQ, baselines/ablations and cohort scripts run with documented synthetic inputs and limits | #11 |
| Growing recordings | Closed-minute ingestion, partial-hour reports, duplicate/restart handling and evidence cutoffs are tested | #12 |

Original research videos, clinical tables, annotations and questions are not
published. Synthetic checks establish interface behavior, not reproduction of
paper results. Keep upstream behaviors documented, including unknown labels
becoming zero in the packed activity index; any stricter variant needs a named
configuration and comparison.

## Pull request contract

Each change states the problem, behavior, affected owner and validation. Version
changes to prompts, inputs and result schemas. Preserve prior results and
visible failures. Keep keys, downloaded media, private patient records and raw
run directories out of Git. The public build uses an explicit asset list.
GitHub previews and main deployments follow the [deployment guide](DEPLOYMENT.md).
