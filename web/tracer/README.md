# Static TRACER recording viewer

This route replays the saved fictional SNL run using actual viewer code from
TRACER. It makes no Gemini calls and offers no mutable public chat. The official
YouTube embed supplies playback; no video file is published by this project.

The full 218.87-second source is indexed as three 60-second bins and a final
38.87-second bin. Captions are the previously reviewed public paraphrases.
Activity bits are copied unchanged. The generated report is represented by a
clearly labeled public excerpt, with the local report's SHA-256 for provenance.
No clinical data or demographics are present. Dates inside the JSON are synthetic
indexing keys, while every user-facing position uses elapsed source seconds.

Regenerate the approved public fixture and exact upstream excerpts locally:

```sh
python3 scripts/export_tracer_demo.py
```

This command requires the existing ignored local bundle, manifest and report.
Checked-in generated artifacts allow normal deployment without those private
source folders. Do not turn it into a generic patient export command.

`vendor/tracer-viewer/README.md` documents the pinned source and adapter changes.
The public `provenance.json` records line ranges and hashes. `timeline.mjs` is
generated from those functions plus `vendor/tracer-viewer/static-adapter.mjs`.
One documented typography correction raises the canvas label cap from 8px to
11px while retaining the row-height clamp. The provenance records both source
and published hashes; the original vendored template stays unchanged. Edit the
adapter/exporter rather than the generated module. `source-time.mjs` is the small
source-offset helper shared by the renderer and UI.

The root build must copy `index.html`, `styles.css`, `app.js`, `source-time.mjs`,
`timeline.mjs`, `demo.json`, `provenance.json` and `LICENSE.txt` into `/tracer/`.
It also supplies the shared root styles, mark, and `/assets/state.mjs` plus its
adjacent pinned Marked/DOMPurify modules and licenses. Development files and local
source recordings are not public build inputs.

Checks:

```sh
python3 -m pytest tests/test_export_tracer_demo.py
node --test tests/test_tracer_timeline.mjs
```

The Node DOM test uses the existing `live/node_modules/jsdom` development dependency.
It tests the actual extracted canvas renderer, interval mapping, caption/report
lookup and zoom handlers with a deterministic canvas stub. Browser QA remains
necessary for the official YouTube player's external playback availability.
