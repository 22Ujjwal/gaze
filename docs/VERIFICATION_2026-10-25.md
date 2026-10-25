# Earlier upload verification — 25 October 2026

This is a historical record of the earlier upload work. The current documentary,
surgery and paired case evaluation are recorded in [case verification](VERIFICATION_CASES_2026-10-25.md).

The public timeline replays a saved fictional recording. Hosted uploads run a
separate whole-video Argon analysis. Neither path establishes clinical accuracy.

## Deployed synthetic run

The browser at `https://argon-hospital.vercel.app/analyze/` submitted a local
six-second MP4 through the real upload form, private Vercel Blob storage, Gemini
Files API and background Interactions API. It did not use mocked responses.

| Observation | Result |
| --- | --- |
| Requested and returned model | `gemini-4-argon` |
| Input | 6,659 bytes, 6 seconds, no audio |
| Source SHA-256 | `aababbc8a83ca39e32e9b4cab070d59cb70b063acaeec7290dcd387ac373b379` |
| Answer | Red, then blue at 00:03 |
| Processing trace | One `processing_call`, one `processing_result` |
| Input tokens | 583 |
| Tool-use tokens | 1,636: 736 text and 900 video |
| Thought tokens | 145 |
| Output tokens | 187 |
| Total tokens | 2,551 |
| Explicit cached tokens | 0 reported |
| Dollar cost | Not verified |
| Cleanup | File, stored interaction and temporary Blob deletion requests accepted |

The timestamp button sought the matching local source to 3 seconds; browser
inspection recorded playback at 3.299 seconds and showed the blue frame. Cleanup
acceptance is not independent proof of provider deletion. Private result records
remain available to the owning browser session.

![Hosted synthetic result](assets/hosted-synthetic-result.png)

## Deployed complete-recording run

The same browser then submitted the original 218.87-second fictional SNL video
with its audio track. The file was 14,419,308 bytes, exceeding the Vercel function
request-body limit; direct browser-to-Blob upload completed successfully. The
source hash matched the preserved local original. The returned model was
`gemini-4-argon`, and the job completed with four processing calls and results.

Reported usage: 625 input tokens, 27,882 tool-use tokens (3,803 text + 24,079 video),
1,608 thought tokens and 1,648 output tokens: **31,763 total**. Cached tokens were
zero. All three cleanup requests were accepted. The answer contains timestamped
observations across the recording and explicitly identifies it as edited fiction.
No clinical accuracy or dollar-cost claim is made. This is not a matched
comparison against the earlier Generate Content or TRACER runs.

## Timeline and rendering

The production `/tracer/` route displays all four input bins of the saved
218.87-second fictional recording, including its final 38.87 seconds. Selecting
the final bin changes the caption, action labels and official source link to
180 seconds. The action matrix matches the saved upstream predictions. A public
report excerpt is rendered as semantic Markdown with working timestamp buttons.

The original local result is preserved. Reloading `/live/` renders its existing
answer correctly without another model call. Shared timestamp parsing preserves
fractional source offsets and rejects positions beyond the source duration.

![Reused TRACER activity timeline](assets/tracer-timeline.png)

## Automated checks

The final local verification command includes the catalog checks:

```bash
../tracer-harness/.venv/bin/python -m pytest -q tests web/tests
node --test live/tests/*.test.mjs tests/test_upload_token.mjs \
  tests/test_tracer_timeline.mjs tests/test_hosted_frontend.mjs \
  web/tests/test_feature_catalog.mjs
npm audit --omit=dev
```

142 Python tests and 11 subtests passed. All 30 JavaScript tests passed. The npm
production dependency audit reported no known vulnerabilities at test time.

The hosted tests exercise cross-owner access rejection, source hashing, upload
limits, duplicate requests, concurrent submission claims, provider/persistence
failures, cleanup and stale browser responses. They do not establish production
load capacity, multi-hour video quality or clinical validity.

## Remaining limits

- New uploads do not build a TRACER minute index, hourly reports or clinical EHR
  timeline. The public TRACER route is a saved read-only export.
- No real patient stay, second camera, medication chart, RASS observations,
  reference labels or matched evaluation was supplied for this demo.
- Hosted input limits are bounds, not validated performance claims. Copying a
  large file to Gemini must still finish within the Vercel function time limit.
- Cleanup depends on polling, cancellation or a late-upload callback. There is
  no scheduled orphan sweep. Uncertain provider outcomes stop for operator
  recovery; they are not silently resubmitted.
- An issued upload grant remains valid briefly. Callback failure can leave a
  private orphan file until an operator removes it.
- The long hospital documentaries in `/sources/` are external candidates. They
  have not been downloaded or analyzed here and are edited, not live feeds.

See [hosted job operations](HOSTED_JOBS.md), [TRACER reuse](WEB_WORKSPACE.md) and
[the full feature specification](TRACER_PARITY.md) for boundaries and follow-up work.
