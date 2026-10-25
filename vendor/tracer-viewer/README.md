# Pinned TRACER viewer

`index.html` is an unmodified copy of
[`tracer/viewer/templates/index.html`](https://github.com/zanedurante/tracer-harness/blob/e19c9a2cb937e18c3822153c8ebf364d5471142d/tracer/viewer/templates/index.html)
at commit `e19c9a2cb937e18c3822153c8ebf364d5471142d`. Its SHA-256 is
`671b549a11e272df9e76aa9fcc4e882bf727edaf7c12199188ebb67d88ff6ed1`.
The upstream Apache-2.0 license is included as `LICENSE`.

The public viewer reuses the original action taxonomy, canvas heatmap renderer,
minute-caption lookup, report-window selection and mouse zoom/pan handlers.
`scripts/export_tracer_demo.py` extracts those exact source regions into the
`/* @UPSTREAM */` location in `static-adapter.mjs`. The export fails if the pinned
template changes. `web/tracer/provenance.json` records source lines, original
hashes and published hashes. The only change within an extracted function is a
typography correction: the canvas label font cap is 11px instead of 8px. The
original row-height clamp remains, and the original vendored template is untouched.
The exact before/after expression is recorded in the canvas excerpt's provenance.

Our adapter supplies a saved fictional bundle, maps clicks through the manifest's
exact source offsets, labels time as elapsed recording time, and supports keyboard
zoom and seeking. It connects the official YouTube embed instead of redistributing
downloaded footage. The last bin ends at 218.87 seconds, not at minute 3 or minute 4.
The canvas naturally clips that last bin to the corrected source extent.

The static page has no public chat endpoint, patient navigation, second camera,
EHR medication data or RASS data. They were not provided for this fictional source.
This does not remove those features from upstream TRACER or claim a clinical
evaluation. Report Markdown uses the project's pinned Marked/DOMPurify renderer;
see `live/assets/vendor/README.md` for its separate licenses.

## Documentary event index

`build-documentary-viewer.py` extracts the pinned template's event filters,
event lanes, chronological list and zoom/pan functions into
`documentary-adapter.mjs`, generating `web/documentary/events.mjs`. Its separate
`provenance.json` records each excerpt and hash. Within an extracted function,
the one change replaces the source-label `innerHTML` assignment with `textContent`:
model-provided labels must remain inert text.

The adapter supplies sparse model-reported intervals, anonymous case threads,
source seconds including hours, event-type/search filters, keyboard selection
and official YouTube playback. It does not turn these observations into manual
annotations or a TRACER activity matrix. The original viewer template and saved
SNL matrix are unchanged. Regenerate and check the extracted module with:

```bash
python vendor/tracer-viewer/build-documentary-viewer.py
node --test tests/test_documentary_viewer.mjs
```
