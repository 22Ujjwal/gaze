# Saved documentary evidence

This scoped page consumes the reviewed `analysis.json` envelope supplied by the
run/export workflow. It does not run a model, generate patient records or derive
a TRACER activity matrix from prose. No public placeholder events are included.

The official YouTube player shows `Uc-VmUuK-No`. Duration and fractional source
offsets come from the saved envelope, and times display as `HH:MM:SS`. The source
bar spans the recording; event markers are only selected model-reported events.
Unknown end times stay point markers, and invalid/missing source times remain
visible in an unplaced list rather than being assigned invented positions.

The actual pinned TRACER event-lane renderer, storyline/source checkboxes, event
table and zoom/pan handlers are reused from
`vendor/tracer-viewer/index.html`. Their original API calls are not copied.
`events.mjs` is generated from those source regions plus
`vendor/tracer-viewer/documentary-adapter.mjs`. The one modification inside an
extracted function replaces source-label `innerHTML` with `textContent`.
Tooltips also use safe text, keyboard controls are added by the adapter, and
selection seeks the original recording instead of fictional clip paths.

The upstream UI calls this a manual-event layer. This page deliberately labels
the data **model-reported**, because reusing its presentation does not turn a
model output into a manual annotation. Storyline continuity is shown as reported
by the model and is not inferred again by the UI.

Regenerate source excerpts and inspect their hashes:

```bash
python3 vendor/tracer-viewer/build-documentary-viewer.py
node --test tests/test_documentary_viewer.mjs
```

The tests use only inline synthetic fixtures and the existing
`live/node_modules/jsdom` test dependency. They exercise the actual copied
functions, filters, long timestamps, keyboard seeking, unknown times, zoom and
unsafe labels. No test fixture is published.

The root build allowlists `index.html`, `styles.css`, `app.js`,
`model.mjs`, `events.mjs`, `provenance.json` and the separately reviewed
`analysis.json`. This page reuses the root styles/mark and the shared sanitized
Markdown renderer under `/assets/`. It links to the retained TRACER Apache-2.0
license. No source media, signatures or private provider identifiers belong in
the public envelope.

This is a narrow saved-run adapter. It does not reassign or replace Ujjwal's
broader frontend, comparison or live-job work.
