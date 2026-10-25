# Whole-video Argon baseline

The minute-based TRACER workflow and the whole-video baseline answer different
engineering questions. TRACER builds a searchable timeline and retrieves evidence
for later questions. `scripts/analyze_full_video.py` sends the original video in
one generation request so Argon can describe events across the full recording.
Neither result is a clinical benchmark score.

## What the model actually supports

Google documents `gemini-4-argon` with a **1,048,576-token unified window** shared
by input, thinking and output. It accepts video and audio and supports function
calling, structured output and agentic video. Explicit context caching is not
supported; implicit caching is available. A million-token window is a capacity
limit, not evidence that the model observes every frame or understands every
event. [Model specification](https://ai.google.dev/gemini-api/docs/models/gemini-4-argon)

The model card reports long-context and video benchmark results, but also lists
hallucinations and occasional latency/timeouts as limitations. Those evaluations
do not establish accuracy for hospital scenes or patient outcomes. We need our
own timestamped reference annotations and held-out questions before making an
accuracy claim. [Model card](https://deepmind.google/models/model-cards/gemini-4-argon/)

Google distinguishes two video modes:

| Mode | How it reads the video | Use here |
| --- | --- | --- |
| Static | Samples frames at a configured rate across the video, with audio | Default for our 3:39 scene and broad summary |
| Agentic | Selectively loads transcripts, frames and audio while navigating the timeline | Optional experiment for longer videos and targeted questions |

Google recommends static processing for short videos and broad summaries. Its
default is one frame per second. Agentic mode can reduce loaded content on long
videos, but can add overhead on short clips. To verify agentic navigation, inspect
returned `MEDIA_PROCESSING` tool-call and tool-response parts; setting the request
flag alone is insufficient. The ledger preserves those parts.
[Generate Content video guide](https://ai.google.dev/gemini-api/docs/generate-content/video-understanding)

## Run it

Install the existing project requirements and provide `GEMINI_API_KEY` through
your shell or secret manager. Do not put a key in a command argument, source file,
or browser bundle. From the repository root:

```bash
python scripts/analyze_full_video.py \
  --video data/local/source-media/FUBVuvstPCs.mp4 \
  --out data/local/mahaspital-whole-argon-20261025 \
  --media-kind fictional
```

Use a new output folder for every run. The CLI refuses to overwrite existing
results. The sample is **MAHAspital – SNL**, fictional edited comedy, not a real
patient. `--media-kind` identifies `fictional`, `synthetic`, or `general` public
demonstration media. General media is not assumed to be fictional, edited,
continuous or clinical. No EHR or diagnostic reference is created.

Add a question to request a focused answer instead of the default summary:

```bash
python scripts/analyze_full_video.py \
  --video data/local/source-media/FUBVuvstPCs.mp4 \
  --out data/local/mahaspital-question-001 \
  --media-kind fictional \
  --question "What changes between the opening and closing scenes?"
```

Questions must contain 1–2,000 characters. The normalized question is saved in
`result.json`, and `prompt.txt` contains the exact submitted prompt. Without a
question, fictional/synthetic runs retain the original measured summary prompt.
General videos use a prompt grounded in visible and audible evidence, with no
assumed patient history or invented medical conclusions.

Workers can reuse `analyze_full_video(..., question=None, on_progress=None)`.
The optional callback receives one phase string at each operation boundary:
`validating`, `uploading`, `processing`, `counting`, `generating`, `cleanup`.
These are real stages, not percentage estimates. Callback exceptions are captured
in `progress_callback_errors`; they do not replace model errors or prevent file
cleanup. The worker owns job completion/failure status and any UI updates.

```text
Original audiovisual file (unchanged, complete)
  -> source duration, size and SHA-256
  -> Gemini Files upload -> wait for ACTIVE
  -> count_tokens -> check input + reserved output against context capacity
  -> one generate_content request
  -> analysis.md + result.json + model-calls.jsonl
  -> request deletion of this upload (also after failures)
```

The current settings are explicit: `gemini-4-argon`, v1beta, static processing,
1 FPS, medium media resolution, medium thinking and 8,192 maximum thinking/output
tokens. Other sampling settings use provider defaults. The CLI disables automatic
continuation and HTTP retries; a failure stays visible rather than silently
creating extra generation attempts. The SDK timeout is 20 minutes.

Google's recommended default thinking level is medium. Its recent SDKs can
automatically continue long generations, so we disable that feature to keep this
baseline bounded. A truncated response is saved as `incomplete`, not a successful
full analysis. [Argon API settings](https://ai.google.dev/gemini-api/docs/generate-content/latest-model)

`--processing agentic` requests the alternative mode. `--fps` only changes static
processing; it does not control the model's agentic navigation. This synchronous
adapter is intended for a bounded demonstration. Long-running job queues and
streamed progress remain separate work.

## Storage, measurements and limits

The entire original file is uploaded once per run; audio is not stripped and no
minute clips or source offsets are passed. This is Files API transport, **not
GCS**. The adapter conservatively caps uploads at 2 GB. Google's Files guide says
uploads expire after 48 hours; we also request deletion immediately. A successful
delete response means the API accepted deletion, not that we independently
verified all provider retention behavior. Cleanup failures remain in the result.
[Files API](https://ai.google.dev/gemini-api/docs/files)

The token preflight is a guard, not a promise about final usage. The tested
`count_tokens` endpoint rejects per-part media resolution, so the adapter uses
its default tokenizer for the estimate and sets medium resolution on the
generation configuration. Agentic navigation can also add tool-use tokens.
Inspect the response's complete
usage metadata and served model version. The result does not invent an API dollar
cost, count absent usage counters as zero, or label an alias an immutable snapshot.
`model-calls.jsonl` contains the sanitized request, response, upload/delete outcomes
and source fingerprint. Local artifacts persist until removed by their owner and
remain under the Git-ignored `data/local/` directory.

The offline tests verify whole-file transfer, no trimming, one generation call,
context rejection, stale-output rejection, cleanup on processing/model failure,
visible cleanup failure, truncation status and missing-usage handling. They do not
test the quality of a live model's scene analysis. Run them with:

```bash
python -m pytest -q tests/test_analyze_full_video.py
```

## Measured demonstration — October 25, 2026

The whole-file run on the supplied public SNL video completed. The local file is
218.87 seconds long (the video's public metadata rounds this to 219 seconds) and
14,419,308 bytes. Its original audio and video were uploaded together without
trimming or transcoding.

| Measurement | Observed value |
| --- | --- |
| Requested / returned model | `gemini-4-argon` / `gemini-4-argon` |
| Generation calls | 1 |
| Input tokens | 23,205 |
| Output tokens | 1,231 |
| Total tokens | 24,436 |
| Generation latency | 27.25 seconds |
| Finish reason | `STOP` |
| Upload / delete request | Both accepted |
| Ledger recording errors | 0 |

The response described 12 timestamped events spanning the opening through the
end screen. Timestamps and event accuracy have not received reference annotation
or independent review. Some short quotations and labels remained despite the
prompt requesting paraphrases. The reported model name is an alias, not an
immutable version guarantee.

Artifacts remain in the ignored local folder
`data/local/mahaspital-whole-argon-20261025-v2/`. The earlier failed token-preflight
run is preserved separately. This single broad summary does **not** establish a
cost or quality win over the earlier TRACER build plus two interactive questions:
those runs performed different work. A comparison needs matched questions and
the same evaluation rules.
