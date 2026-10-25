# A documentary index, with source evidence

The selected source is [Emergency S4 E1–3](https://www.youtube.com/watch?v=Uc-VmUuK-No),
published by Real Emergency. The source player's duration was 7,565.761 seconds
on 25 October 2026. The Royal Melbourne Hospital
[describes the series and links its viewing channel](https://www.thermh.org.au/emergency-tv).
It is edited footage of multiple cases, not a continuous patient stay or a
hospital's complete operational record.

## Existing components used

```text
Public YouTube reference + observed source duration
    -> existing agentic_video runner
    -> one background Argon Interaction
    -> saved processing steps, model output, usage and cleanup outcome
    -> Pydantic schema + time/reference validation
    -> separately reviewed public export
    -> pinned TRACER event lanes/filter/list + official source playback
```

`scripts/documentary_analysis.py` supplies the documentary prompt and schema.
It calls the same runner used for local-file agentic analysis; no replacement
agent framework or hosted worker is introduced. The existing hosted upload API
and saved SNL timeline remain separate. Direct YouTube references are documented
in [Google's video guide](https://ai.google.dev/gemini-api/docs/video-understanding#pass-youtube-urls).

The source URL covers the whole recording. Argon chooses what transcripts,
frames and audio to load. Returned processing calls demonstrate navigation, but
do not prove that every second or every frame was inspected.

## Evidence contract

The result contains an overview, recording structure, case threads, chapters,
timestamped events, unresolved questions and limitations. Each event has an
evidence type (visible, audible, on-screen text or mixed) and an uncertainty
field. Diagnoses and outcomes must be attributed to statements in the source;
they are not independently inferred or scored.

Case labels describe the story without names or other patient identifiers.
The model must state why it links returning scenes. Appearance alone does not
establish continuity; uncertain events may remain unassigned. Source time is
not elapsed clinical time. Missing footage does not mean omitted care.

Pydantic validates the response shape. A separate check rejects invalid time
ranges, unknown case references, duplicate IDs and unordered events. It does
not establish clinical accuracy or citation correctness. The public index must
keep its model-generated status visible. It is **not** TRACER's 15-label minute
perception matrix and cannot be scored as the paper's original experiment.

## How events are represented

The documentary schema has a small fixed vocabulary for filtering. The model
writes the observation and its uncertainty as free text.

| Field | Allowed values |
| --- | --- |
| Event category | `presentation`, `assessment`, `test`, `treatment`, `procedure`, `handoff`, `discussion`, `reported_outcome`, `transition` |
| Evidence type | `visible`, `audible`, `on_screen_text`, `mixed` |
| Description and uncertainty | Free text, up to 600 characters per field |
| Case thread | A model-created story ID for this recording, or no assignment |

Each event has one category and one evidence type. For example, the first
saved event covers **00:00–00:58**: the model reports a specialist receiving a
pre-hospital notification and recruiting another specialist. Its category is
`handoff`, its evidence type is `mixed`, and its uncertainty says exact vital
signs and time since the crash were not stated. This remains a model claim
until checked against the footage. Lane colors group case stories; they do
not encode diagnosis, severity or confidence.

The prompt requests at most 100 substantive events. Structural limits allow up
to 160 events, 40 case threads and 60 chapters. The saved 77 events are selected
observations, not a complete inventory of everything that happened. These nine
categories are our documentary schema, not a validated clinical ontology.

Original TRACER uses a different representation: **15 fixed activity labels
per minute**, with multiple labels possible in the same minute. Its packed
index records positive labels as 1; other or missing values become 0, so a zero
does not establish absence. It retains raw perception responses separately.
The documentary adapter reuses the viewer's event controls without replacing
or populating that activity index. See the
[pinned taxonomy](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/perception/taxonomy/activity_key.csv)
and [documentary schema](../scripts/documentary_analysis.py).

## Running and publishing

Use the existing project environment and load the Gemini key privately:

```bash
python scripts/documentary_analysis.py run \
  --youtube-url 'https://www.youtube.com/watch?v=Uc-VmUuK-No' \
  --duration-seconds 7565.761 \
  --title 'Emergency S4 E1–3 — Real Emergency' \
  --out data/local/emergency-agentic-new
```

Every run requires a fresh folder. The request uses `gemini-4-argon`, agentic
processing, medium thinking and a 32,768-token output cap. This cap does not
bound total video/tool/thought usage. JSON is requested in the prompt and checked
locally; it is not provider-constrained structured output. Provider failures and
unknown submission outcomes stay recorded. A failed or malformed result is
never silently presented as a successful index.

After checking the private output and its content:

```bash
python scripts/documentary_analysis.py export \
  --run data/local/emergency-agentic-new \
  --out web/documentary/analysis.json
```

The exporter includes only the source reference, validated observations, returned
step types and usage. It excludes interaction IDs, opaque signatures and raw
private logs. No source recording is redistributed. The original URL is mutable:
this route does not download source bytes or invent a media hash. An Interaction
deletion request is recorded separately from any claim of verified deletion.

## Saved run: 25 October 2026

The [public export](../web/documentary/analysis.json) contains the completed
CLI analysis: **77 events, 12 case threads and 21 chapters**. The source interval
was 7,565.761 seconds. All three requests used `gemini-4-argon` and the direct
YouTube route; they did not download or upload a media file.

| Request | Outcome | Processing calls / results | Reported total tokens |
| --- | --- | --- | --- |
| Initial provider-constrained JSON request | Failed; usage unavailable | 0 / 0 returned | Unknown, not zero |
| Topic-and-two-events probe | Completed | 3 / 3 | 126,692 |
| Full documentary index | Completed in 340.18 seconds, including polling and cleanup | 7 / 7 | 198,082 |
| Total reported across successful requests | Excludes unknown failed-request usage | 10 / 10 | **324,774** |

The full index used medium resolution, medium thinking and a 32,768-token
output cap. JSON was requested in the prompt and passed local structural,
time-bound and reference validation; this was not provider-constrained output.
Its 198,082 tokens comprise 1,785 input, 16,456 output, 53,802 thought and 126,039
tool-use tokens. Dollar cost is unknown. Interaction deletion was accepted for
each request, not independently verified. This long-video result came from the
CLI; it does not validate equivalent multi-hour capacity on the hosted upload
path.

The original model output is retained. A separate AI-assisted text-consistency
review adds five visible notes; it is neither a source-video audit nor clinical
validation:

| Event | Review issue |
| --- | --- |
| `ev-017` | Listed dose increments do not match the reported total. |
| `ev-039` | The uncertainty text guesses an unnamed drug. |
| `ev-041` | A reported rate has unresolved units. |
| `ev-045` | A claim that an intervention was inapplicable lacks support. |
| `ev-055` | A functional-outcome claim lacks an explicit clinical assessment. |

Also, **76 of 77 events are labeled `mixed`**. This gives weak separation of
what was seen, heard or written on screen; the remaining event is labeled
`on_screen_text`. Structural validity does not resolve these evidence problems.
The five notes are not an exhaustive error count. No further model calls were
made for this documentation update.

## Useful timeline additions

| Feature | What it lets a reader check | What is still required |
| --- | --- | --- |
| Case-thread lanes and event list | Whether the model separated different stories | Human verification of scene links |
| Chapters and source seeking | The context around each cited event, including after one hour | Independently checked source timestamps |
| Event-type and text filters | Assessments, tests, procedures, handoffs and reported outcomes | Agreement on an annotation rubric |
| Evidence and uncertainty labels | Seen actions versus reported findings; missing information | Independent reviewers and disagreement tracking |
| Saved usage and processing steps | What the actual run returned | Invoice data for dollar cost; inspected-frame coverage is not exposed |
| Future procedure-phase comparison | Order of surgical phases versus publisher references | A selected surgical source, frozen references and matched evaluation |

This footage cannot measure staffing levels, waiting times, clinical workflow
efficiency or outcome prediction without the missing operational/clinical data.
Hospital management metrics would need a different dataset and a separate study.

## A coherent surgical case for the next experiment

[Prophylactic Total Gastrectomy for CDH1 Gene Mutation](https://jomi.com/article/336/prophylactic-total-gastrectomy-for-cdh1-gene-mutation)
is an approximately 1-hour-48-minute JOMI recording from Massachusetts General
Hospital. It has 17 procedural chapters, an accompanying case report and an
explicit patient-consent statement for filming and online publication. It is a
better candidate for one patient's operative sequence than the three-episode
documentary. The publisher offers free viewing; copyright remains reserved,
and no AI-processing or redistribution license has been established here.

An alternative is [robotic mitral valve replacement, MAZE and appendage ligation
at King Faisal Hospital](https://www.ctsnet.org/article-video/robotic-mvr-maze-procedure-and-appendage-ligation-at-king-faisal-hospital/).
The third embedded player holds the approximately 1-hour-42-minute full
operation. These are source candidates only; neither has been analyzed here.
Publisher chapters and outcomes should be held out of inference when used as
evaluation references, otherwise the comparison would leak its answers.
