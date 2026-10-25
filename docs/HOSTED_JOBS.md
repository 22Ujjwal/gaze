# Hosted video jobs

The Vercel frontend can submit a new demonstration video to **Gemini Argon agentic processing**. This is a separate whole-video path alongside the existing TRACER timeline. It does not run the TRACER perception pipeline or create a patient record.

```text
Browser → unlock with team access code → HttpOnly session cookie
        → reserve job, source SHA-256 and question
        → scoped upload token → private Vercel Blob (video bytes)
        → start → validate bytes/duration → Gemini Files upload
        → poll → Files ACTIVE → static token estimate → one background Interaction
        → poll → actual result, processing steps and usage
        → persist result → request deletion of Files input, Interaction and Blob input
```

The API reuses `scripts/agentic_video.py`, `build_prompt()` and the existing FFmpeg inspector. Argon owns background inference; Vercel handles short upload, validation, submission and polling requests. There is no serverless worker thread, local SQLite database, invented progress percentage or automatic retry of model submission.

## Boundaries

- Only permitted demonstration footage without patient data. The shared access code gates spending; it is not institutional authentication or a patient-data deployment.
- The first hosted version accepts up to **100 MiB and three hours**, whichever limit is reached first. These are enforced limits, not evidence that three-hour videos have been validated. Long uploads must also survive transfer and validation inside Vercel's 300-second Hobby function limit.
- Browser uploads go directly to **private Blob**, bypassing the function's 4.5 MB request-body limit. Python then copies the source to Gemini Files. The original audiovisual file is not trimmed or transcoded.
- Before generation, `count_tokens` checks the original file and prompt against the 1,048,576-token context limit, reserving 8,192 output tokens. This is a **static/default tokenization estimate**, not a prediction of Argon's navigation usage. It may conservatively reject material that agentic processing could otherwise handle. Reported usage comes from the completed Interaction; dollar cost remains unverified.
- `background=True` requires `store=True`. Gemini therefore retains an Interaction until deletion or its provider retention period. The browser must keep polling or explicitly cancel for our cleanup requests to run. Closing the tab is not a cleanup scheduler. Private result/state records remain in Blob.
- Upload grants expire after 15 minutes and cannot be revoked individually after issuance. A grant only permits its exact path, content type and reserved byte limit, without overwriting. A verified Blob completion callback deletes media that finishes uploading after the job was cancelled or completed. This first version has no scheduled orphan sweep if callback delivery permanently fails. Do not use it for sensitive footage.

## State and failure behavior

`scripts/hosted_storage.py` writes create-only JSON records. Neither a resumed request nor a later run overwrites a result. The actual Blob service was checked for duplicate-create refusal and preservation of the first record.

A sequence of immutable account claims permits **one active job across the shared demo account**. Per-job operation claims serialize starts, polls and cancellation. Submission has its own exclusive marker, written before requesting inference. A reused request ID must match the original file SHA-256, size, media kind and question.

If a function stops after claiming an operation, or submission may have succeeded without returning an ID, the job remains blocked for operator recovery. The system does not automatically retry and risk a second billed generation. Cleanup only releases the active slot after known resources have been removed or reported absent. An uncertain Files upload remains explicitly unresolved.

There is no unattended recovery daemon. A lost session or expired job token needs operator assistance; the shared code is not a durable user identity. This deliberately small implementation is appropriate for a supervised hackathon demo, not a multi-user production service.

## HTTP contract

All routes require the exact configured origin/host (or Vercel's exact deployment URL), with no public CORS. Mutation requests require `Origin`. Job calls require both the session cookie and `X-Argon-Job-Token` returned at reservation. Tokens must stay out of URLs, analytics and logs.

| Route | Behavior |
|---|---|
| `GET /api/hosted/config` | Model, limits, session status and cleanup limitation. |
| `POST /api/hosted/session` | `{access_code}`; sets a Secure, HttpOnly, SameSite=Strict cookie for eight hours. |
| `POST /api/hosted/jobs` | `{filename,size_bytes,source_sha256,question,media_kind,request_id,rights_confirmed:true}`; returns job ID, job token, upload path and upload capability. |
| `POST /api/upload-token` | Vercel Blob SDK token exchange. Cookie, signed capability and reserved metadata constrain its upload permission. |
| `POST /api/hosted/jobs/{id}/start` | Validates stored media and uploads it to Gemini Files. Never accepts an arbitrary source URL. |
| `GET /api/hosted/jobs/{id}` | Advances processing/submission or polls the saved Interaction; returns actual state. |
| `DELETE /api/hosted/jobs/{id}` | Cancels a known active Interaction, then requests cleanup; it cannot resolve an unknown submission. |

Polling returns `status`, `stage`, `source`, `question`, exact `prompt`, `token_preflight`, `result`, `error`, `cleanup` and `released`. Completed `result` includes output text, actual provider steps, navigation-call counts, model and usage. Provider errors are reduced to class/status instead of exposing raw URLs or credentials. Text is rendered as sanitized content by the frontend.

## Deployment and checks

Server-only configuration: `GEMINI_API_KEY`, `ARGON_DEMO_ACCESS_CODE`, `ARGON_SESSION_SECRET` and the project's Blob credentials. `ARGON_ALLOWED_ORIGIN` defaults to the production URL. Never place these in a public environment prefix or frontend build fixture.

Vercel routes `/api/hosted/:path*` to `api/handler.py`; `api/upload-token.mjs` is a native Node function. Python runtime dependencies are declared in `pyproject.toml`; install them locally with `uv sync --no-install-project`. Node dependencies and their security override are pinned in the package lock.

Offline coverage checks full progression and usage, repeated requests, source mismatch, byte/duration/context limits, unknown submissions, cancellation, process restart, blocked operations, cookie scope, origin checks and scoped upload grants. Run `pytest tests/test_hosted_api.py` and `node --test tests/test_upload_token.mjs`. An actual deployed browser upload and generation must be verified separately; offline tests do not establish it.

References: [Vercel function limits](https://vercel.com/docs/functions/limitations), [private client uploads](https://vercel.com/docs/vercel-blob/client-upload), [Python Blob SDK](https://vercel.com/docs/vercel-blob/python-sdk-reference), [Gemini background execution](https://ai.google.dev/gemini-api/docs/background-execution).
