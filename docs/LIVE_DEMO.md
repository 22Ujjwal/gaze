# Run a new video locally

The local app accepts one recording and an optional question, runs the existing
whole-video Argon analyzer, and displays the actual result. This is analysis of
an uploaded recording, not a live camera stream. The public site separately
provides a [hosted analysis route](HOSTED_JOBS.md) and a saved TRACER viewer;
this document describes the local app.

After installing the repository's Python dependencies, load `GEMINI_API_KEY`
privately into the environment and run:

```bash
.venv/bin/python scripts/serve_live.py --port 8098
```

Open <http://127.0.0.1:8098/live/>. Choose a supported video and identify it as
general, fictional or synthetic. An optional question can contain up to 2,000
characters. With no question, Argon produces a chronological scene summary.
Use shareable demonstration footage; this local app is not a patient-data
processing service.

## What happens

```text
Browser upload -> bounded media validation -> SQLite job queue
  -> one worker -> existing analyze_full_video function
  -> Files upload -> processing -> token preflight -> generation -> cleanup
  -> saved answer, source metadata, settings and usage -> browser
```

The accepted file is analyzed in full, without trimming or transcoding. The app
limits each recording to **100 MiB and 10 minutes**, with one active job and two
waiting jobs. These are application limits, not Argon's full capabilities.
Media probing has a 30-second timeout. The analyzer retains its existing token
preflight, generation limit and provider timeout. Phases reflect actual callbacks;
there is no invented progress percentage or estimated bill.

The optional question, exact prompt, response, source hash, model settings, usage
and cleanup outcome are saved. Incomplete output is labeled incomplete. A
recording or question change with the same request identifier is rejected;
retrying identical inputs with that identifier returns the existing job.

## Persistence and access

Jobs are stored in `data/local/live/jobs.sqlite`; recordings and analyzer results
live under generated job IDs in `data/local/live/jobs/`. Original filenames are
not used as storage paths. These directories are Git-ignored and remain local
until their owner removes them. There is no automatic local retention policy.

The server runs on macOS/Linux and binds only to `127.0.0.1`. It checks the HTTP host and request origin,
rejects cross-site browser requests and requires an Origin header for uploads.
It is a **single-user local application**, not an authenticated multi-user
service. Do not expose it through a public tunnel. The browser never receives
the Gemini key, raw provider error bodies or a local filesystem path.

Restarting the server marks waiting/running jobs interrupted and preserves their
files. It does not silently repeat billable work. A new attempt needs a new
submission. If the process is terminated during a provider call, the analyzer's
cleanup block may not finish; the original ledger remains available for checking
upload cleanup. A successful deletion response means API acceptance, not an
independent provider-retention guarantee.

On macOS/Linux, an exclusive process lock allows only one server to own a data
directory. A second launch fails before changing job states, even on a different
port. Shutdown keeps that lock while an active worker finishes; process exit
releases it automatically. The `worker.lock` file can remain on disk and is not
itself evidence of an active process. Do not delete it while the server runs.

## API

| Endpoint | Behavior |
|---|---|
| `GET /api/config` | Model, application bounds and supported recording types |
| `POST /api/jobs` | Multipart `file`, `question`, `media_kind`, `request_id`; returns job ID and URLs |
| `GET /api/jobs/{id}` | State, actual phase, timestamps and safe failure code; `/status` is an alias |
| `GET /api/jobs/{id}/result` | Saved analysis and result metadata; 202 while waiting/running |
| `GET /api/jobs/{id}/media` | Source recording with byte-range playback |

States are `queued`, `running`, `completed`, `incomplete`, `failed` and
`interrupted`. The UI uses the API's job ID to recover status after a page reload.
Polling a finished job makes no additional model call.

## Verification

```bash
.venv/bin/python -m pytest tests/test_serve_live.py -q
```

Tests use fake model execution and a generated video. They check request limits,
actual media validation, single-worker execution, idempotency, origin/host checks,
filename handling, private result playback, failure messages, incomplete output
and restart behavior. A 14 MiB multipart regression case covers file data crossing
Werkzeug's read buffers: the previous 64 KiB form-memory setting could reject a
valid upload when an incomplete boundary or CR/LF remained buffered. The parser
now has 512 KiB of form memory; the separate 100 MiB file limit and 2,000-character
question limit still apply. Tests make no external API calls. The frontend tests
verify sanitized Markdown, timestamp seeking and rejection of executable markup.

A separate [hosted implementation](HOSTED_JOBS.md) now provides team access,
private Blob storage and session-bound whole-video jobs. Its 100 MiB / three-hour
bounds differ from this local app. [Production verification](VERIFICATION_2026-10-25.md)
covers a synthetic recording and the complete fictional SNL source; it does not
validate multi-hour recordings or a clinical service. Local success alone does
not establish hosted behavior.

## Verified browser runs — October 25, 2026

Both were submitted through the local upload UI, with one generation each.
The original saved CLI/TRACER runs were preserved.

| Source | Result | Provider-reported tokens |
|---|---|---|
| Generated 6-second red/blue fixture | Correctly identified red first and the switch to blue at 00:03 | 664 input + 64 output = 728 total |
| Complete 218.87-second MAHAspital–SNL file, with audio | Returned a timestamped answer to a new sequence question; no independent accuracy score | 23,249 input + 1,265 output = 24,514 total |

Both reported `gemini-4-argon`, `STOP`, zero recording errors and accepted
Files API deletion requests. Generation used static video at 1 FPS, medium
resolution and medium thinking. No invoice cost or independent deletion
verification is claimed.

Browser checks covered submission, actual processing phases, timestamp seeking,
reload during processing, completed-result restoration and restored question/type.
Testing the larger source exposed a multipart parser memory-limit bug; it was
fixed and covered by a 14 MiB regression test before that run completed.
A separate ownership-lock regression prevents a second local server from
marking another server's active jobs interrupted.
