# Hosted video jobs

The gated demo accepts a permitted recording and runs **whole-video inspection → independent clips → actual frames → supported crops**. Videos use Gemini background Interactions; frame and crop images use the same Argon model through GenerateContent. The Vercel deployment uses private Blob storage. An explicit local mode runs the same UI and workflow with private files on the operator's computer. Both modes reuse the parallel inspector's clip/frame prompts and validators. This workflow does not run TRACER, create an EHR, or establish clinical accuracy.

```text
Browser → team access code → HttpOnly owner session
        → reserve source hash + immutable request ID
        → direct upload to private Blob (2 GiB maximum)
        → ≤100 MiB: Vercel advances work; larger sources: verified local media worker
        → validate source → Gemini Files
        → whole-video background Interaction → validated event index
        → fixed selection: first eligible event in each source quarter
          ├─ clip 1 → clip Interaction → source frames → GenerateContent → supported crops
          ├─ clip 2 → …
          ├─ clip 3 → …
          └─ clip 4 → …
        → saved evidence + reported usage → provider cleanup
        → explicit Delete → remove source and derived Blob media
```

## Execution contract

`workflow: "parallel_inspection"` selects this workflow. `one_pass` remains available for saved clients and the earlier question-driven whole-video path. An optional user question focuses **only the whole-video index**. It is labeled as an exploratory request, not a verified fact or expected answer. Clip, frame and crop prompts remain independent of that question and the earlier narrative. This upload path is not a frozen benchmark arm; it receives no benchmark reference or score feedback.

The first pass reuses `DocumentaryAnalysis` and its strict validator with a neutral recording prompt. The selection policy is fixed before inference, although the optional question can influence the index it operates on: take the first non-transition event supported by visible or mixed evidence in each chronological source quarter, skip overlaps, and limit each interval to 300 seconds. Empty quarters stay empty. This selects up to four excerpts; it does not claim exhaustive coverage or choose the clinically most important event.

Each clip can propose up to four frame times. FFmpeg extracts actual source pixels and records the decoded timestamp, which may differ from the requested time. A frame pass inspects those images independently. A positive, in-bounds region is eligible only when the model reports visible manual action. Otherwise that branch ends without a crop or corrective model retry. Each eligible crop is inspected together with its parent frame. Crops are not generated or enhanced images.

At most **two provider requests are in flight**: two background video Interactions, or one video Interaction alongside one synchronous image request. Each poll advances one preparation/submission step or reads at most two running Interactions. An image step waits for one GenerateContent response, with a 60-second timeout and no retry; it is not a background Interaction. Media work is one bounded extraction per poll; provider deletion handles at most two workflow resources per poll. There is no fire-and-forget thread, fake completion percentage, Gemini Batch request, or Live API connection.

The new configuration uses high thinking, 32,768 output tokens for whole-video/clip calls, and high-resolution image input with 8,192 output tokens for frame/crop calls. Image continuation is disabled. The maximum graph has 25 generation attempts: one whole pass, four clip calls, four frame batches, and sixteen crops. Actual branches can be much smaller. Every stage saves its exact prompt, settings and API route, token estimate, returned model, validated output, and reported usage; image inputs also retain their artifact IDs and hashes. Unknown usage stays unknown; no invoice dollar cost is claimed.

## Limits and retention

- Accept only footage the uploader is permitted to process, without private patient data. A shared team access code is not institutional identity or a compliant clinical deployment.
- Source limits are **2 GiB, three hours, and 2,073,600 pixels per video frame**. Sources above 100 MiB require the explicitly configured local media worker; they are not downloaded or decoded inside Vercel Functions. Only self-contained MOV/MP4-family or Matroska/WebM containers are decoded. Playlists and external-track dependencies are rejected. These limits do not prove a three-hour source will finish within hosting resources.
- Source bytes go directly from the browser to private Blob, then to Gemini Files. The whole-video pass receives those original bytes. Selected clips are re-encoded; exact frames and crops use decoded original-source pixels. Hashes and source-time mappings are retained.
- Hosted FFmpeg commands time out after 75 seconds; probes have separate 20/30-second limits. Derived files cannot exceed 100 MiB, and a PNG cannot exceed 4 MiB. A large/complex recording can fail these limits. This is not a scalable transcoding service.
- Every generation attempts a `count_tokens` preflight. Video calls use Interactions agentic processing: the GenerateContent static/default estimate is recorded as **advisory**, with `enforced: false` and its reason. An excessive or unavailable estimate does not block that different API route; Interactions enforces its own actual context limit. Frame/crop calls use GenerateContent, so their count plus reserved output must fit the configured context limit, and a missing count fails closed. Both paths submit each generation at most once; an uncertain provider response is never retried automatically. Actual usage comes from the provider response. The task Details expose the estimate, enforcement rule and any measurement error.
- Video `background=True` requires `store=True`. Provider Files and video Interactions stay available until the whole workflow stops; polling then requests deletion. Image GenerateContent calls create no Files or Interactions resource in this implementation. Private source and derived media remain until explicit **Delete** or operator removal; gallery access itself is limited by the eight-hour session. State and result JSON remain for audit.
- **For sources up to 100 MiB, closing the page pauses orchestration, not an already submitted provider request.** Reopen with the same owner session/job token to resume. For larger sources, the local worker continues while its process is running; the page reads progress and displays artifacts as they are saved. This is an explicitly operated media worker, not a managed queue service or cleanup scheduler.

## Persistence and failure behavior

`hosted_storage.py` uses create-only records. Account claims allow one active job across the shared demo; per-job operation claims serialize advancing requests. Task submission/upload claims are written before their external side effects. Background IDs are saved immediately. Two independent saved IDs can run in parallel without parallel Flask workers.

A repeat request ID must match the original source hash, size, workflow, media kind and question. Polling reads saved IDs rather than creating a second generation. Invalid JSON, out-of-bounds timestamps, absent frames, or unsupported regions are preserved as incomplete/failed stages; the system does not repair clinical content or ask repeatedly until a preferred answer appears.

An interrupted operation or uncertain provider submission requires operator recovery. The API does not steal the claim or retry an operation that may have been billed. A provider ID/file name or image response returned before a storage failure is retained privately when possible; it is not mistaken for a provider rejection. An image timeout has no cancellable Interaction ID, so it stops automatic advancement and keeps its usage unknown. Cleanup cannot release a job with unknown resources. Explicit cancellation still stops known running interactions and queued branches when a peer has an unknown outcome. Cancellation intent is durable, so later polls cannot start new generations. Known returned output and usage are retained; unknown resources keep the job and active account claim blocked for operator recovery.

**Known access limitation:** the signed cookie and job capability expire after eight hours. Re-authentication preserves a still-valid owner session, but after session expiry it creates a new owner. That owner cannot retrieve or delete the earlier job's retained media; expired job capabilities also cannot control the old job. Recovery or removal then requires an operator. Files do not expire automatically, and an unfinished old job can keep the shared active slot occupied. Finish and delete media before access expires; this demo has no durable identity renewal or automatic retention cleanup. Upload grants expire after fifteen minutes for small sources and two hours for worker-sized sources. A verified completion callback removes an upload that arrives after cancellation or an explicit media-deletion request. Completed parallel jobs retain their source for playback; legacy one-pass jobs still clean it up. The callback cannot guarantee recovery from permanently lost callbacks.

## HTTP contract

All routes enforce the configured origin and host (or exact Vercel deployment URL). Mutation requests require `Origin`; no public CORS is enabled. Job actions require the owner session and `X-Argon-Job-Token`. Keep tokens out of URLs and logs.

| Route | Behavior |
|---|---|
| `GET /api/hosted/config` | Supported workflows, model, bounds, session status and scheduling limitation. |
| `POST /api/hosted/session` | `{access_code}` creates a Secure, HttpOnly, SameSite=Strict owner cookie. |
| `GET /api/hosted/active-job` | Recovers the same owner's active job after navigation. Its capability expires with the existing owner session. Other owners' jobs are not returned. |
| `POST /api/hosted/jobs` | `{filename,size_bytes,source_sha256,workflow,question?,media_kind?,request_id,rights_confirmed:true}` reserves a job and scoped upload capability. |
| `POST /api/hosted/jobs/{id}/upload-grant` | Reissues a scoped upload grant before processing starts. The browser must reselect the identical source; a completed immutable upload is reused. An interrupted upload restarts, rather than resuming individual multipart chunks. |
| `POST /api/upload-token` | Existing Vercel Blob client-upload token exchange. |
| `POST /api/hosted/jobs/{id}/start` | For a small source, validates and transfers bytes to Gemini Files. For a large source, records `worker-requested.json`; an operator worker validates its exact local original and executes the same start route. |
| `GET /api/hosted/jobs/{id}` | Advances small-source work. For a worker job, returns persisted progress without starting provider or media work. |
| `GET /api/hosted/jobs/{id}/media/{artifact_id}` | Owner-cookie-authenticated clip/frame/crop bytes; supports one HTTP range of at most 4 MiB. No private Blob URL or query token is exposed. |
| `DELETE /api/hosted/jobs/{id}` | Cancels small-source work or queues cancellation for an active worker job. The worker checks cancellation before each step. Released jobs can delete retained Blob media directly. Original result JSON is preserved. |

New polling responses add `workflow`, `tasks`, `artifacts`, `selection`, `protocol`, `progress`, `usage`, and `media_retained`. Each task has an ID, kind, real status, validated `result`, prompt/settings, usage and any sanitized error. Artifact records contain hashes, measured source times, pixel bounds and authenticated `media_url`. Task kinds are `whole_video`, `clip`, `frames`, `crop`; stages are `whole_video`, `clips`, `frames`, `crops`, `finished`, `attention_required` plus upload stages. Task totals grow only when validated parent outputs establish their children. `released` means the active account slot is free; it does not mean saved media was deleted.

The new API never returns opaque provider signatures, private resource URLs, internal paths, or inline image payloads. Full normalized provider responses stay in private state. The media proxy bounds each response below Vercel's 4.5 MB limit; currently it may read preceding Blob bytes for a range seek, so seeking near the end is not bandwidth-optimal.

## Operating the large-source worker

`scripts/hosted_worker.py` reuses `create_app`, the existing authenticated routes and cross-process operation claims. It processes only the latest active job with an explicit browser queue marker and an exact match to the operator-supplied source SHA-256, size and suffix. It does not choose an arbitrary local path from a remote request. By default, state and derived media use the same private Blob store; reads of that reserved original resolve to the verified local file. `--store-dir` explicitly selects local storage instead. The original is copied and hashed incrementally into private temporary files and is never modified or deleted.

The worker needs the same private environment configuration as the hosted project: `GEMINI_API_KEY`, `ARGON_SESSION_SECRET`, `ARGON_DEMO_ACCESS_CODE`, and `BLOB_READ_WRITE_TOKEN` (or `VERCEL_BLOB_READ_WRITE_TOKEN`). Load these through the existing private configuration; do not put values in a command, ticket or repository.

```sh
python -m scripts.hosted_worker \
  --source "$RECORDING_SOURCE" \
  --sha256 "$RECORDING_SHA256" \
  --size-bytes "$RECORDING_BYTES" \
  --out data/local/full-surgery-worker-new-attempt
```

Set the three `RECORDING_` variables from the verified source manifest before running this example. They contain the file path, SHA-256 and exact byte count, not credentials.

An optional `--job` pins the worker to one known job ID. Without it, it waits up to 15 minutes for the matching browser-queued active job. Use a new output directory for every worker attempt; the progress snapshots are immutable. It never automatically retries an uncertain upload or generation. A known saved upload is polled rather than uploaded again. `worker-started.json` records verified source metadata, and `worker-cancel-requested.json` stops new work before the next API step.

The original Files upload uses a 1,200-second HTTP timeout and one attempt, because it does not run inside a Vercel request. Background video operations and synchronous image calls retain their explicit 60-second HTTP deadlines; the background video computation itself can continue longer.

## Local fallback when Blob is unavailable

On October 25, 2026, the configured Vercel Blob store was suspended and authenticated reads returned HTTP 403. The full-surgery cloud upload did not complete or start its Gemini analysis. That production attempt remains separate from the new local run; a local result does not establish that the production storage problem is fixed.

The fallback serves the existing website at **http://127.0.0.1:8100/analyze/**. The UI, job state and derived clips/frames/crops stay on the operator's computer. **The worker still sends the complete original recording to Google Gemini**, followed by selected clips and source images. This is local orchestration and storage, with remote model inference. Vercel Blob is not used in this mode.

```text
Loopback browser → select recording and verify SHA-256
                 → reserve the prepared source → durable local queue marker
Local worker     → exact verified original → Gemini Files → whole-video analysis
                 → selected clips → frames → crops
                 → immutable local state and evidence files
Loopback browser ← progress and playable evidence as each stage is saved
```

Build the website once with `node web/build.mjs`. Load `GEMINI_API_KEY`, `ARGON_SESSION_SECRET` and `ARGON_DEMO_ACCESS_CODE` privately in both terminal environments. Blob credentials are not needed for this fallback. Use a new private store directory for each separate experiment, and the **same directory and original-source variables in both commands**.

Terminal 1 serves the UI and queues work; it never runs the model:

```sh
python -m scripts.serve_hosted_local \
  --source "$RECORDING_SOURCE" \
  --sha256 "$RECORDING_SHA256" \
  --size-bytes "$RECORDING_BYTES" \
  --store-dir data/local/full-surgery-local-new-run
```

Terminal 2 executes the queued run and saves progress snapshots:

```sh
python -m scripts.hosted_worker \
  --source "$RECORDING_SOURCE" \
  --sha256 "$RECORDING_SHA256" \
  --size-bytes "$RECORDING_BYTES" \
  --store-dir data/local/full-surgery-local-new-run \
  --origin http://127.0.0.1:8100 \
  --out data/local/full-surgery-local-new-run-snapshots
```

Open the local demo, unlock it with the configured access code, and select the matching original. The browser checks its hash and size; `source_transport: "verified_local"` skips a redundant upload because the worker already has those exact verified bytes. Clicking Analyze creates the explicit queue marker. The worker then uses the same workflow as the hosted path, and the gallery updates as artifacts appear. Keep the worker running; closing the browser does not stop it. The local server binds only to loopback, and this run is not available through the public Vercel URL.

For a second recording in parallel, leave the first server and worker running. Set the `SECOND_RECORDING_` variables from that recording's verified manifest, use a separate store and snapshot directory, and match the second worker's origin to the server's port:

```sh
# Second browser server, in its own terminal.
python -m scripts.serve_hosted_local \
  --source "$SECOND_RECORDING_SOURCE" \
  --sha256 "$SECOND_RECORDING_SHA256" \
  --size-bytes "$SECOND_RECORDING_BYTES" \
  --store-dir data/local/second-recording-new-run \
  --port 8101

# Second worker, in another terminal.
python -m scripts.hosted_worker \
  --source "$SECOND_RECORDING_SOURCE" \
  --sha256 "$SECOND_RECORDING_SHA256" \
  --size-bytes "$SECOND_RECORDING_BYTES" \
  --store-dir data/local/second-recording-new-run \
  --origin http://127.0.0.1:8101 \
  --out data/local/second-recording-new-run-snapshots
```

Open **http://127.0.0.1:8101/analyze/** for that recording. Keep the same privately loaded access code and session secret in both servers and workers: browser cookies share the host across ports. Job controls remain bound to the exact origin and each experiment's separate store. Port 8100 remains the default; choosing another port never changes the loopback-only bind. Each worker has its own concurrency limit, so two workers can together make up to four model requests at once, subject to the provider's account limits.

`LocalFileStore` publishes JSON and media atomically without overwriting prior files. Store directories use mode `0700`, files use `0600`, and traversal and symlinks are rejected. Cancellation and cleanup use the same durable markers and operation locks. Delete removes derived evidence through the store interface; the operator's original recording remains untouched. Earlier cloud runs are not imported, rewritten or silently resumed by these commands.

### Recover a completed response that failed index parsing

If Gemini completed the whole-video request but its index failed local parsing,
do not repeat the paid request automatically. `scripts.recover_hosted_index`
validates the saved response with the current parser and forks a new local job.
It requires the original run to be incomplete and released, the same verified
source, and confirmed cleanup of the original provider resources. It cannot
recover missing responses or unresolved provider outcomes.

```sh
python -m scripts.recover_hosted_index \
  --store-dir "$RECORDING_STORE" --source "$RECORDING_SOURCE" \
  --sha256 "$RECORDING_SHA256" --size-bytes "$RECORDING_BYTES" \
  --from-job "$ORIGINAL_JOB_ID" --request-id "$NEW_RECOVERY_REQUEST_ID" \
  --origin http://127.0.0.1:8100
```

The default is validation only. Review the disclosed format repairs, then add
`--apply` to reserve and queue a new job. Start the normal worker with that new
job ID and a new snapshot directory. No original result is overwritten. The
new job retains the raw response and hashes of every original file; it inherits
no active provider resources. Its token total counts new clip, frame and crop
requests, while the original first-pass usage is reported separately as reused.
Technical ID normalization does not change observations, timestamps or labels.

## Deployment and verification

Server-only configuration remains `GEMINI_API_KEY`, `ARGON_DEMO_ACCESS_CODE`, `ARGON_SESSION_SECRET`, and Blob credentials. `ARGON_ALLOWED_ORIGIN` defaults to production. `vercel.json` routes the API to a Python function with a 300-second configured maximum; dependencies live in `pyproject.toml` and `scripts/**` is included. No secret belongs in the frontend bundle.

```sh
pytest tests/test_hosted_api.py tests/test_hosted_workflow.py tests/test_hosted_media.py tests/test_hosted_request_cache.py
node --test tests/test_upload_token.mjs
```

Offline tests exercise the full graph, two in-flight calls, idempotency/restart, uncertain create and persistence failures, no-crop branches, invalid index bounds, cancellation/retention, owner isolation, ranges, and no private trace leakage. Real FFmpeg fixtures verify decoded source timestamps, audio, pixel-exact crops, resolution/container limits and exclusive boundaries. Deployment and an actual provider run must be checked separately; these tests alone do not establish either.

On October 25, the original hosted run's image stages returned HTTP 400: the Argon agent route did not enable image input. A separately recorded reproduction confirmed that error. The same four real surgical frames and prompt then completed through `gemini-4-argon` GenerateContent in **33.17 seconds, 7,805 reported tokens**, with strict frame validation and no trace-recording errors. Both attempts remain saved privately. This verifies the image route; it is not a claim that the original failed hosted job completed or that all future images will finish within the timeout.

Sources: [Vercel function limits](https://vercel.com/docs/functions/limitations), [private Blob client uploads](https://vercel.com/docs/vercel-blob/client-upload), [Gemini background execution](https://ai.google.dev/gemini-api/docs/background-execution), [image understanding](https://ai.google.dev/gemini-api/docs/image-understanding). Generic Interactions image support does not establish image support on the Argon agent route; the recorded rejection above is the route-specific evidence.
