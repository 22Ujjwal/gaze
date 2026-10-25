"""Public export tests run without private/local source artifacts."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("export_tracer_demo", ROOT / "scripts/export_tracer_demo.py")
exporter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(exporter)
PUBLIC = json.loads((ROOT / "web/tracer/demo.json").read_text())


def fixture_inputs():
    """Reconstruct minimal source shapes using only the reviewed public fixture."""
    manifest = {
        "media_kind": "fictional", "clinical_data_supplied": False,
        "source": PUBLIC["source"], "selection": {"start_seconds": 0, "end_seconds": 218.87},
        "clips": [{"video_id": item["id"], "source_start_seconds": item["start_seconds"],
                   "source_end_seconds": item["end_seconds"], "duration_seconds": item["duration_seconds"]}
                  for item in PUBLIC["bins"]],
    }
    bundle = {
        "patient_id": "scene_001", "activity_labels": PUBLIC["activity_labels"],
        "encounter_info": {"patient_age": None, "hosp_service_name": None},
        "activity_heatmap": [{"utc": item["index_utc"], "bits": item["bits"]} for item in PUBLIC["bins"]],
    }
    captions = {"source": {"sha256": PUBLIC["source"]["sha256"]}, "segments": [
        {"start_seconds": item["start_seconds"], "end_seconds": item["end_seconds"], "summary": item["caption"]}
        for item in PUBLIC["bins"]
    ]}
    return copy.deepcopy((bundle, manifest, captions))


def export(bundle, manifest, captions):
    return exporter.export_data(bundle, manifest, captions, PUBLIC["report"]["source_sha256"])


def test_public_fixture_is_reproducible_and_covers_last_partial_minute():
    output = export(*fixture_inputs())
    assert output == PUBLIC
    assert [item["duration_seconds"] for item in output["bins"]] == [60, 60, 60, 38.87]
    assert output["timeline_bounds"]["end_utc"] == "2000-01-01T00:03:38.870000+00:00"
    assert sum(item["duration_seconds"] for item in output["bins"]) == 218.87
    assert len(output["activity_labels"]) == 15


def test_unlisted_metadata_never_crosses_public_export_boundary():
    bundle, manifest, captions = fixture_inputs()
    bundle["minute_captions"] = {"private": "unreviewed secret /Users/private"}
    bundle["provider_uri"] = "gs://private-bucket/patient.json"
    manifest["source"]["path"] = "/Users/private/patient.mp4"
    manifest["tracer_repo"] = "/Users/private/checkout"
    manifest["api_key"] = "secret-test-key"
    output = json.dumps(export(bundle, manifest, captions))
    assert "secret" not in output
    assert "/Users/" not in output
    assert "gs://" not in output
    assert "patient_id" not in output
    assert "2000-01-01" in output  # Explicitly labeled indexing keys remain, not fake patient dates.


@pytest.mark.parametrize("change", [
    lambda b, m, c: m.update(media_kind="clinical"),
    lambda b, m, c: m.update(clinical_data_supplied=True),
    lambda b, m, c: m["source"].update(sha256="a" * 64),
    lambda b, m, c: m["source"].update(url="https://example.com/other-recording"),
    lambda b, m, c: m["selection"].update(end_seconds=180),
    lambda b, m, c: m["clips"][-1].update(source_end_seconds=240),
    lambda b, m, c: m["clips"][1].update(source_start_seconds=61),
    lambda b, m, c: m["clips"][0].update(source_end_seconds=float("nan")),
    lambda b, m, c: b["activity_heatmap"][0].update(utc="2000-01-01T00:01:00Z"),
    lambda b, m, c: b["activity_heatmap"][0]["bits"].__setitem__(0, True),
    lambda b, m, c: b["activity_labels"].__setitem__(0, "invented_label"),
    lambda b, m, c: b["encounter_info"].update(patient_age=67),
    lambda b, m, c: b.update(medication_data=[{"drug": "private"}]),
    lambda b, m, c: c["segments"][0].update(summary="See gs://private-bucket/record"),
])
def test_export_fails_closed_for_different_source_clinical_payload_or_bad_mapping(change):
    inputs = fixture_inputs()
    change(*inputs)
    with pytest.raises(ValueError):
        export(*inputs)


def test_generated_timeline_has_pinned_functions_and_only_documented_typography_change():
    template = (ROOT / "vendor/tracer-viewer/index.html").read_text()
    excerpts, provenance = exporter.extract_upstream(template)
    adapter = (ROOT / "vendor/tracer-viewer/static-adapter.mjs").read_text()
    assert (ROOT / "web/tracer/timeline.mjs").read_text() == adapter.replace("/* @UPSTREAM */", excerpts)
    stored = json.loads((ROOT / "web/tracer/provenance.json").read_text())
    assert stored["excerpts"] == provenance
    for name, (start, end) in exporter.EXCERPTS.items():
        original = template[template.index(start):template.index(end)]
        published = excerpts.split(f"// BEGIN upstream:{name}\n", 1)[1].split(f"// END upstream:{name}", 1)[0]
        if name == "canvas_heatmap":
            assert provenance[name]["adaptations"] == [exporter.TYPOGRAPHY_ADAPTATION]
            assert published.replace(exporter.TYPOGRAPHY_ADAPTATION["replacement"], exporter.TYPOGRAPHY_ADAPTATION["original"]) == original
        else:
            assert published == original
            assert "adaptations" not in provenance[name]
        assert provenance[name]["published_sha256"] == hashlib.sha256(published.encode()).hexdigest()
    assert stored["template_sha256"] == hashlib.sha256(template.encode()).hexdigest()
    assert (ROOT / "web/tracer/LICENSE.txt").read_bytes() == (ROOT / "vendor/tracer-viewer/LICENSE").read_bytes()
    with pytest.raises(ValueError, match="Upstream template changed"):
        exporter.extract_upstream(template.replace("function renderActivityHeatmap", "function rewrittenHeatmap"))


def test_public_route_has_no_chat_camera_or_downloaded_video_endpoint():
    html = (ROOT / "web/tracer/index.html").read_text()
    script = (ROOT / "web/tracer/app.js").read_text()
    # The teammate's whole-episode page replaces the older public SNL embed.
    # Keep checking that the local copyrighted source is not published.
    assert "Original video not published" in html
    assert "<iframe" not in html
    # A local-only player is allowed; its source is assigned only on loopback.
    video_tag = html.split("<video", 1)[1].split(">", 1)[0]
    assert "src=" not in video_tag
    assert "chatSend" not in html
    assert "swapView" not in html
    assert "/api/patient" not in script
    assert "/video/" not in script
    assert "Public excerpt" in PUBLIC["report"]["kind"].replace("_", " ").capitalize()
