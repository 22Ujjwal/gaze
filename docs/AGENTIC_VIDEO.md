# Argon background video analysis

[`scripts/agentic_video.py`](../scripts/agentic_video.py) adds an optional
Interactions API route. It uploads the complete original recording, submits one
background job with agentic video processing, saves returned steps and usage,
and requests cleanup after the job ends. The existing
[`analyze_full_video.py`](../scripts/analyze_full_video.py) baseline is unchanged.

This analyzes a recording. It is not continuous camera input or a TRACER
minute/hour index. The [model card](https://ai.google.dev/gemini-api/docs/models/gemini-4-argon)
lists Live API as unsupported for Argon.

## Run locally

With the repository dependencies installed and `GEMINI_API_KEY` supplied
privately in the environment:

```bash
python scripts/agentic_video.py \
  --video path/to/demo.mp4 \
  --out data/local/agentic-example-01 \
  --media-kind synthetic \
  --question 'Which visible events occur, and when?'
```

Use a new output directory every time. Supported recording categories are
`general`, `fictional` and `synthetic`; this is a public demonstration workflow,
not a patient-data service. The question limit is 2,000 characters. The original
source is not trimmed or transcoded. Existing prompt constraints, media probing,
hashing and Files upload logic are reused.

The request uses `gemini-4-argon`, `processing="agentic"`, medium resolution,
medium thinking and an 8,192-token output/thinking budget by default. A read-only
Models API check accepted that model ID; `gemini-argon` returned 404. The adapter
has a conservative 32,768 maximum output setting. It does not opt into long
decode or silently increase budgets.

## Request lifecycle

```text
validate/hash -> upload -> wait for ACTIVE
  -> interactions.create(background=True, store=True)
  -> save returned ID -> poll interactions.get
  -> save result/steps/usage -> delete interaction and uploaded file
```

Background execution is documented for Argon. It requires stored interactions;
`background=True` with `store=False` is invalid. The CLI requests deletion after
saving a terminal response. Provider interaction retention and Files retention
are separate; deletion acceptance is recorded, not presented as independent
verification of physical deletion. See
[background execution](https://ai.google.dev/gemini-api/docs/background-execution).

One creation request is attempted. SDK 2.33.0 translates legacy retry settings
differently for Interactions, so `create_client()` disables retries in its
generated resource configuration. A mock HTTP 503 test checks that only one
request is sent. This small SDK-specific seam must be retested when upgrading.

If a creation request times out without an ID, the result records an unknown
outcome and retains the uploaded-file name; it does not submit a duplicate or
delete media that an unknown running job might still need. If polling fails
after an ID is known, the CLI attempts cancellation. Unconfirmed cancellation
leaves resources and identifiers available for recovery. Explicit validation or
authentication rejection allows file cleanup.

## Artifacts and observability

| Artifact | Contents |
|---|---|
| `prompt.txt` | Exact question prompt |
| `request.json` | Sanitized request settings and video reference |
| `result.json` | Source hash/duration, model, status, usage and cleanup outcomes |
| `interaction.json` | Latest sanitized provider response |
| `interaction-calls.jsonl` | Every create/get/cancel/delete response or error, with elapsed time |
| `file-calls.jsonl` | Existing Files-operation ledger |
| `analysis.md` | Text from returned `model_output` steps |

Artifacts remain in the local output folder, which should be under Git-ignored
`data/local/`. Secrets and URL query credentials are redacted. Provider steps
are retained, including opaque processing signatures; these are not a public
data export. Model output is evidence to inspect, not executable markup.

`processing_call` and `processing_result` indicate actual agentic processing.
The documented step schema does not necessarily disclose the precise intervals
visited, so the UI must not invent a detailed frame-navigation trace. Token
usage includes separate input, output, thought, tool-use and cache counters.
Use the provider total; do not assume all counters are additive. There is no
invoice-dollar calculation. See
[video processing](https://ai.google.dev/gemini-api/docs/video-understanding#agentic-video-understanding)
and the [Interactions schema](https://ai.google.dev/api/interactions-api).

## Hosting integration

The module exposes `create_video_interaction`, `get_video_interaction` and
`normalize_interaction`. Create/get each make one bounded request; they do not
poll internally. Hosted handlers should persist the provider ID in durable
storage, return promptly, and poll through later requests. The standalone CLI
does poll, so it should not be copied wholesale into a short-lived HTTP handler.

The caller remains responsible for authentication, job ownership, rate limits,
durable metadata, media storage and cleanup. A local successful call does not
deploy those capabilities to Vercel. The wrappers also do not prove all TRACER
features are implemented; see [TRACER_PARITY.md](TRACER_PARITY.md).

No agentic-specific input count is claimed. The existing Generate Content token
preflight is static/default tokenization and is not an estimate of which
segments an agentic request will actually load. A hosted application may use
that count as a conservative guard, but must label it accordingly.

## Verified synthetic run

On October 25, 2026, a six-second synthetic recording completed through this
adapter. The result is saved locally under
`data/local/agentic-synthetic-20261025-01/`.

| Measured item | Result |
|---|---|
| Source | 6.0 seconds; 6,659 bytes; no audio |
| Requested/returned model | `gemini-4-argon` |
| Provider status | `completed` |
| Submission | One create; returned in 0.747 seconds |
| Retrieval | Seven get calls; no resubmission |
| End-to-end time | 22.12 seconds, including upload/polling/cleanup |
| Returned steps | `user_input`, `processing_call`, `processing_result`, `thought`, `model_output` |
| Usage | 592 input, 143 output, 1,576 tool-use, 0 thought, 0 cached; 2,311 total |
| Tool-use modalities | 676 text tokens and 900 video tokens |
| Cleanup | File and interaction deletion accepted; not independently verified |
| Recorded failures | None |

The answer described red followed by blue and placed the transition around
00:03. This demonstrates the API, background lifecycle and navigation markers
on a tiny synthetic input. It does not establish accuracy on a hospital video,
performance on long recordings or a cost advantage over TRACER.

```bash
python -m pytest tests/test_agentic_video.py -q
```

The twelve offline tests cover request schema, no automatic create retry,
polling, SDK response normalization, text across output steps, source/result
persistence, rejection cleanup, uncertain outcomes, cancellation, incomplete
responses and secret redaction. They make no external model calls.
