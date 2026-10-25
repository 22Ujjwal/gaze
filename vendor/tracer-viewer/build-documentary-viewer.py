#!/usr/bin/env python3
"""Extract pinned TRACER event presentation for the saved documentary adapter."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "vendor/tracer-viewer/index.html"
SHA = "671b549a11e272df9e76aa9fcc4e882bf727edaf7c12199188ebb67d88ff6ed1"
EXCERPTS = {
    "source_filters": ("        function renderManualEventSourceFilters()", "        function renderManualEventLanes()"),
    "event_lanes": ("        function renderManualEventLanes()", "        function _formatManualPT("),
    "event_list": ("        function renderManualEventList()", "        function updateManualEventCount()"),
    "view_window": ("        function getTimelineViewBounds()", "        // Calculate X position based on UTC timestamp"),
    "render_scheduler": ("        let _timelineRenderPending =", "        function renderAllTimelineViews()"),
    "zoom_and_pan": ("        (function setupZoomAndPan()", "        // Add hover tooltip for heatmap"),
}
UNSAFE_SOURCE = 'tdSrc.innerHTML = `<span class="manual-events-source-swatch" style="background-color:${manualSourceColor[e.source]};"></span> ${e.source}`;'
SAFE_SOURCE = "tdSrc.textContent = e.source;"


def generate():
    template = SOURCE.read_text()
    assert hashlib.sha256(template.encode()).hexdigest() == SHA, "Review changed upstream before extraction"
    parts, regions = [], {}
    for name, (begin, end) in EXCERPTS.items():
        assert template.count(begin) == template.count(end) == 1
        start, stop = template.index(begin), template.index(end)
        original = template[start:stop]
        output = original
        adaptations = []
        if name == "event_list":
            assert output.count(UNSAFE_SOURCE) == 1
            output = output.replace(UNSAFE_SOURCE, SAFE_SOURCE)
            adaptations.append({"original": UNSAFE_SOURCE, "replacement": SAFE_SOURCE, "reason": "Render model-provided storyline labels as text, never executable HTML."})
        parts.append(f"// BEGIN upstream:{name}\n{output}// END upstream:{name}\n")
        regions[name] = {"start_line": template[:start].count("\n") + 1, "end_line": template[:stop].count("\n"),
                         "source_sha256": hashlib.sha256(original.encode()).hexdigest(),
                         "published_sha256": hashlib.sha256(output.encode()).hexdigest(), "adaptations": adaptations}
    adapter = (ROOT / "vendor/tracer-viewer/documentary-adapter.mjs").read_text()
    assert adapter.count("/* @UPSTREAM */") == 1
    output = ROOT / "web/documentary"
    output.mkdir(exist_ok=True)
    (output / "events.mjs").write_text(adapter.replace("/* @UPSTREAM */", "\n".join(parts)))
    (output / "provenance.json").write_text(json.dumps({
        "repository": "https://github.com/zanedurante/tracer-harness",
        "commit": "e19c9a2cb937e18c3822153c8ebf364d5471142d",
        "source_path": "tracer/viewer/templates/index.html", "template_sha256": SHA,
        "license": "Apache-2.0", "excerpts": regions,
        "adapter_note": "These are model-reported documentary events. The upstream manual-event presentation is reused, not its provenance claim. Times are source-relative, callbacks seek the official recording, keyboard controls are added, and tooltips use textContent. No minute activity matrix is created.",
    }, indent=2) + "\n")


if __name__ == "__main__":
    generate()
