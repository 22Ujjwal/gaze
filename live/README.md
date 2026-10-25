# Local analysis UI

The local backend serves this page at `http://127.0.0.1:8098/live/`. It accepts a
video and an optional question, submits a real job, polls server-reported phases,
then renders the saved answer, source timestamps, model settings and usage.

This directory is separate from `web/`, the public saved-demo site. It is not part
of the static Vercel build and contains no Gemini credentials.

API contract:

- `GET /api/config`: model and limits.
- `POST /api/jobs`: multipart `file`, `question`, `media_kind`, `request_id`.
- `GET /api/jobs/{id}`: saved status and current stage; `has_result` indicates an
  available result. Reload restores the last accepted job ID, without resubmitting.
- `GET /api/jobs/{id}/result`: `{job_id, status, analysis, result}`. `result` holds
  the analyzer’s exact usage/settings/cleanup fields.
- `GET /api/jobs/{id}/media`: original uploaded source for replay.

The browser preview provides an early size/duration check. The backend must still
validate the file before model use. A retry after an uncertain submission response
reuses the same request ID when file metadata, question and media kind are unchanged.

Analysis text is inserted as text, never HTML. Source timestamps within the known
duration become seek buttons. No confidence scores or progress percentages are
invented. Provider counters and deletion verification remain unknown when absent.

Offline checks:

```bash
node --check live/assets/app.js
node --test live/tests/state.test.mjs
```
