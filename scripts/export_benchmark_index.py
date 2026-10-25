#!/usr/bin/env python3
"""Publish reviewed TRACER predictions for a source-mapped benchmark montage.

Copies only labels, captions, the exact saved report and source offsets. No
media, EHR, prompts, provider responses or local paths enter the public payload.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

try:
    from .export_tracer_demo import LABELS
    from .prepare_video import DEFAULT_TRACER_REPO
except ImportError:
    from export_tracer_demo import LABELS
    from prepare_video import DEFAULT_TRACER_REPO


def read(path):
    return json.loads(Path(path).read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def public_text(value):
    require(isinstance(value, str) and 0 < len(value) < 100000, "Missing or oversized reviewed text")
    require(not re.search(r"/Users/|/home/|file://|gs://|s3://|AIza[\w-]+|sk-[A-Za-z0-9]{12,}", value), "Text contains a local path or credential-shaped value")
    return value


def export_data(manifest, composition, build, matrix, captions, report, *, reviewed=False,
                comparison_id="benchmark-index", title="Published benchmark montage"):
    require(reviewed, "Explicit source/caption/report publication review is required")
    require(manifest.get("media_kind") == "published" and manifest.get("clinical_data_supplied") is False, "Only published video without clinical records is supported")
    require(build.get("status") == "completed", "TRACER build is not complete")
    require(build.get("ledger_recording_errors") == 0, "TRACER build trace is incomplete or unverified")
    source = manifest["source"]
    require(source.get("sha256") == composition.get("source_sha256"), "Montage source hash differs from composition")
    require(bool(re.fullmatch(r"[a-f0-9]{64}", source.get("sha256", ""))), "Invalid source hash")
    duration = source["duration_seconds"]
    require(number(duration) and duration > 0 and duration <= 3600, "This exporter supports a single partial-hour report")
    require(manifest["selection"]["start_seconds"] == 0 and manifest["selection"]["end_seconds"] == duration, "Export must cover the complete montage")
    url = urlsplit(composition["source_url"])
    ids = parse_qs(url.query).get("v", [])
    require(url.scheme == "https" and url.hostname == "www.youtube.com" and url.path == "/watch" and not url.username and not url.password and len(ids) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{11}", ids[0]), "Expected public YouTube source URL")
    require(source.get("url") == composition["source_url"], "Source URLs disagree")
    segments, previous = [], 0
    for segment in composition["segments"]:
        fields = ("start_seconds", "end_seconds", "source_start_seconds", "source_end_seconds")
        require(all(number(segment.get(key)) for key in fields), "Invalid source mapping")
        start, end, original_start, original_end = (segment[key] for key in fields)
        require(start == previous and end > start and original_start >= 0 and math.isclose(end-start, original_end-original_start, abs_tol=.001), "Composition has gaps or changed time scale")
        segments.append({key: segment[key] for key in fields})
        previous = end
    require(previous == duration, "Composition does not cover the montage")
    anchor = datetime.fromisoformat(manifest["synthetic_anchor_utc"].replace("Z", "+00:00"))
    require(anchor.utcoffset() is not None, "Index anchor must have a timezone")
    clips = manifest["clips"]
    require(len(clips) == math.ceil(duration / 60) and len(matrix) >= len(clips), "Missing activity bins")
    bins, previous = [], 0
    for index, clip in enumerate(clips):
        start, end = clip["source_start_seconds"], clip["source_end_seconds"]
        require(number(start) and number(end) and start == previous and start == index*60 and 0 < end-start <= 60, "Invalid bin offsets")
        require(end <= duration and math.isclose(clip["duration_seconds"], end-start), "Bin exceeds source")
        bits = list(matrix[index])
        require(len(bits) == len(LABELS) and all(type(bit) is int and bit in (0, 1) for bit in bits), "Invalid action matrix")
        # The parser's generated video_id can contain an invented date. Never use it.
        caption = captions[clip["video_id"]]
        bins.append({"id": f"bin-{index:03d}", "start_seconds": start, "end_seconds": end,
                     "duration_seconds": end-start, "index_utc": (anchor+timedelta(seconds=start)).isoformat(),
                     "bits": bits, "caption": public_text(caption)})
        previous = end
    require(previous == duration, "Final partial bin missing")
    require(bool(re.fullmatch(r"[A-Za-z0-9_-]+", comparison_id)), "Invalid comparison ID")
    return {"schema_version": 1, "kind": "saved_benchmark_tracer_index", "comparison_id": comparison_id,
            "source": {"title": public_text(title), "url": composition["source_url"], "youtube_id": ids[0],
                       "duration_seconds": duration, "sha256": source["sha256"], "original_recording_sha256": None},
            "model": build["model_requested"], "upstream_commit": build["upstream_commit"],
            "clinical_data_supplied": False, "camera_views": 1,
            "clock_note": "Elapsed montage seconds map to original recording seconds below. UTC keys are synthetic indexing coordinates, not patient dates.",
            "caption_note": "Exact saved model captions and report, reviewed for publication, not clinically validated. Zero bits include NO and UNABLE TO IDENTIFY in upstream's binary projection.",
            "activity_labels": LABELS, "bins": bins, "composition": {"segments": segments},
            "timeline_bounds": {"start_utc": anchor.isoformat(), "end_utc": (anchor+timedelta(seconds=duration)).isoformat()},
            "report": {"id": "saved-partial-hour-report", "start_seconds": 0, "end_seconds": duration,
                       "kind": "exact_saved_model_report", "sha256": hashlib.sha256(report.encode()).hexdigest(), "markdown": public_text(report)}}


def export_store(store, composition, *, tracer_repo=DEFAULT_TRACER_REPO, reviewed=False,
                 comparison_id="benchmark-index", title="Published benchmark montage"):
    store = Path(store).resolve()
    require(reviewed, "Explicit publication review is required")
    manifest = read(store/"manifest.json")
    build = read(store/"build-result.json")
    require(build.get("prepared_manifest_sha256") == hashlib.sha256((store/"manifest.json").read_bytes()).hexdigest(), "Build and prepared manifest differ")
    for filename in ("demographics.json", "encounters.json", "events.json"):
        require(not read(store/filename), "Clinical records cannot be published")
    for path in (store/"ehr").glob("*.csv"):
        with path.open(newline="") as handle:
            require(not list(csv.DictReader(handle)), "EHR rows are present")
    patient_id = manifest["patient_id"]
    require(bool(re.fullmatch(r"[A-Za-z0-9_-]+", patient_id)), "Invalid store ID")
    captions = {}
    perception = store/"perception"/build["model_requested"]/"perception_prompt"/"run_0"
    require(perception.resolve().is_relative_to(store), "Invalid model directory")
    for clip in manifest["clips"]:
        key = clip["video_id"]
        require(re.fullmatch(r"\d{4}_\d{2}_\d{2}/\d{2}_\d{2}_[A-Za-z0-9]+_(lt|rt)\.mp4", key), "Invalid clip identifier")
        payload = read(perception/(key.replace("/", "__").removesuffix(".mp4")+".json"))
        captions[key] = payload["parsed_response"]["summary"]
    reports = list((store/"reports"/patient_id).glob("hour_*.md"))
    require(len(reports) == 1, "Expected exactly one saved report")
    # Reuse the released bit-packed timeline loader rather than reimplement it.
    sys.path.insert(0, str(Path(tracer_repo).resolve()))
    from tracer.tools import common
    from tracer.tools.labels import ACTIVITY_LABELS
    require(ACTIVITY_LABELS == LABELS, "Upstream taxonomy changed")
    old = os.environ.get("TRACER_DATA_ROOT")
    try:
        os.environ["TRACER_DATA_ROOT"] = str(store)
        common.reset_caches()
        matrix = common.load_action_matrix(patient_id).tolist()
    finally:
        if old is None:
            os.environ.pop("TRACER_DATA_ROOT", None)
        else:
            os.environ["TRACER_DATA_ROOT"] = old
        common.reset_caches()
    return export_data(manifest, read(composition), build, matrix, captions, reports[0].read_text(), reviewed=reviewed,
                       comparison_id=comparison_id, title=title)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--composition", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tracer-repo", type=Path, default=DEFAULT_TRACER_REPO)
    parser.add_argument("--reviewed", action="store_true", help="Confirm publication review of all captions and report")
    parser.add_argument("--comparison-id", required=True)
    parser.add_argument("--title", required=True)
    args = parser.parse_args()
    require(not args.out.exists(), "Output already exists")
    result = export_store(args.store, args.composition, tracer_repo=args.tracer_repo, reviewed=args.reviewed,
                          comparison_id=args.comparison_id, title=args.title)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(f"Exported {len(result['bins'])} saved model bins; no media or EHR copied.")


if __name__ == "__main__":
    main()
