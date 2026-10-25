"""Actual upstream registry handlers with synthetic metadata; no provider calls."""
from datetime import datetime, timedelta, timezone
import math
import sys

import pytest

from scripts.prepare_video import DEFAULT_TRACER_REPO
from scripts.tracer_report_tools import adapt_report_tools

sys.path.insert(0, str(DEFAULT_TRACER_REPO))

BODY = b"# Saved report\r\n\r\nObserved blue then red.\r\nMedication records unknown.\r\n"


def fixture_store(tmp_path, monkeypatch, duration, source_offset=0):
    from tracer import data
    from tracer.tools import common
    anchor = datetime(2000, 1, 1, tzinfo=timezone.utc)
    clips = []
    for minute in range(math.ceil(duration / 60)):
        start = minute * 60
        clips.append({"synthetic_minute_utc": (anchor + timedelta(seconds=start)).isoformat(),
                      "source_start_seconds": source_offset + start,
                      "source_end_seconds": source_offset + min(start + 60, duration)})
    manifest = {"patient_id": "scene_001", "clinical_data_supplied": False, "clips": clips}
    reports = tmp_path / "reports/scene_001"
    reports.mkdir(parents=True)
    for hour in range(math.ceil(duration / 3600)):
        (reports / f"hour_2000-01-01_{hour:02d}.md").write_bytes(BODY)
    # Existing reports outside the manifest must never become discoverable.
    (reports / "hour_2000-01-02_00.md").write_bytes(b"Unrelated report")
    (tmp_path / "stays.csv").write_text(
        "pat_id,start_time_utc,end_time_utc,room\n"
        f"scene_001,{anchor.isoformat()},{clips[-1]['synthetic_minute_utc']},r001\n")
    monkeypatch.setenv("TRACER_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("TRACER_LOCAL_TZ", "UTC")
    data.reset_caches()
    common.reset_caches()
    return manifest


@pytest.mark.parametrize("duration", [6, 60, 65, 3600, 3606])
def test_exact_coverage_with_actual_registry_preserves_minute_window(tmp_path, monkeypatch, duration):
    from tracer.harness.registry import build_registry
    from tracer.tools.common import video_minute_window
    manifest = fixture_store(tmp_path, monkeypatch, duration)
    registry = build_registry()
    original_stays = (tmp_path / "stays.csv").read_bytes()
    adapted, provenance = adapt_report_tools(registry, manifest, tmp_path)
    listing = adapted["list_hourly_reports"].handler({}, "scene_001", "unused")
    expected = [{"date": "2000-01-01", "hour": hour} for hour in range(math.ceil(duration / 3600))]
    assert listing == {"pat_id": "scene_001", "reports": expected}
    for entry in expected:
        response = adapted["get_hourly_report"].handler(entry, "scene_001", "unused")
        body = response["markdown"]
        start, end = entry["hour"] * 3600, min((entry["hour"] + 1) * 3600, duration)
        assert f"[{start}, {end}) seconds; {end - start} seconds supplied" in body
        assert body.encode().endswith(BODY)
        assert "OUTSIDE" not in body and "no clickable video" not in body
        if end == duration and duration % 60:
            assert f"only {duration % 60} seconds of source video" in body
        else:
            assert "Final index minute" not in body
    assert "error" in adapted["get_hourly_report"].handler({"date": "2000-01-02", "hour": 0}, "scene_001", "unused")
    # The adapter does not alter TRACER's inclusive-minute interpretation.
    padded_minutes = math.ceil(duration / 3600) * 60
    assert video_minute_window("scene_001", {"icu_start": "2000-01-01 00:00:00"}, padded_minutes) == (0, math.ceil(duration / 60))
    assert (tmp_path / "stays.csv").read_bytes() == original_stays
    for name, tool in registry.items():
        if name in provenance["handlers"]:
            assert adapted[name].declaration is tool.declaration
            assert adapted[name].name == tool.name and adapted[name].group == tool.group
        else:
            assert adapted[name] is tool
    assert len(provenance["sha256"]) == 64
    if duration == 6:
        assert registry["list_hourly_reports"].handler({}, "scene_001", "unused")["reports"] == []


def test_nonzero_source_offset_and_partial_second_are_preserved(tmp_path, monkeypatch):
    from tracer.harness.registry import build_registry
    manifest = fixture_store(tmp_path, monkeypatch, 65.761, source_offset=120)
    adapted, _ = adapt_report_tools(build_registry(), manifest, tmp_path)
    response = adapted["get_hourly_report"].handler({"date": "2000-01-01", "hour": 0}, "scene_001", "unused")
    assert "[120, 185.761) seconds; 65.761 seconds supplied" in response["markdown"]
    assert "Final index minute 00:01 contains only 5.761 seconds" in response["markdown"]


def test_missing_reports_and_other_patient_requests_keep_explicit_results(tmp_path, monkeypatch):
    from tracer.harness.registry import build_registry
    manifest = fixture_store(tmp_path, monkeypatch, 6)
    registry = build_registry()
    adapted, _ = adapt_report_tools(registry, manifest, tmp_path)
    report_path = tmp_path / "reports/scene_001/hour_2000-01-01_00.md"
    report_path.write_text(" \n")
    assert "Report is empty" in adapted["get_hourly_report"].handler({"date": "2000-01-01", "hour": 0}, "scene_001", "unused")["error"]
    report_path.unlink()
    assert adapted["list_hourly_reports"].handler({}, "scene_001", "unused")["reports"] == []
    assert "Report not found" in adapted["get_hourly_report"].handler({"date": "2000-01-01", "hour": 0}, "scene_001", "unused")["error"]
    for name in ("list_hourly_reports", "get_hourly_report"):
        args = {"pat_id": "other", "date": "2000-01-01", "hour": 0} if name == "get_hourly_report" else {"pat_id": "other"}
        assert adapted[name].handler(args, "scene_001", "unused") == registry[name].handler(args, "scene_001", "unused")


@pytest.mark.parametrize("change", ["empty", "duplicate", "too_long", "not_minute", "clinical"])
def test_invalid_coverage_fails_before_registry_replacement(tmp_path, monkeypatch, change):
    from tracer.harness.registry import build_registry
    manifest = fixture_store(tmp_path, monkeypatch, 6)
    if change == "empty":
        manifest["clips"] = []
    elif change == "duplicate":
        manifest["clips"].append(dict(manifest["clips"][0]))
    elif change == "too_long":
        manifest["clips"][0]["source_end_seconds"] = 61
    elif change == "not_minute":
        manifest["clips"][0]["synthetic_minute_utc"] = "2000-01-01T00:00:01Z"
    else:
        manifest["clinical_data_supplied"] = True
    with pytest.raises(ValueError):
        adapt_report_tools(build_registry(), manifest, tmp_path)
