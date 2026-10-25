# Delivery plan

Deliver one inspectable comparison: **procedure steps and sequence, direct
agentic Argon versus TRACER with the same Argon**. Use the same frozen recording
and questions, then show answers, evidence, scores, latency and all-role usage.
The [protocol](BENCHMARK_PROTOCOL.md) defines the experiment; the
[product contract](FEATURE_SPEC.md) defines the interface.

The saved documentary and fictional TRACER example demonstrate separate parts
of the system. They are not matched results or independent reference answers.
The first scored procedure pilot has not run.

## Ownership

| Owner | Work | Issues |
|---|---|---|
| Raheel (`raheeldeal`) | Source scope/permissions, human-checked questions and reference review | [#1](https://github.com/Ali-Maq/argon-hospital/issues/1), [#2](https://github.com/Ali-Maq/argon-hospital/issues/2) |
| Ujjwal (`22Ujjwal`) | Frontend, evidence comparison and upload/job states | [#3](https://github.com/Ali-Maq/argon-hospital/issues/3), [#4](https://github.com/Ali-Maq/argon-hospital/issues/4), [#8](https://github.com/Ali-Maq/argon-hospital/issues/8) |
| Ali (`Ali-Maq`) | Video ingestion, model execution, evaluation, hosting and caching | #5–7, #9–12 |

`uagarwal310` has repository access; no work area is assigned yet. Cross-owner
changes should identify the affected issue and owner in the PR. The
[board](https://github.com/users/Ali-Maq/projects/2/) holds current status;
[issue mapping](ISSUES.json) and [initial tickets](TICKETS.json) preserve assignments.

## Gates for the first comparison

| Gate | Done when | Owner |
|---|---|---|
| 1. Source | One permitted procedure recording is selected, local bytes and hash are available, and both arms' audiovisual inputs/offsets are documented. JOMI is a candidate, not a cleared dataset | Raheel + Ali / #1, #5 |
| 2. References | A reviewer watches the source and freezes 8–10 step/sequence questions, five distinct options, answers, supporting intervals and ambiguity notes before reading model answers | Raheel / #2 |
| 3. Execution | Released evaluation functions are connected to both arms; synthetic checks verify reference isolation, identical fixed options, same model across roles, failure preservation and all-role usage | Ali / #6, #11 |
| 4. Paired run | Both arms complete the frozen trials or retain explicit failures; first-query/indexing and later-query costs remain distinguishable | Ali / #6 |
| 5. Review | Each answer can be checked beside its scene and reference; publish per-question scores, disagreements, time, usage and limits without a clinical-accuracy claim | Ujjwal + Raheel / #4 |

The index is built once without reference questions. Both arms receive no EHR.
Do not replace the original fifteen activity labels with surgery phases during
this comparison. The [paper capability map](TRACER_PARITY.md) records those
semantics and the broader released features; it is not a mandate to build them
all before the pilot.

## After the pilot

A hybrid retrieval/whole-video arm needs a separate protocol. Staff counting
would need footage that actually shows the room and a different annotation
contract. Neither is in the first experiment.

Existing backlog remains: larger hosted jobs and unattended cleanup (#7–9),
complete synchronized stays/EHR (#10), broader released evaluations (#11) and
incremental recordings (#12). Keep these as distinct work, not prerequisites
for scoring procedure sequence on one permitted recording.

## Pull request contract

State the problem, behavior, affected owner and verification. Version prompts,
inputs and result schemas; preserve earlier outputs and failures. Keep secrets,
downloaded media, private patient data and raw runs out of Git. The public build
uses an explicit asset list. Follow the [deployment guide](DEPLOYMENT.md) for
previews and main deployments.
