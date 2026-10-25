#!/usr/bin/env python3
"""Extract a bounded local video interval and actual source frames/crops.

No model calls, downloads, resizing or generated imagery. Frame times are source
seconds; each selects the first decoded frame at or after that time and before
the exclusive interval end. FFmpeg's autorotation is applied before extraction.
Inputs must be self-contained MOV/MP4-family or Matroska/WebM containers;
playlists and manifests are rejected by detected format, regardless of suffix.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import struct
import subprocess

from imageio_ffmpeg import get_ffmpeg_exe

try:
    from .prepare_video import inspect_media, sha256_file, write_json
except ImportError:
    from prepare_video import inspect_media, sha256_file, write_json

MAX_INTERVAL_SECONDS = 300
MAX_FRAMES = 16
MAX_CROPS = 32
SOURCE_FORMATS = {"mov,mp4,m4a,3gp,3g2,mj2": "mov", "matroska,webm": "matroska"}


def _finite(value):
    return type(value) in {int, float} and math.isfinite(value)


def _source_media(ffmpeg, video):
    # Reject dependency-bearing demuxers before they can open referenced files.
    # MOV external tracks are disabled by FFmpeg's default and explicitly below.
    result = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-protocol_whitelist", "file,pipe",
                             "-format_whitelist", "mov,matroska", "-i", str(video)],
                            capture_output=True, text=True, timeout=30)
    detected = re.search(r"^Input #0, (.+), from ", result.stderr, re.MULTILINE)
    if not detected or detected.group(1) not in SOURCE_FORMATS:
        raise ValueError("Only self-contained MOV/MP4-family or Matroska/WebM sources are supported; playlists and manifests are rejected.")
    duration = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not duration or not re.search(r"Stream .*Video:", result.stderr):
        raise ValueError("Could not read a video duration from the supported source container.")
    hours, minutes, seconds = map(float, duration.groups())
    demuxer = SOURCE_FORMATS[detected.group(1)]
    inputs = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "mov,matroska", "-f", demuxer]
    if demuxer == "mov":
        inputs += ["-enable_drefs", "0", "-use_absolute_path", "0"]
    return {"duration_seconds": hours * 3600 + minutes * 60 + seconds,
            "has_audio": bool(re.search(r"Stream .*Audio:", result.stderr)),
            "demuxer": demuxer}, [*inputs, "-i", str(video)]


def _run(ffmpeg, arguments):
    result = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-n", *arguments],
                            capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(f"FFmpeg failed: {result.stderr[-1500:]}")
    return result.stderr


def _decoded_frames(log):
    base = re.search(r"config in time_base:\s*(\d+/\d+)", log)
    matches = re.findall(r"\bn:\s*\d+\s+pts:\s*(-?\d+)\s+pts_time:\s*\S+.*?\bs:(\d+)x(\d+)", log)
    if not base or not matches:
        raise ValueError("No decoded video frame exists in the requested interval.")
    return [{"decoded_source_pts": int(pts), "time_base": base.group(1),
             "decoded_source_seconds": float(int(pts) * Fraction(base.group(1))),
             "width": int(width), "height": int(height)} for pts, width, height in matches]


def _png_size(path):
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n" or len(header) != 24:
        raise ValueError("Expected an extracted PNG.")
    return struct.unpack(">II", header[16:24])


def _artifact(path, out):
    return {"path": str(path.relative_to(out)), "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size}


def extract_evidence(video, out, start_seconds, end_seconds, frame_times=None, boxes=None, *, include_clip=True):
    """Save clip + frames + crops in a new directory and return their manifest.

    ``boxes`` is a list of {frame_index, box_2d:[ymin,xmin,ymax,xmax]} using
    0–1000 coordinates on the autorotated full frame. Invalid boxes are rejected,
    never clamped. With no frame_times, extract one frame at the interval start.
    include_clip=False skips redundant video encoding for frame/crop-only work.
    """
    video, out = Path(video).expanduser().resolve(), Path(out).expanduser().resolve()
    if not video.is_file():
        raise ValueError("An existing local video file is required.")
    if out.exists():
        raise ValueError("Output directory already exists; use a new directory.")
    if type(include_clip) is not bool:
        raise ValueError("include_clip must be a boolean.")
    if (not all(_finite(v) for v in (start_seconds, end_seconds))
            or not 0 <= start_seconds < end_seconds
            or end_seconds - start_seconds > MAX_INTERVAL_SECONDS):
        raise ValueError("Choose a positive interval of at most 300 seconds with a nonnegative start.")
    times = [start_seconds] if frame_times is None else list(frame_times)
    if (not 1 <= len(times) <= MAX_FRAMES
            or any(not _finite(t) or not start_seconds <= t < end_seconds for t in times)):
        raise ValueError("Choose 1–16 source frame times inside [start, end).")
    boxes = [] if boxes is None else list(boxes)
    if len(boxes) > MAX_CROPS:
        raise ValueError("At most 32 crops may be requested.")
    for item in boxes:
        if (not isinstance(item, dict) or set(item) != {"frame_index", "box_2d"}
                or type(item["frame_index"]) is not int or not 0 <= item["frame_index"] < len(times)
                or not isinstance(item["box_2d"], (list, tuple)) or len(item["box_2d"]) != 4):
            raise ValueError("Each crop needs a valid frame_index and four box_2d coordinates.")
        ymin, xmin, ymax, xmax = item["box_2d"]
        if (not all(_finite(v) and 0 <= v <= 1000 for v in (ymin, xmin, ymax, xmax))
                or ymin >= ymax or xmin >= xmax):
            raise ValueError("Crop box must have positive area and coordinates within 0–1000.")
    ffmpeg = get_ffmpeg_exe()
    media, inputs = _source_media(ffmpeg, video)
    if end_seconds > media["duration_seconds"]:
        raise ValueError("Requested interval exceeds the probed source duration.")
    source_hash = sha256_file(video)
    out.mkdir(parents=True, exist_ok=False)
    result = {"schema_version": 1, "status": "started", "model_calls": 0,
              "source": {"path": str(video), "sha256": source_hash, **media,
                         "duration_precision_note": "FFmpeg container duration probe; typically rounded to hundredths of a second."},
              "selection": {"start_seconds": start_seconds, "end_seconds": end_seconds, "end_exclusive": True},
              "settings": {"rotation": "FFmpeg default autorotation applied; dimensions and boxes use the displayed orientation.",
                           "source_formats": "Detected MOV/MP4-family or Matroska/WebM only; decoder format pinned, MOV external tracks disabled, no playlist dependencies.",
                           "frame_selection": "First decoded frame at or after requested source time and before interval end.",
                           "clock": "FFmpeg input playback timestamps normalized by its default demuxer behavior; not wall-clock time.",
                           "frames": "Full decoded resolution, RGB24 PNG; no resize, enhancement or generated pixels.",
                           "clip": "H.264 CRF18, VFR timestamps; first audio stream trimmed and re-encoded as AAC when present.",
                           "crop_rounding": "floor left/top and ceil right/bottom; pixel bounds are end-exclusive."},
              "frames": [], "crops": []}
    write_json(out / "manifest.json", result)
    try:
        for index, requested in enumerate(times):
            target = out / f"frame-{index:03d}.png"
            filters = f"select='gte(t,{requested})*lt(t,{end_seconds})',format=rgb24,showinfo"
            log = _run(ffmpeg, [*inputs, "-map", "0:v:0", "-vf", filters, "-frames:v", "1",
                                "-fps_mode", "passthrough", "-an", str(target)])
            decoded = _decoded_frames(log)[0]
            if not requested <= decoded["decoded_source_seconds"] < end_seconds:
                raise ValueError("Decoded frame timestamp is outside the requested bounds.")
            if _png_size(target) != (decoded["width"], decoded["height"]):
                raise ValueError("Extracted frame dimensions do not match decoder metadata.")
            result["frames"].append({"index": index, "requested_source_seconds": requested,
                                     **decoded, **_artifact(target, out)})
        for index, item in enumerate(boxes):
            parent = result["frames"][item["frame_index"]]
            ymin, xmin, ymax, xmax = item["box_2d"]
            left, top = math.floor(xmin * parent["width"] / 1000), math.floor(ymin * parent["height"] / 1000)
            right, bottom = math.ceil(xmax * parent["width"] / 1000), math.ceil(ymax * parent["height"] / 1000)
            target = out / f"crop-{index:03d}.png"
            _run(ffmpeg, ["-i", str(out / parent["path"]), "-vf",
                          f"crop={right-left}:{bottom-top}:{left}:{top}:exact=1,format=rgb24",
                          "-frames:v", "1", str(target)])
            if _png_size(target) != (right - left, bottom - top):
                raise ValueError("Crop dimensions do not match requested pixel bounds.")
            result["crops"].append({"frame_index": item["frame_index"], "parent_frame_sha256": parent["sha256"],
                                    "decoded_source_seconds": parent["decoded_source_seconds"],
                                    "box_2d": list(item["box_2d"]), "pixel_xyxy": [left, top, right, bottom],
                                    "width": right-left, "height": bottom-top, **_artifact(target, out)})
        if not include_clip:
            if sha256_file(video) != source_hash:
                raise ValueError("Source changed during extraction.")
            result.update(status="completed", clip_omitted=True)
            return result
        target = out / "clip.mp4"
        filters = f"trim=start={start_seconds}:end={end_seconds},showinfo,setpts=PTS-{start_seconds}/TB"
        audio = (["-af", f"atrim=start={start_seconds}:end={end_seconds},asetpts=PTS-{start_seconds}/TB",
                  "-c:a", "aac", "-b:a", "192k"] if media["has_audio"] else [])
        log = _run(ffmpeg, [*inputs, "-map", "0:v:0", "-map", "0:a:0?", "-vf", filters,
                            *audio, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                            "-pix_fmt", "yuv444p", "-fps_mode", "vfr", "-t", str(end_seconds-start_seconds),
                            "-movflags", "+faststart", str(target)])
        frames = _decoded_frames(log)
        if any(not start_seconds <= frame["decoded_source_seconds"] < end_seconds for frame in frames):
            raise ValueError("Clip contains decoded frames outside the requested interval.")
        encoded = inspect_media(ffmpeg, target)
        if media["has_audio"] and not encoded["has_audio"]:
            raise ValueError("Source audio was lost from the extracted clip.")
        result["clip"] = {**_artifact(target, out), "encoded_duration_seconds": encoded["duration_seconds"],
                          "has_audio": encoded["has_audio"], "source_frame_count": len(frames),
                          "first_source_frame": frames[0], "last_source_frame": frames[-1],
                          "duration_note": "Encoded duration can differ at frame/audio-packet boundaries; source frame timestamps above are measured before re-encoding."}
        if sha256_file(video) != source_hash:
            raise ValueError("Source changed during extraction.")
        result["status"] = "completed"
    except Exception as exc:
        result.update(status="failed", error={"class": type(exc).__name__, "message": str(exc)[:1800]})
        raise
    finally:
        write_json(out / "manifest.json", result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--start-seconds", type=float, required=True)
    parser.add_argument("--end-seconds", type=float, required=True)
    parser.add_argument("--frame-times", type=float, nargs="+", help="Absolute source seconds; default is interval start")
    parser.add_argument("--boxes", type=Path, help="JSON list of {frame_index, box_2d:[ymin,xmin,ymax,xmax]} in 0–1000 coordinates")
    args = vars(parser.parse_args(argv))
    if args["boxes"] is not None:
        args["boxes"] = json.loads(args["boxes"].read_text())
    result = extract_evidence(**args)
    print(json.dumps({"status": result["status"], "frames": len(result["frames"]),
                      "crops": len(result["crops"]), "manifest": str(Path(args["out"]) / "manifest.json")}))


if __name__ == "__main__":
    main()
