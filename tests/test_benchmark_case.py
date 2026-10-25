import json
import sys
from copy import deepcopy

import pytest

from scripts import benchmark_case as case

sys.path.insert(0, str(case.bench.DEFAULT_TRACER_REPO))


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    source_path = tmp_path / "composite.mp4"
    source_path.write_bytes(b"Frozen synthetic source bytes; media probing belongs to benchmark plan.")
    source_sha256 = case.bench.sha256_file(source_path)
    monkeypatch.setattr(case.bench, "inspect_media", lambda ffmpeg, path: {"has_audio": True, "duration_seconds": 10})
    inspection = {"kind": "case_video_inspection", "status": "completed", "run": {"scored": False, "reported_tokens": 42},
                  "source": {"url": "https://example.com/source"}, "plan": {},
                  "clips": [{"status": "completed", "source_interval": {"start_seconds": 100, "end_seconds": 110},
                             "source_excerpt": {"sha256": "abc", "has_audio": True}, "observations": [{"visible_actions": ["A visible action"]}],
                             "continuity_limits": ["Edited scene"], "frame_checks": [], "crop_status": "not_proposed", "crop_analysis": None}]}
    composition = {"source_sha256": source_sha256, "source_url": "https://example.com/source", "media": {"has_audio": True},
                   "segments": [{"sha256": "abc", "start_seconds": 0, "end_seconds": 10,
                                 "source_start_seconds": 100, "source_end_seconds": 110}]}
    manifest = {"source": {"path": source_path.name, "sha256": source_sha256, "url": "https://example.com/source", "duration_seconds": 10}}
    values = [inspection, composition, manifest]
    paths = [tmp_path / name for name in ("inspection.json", "composition.json", "manifest.json")]

    def save():
        for path, value in zip(paths, values):
            path.write_text(json.dumps(value))

    save()
    return values, paths, save


def test_evidence_preserves_clocks_conflicts_and_separate_preparation(frozen):
    _, paths, _ = frozen
    data, metadata = case.frozen_evidence(*paths)
    assert data[0]["benchmark_interval_seconds"] == [0, 10]
    assert data[0]["original_recording_interval_seconds"] == [100, 110]
    assert data[0]["crop_analysis"] is None
    assert metadata["preparation"]["reported_tokens"] == 42
    assert "run" not in data[0] and "plan" not in data[0]


@pytest.mark.parametrize("change", ["status", "scored", "url", "hash", "coverage", "clock", "nan", "extra_clip"])
def test_evidence_cannot_expand_or_replace_benchmark_source(frozen, change):
    (inspection, composition, manifest), paths, save = frozen
    if change == "status":
        inspection["status"] = "incomplete"
    elif change == "scored":
        inspection["run"]["scored"] = True
    elif change == "url":
        inspection["source"]["url"] = "https://example.com/other"
    elif change == "hash":
        inspection["clips"][0]["source_excerpt"]["sha256"] = "other"
    elif change == "coverage":
        manifest["source"]["duration_seconds"] = 11
    elif change == "clock":
        composition["segments"][0]["source_start_seconds"] = 99
    elif change == "nan":
        composition["segments"][0]["start_seconds"] = float("nan")
    else:
        inspection["clips"].append(deepcopy(inspection["clips"][0]))
    save()
    with pytest.raises(ValueError):
        case.frozen_evidence(*paths)


def test_tool_is_read_only_bounded_and_rejects_arbitrary_arguments(frozen):
    _, paths, _ = frozen
    data, _ = case.frozen_evidence(*paths)
    tool = case.evidence_tool(data)
    data[0]["observations"].clear()
    listed = tool.handler({}, None, None)
    assert len(listed["clips"]) == 1 and "observations" not in listed["clips"][0]
    result = tool.handler({"clip_index": 0}, None, None)
    assert len(result["observations"]) == 1
    result["observations"].clear()
    assert len(tool.handler({"clip_index": 0}, None, None)["observations"]) == 1
    for args in ({"clip_index": -1}, {"clip_index": 1}, {"clip_index": True}, {"path": "/private"}):
        assert "error" in tool.handler(args, None, None)


@pytest.mark.parametrize("composite_audio,excerpt_audio", [(False, True), (True, False), (None, True), (True, None), (1, True), (True, 1)])
def test_audio_mismatch_or_missing_evidence_rejected_before_run(frozen, composite_audio, excerpt_audio):
    (inspection, composition, _), paths, save = frozen
    composition["media"]["has_audio"] = composite_audio
    inspection["clips"][0]["source_excerpt"]["has_audio"] = excerpt_audio
    save()
    with pytest.raises(ValueError, match="audio"):
        case.frozen_evidence(*paths)


def test_matching_silent_sources_are_valid(frozen):
    (inspection, composition, _), paths, save = frozen
    composition["media"]["has_audio"] = False
    inspection["clips"][0]["source_excerpt"]["has_audio"] = False
    save()
    assert len(case.frozen_evidence(*paths, inspector=lambda path: {"has_audio": False, "duration_seconds": 10})[0]) == 1


@pytest.mark.parametrize("change", ["modified", "missing"])
def test_composite_source_is_hashed_before_evidence_is_accepted(frozen, change):
    (_, _, manifest), paths, _ = frozen
    source_path = paths[2].parent / manifest["source"]["path"]
    if change == "modified":
        source_path.write_bytes(b"Replacement footage")
    else:
        source_path.unlink()
    with pytest.raises(ValueError, match="Composite source bytes"):
        case.frozen_evidence(*paths)


@pytest.mark.parametrize("measured", [{"has_audio": False, "duration_seconds": 10},
    {"has_audio": 1, "duration_seconds": 10}, {"has_audio": True, "duration_seconds": 10.02},
    {"has_audio": True, "duration_seconds": float("nan")}])
def test_actual_media_audio_and_duration_are_bound_to_metadata(frozen, measured):
    _, paths, _ = frozen
    with pytest.raises(ValueError, match="Actual composite"):
        case.frozen_evidence(*paths, inspector=lambda path: measured)
