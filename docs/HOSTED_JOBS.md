# Hosted video jobs

The gated Vercel demo accepts a permitted recording and runs **whole-video inspection → independent clips → actual frames → supported crops**. Videos use Gemini background Interactions; frame and crop images use the same Argon model through GenerateContent. Private Blob storage and the local parallel inspector's clip/frame prompts and validators are shared. This workflow does not run TRACER, create an EHR, or establish clinical accuracy.

```text
Browser → team access code → HttpOnly owner session
        → reserve source hash + immutable request ID
        → direct upload to private Blob (100 MiB maximum)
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

The new configuration uses high thinking, 16,384 output tokens for whole-video/clip calls, and high-resolution image input with 8,192 output tokens for frame/crop calls. Image continuation is disabled. The maximum graph has 25 generation attempts: one whole pass, four clip calls, four frame batches, and sixteen crops. Actual branches can be much smaller. Every stage saves its exact prompt, settings and API route, token estimate, returned model, validated output, and reported usage; image inputs also retain their artifact IDs and hashes. Unknown usage stays unknown; no invoice dollar cost is claimed.

## Limits and retention

- Accept only footage the uploader is permitted to process, without private patient data. A shared team access code is not institutional identity or a compliant clinical deployment.
- Source limits are **100 MiB, three hours, and 2,073,600 pixels per video frame**. Only self-contained MOV/MP4-family or Matroska/WebM containers are decoded. Playlists and external-track dependencies are rejected. These limits do not prove a three-hour source will finish within hosting resources.
- Source bytes go directly from the browser to private Blob, then to Gemini Files. The whole-video pass receives those original bytes. Selected clips are re-encoded; exact frames and crops use decoded original-source pixels. Hashes and source-time mappings are retained.
- Hosted FFmpeg commands time out after 75 seconds; probes have separate 20/30-second limits. Derived files cannot exceed 100 MiB, and a PNG cannot exceed 4 MiB. A large/complex recording can fail these limits. This is not a scalable transcoding service.
- Every generation gets a `count_tokens` preflight. It is a static/default estimate, not a forecast of agentic navigation usage. It conservatively rejects a count plus reserved output above the model context limit. Actual usage comes from the provider response.
- Video `background=True` requires `store=True`. Provider Files and video Interactions stay available until the whole workflow stops; polling then requests deletion. Image GenerateContent calls create no Files or Interactions resource in this implementation. Private source and derived media remain until explicit **Delete** or operator removal; gallery access itself is limited by the eight-hour session. State and result JSON remain for audit.
- **Closing the page pauses orchestration, not an already submitted provider request.** Reopen with the same owner session/job token to resume. There is no unattended queue worker, cleanup scheduler, or orphan sweep. This remains a supervised demo.

## Persistence and failure behavior

`hosted_storage.py` uses create-only records. Account claims allow one active job across the shared demo; per-job operation claims serialize advancing requests. Task submission/upload claims are written before their external side effects. Background IDs are saved immediately. Two independent saved IDs can run in parallel without parallel Flask workers.

A repeat request ID must match the original source hash, size, workflow, media kind and question. Polling reads saved IDs rather than creating a second generation. Invalid JSON, out-of-bounds timestamps, absent frames, or unsupported regions are preserved as incomplete/failed stages; the system does not repair clinical content or ask repeatedly until a preferred answer appears.

An interrupted operation or uncertain provider submission requires operator recovery. The API does not steal the claim or retry an operation that may have been billed. A provider ID/file name or image response returned before a storage failure is retained privately when possible; it is not mistaken for a provider rejection. An image timeout has no cancellable Interaction ID, so it stops automatic advancement and keeps its usage unknown. Cleanup cannot release a job with unknown resources. Explicit cancellation still stops known running interactions and queued branches when a peer has an unknown outcome. Cancellation intent is durable, so later polls cannot start new generations. Known returned output and usage are retained; unknown resources keep the job and active account claim blocked for operator recovery.

**Known access limitation:** the signed cookie and job capability expire after eight hours. Re-authentication preserves a still-valid owner session, but after session expiry it creates a new owner. That owner cannot retrieve or delete the earlier job's retained media; expired job capabilities also cannot control the old job. Recovery or removal then requires an operator. Files do not expire automatically, and an unfinished old job can keep the shared active slot occupied. Finish and delete media before access expires; this demo has no durable identity renewal or automatic retention cleanup. Upload grants expire after fifteen minutes. A verified completion callback removes an upload that arrives after cancellation or an explicit media-deletion request. Completed parallel jobs retain their source for playback; legacy one-pass jobs still clean it up. The callback cannot guarantee recovery from permanently lost callbacks.

## HTTP contract

All routes enforce the configured origin and host (or exact Vercel deployment URL). Mutation requests require `Origin`; no public CORS is enabled. Job actions require the owner session and `X-Argon-Job-Token`. Keep tokens out of URLs and logs.

| Route | Behavior |
|---|---|
| `GET /api/hosted/config` | Supported workflows, model, bounds, session status and scheduling limitation. |
| `POST /api/hosted/session` | `{access_code}` creates a Secure, HttpOnly, SameSite=Strict owner cookie. |
| `POST /api/hosted/jobs` | `{filename,size_bytes,source_sha256,workflow,question?,media_kind?,request_id,rights_confirmed:true}` reserves a job and scoped upload capability. |
| `POST /api/upload-token` | Existing Vercel Blob client-upload token exchange. |
| `POST /api/hosted/jobs/{id}/start` | Validates Blob bytes/hash/container/duration and uploads the original to Gemini Files. |
| `GET /api/hosted/jobs/{id}` | Advances bounded work and returns persisted progress. |
| `GET /api/hosted/jobs/{id}/media/{artifact_id}` | Owner-cookie-authenticated clip/frame/crop bytes; supports one HTTP range of at most 4 MiB. No private Blob URL or query token is exposed. |
| `DELETE /api/hosted/jobs/{id}` | Cancels known active work, requests provider cleanup, and removes source/derived media. It preserves a completed run's original result. Repeat/poll if cleanup is pending. |

New polling responses add `workflow`, `tasks`, `artifacts`, `selection`, `protocol`, `progress`, `usage`, and `media_retained`. Each task has an ID, kind, real status, validated `result`, prompt/settings, usage and any sanitized error. Artifact records contain hashes, measured source times, pixel bounds and authenticated `media_url`. Task kinds are `whole_video`, `clip`, `frames`, `crop`; stages are `whole_video`, `clips`, `frames`, `crops`, `finished`, `attention_required` plus upload stages. Task totals grow only when validated parent outputs establish their children. `released` means the active account slot is free; it does not mean saved media was deleted.

The new API never returns opaque provider signatures, private resource URLs, internal paths, or inline image payloads. Full normalized provider responses stay in private state. The media proxy bounds each response below Vercel's 4.5 MB limit; currently it may read preceding Blob bytes for a range seek, so seeking near the end is not bandwidth-optimal.

## Deployment and verification

Server-only configuration remains `GEMINI_API_KEY`, `ARGON_DEMO_ACCESS_CODE`, `ARGON_SESSION_SECRET`, and Blob credentials. `ARGON_ALLOWED_ORIGIN` defaults to production. `vercel.json` routes the API to a Python function with a 300-second configured maximum; dependencies live in `pyproject.toml` and `scripts/**` is included. No secret belongs in the frontend bundle.

```sh
pytest tests/test_hosted_api.py tests/test_hosted_workflow.py tests/test_hosted_media.py tests/test_hosted_request_cache.py
node --test tests/test_upload_token.mjs
```

Offline tests exercise the full graph, two in-flight calls, idempotency/restart, uncertain create and persistence failures, no-crop branches, invalid index bounds, cancellation/retention, owner isolation, ranges, and no private trace leakage. Real FFmpeg fixtures verify decoded source timestamps, audio, pixel-exact crops, resolution/container limits and exclusive boundaries. Deployment and an actual provider run must be checked separately; these tests alone do not establish either.

On October 25, the original hosted run's image stages returned HTTP 400: the Argon agent route did not enable image input. A separately recorded reproduction confirmed that error. The same four real surgical frames and prompt then completed through `gemini-4-argon` GenerateContent in **33.17 seconds, 7,805 reported tokens**, with strict frame validation and no trace-recording errors. Both attempts remain saved privately. This verifies the image route; it is not a claim that the original failed hosted job completed or that all future images will finish within the timeout.

Sources: [Vercel function limits](https://vercel.com/docs/functions/limitations), [private Blob client uploads](https://vercel.com/docs/vercel-blob/client-upload), [Gemini background execution](https://ai.google.dev/gemini-api/docs/background-execution), [image understanding](https://ai.google.dev/gemini-api/docs/image-understanding). Generic Interactions image support does not establish image support on the Argon agent route; the recorded rejection above is the route-specific evidence.
