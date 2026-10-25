#!/usr/bin/env python3
"""Export the approved fictional demo and the pinned TRACER viewer functions.

This is deliberately not a generic patient-data exporter. New recordings require a
separate reviewed publication fixture. No media or private trace is copied.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_COMMIT = "e19c9a2cb937e18c3822153c8ebf364d5471142d"
TEMPLATE_SHA256 = "671b549a11e272df9e76aa9fcc4e882bf727edaf7c12199188ebb67d88ff6ed1"
SOURCE_SHA256 = "7ab9c162fbea649a2b6ad55fb803fbdae97f02662cae2fa330508cf9314aa421"
SOURCE_URL = "https://www.youtube.com/watch?v=FUBVuvstPCs"
ANCHOR = datetime(2000, 1, 1, tzinfo=timezone.utc)
LABELS = [
    "patient_grabbing_medical_equipment", "patient_using_non_medical_objects",
    "patient_gesticulating", "patient_adjusting_bedding", "patient_other_arm_movements",
    "patient_position_change", "patient_other_torso_movement", "patient_looking_at_others",
    "patient_head_turning", "patient_leg_ADL_movement", "patient_leg_in_bed_movement",
    "patient_communication", "clinician_patient_contact",
    "clinician_patient_object_exchange", "patient_restrained",
]
# Exact source boundaries, checked against the pinned template hash before use.
EXCERPTS = {
    "taxonomy_and_legend": ("        const ACTION_GROUPS =", "        function localMinuteString"),
    "caption": ("        function updateMinuteCaption()", "        // Look up the active labels"),
    "view_window": ("        function getTimelineViewBounds()", "        // Calculate X position based on UTC timestamp"),
    "canvas_heatmap": ("        function renderActivityHeatmap()", "        // Click handler: identical logic to seekToTime"),
    "render_scheduler": ("        let _timelineRenderPending =", "        function renderAllTimelineViews()"),
    "zoom_and_pan": ("        (function setupZoomAndPan()", "        // Add hover tooltip for heatmap"),
    "report_selection": ("        function findReportForCurrentVideo()", "        function updateReportButton()"),
}
TYPOGRAPHY_ADAPTATION = {
    "original": "const fontSize = Math.min(8, rowH - 1);",
    "replacement": "const fontSize = Math.min(11, rowH - 1);",
    "reason": "Raise the canvas action-label font cap from 8px to 11px for readability; preserve the row-height clamp and all timeline logic.",
}
REPORT_EXCERPT = """## Movement and interaction

- **00:00–02:00:** The report describes head movement, torso movement and staff interaction across edited scenes.
- **02:00–03:00:** It records object use and arm movement.
- **03:00–03:38.87:** The final partial bin is included; the report identifies a closing sequence and end screen.

## Missing clinical context

No EHR or medication records were supplied. Medication administration is **unknown**. This short, edited fictional recording cannot establish prolonged stillness or a clinical outcome.
"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def iso_at(seconds: float) -> str:
    return (ANCHOR + timedelta(seconds=seconds)).isoformat()


def export_data(bundle: dict, manifest: dict, public_demo: dict, report_sha: str) -> dict:
    """Select fields from the one approved source; never recursively copy a payload."""
    source = manifest["source"]
    require(manifest.get("media_kind") == "fictional", "Only the approved fictional recording may be published")
    require(manifest.get("clinical_data_supplied") is False, "Clinical data cannot be exported")
    require(source.get("sha256") == SOURCE_SHA256 and source.get("url") == SOURCE_URL, "Unapproved source recording")
    require(source.get("duration_seconds") == 218.87, "Unexpected source duration")
    require(manifest.get("selection", {}).get("start_seconds") == 0, "The demo must cover the entire recording")
    require(manifest.get("selection", {}).get("end_seconds") == 218.87, "The trailing partial minute must be included")
    require(bundle.get("patient_id") == "scene_001", "Unexpected recording identifier")
    require(bundle.get("activity_labels") == LABELS, "Unexpected activity taxonomy")
    require(not any(bundle.get(key) for key in ("manual_events", "medication_data", "rass_timeline", "medication_table")), "Clinical records cannot be exported")
    require(all(value is None for value in bundle.get("encounter_info", {}).values()), "Patient demographics cannot be exported")
    require(public_demo.get("source", {}).get("sha256") == SOURCE_SHA256, "Caption source does not match recording")
    require(bool(re.fullmatch(r"[a-f0-9]{64}", report_sha)), "Invalid source report hash")
    clips = manifest["clips"]
    require(len(clips) == 4 and len(bundle["activity_heatmap"]) == 4, "Expected four indexed bins")
    require(len(public_demo["segments"]) == 4, "Expected four reviewed captions")
    bins = []
    previous_end = 0
    for index, (clip, entry, caption) in enumerate(zip(clips, bundle["activity_heatmap"], public_demo["segments"])):
        start, end = clip["source_start_seconds"], clip["source_end_seconds"]
        require(all(isinstance(value, (int, float)) and math.isfinite(value) for value in (start, end)), "Invalid offsets")
        require(start == previous_end and 0 < end - start <= 60 and end <= 218.87, "Clip offsets overlap, have gaps or exceed the source")
        require(math.isclose(end - start, clip["duration_seconds"]), "Clip duration does not match offsets")
        require(clip["video_id"] == f"2000_01_01/00_0{index}_r001_lt.mp4", "Unexpected index path")
        require(datetime.fromisoformat(entry["utc"].replace("Z", "+00:00")) == ANCHOR + timedelta(seconds=start), "Heatmap offset does not match clip")
        require(len(entry["bits"]) == len(LABELS) and all(type(bit) is int and bit in (0, 1) for bit in entry["bits"]), "Invalid activity bits")
        require(caption["start_seconds"] == start and caption["end_seconds"] == end, "Reviewed caption offsets do not match")
        require(isinstance(caption.get("summary"), str) and len(caption["summary"]) <= 500, "Invalid reviewed caption")
        require(not re.search(r"(?:/Users/|/home/|gs://|s3://|file://|https?://|AIza|sk-[A-Za-z0-9])", caption["summary"]), "Reviewed captions must not contain links, local paths or credential-shaped text")
        # Never copy raw model captions, paths, provider URIs or other bundle metadata.
        bins.append({
            "id": clip["video_id"], "start_seconds": start, "end_seconds": end,
            "duration_seconds": round(end - start, 2), "index_utc": iso_at(start),
            "bits": entry["bits"], "caption": caption["summary"],
        })
        previous_end = end
    require(previous_end == source["duration_seconds"], "The final source interval is missing")
    return {
        "schema_version": 1, "kind": "saved_fictional_tracer_recording",
        "source": {"title": "MAHAspital – SNL", "url": SOURCE_URL, "youtube_id": "FUBVuvstPCs",
                   "duration_seconds": 218.87, "sha256": SOURCE_SHA256},
        "model": "gemini-4-argon", "upstream_commit": UPSTREAM_COMMIT,
        "clock_note": "UTC values are synthetic indexing keys. Display and citations use elapsed source time, not clinical dates.",
        "clinical_data_supplied": False, "camera_views": 1,
        "caption_note": "Reviewed public paraphrases of the saved model captions; activity bits are unchanged.",
        "activity_labels": LABELS, "bins": bins,
        "timeline_bounds": {"start_utc": iso_at(0), "end_utc": iso_at(218.87)},
        "report": {"id": "saved-report-excerpt", "start_seconds": 0, "end_seconds": 218.87,
                   "kind": "public_excerpt", "source_sha256": report_sha, "markdown": REPORT_EXCERPT},
    }


def extract_upstream(template: str) -> tuple[str, dict]:
    require(hashlib.sha256(template.encode()).hexdigest() == TEMPLATE_SHA256, "Upstream template changed; review extraction before publishing")
    parts, provenance = [], {}
    for name, (start, end) in EXCERPTS.items():
        require(template.count(start) == 1 and template.count(end) == 1, f"Ambiguous extraction: {name}")
        begin, finish = template.index(start), template.index(end)
        require(finish > begin, f"Invalid extraction: {name}")
        text = template[begin:finish]
        provenance[name] = {"start_line": template[:begin].count("\n") + 1,
                            "end_line": template[:finish].count("\n"),
                            "sha256": hashlib.sha256(text.encode()).hexdigest()}
        if name == "canvas_heatmap":
            require(text.count(TYPOGRAPHY_ADAPTATION["original"]) == 1, "Canvas typography adaptation no longer matches upstream")
            text = text.replace(TYPOGRAPHY_ADAPTATION["original"], TYPOGRAPHY_ADAPTATION["replacement"])
            provenance[name]["adaptations"] = [TYPOGRAPHY_ADAPTATION]
        provenance[name]["published_sha256"] = hashlib.sha256(text.encode()).hexdigest()
        parts.append(f"// BEGIN upstream:{name}\n{text}// END upstream:{name}\n")
    return "\n".join(parts), provenance


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=ROOT / "data/local/design-review-20261025/tracer-bundle.json")
    parser.add_argument("--manifest", type=Path, default=ROOT / "data/local/mahaspital-argon-20261025/manifest.json")
    parser.add_argument("--report", type=Path, default=ROOT / "data/local/mahaspital-argon-20261025/reports/scene_001/hour_2000-01-01_00.md")
    parser.add_argument("--output", type=Path, default=ROOT / "web/tracer")
    args = parser.parse_args()
    output = export_data(read_json(args.bundle), read_json(args.manifest), read_json(ROOT / "web/demo.json"), sha256(args.report))
    template = (ROOT / "vendor/tracer-viewer/index.html").read_text()
    excerpts, provenance = extract_upstream(template)
    adapter = (ROOT / "vendor/tracer-viewer/static-adapter.mjs").read_text()
    require(adapter.count("/* @UPSTREAM */") == 1, "Missing static adapter insertion point")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "demo.json").write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    (args.output / "timeline.mjs").write_text(adapter.replace("/* @UPSTREAM */", excerpts))
    (args.output / "provenance.json").write_text(json.dumps({
        "repository": "https://github.com/zanedurante/tracer-harness", "commit": UPSTREAM_COMMIT,
        "source_path": "tracer/viewer/templates/index.html", "template_sha256": TEMPLATE_SHA256,
        "license": "Apache-2.0", "excerpts": provenance,
    }, indent=2) + "\n")
    print("Exported four source bins (0–218.87s), public report excerpt and pinned TRACER viewer functions.")


if __name__ == "__main__":
    main()
