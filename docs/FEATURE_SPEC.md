# Product contract: inspect hospital video evidence

A reader should be able to follow a case through a long recording, find a
reported event, and play the scene that supports it. The interface must make
uncertainty and review findings as accessible as the model's answer.

The current example is [Emergency S4 E1–3](https://www.youtube.com/watch?v=Uc-VmUuK-No):
a 2-hour-6-minute documentary compilation. Its saved Argon output contains
**12 case stories, 77 events and 21 chapters**. Five review notes on the model text flag
unsupported inferences or inconsistent medication details without changing the
original output. This is an inspectable result, not a verified patient record.

## Vocabulary

| Term | Meaning in this product |
|---|---|
| Case story | Scenes the model links to the same case, with its stated reason for linking them. A lane groups these scenes; it is not an independently verified patient identity. |
| Chapter | A broad section of the recording that can contain several case stories. |
| Event | A model-reported observation with a source interval, category, evidence type and uncertainty. |
| Timeline | Position in the source recording, shown as hours, minutes and seconds. It is not elapsed clinical time. |
| TRACER activity index | The separate upstream minute-level action labels and captions. Documentary events do not populate this index. |

## Reader workflow

1. Open the recording and read its summary and review notes.
2. Choose a case story or chapter. Filter by event type or search the text.
3. Select an event to see its claim, uncertainty and original source scene.
4. Inspect how the model linked returning scenes and what remains unresolved.
5. Open run details for model settings, processing steps, usage and prior attempts.

The player uses the official YouTube source. Saved pages make no inference calls
and do not redistribute the recording. Event lanes, filters, list and zoom/pan
behavior reuse the pinned TRACER viewer; [provenance](../web/documentary/README.md)
identifies the extracted code and adaptations.

## Evidence contract

- Preserve source duration and offsets. Use a byte hash for local files; do not
  invent one for a YouTube reference. A public URL can change over time.
- Separate stories unless narration or other explicit source evidence supports
  continuity. Record the linking reason; allow an event to remain unassigned.
- Attribute clinical findings and outcomes to the source. Unknown medication,
  missing footage or absent records must not become an invented fact or negative
  finding. Review notes remain separate from the original model response.
- Validate JSON structure, timestamp bounds, unique IDs and case references.
  Keep this validation status separate from provider completion. These checks
  do not verify the footage, anonymize the text or measure clinical accuracy.
- Save the exact prompt, requested/returned model, settings, provider steps,
  usage, failures and cleanup outcomes. Publish only the reviewed export;
  private traces and opaque provider identifiers stay out of public assets.
- Label events as model-reported. Full-source input and processing-call counts
  do not establish exhaustive frame coverage. Unknown usage stays unknown;
  token counts do not establish dollar cost.

## Implemented paths

| Path | Current behavior | Remaining boundary |
|---|---|---|
| Documentary CLI and saved viewer | Direct public YouTube input → background Argon analysis → local validation → reviewed export → event lanes and source playback | The two-hour recording completed; timestamps, clinical claims and story links still need source verification |
| Hosted upload | Team-access form → private Blob → Gemini Files → background analysis → answer, steps and usage | 100 MiB / three-hour bounds; verified with short synthetic and fictional footage, not the long documentary. Does not create a new timeline index |
| Local upload | Loopback app with file/question input, persistent jobs and playback | 100 MiB / ten-minute bounds; single user, one worker |
| TRACER pipeline | Audio-preserving minute clips → upstream perception, timeline and report → local question agent and evidence tools | Demonstrated on a fictional sketch with empty EHR; original clinical data and results have not been reproduced |
| Whole-file baseline | Complete file, explicit generation settings, timestamped answer and saved usage | Earlier runs did different work from TRACER; no matched quality or cost advantage is established |

The TRACER perception and question-agent prompts remain upstream. Its report
adapter identifies edited demonstration footage, partial-hour coverage and
missing EHR; it removes the unsupported empty-table assertion that no medication
was given. The saved prompt records that change.

Implementation and run details live in [DOCUMENTARY_WORKFLOW.md](DOCUMENTARY_WORKFLOW.md),
[HOSTED_JOBS.md](HOSTED_JOBS.md), [LIVE_DEMO.md](LIVE_DEMO.md) and
[ARGON_VIDEO.md](ARGON_VIDEO.md). [TRACER_PARITY.md](TRACER_PARITY.md) is the
source-backed map for the larger paper workflow, complete-stay inputs and
released evaluation tools. Those capabilities are not implied by reusing its viewer.

## Next acceptance checks

| Work | Done when | Owner / issue |
|---|---|---|
| Reference set | Freeze 5–10 questions, independently checked answers and supporting intervals, including unanswerable questions. Keep references out of model inputs | Raheel / [#2](https://github.com/Ali-Maq/argon-hospital/issues/2) |
| Evidence comparison | Show each answer beside its cited scene, reference and review findings; preserve source time and distinguish absent evidence from a negative finding | Ujjwal / [#4](https://github.com/Ali-Maq/argon-hospital/issues/4) |
| Matched experiment | Run both paths with the same source, audio access and question wording; score correctness, support and timestamp error separately; include failures and TRACER preprocessing costs | Ali / [#6](https://github.com/Ali-Maq/argon-hospital/issues/6) |
| Hosted reliability | Verify larger recordings, recovery after interruption and unattended cleanup; show actual job states without repeating billed submissions | Ali + Ujjwal / [#7](https://github.com/Ali-Maq/argon-hospital/issues/7), [#8](https://github.com/Ali-Maq/argon-hospital/issues/8), [#9](https://github.com/Ali-Maq/argon-hospital/issues/9) |

Current offline tests cover structural validation, long source offsets, case
references, unsafe text rendering, filtering/seeking, job isolation and failure
handling. They do not assess whether the model understood the scenes correctly.
Run commands are in the [README](../README.md#test). The
[team board](https://github.com/users/Ali-Maq/projects/2/) holds delivery status.

This prototype accepts permitted demonstration footage, not private patient
records. Continuous camera input, complete clinical-stay integration and
clinical decision support are outside the demonstrated workflow.
