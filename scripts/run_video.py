#!/usr/bin/env python3
"""Build a prepared video-only store using TRACER's existing model pipeline.

Perception uses the unchanged upstream prompt. The report prompt gets one explicit
context wrapper: source coverage, unverified continuity and absent EHR.
This script does not start a viewer or load credentials from disk.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

try:
    from .model_ledger import ModelLedger
    from .prepare_video import DEFAULT_TRACER_REPO, sha256_file, validate_source, write_json
except ImportError:  # Direct execution as python scripts/run_video.py.
    from model_ledger import ModelLedger
    from prepare_video import DEFAULT_TRACER_REPO, sha256_file, validate_source, write_json

EMPTY_MEDS_ASSERTION = "No medications were administered or actively infusing during this hour."
UNKNOWN_MEDS = "No EHR medication records were supplied. Medication administration and active infusions are unknown."


def _report_clips(manifest: dict, hour_start: dt.datetime | None) -> list[dict]:
    """Select clips by the synthetic indexing hour, never by clinical time."""
    if hour_start is None:
        return manifest["clips"]
    start = hour_start.replace(minute=0, second=0, microsecond=0)
    if start.tzinfo is None:
        start = start.replace(tzinfo=dt.timezone.utc)
    end = start + dt.timedelta(hours=1)
    clips = [clip for clip in manifest["clips"]
             if start <= dt.datetime.fromisoformat(clip["synthetic_minute_utc"].replace("Z", "+00:00")) < end]
    if not clips:
        raise ValueError("No source clips cover this report's indexing hour.")
    return clips


def report_context(prompt_text: str, manifest: dict, *, hour_start: dt.datetime | None = None) -> str:
    """Correct upstream's empty-EHR assertion at its prompt construction boundary."""
    if prompt_text.count(EMPTY_MEDS_ASSERTION) != 1:
        raise ValueError("Expected exactly one upstream empty-medication fallback; review the report adapter.")
    clips = _report_clips(manifest, hour_start)
    duration = sum(clip["duration_seconds"] for clip in clips)
    coverage_note = ("This is partial-hour source coverage, not an hour of observation."
                     if duration < 3600 else
                     "This covers one full source hour." if duration == 3600 else
                     "This source selection spans more than one indexing hour.")
    intervals = ", ".join(
        f"{clip['synthetic_minute_utc']}: source seconds "
        f"{clip['source_start_seconds']:g}–{clip['source_end_seconds']:g}"
        for clip in clips
    )
    context = (
        "SOURCE CONTEXT FOR THIS DEMONSTRATION (apply throughout the report):\n"
        f"This is {manifest['media_kind']} footage and may contain edits, camera changes, "
        "or different people. It is not a verified continuous recording of one clinical patient. "
        "Do not join identities or events across cuts without evidence.\n"
        f"Only {duration:g} seconds of source media are represented in this report "
        f"(original offsets {clips[0]['source_start_seconds']:g}–{clips[-1]['source_end_seconds']:g} seconds). "
        f"{coverage_note} The final minute may be partial. "
        "The upstream hour and minute labels are indexing bins, not observed durations.\n"
        "One source video stream is stored as the left view; there is no separate second camera. "
        f"Clips are re-encoded to {manifest['encoding']['height']} pixels high; this can remove visual detail.\n"
        "The calendar date is a synthetic UTC index, not an admission or clinical date. "
        f"Exact clip mapping: {intervals}.\n"
        f"{UNKNOWN_MEDS} No separate demographic, diagnosis, encounter, laboratory or vital-sign records were supplied. "
        "Do not infer a diagnosis, clinical state, medication identity/dose, treatment effect or outcome. "
        "Visible actions are model observations; dialogue, if present in captions, is a statement in "
        "the scene rather than verified clinical ground truth. Unidentifiable labels are unknown.\n"
        "For medication and activity-medication sections, explicitly state that records were not supplied "
        "and no alignment can be established. Retain the upstream six-section report format.\n\n"
    )
    return context + prompt_text.replace(EMPTY_MEDS_ASSERTION, UNKNOWN_MEDS)


def check_store(store: Path) -> dict:
    manifest = json.loads((store / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "prepared" or manifest.get("clinical_data_supplied") is not False:
        raise ValueError("Expected a prepared video-only store without supplied clinical records.")
    validate_source(manifest.get("media_kind"), manifest.get("source", {}).get("url"))
    pid = manifest.get("patient_id")
    if not isinstance(pid, str) or not pid.replace("_", "").isalnum():
        raise ValueError("Invalid scene identifier in manifest")
    artifacts = [store / "build-result.json", store / "model-calls.jsonl",
                 store / "perception", store / "reports", store / "timelines" / f"{pid}.npz",
                 store / "timelines" / f"{pid}_timeline.json"]
    if any(path.exists() for path in artifacts):
        raise ValueError("Build artifacts already exist. Prepare a new isolated store; results are never reused.")
    clips = manifest.get("clips") or []
    if not clips:
        raise ValueError("Prepared store contains no clips")
    root = (store / "video").resolve()
    for clip in clips:
        path = (root / clip["video_id"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Manifest references a missing clip or a path outside the video store")
        if sha256_file(path) != clip["sha256"]:
            raise ValueError(f"Prepared clip hash changed: {clip['video_id']}")
    if len({clip["video_id"] for clip in clips}) != len(clips):
        raise ValueError("Duplicate clip IDs in manifest")
    if abs(sum(clip["duration_seconds"] for clip in clips) - manifest["selection"]["duration_seconds"]) > 0.01:
        raise ValueError("Clip durations do not match the selected source duration")
    return manifest


def validate_perception(path: Path, labels: list[str], video_id: str) -> None:
    result = json.loads(path.read_text(encoding="utf-8"))
    parsed = result.get("parsed_response")
    if result.get("video_id") != video_id or not isinstance(parsed, dict):
        raise ValueError(f"Invalid perception result for {video_id}")
    actual = parsed.get("labels")
    if (not isinstance(actual, dict) or set(actual) != set(labels)
            or any(value not in {"YES", "NO", "UNABLE TO IDENTIFY"} for value in actual.values())):
        raise ValueError(f"Perception must return every taxonomy label with an allowed value: {video_id}")
    if not isinstance(parsed.get("summary"), str) or not parsed["summary"].strip():
        raise ValueError(f"Perception returned no summary: {video_id}")


def ledger_summary(path: Path) -> dict:
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    roles = collections.Counter(record["role"] for record in records)
    usage = {}
    for field in ("prompt_token_count", "candidates_token_count", "total_token_count",
                  "cached_content_token_count", "thoughts_token_count"):
        values = [(record.get("usage_metadata") or {}).get(field) for record in records]
        # Missing provider counters are unknown, not zero-cost/zero-token calls.
        usage[field] = sum(values) if values and all(value is not None for value in values) else None
    return {
        "model_call_count": len(records), "calls_by_role": dict(roles),
        "model_versions_served": sorted({r["model_served"] for r in records if r.get("model_served")}),
        "failed_model_calls": sum(r["status"] == "error" for r in records),
        "usage": usage,
        "calls_with_usage": sum(bool(record.get("usage_metadata")) for record in records),
        "usage_note": "Totals require a provider counter for every call; otherwise null. Cached/thought tokens are subsets, not extra totals. API dollar cost not calculated.",
    }


def build_video(store: Path, *, tracer_repo: Path = DEFAULT_TRACER_REPO,
                model: str = "gemini-4-argon") -> dict:
    store = Path(store).expanduser().resolve()
    tracer_repo = Path(tracer_repo).expanduser().resolve()
    manifest = check_store(store)
    if not (tracer_repo / "tracer/perception/run_perception.py").is_file():
        raise ValueError("TRACER checkout not found")
    # Set store settings before importing any upstream module with cached state.
    os.environ.update(TRACER_DATA_ROOT=str(store), TRACER_LOCAL_TZ="UTC",
                      TRACER_RESULTS_ROOT=str(store / "results"), TRACER_CACHE_ROOT=str(store / "cache"))
    sys.path.insert(0, str(tracer_repo))
    from tracer import config, data
    from tracer.backends.gemini import get_gemini_client
    from tracer.perception import build_timeline, run_perception
    from tracer.perception.prompts import load_prompt
    from tracer.perception.save_results import get_run_dir, video_id_to_filename
    from tracer.reports import generate_reports
    from tracer.tools import common
    from tracer.tools.labels import ACTIVITY_LABELS

    if config.REPO_ROOT.resolve() != tracer_repo:
        raise ValueError("A different TRACER checkout is already imported; run this in a fresh process.")
    data.reset_caches()
    common.reset_caches()
    revision = subprocess.run(["git", "-C", str(tracer_repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    result = {
        "status": "running", "started_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "patient_id": manifest["patient_id"], "model_requested": model,
        "upstream_commit": revision, "prepared_manifest_sha256": sha256_file(store / "manifest.json"),
        "prompt_sha256": {name: sha256_file(tracer_repo / "prompts" / f"{name}.yaml")
                          for name in ("perception_prompt", "report_hourly_v1")},
        "adapter_sha256": sha256_file(Path(__file__)),
        "report_prompt_change": "Explicit source kind, hour-specific coverage and unverified continuity; replace empty-EHR no-medication assertion with unknown.",
        "perception_prompt_changed": False,
        "fps_requested": None,
        "fps_note": "Provider default; upstream saved fps=1 is its assumption, not a measured sampling rate.",
        "source_duration_seconds": manifest["selection"]["duration_seconds"],
        "stage_counts": {"perception_expected": len(manifest["clips"]), "perception_completed": 0,
                         "timeline_minutes": 0, "reports_completed": 0},
    }
    result_path = store / "build-result.json"
    write_json(result_path, result)
    active_source = {}
    ledger = ModelLedger(store / "model-calls.jsonl", source_mapper=lambda _request: dict(active_source))
    try:
        client = ledger.instrument(get_gemini_client(), role="perception")
        prompt = load_prompt("perception_prompt")
        run_dir = get_run_dir(model, prompt.name, 0, store / "perception")
        for clip in manifest["clips"]:
            active_source.clear()
            active_source.update({"video_id": clip["video_id"], "source_url": manifest["source"].get("url"),
                                  "source_media_sha256": manifest["source"]["sha256"],
                                  "clip_sha256": clip["sha256"],
                                  "source_start_seconds": clip["source_start_seconds"],
                                  "source_end_seconds": clip["source_end_seconds"],
                                  "duration_seconds": clip["duration_seconds"]})
            run_perception.run_one(clip["video_id"], model, prompt, client, 0,
                                   video_root=store / "video", output_root=store / "perception")
            validate_perception(run_dir / video_id_to_filename(clip["video_id"]), ACTIVITY_LABELS, clip["video_id"])
            result["stage_counts"]["perception_completed"] += 1
            write_json(result_path, result)

        timeline = build_timeline.build(manifest["patient_id"], run_dir, store / "timelines",
                                        events=[], demographics={}, encounters=[])
        result["stage_counts"]["timeline_minutes"] = timeline["n_minutes"]
        result["timeline_note"] = "Minute slots; the final slot can be partial. Unknown labels remain in perception JSON but upstream's binary timeline maps them to zero."
        report_dir = store / "reports" / manifest["patient_id"]
        report_dir.mkdir(parents=True)
        report_template = load_prompt("report_hourly_v1")
        hours = generate_reports.group_outputs_by_hour(sorted(run_dir.glob("*.json")), room=data.room_for(manifest["patient_id"]))
        if not hours:
            raise ValueError("No perception outputs could be grouped for reporting")
        ledger.instrument(client, role="report")
        active_source.clear()
        for (date, hour), hour_data in sorted(hours.items()):
            clips = _report_clips(manifest, hour_data["start_local"])
            active_source.update({"source_media_sha256": manifest["source"]["sha256"],
                                  "source_start_seconds": clips[0]["source_start_seconds"],
                                  "source_end_seconds": clips[-1]["source_end_seconds"],
                                  "duration_seconds": sum(clip["duration_seconds"] for clip in clips),
                                  "evidence": "saved perception labels and captions; no EHR"})
            original = generate_reports.build_prompt_text(report_template, hour_data, [],
                                                         hour_data["start_local"], hour_data["end_local"])
            wrapped = report_context(original, manifest, hour_start=hour_data["start_local"])
            filename = f"hour_{date}_{hour:02d}"
            (report_dir / f"{filename}.prompt.txt").write_text(wrapped, encoding="utf-8")
            report = generate_reports.call_report_model(wrapped, model)
            if not isinstance(report, str) or not report.strip():
                raise ValueError("Report model returned no text")
            (report_dir / f"{filename}.md").write_text(report, encoding="utf-8")
            result["stage_counts"]["reports_completed"] += 1
        if ledger.recording_errors:
            raise RuntimeError("Model ledger could not save every call; this build is not auditable")
        result.update(ledger_summary(ledger.path))
        result["status"] = "completed"
    except Exception as error:
        result["status"] = "failed"
        result["error_type"] = type(error).__name__
        result.update(ledger_summary(ledger.path))
        raise
    finally:
        result["finished_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        result["ledger_recording_errors"] = ledger.recording_errors
        write_json(result_path, result)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--tracer-repo", type=Path, default=DEFAULT_TRACER_REPO)
    parser.add_argument("--model", default="gemini-4-argon")
    args = parser.parse_args(argv)
    try:
        result = build_video(**vars(args))
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        parser.exit(1, f"Build failed: {message}. Inspect the store's build-result.json and model-calls.jsonl.\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
