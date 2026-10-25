#!/usr/bin/env python3
"""Prepare a video-only TRACER store without importing synthetic patient records.

This command only reads and encodes local media. It makes no model or network
calls. TRACER's existing perception, timeline, report and viewer commands can
consume the resulting store. Dates are synthetic clock coordinates; manifest.json
maps them back to offsets in the original media.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

ANCHOR = dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
PAT_ID = "scene_001"
ROOM = "r001"
DEFAULT_TRACER_REPO = Path(__file__).resolve().parents[2] / "tracer-harness"
MEDICATION_COLUMNS = [
    "pat_id", "display_name", "taken_time", "mar_action", "sig", "dose_unit",
    "route", "infusion_rate", "mar_inf_rate_unit", "pharm_class_name", "thera_class_name",
]
FLOWSHEET_COLUMNS = ["pat_id", "row_disp_name", "recorded_time", "meas_value", "units"]
MEDIA_KINDS = ("fictional", "synthetic", "published")


def validate_source(media_kind: str, source_url: str | None) -> str | None:
    """Require provenance for published footage; do not verify reuse permission."""
    if media_kind not in MEDIA_KINDS:
        raise ValueError("Choose fictional, synthetic or published footage.")
    if media_kind != "published":
        return source_url
    if not isinstance(source_url, str) or not source_url.strip():
        raise ValueError("Published footage requires a source_url.")
    source_url = source_url.strip()
    parsed = urlsplit(source_url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password):
        raise ValueError("Published source_url must be an HTTP(S) viewing URL without credentials.")
    return source_url


def inspect_media(ffmpeg: str, path: Path) -> dict:
    """Use the bundled ffmpeg; its package does not bundle ffprobe."""
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(path)],
        capture_output=True, text=True, timeout=30,
    )
    duration = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not duration or not re.search(r"Stream .*Video:", result.stderr):
        raise ValueError(f"Could not read a video duration from {path.name}")
    hours, minutes, seconds = map(float, duration.groups())
    return {
        "duration_seconds": hours * 3600 + minutes * 60 + seconds,
        "has_audio": bool(re.search(r"Stream .*Audio:", result.stderr)),
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, columns: list[str], rows=()) -> None:
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def prepare_video(video: Path, out: Path, *, tracer_repo: Path = DEFAULT_TRACER_REPO,
                  max_minutes: float = 3, start_seconds: float = 0,
                  source_url: str | None = None, media_kind: str = "fictional",
                  height: int = 540) -> dict:
    """Create an isolated store. Refuse all existing nonempty output folders."""
    video = Path(video).expanduser().resolve()
    out = Path(out).expanduser().resolve()
    tracer_repo = Path(tracer_repo).expanduser().resolve()
    if not video.is_file():
        raise ValueError(f"Video file does not exist: {video}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError("Output must be a new or empty directory; existing stores are never reused.")
    if not math.isfinite(max_minutes) or max_minutes <= 0:
        raise ValueError("max_minutes must be a positive finite number")
    if not math.isfinite(start_seconds) or start_seconds < 0:
        raise ValueError("start_seconds must be a nonnegative finite number")
    if height <= 0 or height % 2:
        raise ValueError("height must be a positive even number")
    source_url = validate_source(media_kind, source_url)
    taxonomy = tracer_repo / "tracer/perception/taxonomy/activity_key.csv"
    if not taxonomy.is_file():
        raise ValueError(f"TRACER taxonomy not found in {tracer_repo}")

    from imageio_ffmpeg import get_ffmpeg_exe

    ffmpeg = get_ffmpeg_exe()
    source_info = inspect_media(ffmpeg, video)
    remaining = source_info["duration_seconds"] - start_seconds
    if remaining <= 0:
        raise ValueError("start_seconds is outside the source video")
    duration = min(remaining, max_minutes * 60)
    source_hash = sha256_file(video)
    out.mkdir(parents=True, exist_ok=True)
    clips = []

    for index in range(math.ceil(duration / 60)):
        offset = index * 60
        length = min(60, duration - offset)
        clock = ANCHOR + dt.timedelta(seconds=offset)
        video_id = f"{clock:%Y_%m_%d}/{clock:%H_%M}_{ROOM}_lt.mp4"
        destination = out / "video" / video_id
        destination.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
            "-ss", str(start_seconds + offset), "-i", str(video), "-t", str(length),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "26", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart", str(destination),
        ], check=True)
        encoded = inspect_media(ffmpeg, destination)
        if source_info["has_audio"] and not encoded["has_audio"]:
            raise RuntimeError(f"Source audio was lost while encoding {video_id}")
        clips.append({
            "video_id": video_id,
            "synthetic_minute_utc": clock.isoformat().replace("+00:00", "Z"),
            "source_start_seconds": round(start_seconds + offset, 6),
            "source_end_seconds": round(start_seconds + offset + length, 6),
            "duration_seconds": round(length, 6),
            "encoded_duration_seconds": encoded["duration_seconds"],
            "has_audio": encoded["has_audio"],
            "size_bytes": destination.stat().st_size,
            "sha256": sha256_file(destination),
        })

    # TRACER's end_time_utc is the start of its final exposed minute, inclusive.
    # The precise end of a partial clip is carried separately in the manifest.
    write_csv(out / "stays.csv", [
        "pat_id", "start_time_utc", "end_time_utc", "room", "video_dir", "timeline_dir",
    ], [{
        "pat_id": PAT_ID, "start_time_utc": clips[0]["synthetic_minute_utc"],
        "end_time_utc": clips[-1]["synthetic_minute_utc"], "room": ROOM,
        "video_dir": "", "timeline_dir": "",
    }])
    (out / "ehr").mkdir()
    write_csv(out / "ehr/medications.csv", MEDICATION_COLUMNS)
    write_csv(out / "ehr/flowsheet.csv", FLOWSHEET_COLUMNS)
    write_json(out / "events.json", [])
    write_json(out / "demographics.json", {})
    write_json(out / "encounters.json", [])
    (out / "timelines").mkdir()
    shutil.copyfile(taxonomy, out / "timelines/activity_key.csv")
    (out / "clips.txt").write_text(
        "".join(f"{clip['video_id']}\n" for clip in clips), encoding="utf-8",
    )
    manifest = {
        "schema_version": 1,
        "status": "prepared",
        "prepared_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "patient_id": PAT_ID,
        "media_kind": media_kind,
        "clinical_data_supplied": False,
        "synthetic_anchor_utc": ANCHOR.isoformat().replace("+00:00", "Z"),
        "clock_note": "Synthetic UTC clock for TRACER indexing, not a clinical date. Use clip source offsets for citations.",
        "source": {
            "path": str(video), "url": source_url, "sha256": source_hash,
            "size_bytes": video.stat().st_size, **source_info,
            "permission_note": "Source use is the caller's responsibility; this adapter does not verify publication, consent or reuse permission.",
        },
        "selection": {
            "start_seconds": start_seconds, "end_seconds": start_seconds + duration,
            "duration_seconds": duration, "max_minutes": max_minutes,
        },
        "encoding": {
            "clip_seconds": 60, "height": height, "video_codec": "h264", "crf": 26,
            "camera_views": ["lt"],
            "view_note": "One source video stream stored as the left view; no second camera is supplied. Clips are re-encoded at the stated height.",
            "audio": "First source audio track preserved as AAC when present; no transcript produced.",
            "partial_final_minute_preserved": True,
        },
        "tracer_repo": str(tracer_repo),
        "clips": clips,
        "model_calls": 0,
    }
    write_json(out / "manifest.json", manifest)
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="New or empty isolated data store")
    parser.add_argument("--tracer-repo", type=Path, default=DEFAULT_TRACER_REPO)
    parser.add_argument("--max-minutes", type=float, default=3, help="Maximum media minutes to prepare (default: 3)")
    parser.add_argument("--start-seconds", type=float, default=0)
    parser.add_argument("--source-url", help="Required viewing URL for published footage; permission to use the source is the caller's responsibility")
    parser.add_argument("--media-kind", choices=MEDIA_KINDS, default="fictional")
    parser.add_argument("--height", type=int, default=540)
    args = parser.parse_args(argv)
    try:
        manifest = prepare_video(**vars(args))
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Preparation failed: {error}\n")
    print(json.dumps({
        "store": str(args.out.expanduser().resolve()), "clips": len(manifest["clips"]),
        "prepared_seconds": manifest["selection"]["duration_seconds"],
        "clinical_data_supplied": False, "model_calls": 0,
        "manifest": str(args.out.expanduser().resolve() / "manifest.json"),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
