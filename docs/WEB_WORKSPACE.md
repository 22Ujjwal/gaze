# Web workspace: what runs where

The shared site exposes a saved TRACER recording and a separate whole-video
analysis path. They are different workflows. Uploading a video does not silently
claim to have built a new TRACER timeline, hourly report or clinical record.

| Entry point | What it does | Model calls |
|---|---|---|
| `/tracer/` | Replays the approved SNL recording: source playback, activity heatmap, minute captions, report excerpt and an accessible label table. | None; saved output only. |
| `/documentary/` | Replays the completed Emergency case/event index using TRACER's event lanes/list, with source playback, five content-review issues and API usage. | None; saved output only. |
| `/analyze/` | Accepts a permitted demonstration video through the hosted job API, then displays actual provider steps, output and usage. Requires team access and server configuration. | New whole-video Argon background Interaction. |
| `/features/` and `/sources/` | Explain implemented capabilities, limitations and upstream references. | None. |
| Local `http://127.0.0.1:8098/live/` | Uploads and runs the existing local whole-video workflow, with persisted local jobs. | New local-worker generation. |
| Local `http://127.0.0.1:8096/` | Runs the upstream TRACER viewer and question agent against a prepared local store. | TRACER agent/tool calls when requested. |

The hosted implementation and its separate deployment validation are documented
in [HOSTED_JOBS.md](HOSTED_JOBS.md). This route map describes the code, not a claim
that every deployment has credentials, storage and a verified live run.

## Actual TRACER reuse

```text
Saved perception output + source-offset manifest
             |
      reviewed public export
             |
      /tracer/demo.json
             |
      pinned TRACER viewer functions
        |       |         |
     heatmap  captions  report-window lookup
        |       |         |
        +--- elapsed source position ---+
                     |
              official YouTube embed
```

The viewer source is pinned to commit
`e19c9a2cb937e18c3822153c8ebf364d5471142d` of
[`zanedurante/tracer-harness`](https://github.com/zanedurante/tracer-harness).
The unmodified template and Apache-2.0 license are in
[`vendor/tracer-viewer/`](../vendor/tracer-viewer/README.md).

The exporter extracts the original action taxonomy, canvas renderer, minute
caption lookup, report selection and mouse zoom/pan functions. It verifies the
entire template hash, and records each copied region's source lines and hash in
[`web/tracer/provenance.json`](../web/tracer/provenance.json). It does not replace
the renderer with a new approximation. The adapter changes the input transport,
connects official source playback, adds keyboard controls and labels source time.
One typography correction raises the canvas label font cap from 8px to 11px,
retaining the row-height clamp. Provenance records the exact replacement and both
source and published hashes. The original vendored template remains unchanged.

The original minute-index click calculation is not used: positions map through
the actual source intervals. The 218.87-second recording has three 60-second bins
and a 38.87-second final bin. A click at 00:59 stays in the first bin. The full
timeline ends at 03:38.87. Synthetic UTC indexing keys are not patient dates.

This edited comedy sketch contains multiple characters and is not a continuous
patient stay. No demographics, second camera, EHR medications or RASS values are
fabricated. The public viewer omits those unavailable controls and public mutable
chat. Actual local TRACER chat remains available through its local viewer.

## Export and rendering boundary

[`scripts/export_tracer_demo.py`](../scripts/export_tracer_demo.py) accepts only
the approved fictional source hash and exact offset mapping. It rejects clinical
metadata, changed sources, invalid labels and missing final coverage. It selects
fields explicitly, excluding local paths, provider URIs and private traces.
The public output contains the unchanged activity bits, four previously reviewed
caption paraphrases and a labeled report excerpt. The local original report is
preserved; its hash accompanies the excerpt. Downloaded source video is never
published by this exporter.

Model Markdown is parsed with pinned Marked and sanitized with DOMPurify through
the shared [`renderAnalysis()`](../live/assets/state.mjs) renderer. Active HTML,
images, unsafe links and model-defined event handlers are removed. Timestamp
buttons are constructed locally after sanitization; the original JSON remains
available for inspection. Runtime packages and their licenses are vendored,
without a runtime Markdown CDN dependency.

## Build and verification

```bash
npm ci
node web/build.mjs
python3 -m http.server 8097 --bind 127.0.0.1 --directory web/dist
```

Open `/tracer/` on that local server. Static preview can show the upload page, but
cannot execute its Vercel API. The build copies an explicit public allowlist and
bundles the hosted upload client. It does not read `data/local/`. Regenerating the
approved public fixture is a separate local action:

```bash
python3 scripts/export_tracer_demo.py
```

Tests use the checked-in public fixture, so private source files are unnecessary:

```bash
npm ci --prefix live
python3 -m pytest tests/test_export_tracer_demo.py -q
node --test tests/test_tracer_timeline.mjs
npm test --prefix live
```

The checks cover source/offset integrity, export rejection, byte-for-byte upstream
extraction, the real canvas renderer, caption/report lookup, zoom controls,
source seeking and Markdown sanitization. YouTube availability and a real hosted
upload still require browser and deployment checks. No clinical accuracy or
matched cost comparison follows from these engineering tests.

## Frontend ownership

Ujjwal (`22Ujjwal`) remains the owner of
[#3](https://github.com/Ali-Maq/argon-hospital/issues/3),
[#4](https://github.com/Ali-Maq/argon-hospital/issues/4) and
[#8](https://github.com/Ali-Maq/argon-hospital/issues/8).
Ali requested this overlapping implementation on
`feat/tracer-workspace-agentic` to unblock the recording timeline, readable model
results and hosted workflow. The pull request must identify these touched areas
and their provenance for Ujjwal's review. This work does not reassign the tickets
or replace unmerged frontend work without review.

The subsequent documentary addition is limited to `web/documentary/`, its saved
evidence adapter/tests, and discovery links in the existing homepage and Analyze
navigation. It reuses the established page styles and pinned TRACER event
presentation. Ujjwal retains the broader frontend, comparison and live-job scope;
this addition is not a redesign or a ticket reassignment. Its real saved dataset
must pass validation before the page is built or deployed.
